"""Event-scoped dashboard clarity: themes, ranked content, and priority flags."""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timezone
import os
import re

import requests

import config
from articles_store import list_articles_for_analysis


FLAG_QUERIES = (
    (
        "ownership_regret",
        "Ownership regret",
        "A customer bought the vehicle or product and strongly regrets the purchase or feels disappointed after owning it.",
        "Someone may regret buying or owning the product.",
    ),
    (
        "safety_reliability",
        "Safety or reliability",
        "A serious safety issue, breakdown, repeated defect, reliability failure, recall, fire, crash, or dangerous malfunction.",
        "Potential safety, defect, or reliability concern.",
    ),
    (
        "reputation_risk",
        "Escalating criticism",
        "Severe criticism, anger, boycott intent, legal escalation, viral complaint, or major reputation risk for an automotive brand.",
        "Strong criticism may need a response.",
    ),
)

NEGATIVE_TERMS = {
    "regret", "disappointed", "disappointment", "worst", "hate", "broken",
    "breakdown", "unsafe", "dangerous", "defect", "failure", "failed", "recall",
    "fire", "crash", "lawsuit", "fraud", "unreliable", "problem", "complaint",
}


def _article_view(row):
    return {
        "id": row.get("id"),
        "url": row.get("url"),
        "title": row.get("title") or "Untitled article",
        "source": row.get("source") or row.get("feed") or "Unknown source",
        "author": row.get("author"),
        "published": row.get("published") or row.get("created_at") or row.get("fetched_at"),
        "summary": row.get("summary") or "",
        "sentiment": (row.get("sentiment") or "neutral").lower(),
        "relevance_score": float(row.get("relevance_score") or 0),
        "topics": row.get("topics") or [],
        "brands": row.get("brands") or row.get("organizations") or [],
        "car_models": row.get("car_models") or row.get("entities") or [],
        "risks": row.get("risks") or [],
        "opportunities": row.get("opportunities") or [],
        "key_points": row.get("key_points") or [],
        "text": (row.get("text") or "")[:360],
    }


def _all_articles(event_id=None, limit=300):
    return list_articles_for_analysis(event_id=event_id, limit=limit)


def _clean_tag(value):
    tag = re.sub(r"\s+", " ", str(value or "").strip())
    if len(tag) < 2 or len(tag) > 80:
        return ""
    return tag


def _theme_split(articles):
    groups = {}
    for article in articles:
        seen = set()
        tagged_values = (
            [("topic", value) for value in article.get("topics") or []]
            + [("brand", value) for value in article.get("brands") or []]
            + [("model", value) for value in article.get("car_models") or []]
            + [("risk", value) for value in article.get("risks") or []]
            + [("opportunity", value) for value in article.get("opportunities") or []]
        )
        for kind, raw_value in tagged_values:
            label = _clean_tag(raw_value)
            key = label.lower()
            if not label or key in seen:
                continue
            seen.add(key)
            if key not in groups:
                groups[key] = {
                    "label": label,
                    "kind": kind,
                    "count": 0,
                    "sentiments": {"positive": 0, "negative": 0, "neutral": 0},
                    "articles": [],
                }
            group = groups[key]
            group["count"] += 1
            sentiment = article.get("sentiment") or "neutral"
            if sentiment not in group["sentiments"]:
                sentiment = "neutral"
            group["sentiments"][sentiment] += 1
            if len(group["articles"]) < 15:
                group["articles"].append(_article_view(article))
    return sorted(groups.values(), key=lambda item: (-item["count"], item["label"].lower()))[:15]


def _date_timestamp(value):
    if not value:
        return 0
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00")).timestamp()
    except Exception:
        return 0


