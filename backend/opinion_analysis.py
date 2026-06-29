"""Filtered semantic retrieval and deterministic theme aggregation for claims."""

import math
import os
import re

import requests

import config
from embeddings import embed_query, to_pgvector

CLUSTER_SIMILARITY = float(os.environ.get("CLAIM_CLUSTER_SIMILARITY", "0.82"))
MIN_QUERY_SIMILARITY = float(os.environ.get("CLAIM_MIN_QUERY_SIMILARITY", "0.35"))
MAX_CLAIMS = int(os.environ.get("CLAIM_ANALYSIS_MAX_ROWS", "5000"))
VALID_SENTIMENTS = {"positive", "negative", "neutral", "mixed"}
VALID_SPEAKER_TYPES = {
    "enthusiast", "owner", "customer", "journalist", "official", "unknown",
}
ASPECT_TERMS = {
    "leather", "upholstery", "seat", "seats", "interior", "steering",
    "handling", "ride", "comfort", "suspension", "engine", "transmission",
    "performance", "acceleration", "brake", "brakes", "reliability",
    "quality", "price", "value", "design", "exterior", "infotainment",
    "technology", "screen", "range", "charging", "battery", "space", "cargo",
}


def infer_claim_filters(question):
    text = str(question or "").casefold()
    if any(word in text for word in (
        "negative", "complaint", "complaints", "concern", "concerns",
        "problem", "problems", "dislike", "hate", "worst",
    )):
        sentiment = "negative"
    elif any(word in text for word in (
        "positive", "praise", "praises", "love", "liked", "best",
    )):
        sentiment = "positive"
    elif "neutral" in text:
        sentiment = "neutral"
    else:
        sentiment = None
    speaker_aliases = {
        "enthusiast": ("enthusiast", "enthusiasts", "car people", "petrolhead"),
        "owner": ("owner", "owners"),
        "customer": ("customer", "customers", "buyer", "buyers", "shopper"),
        "journalist": ("journalist", "journalists", "reviewer", "reviewers", "press"),
        "official": ("official", "manufacturer", "dealer", "regulator"),
    }
    speaker_type = next(
        (kind for kind, words in speaker_aliases.items() if any(w in text for w in words)),
        None,
    )
    return sentiment, speaker_type


def is_pattern_question(question):
    return bool(re.search(
        r"\b(most repeated|keep repeating|repeated|recurring|common(?:est)?|"
        r"top complaint|main complaint|patterns?|themes?|across|overall)\b",
        str(question or "").casefold(),
    ))


def _clean_list(value, allowed=None, lowercase=False, limit=50):
    if not isinstance(value, list):
        return []
    result = []
    for item in value[:limit]:
        text = str(item or "").strip()
        if lowercase:
            text = text.lower()
        if text and (allowed is None or text in allowed) and text not in result:
            result.append(text)
    return result


def normalize_analysis_filters(value):
    """Validate the client filter contract; disabled filters have no effect."""
    raw = value if isinstance(value, dict) else {}
    enabled = raw.get("enabled") is True
    if not enabled:
        return {
            "enabled": False,
            "sources": [],
            "sentiments": [],
            "categories": [],
            "speaker_types": [],
            "exclude_promotional": False,
        }
    return {
        "enabled": True,
        "sources": _clean_list(raw.get("sources")),
        "sentiments": _clean_list(
            raw.get("sentiments"), VALID_SENTIMENTS, lowercase=True,
        ),
        "categories": _clean_list(raw.get("categories"), lowercase=True),
        "speaker_types": _clean_list(
            raw.get("speaker_types"), VALID_SPEAKER_TYPES, lowercase=True,
        ),
        "exclude_promotional": raw.get("exclude_promotional") is True,
    }


def _intersect_inferred(explicit, inferred):
    if not inferred:
        return explicit
    if explicit and inferred not in explicit:
        return ["__no_match__"]
    return [inferred]


def _effective_filters(question, filters):
    normalized = normalize_analysis_filters(filters)
    inferred_sentiment, inferred_speaker = infer_claim_filters(question)
    sentiments = normalized["sentiments"] if normalized["enabled"] else []
    speakers = normalized["speaker_types"] if normalized["enabled"] else []
    text = str(question or "").casefold()
    return {
        **normalized,
        "sentiments": _intersect_inferred(sentiments, inferred_sentiment),
        "speaker_types": _intersect_inferred(speakers, inferred_speaker),
        "exclude_promotional": (
            normalized["exclude_promotional"]
            or any(phrase in text for phrase in (
                "not promotional", "non-promotional", "non promotional",
                "organic opinions", "genuine opinions",
            ))
        ),
    }


def _headers():
    return {
        "apikey": config.SUPABASE_SERVICE_KEY,
        "Authorization": f"Bearer {config.SUPABASE_SERVICE_KEY}",
        "Content-Type": "application/json",
    }


def _parse_vector(value):
    if isinstance(value, list):
        return [float(x) for x in value]
    text = str(value or "").strip().strip("[]")
    if not text:
        return []
    try:
        return [float(x) for x in text.split(",")]
    except ValueError:
        return []


