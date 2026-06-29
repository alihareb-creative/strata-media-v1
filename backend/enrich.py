"""The ENRICHER stage: clean scraped articles, tag them with DeepSeek, and hand
them to the saver (store.save_articles). Reads articles.json, writes
enriched_articles.json, then upserts to Supabase.
"""

import json
import os
import time
from pathlib import Path

import requests

import config
from pipeline_runs import update_pipeline_run
from store import save_articles

DEEPSEEK_API_KEY = config.DEEPSEEK_API_KEY
MIN_TEXT_LENGTH = 200
VALID_SENTIMENTS = {"positive", "negative", "neutral"}
VALID_CATEGORIES = {
    "review",
    "event",
    "recall",
    "auction",
    "race",
    "tech",
    "industry",
    "other",
}
STORAGE_DIR = Path(__file__).resolve().parent.parent / "storage"
PIPELINE_RUN_ID = os.environ.get("PIPELINE_RUN_ID", "").strip()
INPUT_FILE = Path(os.environ.get("PIPELINE_RAW_FILE", "articles.json"))
OUTPUT_FILE = Path(os.environ.get("PIPELINE_ENRICHED_FILE", "enriched_articles.json"))
PIPELINE_STATS_FILE = Path(os.environ.get("PIPELINE_STATS_FILE", "")) if os.environ.get("PIPELINE_STATS_FILE") else None

# Used when no DeepSeek key is available, so the pipeline still produces
# rows that satisfy the Supabase schema instead of crashing.
DEFAULT_ENRICHMENT = {
    "summary": "",
    "entities": [],
    "organizations": [],
    "topics": [],
    "key_points": [],
    "risks": [],
    "opportunities": [],
    "car_models": [],
    "brands": [],
    "sentiment": "neutral",
    "category": "other",
    "relevance_score": 0,
    "opinion_claims": [],
    "source_language": "unknown",
    "english_text": None,
}

VALID_CLAIM_SENTIMENTS = {"positive", "negative", "neutral", "mixed"}
VALID_SPEAKER_TYPES = {
    "enthusiast", "owner", "customer", "journalist", "official", "unknown",
}


def clean_articles(articles):
    seen_urls = set()
    cleaned = []
    for a in articles:
        url = a.get("url", "")
        text = a.get("text", "")
        if url in seen_urls:
            continue
        if len(text) < MIN_TEXT_LENGTH:
            continue
        if not a.get("title"):
            continue
        seen_urls.add(url)
        cleaned.append(a)
    print(f"Cleaned: {len(articles)} -> {len(cleaned)} articles")
    return cleaned


def _load_prompt_template():
    prompt_file = STORAGE_DIR / "enrichment_prompt.txt"
    try:
        return prompt_file.read_text(encoding="utf-8")
    except Exception:
        return (
            "Analyze this article and return ONLY a JSON object, no explanation.\n"
            "Title: {title}\n"
            "Text: {text}\n"
            "Return this exact JSON structure:\n"
            "{\n"
            '    "summary": "2 sentence summary",\n'
            '    "entities": ["people", "products", "projects", "places"],\n'
            '    "organizations": ["companies", "groups", "institutions"],\n'
            '    "topics": ["main", "themes"],\n'
            '    "key_points": ["short", "bullets"],\n'
            '    "risks": ["risks", "or", "concerns"],\n'
            '    "opportunities": ["opportunities", "or", "upsides"],\n'
            '    "sentiment": "positive|negative|neutral",\n'
            '    "category": "review|event|recall|auction|race|tech|industry|other",\n'
            '    "relevance_score": 1\n'
            "}"
        )


def _strip_code_fences(raw: str) -> str:
    raw = (raw or "").strip()
    if raw.startswith("```"):
        raw = raw.split("\n", 1)[-1]
        if raw.endswith("```"):
            raw = raw[:-3]
    return raw.strip()


def _as_list(value):
    if value is None:
        return []
    if isinstance(value, list):
        items = value
    elif isinstance(value, str):
        items = [part.strip() for part in value.replace("\n", ",").split(",")]
    else:
        items = [value]
    cleaned = []
    for item in items:
        text = str(item).strip()
        if text and text not in cleaned:
            cleaned.append(text)
    return cleaned


def _normalize_relevance_score(value):
    try:
        score = float(value)
    except Exception:
        return 0
    return max(0, min(score, 10))