def _rank_top(articles):
    now = datetime.now(timezone.utc).timestamp()
    source_counts = defaultdict(int)
    ranked = []
    for article in articles:
        source = article.get("source") or article.get("feed") or ""
        source_counts[source] += 1
        relevance = float(article.get("relevance_score") or 0)
        age_days = max(0, (now - _date_timestamp(article.get("published") or article.get("created_at"))) / 86400)
        recency = max(0, 1 - min(age_days, 30) / 30)
        depth = min(len(article.get("text") or "") / 2500, 1)
        enrichment = min(
            (
                len(article.get("topics") or [])
                + len(article.get("key_points") or [])
                + len(article.get("risks") or [])
            )
            / 10,
            1,
        )
        score = relevance * 7 + recency * 16 + depth * 8 + enrichment * 6
        ranked.append((score, article))
    ranked.sort(key=lambda item: item[0], reverse=True)

    result = []
    selected_per_source = defaultdict(int)
    for score, article in ranked:
        source = article.get("source") or article.get("feed") or ""
        if selected_per_source[source] >= 3 and len(result) < 8:
            continue
        selected_per_source[source] += 1
        view = _article_view(article)
        view["priority_score"] = round(score, 1)
        result.append(view)
        if len(result) >= 10:
            break
    return result


def _rpc_vector_matches(event_id):
    try:
        from embeddings import embed_one, to_pgvector
    except Exception:
        return []

    endpoint = f"{config.SUPABASE_URL.rstrip('/')}/rest/v1/rpc/match_event_articles"
    headers = {
        "apikey": config.SUPABASE_SERVICE_KEY,
        "Authorization": f"Bearer {config.SUPABASE_SERVICE_KEY}",
        "Content-Type": "application/json",
    }
    matches = []
    for flag_type, label, query, reason in FLAG_QUERIES:
        vector = embed_one(query)
        if not vector:
            return []
        try:
            response = requests.post(
                endpoint,
                headers=headers,
                json={
                    "query_embedding": to_pgvector(vector),
                    "match_event_id": event_id,
                    "match_count": 6,
                    "min_similarity": 0.58,
                },
                timeout=30,
            )
            response.raise_for_status()
            for row in response.json() or []:
                matches.append(
                    {
                        **_article_view(row),
                        "flag_type": flag_type,
                        "flag_label": label,
                        "flag_reason": reason,
                        "similarity": round(float(row.get("similarity") or 0), 3),
                        "basis": "semantic",
                    }
                )
        except Exception:
            return []
    return matches


def _heuristic_flags(articles):
    flags = []
    for article in articles:
        sentiment = article.get("sentiment") or "neutral"
        body = " ".join(
            [
                article.get("title") or "",
                article.get("summary") or "",
                article.get("text") or "",
                " ".join(article.get("risks") or []),
                " ".join(article.get("key_points") or []),
            ]
        ).lower()
        hits = sorted(term for term in NEGATIVE_TERMS if re.search(rf"\b{re.escape(term)}\b", body))
        relevance = float(article.get("relevance_score") or 0)
        if sentiment != "negative" and not hits:
            continue
        severity = relevance * 8 + min(len(hits), 4) * 9 + (15 if sentiment == "negative" else 0)
        view = _article_view(article)
        view.update(
            {
                "flag_type": "negative_signal",
                "flag_label": "Needs attention",
                "flag_reason": f"Negative signal{f': {', '.join(hits[:3])}' if hits else ''}.",
                "priority_score": round(severity, 1),
                "basis": "signals",
            }
        )
        flags.append(view)
    return sorted(flags, key=lambda item: item["priority_score"], reverse=True)[:12]


def _dedupe_flags(flags):
    unique = {}
    for flag in flags:
        key = flag.get("id") or flag.get("url")
        if key not in unique or flag.get("similarity", 0) > unique[key].get("similarity", 0):
            unique[key] = flag
    return list(unique.values())[:12]


def get_clarity(event_id=None):
    rows = _all_articles(event_id=event_id)
    vectors_enabled = os.environ.get("ENABLE_VECTOR_CLARITY", "").strip().lower() in {"1", "true", "yes", "on"}
    vector_flags = (
        _rpc_vector_matches(event_id)
        if vectors_enabled and rows and config.SUPABASE_URL and config.SUPABASE_SERVICE_KEY
        else []
    )
    return {
        "scope": {"event_id": event_id, "article_count": len(rows)},
        "themes": _theme_split(rows),
        "top_articles": _rank_top(rows),
        "suggested_reads": _dedupe_flags(vector_flags) if vector_flags else _heuristic_flags(rows),
        "suggestion_basis": "vector" if vector_flags else "signals",
        "engagement_available": False,
    }