def _cosine(left, right):
    if not left or len(left) != len(right):
        return 0.0
    dot = sum(a * b for a, b in zip(left, right))
    ln = math.sqrt(sum(a * a for a in left))
    rn = math.sqrt(sum(b * b for b in right))
    return dot / (ln * rn) if ln and rn else 0.0


def _rpc_claims(question, event_id, filters, limit, use_semantic_query=True):
    query_vector = embed_query(question) if use_semantic_query else None
    if use_semantic_query and not query_vector:
        return []
    if not config.SUPABASE_URL or not config.SUPABASE_SERVICE_KEY:
        return []
    effective = _effective_filters(question, filters)
    try:
        response = requests.post(
            f"{config.SUPABASE_URL.rstrip('/')}/rest/v1/rpc/match_opinion_claims",
            headers=_headers(),
            json={
                "query_embedding": to_pgvector(query_vector),
                "match_event_id": event_id,
                "match_sentiments": effective["sentiments"] or None,
                "match_speaker_types": effective["speaker_types"] or None,
                "match_sources": effective["sources"] or None,
                "match_categories": effective["categories"] or None,
                "exclude_promotional": effective["exclude_promotional"],
                "match_count": limit,
            },
            timeout=45,
        )
        response.raise_for_status()
        rows = response.json()
        if not isinstance(rows, list):
            return []
        if not use_semantic_query:
            return rows
        return [row for row in rows if (
            float(row.get("similarity") or 0) >= MIN_QUERY_SIMILARITY
        )]
    except Exception as exc:
        print(f"  opinion retrieval error: {exc}")
        return []


def retrieve_claims(question, event_id=None, limit=250, filters=None):
    """Retrieve claims with explicit and inferred filters applied before rank."""
    return _rpc_claims(
        question, event_id, filters, limit, use_semantic_query=True,
    )


def cluster_claims(rows, threshold=CLUSTER_SIMILARITY):
    """Greedily cluster paraphrases and count distinct source rows."""
    prepared = []
    for row in rows:
        vector = _parse_vector(row.get("embedding"))
        if vector:
            prepared.append({**row, "_vector": vector})
    prepared.sort(key=lambda row: float(row.get("similarity") or 0), reverse=True)

    clusters = []
    clusters_by_aspect = {}
    for row in prepared:
        aspect = str(row.get("aspect") or "unknown")
        candidates = clusters_by_aspect.setdefault(aspect, [])
        best = None
        best_score = threshold
        for cluster in candidates:
            score = _cosine(row["_vector"], cluster["_centroid"])
            if score >= best_score:
                best, best_score = cluster, score
        if best is None:
            best = {
                "_centroid": row["_vector"][:],
                "_vector_sum": row["_vector"][:],
                "rows": [row],
            }
            clusters.append(best)
            candidates.append(best)
            continue
        best["rows"].append(row)
        best["_vector_sum"] = [
            a + b for a, b in zip(best["_vector_sum"], row["_vector"])
        ]
        count = len(best["rows"])
        best["_centroid"] = [value / count for value in best["_vector_sum"]]

    results = []
    for cluster in clusters:
        members = cluster["rows"]
        distinct = {
            row.get("source_url")
            or f"{row.get('source_table')}:{row.get('source_row_id')}"
            for row in members
        }
        representative = max(
            members,
            key=lambda row: (
                float(row.get("confidence") or 0),
                float(row.get("similarity") or 0),
            ),
        )
        evidence = []
        seen_sources = set()
        for row in members:
            source = (
                row.get("source_url")
                or f"{row.get('source_table')}:{row.get('source_row_id')}"
            )
            if source in seen_sources:
                continue
            seen_sources.add(source)
            evidence.append({
                "quote": row.get("evidence"),
                "url": row.get("source_url"),
                "speaker_type": row.get("speaker_type"),
            })
            if len(evidence) == 3:
                break
        results.append({
            "theme": representative.get("theme") or representative.get("claim"),
            "aspect": representative.get("aspect"),
            "sentiment": representative.get("sentiment"),
            "mentions": len(distinct),
            "claim_rows": len(members),
            "evidence": evidence,
        })
    return sorted(results, key=lambda item: (item["mentions"], item["claim_rows"]), reverse=True)


def analyze_claims(question, event_id=None, filters=None):
    """Return claim evidence or repeated themes, depending on query intent."""
    if is_pattern_question(question):
        try:
            has_topic = bool(set(re.findall(
                r"[a-z]+", str(question or "").casefold(),
            )).intersection(ASPECT_TERMS))
            rows = _rpc_claims(
                question,
                event_id,
                filters,
                MAX_CLAIMS,
                use_semantic_query=has_topic,
            )
        except Exception as exc:
            print(f"  opinion population fetch error: {exc}")
            rows = []
    else:
        rows = retrieve_claims(question, event_id, filters=filters)
    applied_filters = _effective_filters(question, filters)
    return {
        "mode": "patterns" if is_pattern_question(question) else "evidence",
        "population": len({
            row.get("source_url")
            or f"{row.get('source_table')}:{row.get('source_row_id')}"
            for row in rows
        }),
        "themes": cluster_claims(rows)[:12],
        "filters": applied_filters,
    }