def _validate_claims(value, source_text):
    """Validate atomic opinions and require evidence copied from the source."""
    if not isinstance(value, list):
        return []
    source_folded = " ".join(str(source_text or "").split()).casefold()
    claims = []
    for raw in value[:20]:
        if not isinstance(raw, dict):
            continue
        claim = str(raw.get("claim") or "").strip()
        evidence = " ".join(str(raw.get("evidence") or "").split()).strip()
        aspect = str(raw.get("aspect") or "").strip().lower().replace(" ", "_")
        theme = str(raw.get("theme") or claim).strip().lower()
        sentiment = str(raw.get("sentiment") or "neutral").strip().lower()
        speaker_type = str(raw.get("speaker_type") or "unknown").strip().lower()
        is_promotional = raw.get("is_promotional")
        if not isinstance(is_promotional, bool):
            is_promotional = None
        car_model = str(raw.get("car_model") or "").strip()
        if not claim or not evidence or not aspect:
            continue
        # Prevent unsupported "evidence" generated by the enrichment model.
        if " ".join(evidence.split()).casefold() not in source_folded:
            continue
        if sentiment not in VALID_CLAIM_SENTIMENTS:
            sentiment = "neutral"
        if speaker_type not in VALID_SPEAKER_TYPES:
            speaker_type = "unknown"
        try:
            confidence = max(0.0, min(float(raw.get("confidence", 0.5)), 1.0))
        except (TypeError, ValueError):
            confidence = 0.5
        claims.append({
            "car_model": car_model[:160],
            "speaker_type": speaker_type,
            "is_promotional": is_promotional,
            "aspect": aspect[:120],
            "theme": theme[:240],
            "sentiment": sentiment,
            "claim": claim[:600],
            "evidence": evidence[:1200],
            "confidence": confidence,
        })
    return claims


def _validate_enrichment(payload, source_text=""):
    if not isinstance(payload, dict):
        return None

    summary = str(payload.get("summary", "")).strip()
    if not summary:
        return None

    sentiment = str(payload.get("sentiment", "neutral")).strip().lower()
    if sentiment not in VALID_SENTIMENTS:
        sentiment = "neutral"

    category = str(payload.get("category", "other")).strip().lower()
    if category not in VALID_CATEGORIES:
        category = "other"

    organizations = _as_list(payload.get("organizations") or payload.get("brands"))
    entities = _as_list(payload.get("entities") or payload.get("car_models"))
    topics = _as_list(payload.get("topics"))
    key_points = _as_list(payload.get("key_points"))
    risks = _as_list(payload.get("risks"))
    opportunities = _as_list(payload.get("opportunities"))
    opinion_claims = _validate_claims(payload.get("opinion_claims"), source_text)
    source_language = str(payload.get("source_language") or "unknown").strip().lower()

    return {
        "summary": summary,
        "entities": entities,
        "organizations": organizations,
        "topics": topics,
        "key_points": key_points,
        "risks": risks,
        "opportunities": opportunities,
        "car_models": entities,
        "brands": organizations,
        "sentiment": sentiment,
        "category": category,
        "relevance_score": _normalize_relevance_score(payload.get("relevance_score", 0)),
        "opinion_claims": opinion_claims,
        "source_language": source_language[:32],
    }


def _enrich_chunk(title, text, api_key):
    prompt = (
        _load_prompt_template()
        .replace("{title}", title)
        .replace("{text}", text)
    )

    def request(max_tokens):
        response = requests.post(
            "https://api.deepseek.com/chat/completions",
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
            },
            json={
                "model": "deepseek-chat",
                "messages": [{"role": "user", "content": prompt}],
                "max_tokens": max_tokens,
                "temperature": 0.1,
            },
            timeout=30,
        )
        response.raise_for_status()
        raw = response.json()["choices"][0]["message"]["content"]
        return json.loads(_strip_code_fences(raw))

    try:
        try:
            parsed = request(4000)
        except json.JSONDecodeError:
            # Long claim lists can hit the output cap mid-JSON. Retry once with
            # enough room rather than silently dropping the source.
            parsed = request(7000)
        validated = _validate_enrichment(parsed, source_text=text)
        if validated is None:
            raise ValueError("DeepSeek returned JSON that did not match the enrichment schema")
        return validated
    except Exception as e:
        print(f"  Enrichment error for '{title[:50]}': {e}")
        return None


def _claim_chunks(text, size=11000, overlap=1000, maximum=4):
    text = str(text or "")
    chunks = []
    start = 0
    while start < len(text) and len(chunks) < maximum:
        chunks.append(text[start:start + size])
        if start + size >= len(text):
            break
        start += size - overlap
    return chunks


def _translate_to_english(text, api_key, size=7000, maximum=12):
    """Translate non-English source text in bounded chunks, preserving meaning."""
    chunks = [
        str(text or "")[start:start + size]
        for start in range(0, min(len(str(text or "")), size * maximum), size)
    ]
    translated = []
    for chunk in chunks:
        try:
            response = requests.post(
                "https://api.deepseek.com/chat/completions",
                headers={
                    "Authorization": f"Bearer {api_key}",
                    "Content-Type": "application/json",
                },
                json={
                    "model": "deepseek-chat",
                    "messages": [
                        {
                            "role": "system",
                            "content": (
                                "Translate the supplied text into natural English. "
                                "Preserve names, numbers, paragraph breaks, claims, and tone. "
                                "Return only the translation with no commentary."
                            ),
                        },
                        {"role": "user", "content": chunk},
                    ],
                    "max_tokens": 5000,
                    "temperature": 0,
                },
                timeout=60,
            )
            response.raise_for_status()
            translated.append(
                response.json()["choices"][0]["message"]["content"].strip()
            )
        except Exception as exc:
            print(f"  Translation error: {exc}")
            return None
    return "\n\n".join(part for part in translated if part) or None


def enrich_article(article, api_key):
    """Enrich a source and extract claims across overlapping text windows."""
    title = article.get("title", "")
    chunks = _claim_chunks(article.get("text", ""))
    if not chunks:
        return None
    enrichment = _enrich_chunk(title, chunks[0], api_key)
    if enrichment is None:
        return None
    claims = list(enrichment.get("opinion_claims") or [])
    for chunk in chunks[1:]:
        extra = _enrich_chunk(title, chunk, api_key)
        if extra:
            claims.extend(extra.get("opinion_claims") or [])
    deduped = []
    seen = set()
    for claim in claims:
        key = (
            str(claim.get("claim") or "").casefold(),
            str(claim.get("evidence") or "").casefold(),
        )
        if key not in seen:
            seen.add(key)
            deduped.append(claim)
    enrichment["opinion_claims"] = deduped
    language = str(enrichment.get("source_language") or "unknown").casefold()
    if language not in {"en", "eng", "english", "unknown"}:
        enrichment["english_text"] = _translate_to_english(
            article.get("text", ""), api_key,
        )
    else:
        enrichment["english_text"] = None
    return enrichment


def enrich_records(records):
    """Enrich a list of article-like dicts and return new dicts with the
    enrichment fields merged in. Used by the spider-feed phase (which doesn't
    go through the file-based main()). Uses DeepSeek when a key is set, else
    falls back to neutral defaults so rows still satisfy the schema.
    """
    enriched = []
    for record in records:
        if DEEPSEEK_API_KEY:
            enrichment = enrich_article(record, DEEPSEEK_API_KEY) or dict(DEFAULT_ENRICHMENT)
            time.sleep(0.5)
        else:
            enrichment = dict(DEFAULT_ENRICHMENT)
        enriched.append({**record, **enrichment})
    return enriched


def write_output(articles):
    OUTPUT_FILE.parent.mkdir(parents=True, exist_ok=True)
    with open(OUTPUT_FILE, "w", encoding="utf-8") as f:
        json.dump(articles, f, ensure_ascii=False, indent=2)
    print(f"Wrote {len(articles)} articles to {OUTPUT_FILE}")


def write_pipeline_stats(stats):
    if not PIPELINE_STATS_FILE:
        return
    PIPELINE_STATS_FILE.parent.mkdir(parents=True, exist_ok=True)
    with open(PIPELINE_STATS_FILE, "w", encoding="utf-8") as f:
        json.dump(stats, f, ensure_ascii=False, indent=2)
    print(f"Wrote pipeline stats to {PIPELINE_STATS_FILE.name}")


def push_run_progress(stats, stage, message, final=False):
    if not PIPELINE_RUN_ID:
        return
    try:
        update_pipeline_run(
            PIPELINE_RUN_ID,
            status="success" if final else "running",
            stage=stage,
            message=message,
            articles_scraped=int(stats.get("articles_scraped") or 0),
            articles_cleaned=int(stats.get("articles_cleaned") or 0),
            articles_saved=int(stats.get("articles_saved") or 0),
        )
    except Exception as e:
        print(f"Pipeline progress update failed: {e}")


def main():
    print(f"Loading articles from {INPUT_FILE}...")
    with open(INPUT_FILE, "r", encoding="utf-8") as f:
        raw_articles = json.load(f)

    articles = clean_articles(raw_articles)
    stats = {
        "articles_scraped": len(raw_articles),
        "articles_cleaned": len(articles),
        "articles_enriched": 0,
        "articles_saved": 0,
    }

    push_run_progress(
        stats,
        stage="enrich",
        message="Scrape complete. Cleaning articles...",
    )

    if not articles:
        print("No articles to process after cleaning.")
        write_output([])
        write_pipeline_stats(stats)
        return

    if not DEEPSEEK_API_KEY:
        print("DEEPSEEK_API_KEY not set - skipping AI enrichment, using defaults.")

    enriched = []
    for idx, article in enumerate(articles):
        title = article.get("title", "")[:60]
        if DEEPSEEK_API_KEY:
            print(f"[{idx + 1}/{len(articles)}] Enriching: {title}")
            enrichment = enrich_article(article, DEEPSEEK_API_KEY)
            if enrichment is None:
                enrichment = dict(DEFAULT_ENRICHMENT)
            time.sleep(0.5)
        else:
            enrichment = dict(DEFAULT_ENRICHMENT)
        enriched.append({**article, **enrichment})

    stats["articles_enriched"] = len(enriched)
    print(f"\nEnriched {len(enriched)} articles successfully.")

    push_run_progress(
        stats,
        stage="enrich",
        message="Enrichment complete. Saving articles...",
    )

    write_output(enriched)

    if enriched:
        print("Uploading to Supabase...")
        stats["articles_saved"] = save_articles(enriched)
        print("Done.")
        push_run_progress(
            stats,
            stage="done",
            message="Pipeline complete.",
            final=True,
        )

    write_pipeline_stats(stats)


if __name__ == "__main__":
    main()
