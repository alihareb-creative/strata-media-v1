"""The SAVER stage: the single Supabase upsert path for enriched articles.

Both the API (main.py) and the CI run go through here, so there is exactly one
place that writes to the database. Upserts on `url` (merge-duplicates), so
re-seeing an article from a feed updates it in place instead of duplicating.
"""

import hashlib
import os

import requests

import config

ARTICLE_COLUMNS = (
    "url", "source", "feed", "title", "author", "published", "text", "english_text",
    "fetched_at", "summary", "sentiment", "relevance_score", "category",
    "organizations", "entities", "topics", "key_points", "risks", "opportunities",
    "brands", "car_models", "embedding",
)


def _attach_embeddings(rows):
    """Best-effort: embed each row's text and stamp `embedding` (pgvector literal)."""
    try:
        from embeddings import embed_texts, to_pgvector, build_doc_text
        vecs = embed_texts([build_doc_text(r) for r in rows])
        if len(vecs) == len(rows):
            for r, v in zip(rows, vecs):
                r["embedding"] = to_pgvector(v)
    except Exception as e:
        print(f"  embedding skipped: {e}")


def _env_event_id():
    """Event id for the current pipeline run, passed via env to subprocesses."""
    value = os.environ.get("PIPELINE_EVENT_ID")
    return int(value) if value and str(value).isdigit() else None


def _resolve_event_id(row, override=None):
    return row.get("event_id") or override or _env_event_id()


def _claim_key(source_table, source_row_id, claim):
    raw = f"{source_table}:{source_row_id}:{str(claim).strip().casefold()}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def save_opinion_claims(source_table, saved_rows, original_rows, event_id=None):
    """Persist validated atomic claims attached to successfully saved sources."""
    if not saved_rows:
        return 0
    from embeddings import embed_texts, to_pgvector

    originals = {str(row.get("url") or ""): row for row in original_rows}
    pending = []
    for saved in saved_rows:
        original = originals.get(str(saved.get("url") or ""), {})
        resolved_event_id = _resolve_event_id(original, event_id)
        for claim in original.get("opinion_claims") or []:
            text = " | ".join(filter(None, (
                claim.get("aspect"), claim.get("theme"), claim.get("claim"),
            )))
            pending.append({
                "source_table": source_table,
                "source_row_id": saved.get("id"),
                "source_url": saved.get("url"),
                "event_id": resolved_event_id,
                "car_model": claim.get("car_model") or None,
                "speaker_type": claim.get("speaker_type") or "unknown",
                "is_promotional": claim.get("is_promotional"),
                "aspect": claim.get("aspect"),
                "theme": claim.get("theme"),
                "sentiment": claim.get("sentiment") or "neutral",
                "claim": claim.get("claim"),
                "evidence": claim.get("evidence"),
                "confidence": claim.get("confidence"),
                "_embedding_text": text,
            })
    if not pending:
        return 0

    vecs = embed_texts([row.pop("_embedding_text") for row in pending])
    if len(vecs) != len(pending):
        print("  opinion claim embedding failed; claims were not saved")
        return 0
    for row, vec in zip(pending, vecs):
        row["embedding"] = to_pgvector(vec)
        row["claim_key"] = _claim_key(
            row["source_table"], row["source_row_id"], row["claim"],
        )
    # Overlapping enrichment windows can produce the same normalized claim
    # with slightly different evidence. A single INSERT ... ON CONFLICT cannot
    # update the same key twice, so collapse duplicates before the REST upsert.
    unique = {}
    for row in pending:
        current = unique.get(row["claim_key"])
        if current is None or float(row.get("confidence") or 0) > float(
            current.get("confidence") or 0
        ):
            unique[row["claim_key"]] = row
    pending = list(unique.values())

    endpoint = (
        f"{config.SUPABASE_URL}/rest/v1/opinion_claims"
        "?on_conflict=claim_key"
    )
    headers = {
        "apikey": config.SUPABASE_SERVICE_KEY,
        "Authorization": f"Bearer {config.SUPABASE_SERVICE_KEY}",
        "Content-Type": "application/json",
        "Prefer": "resolution=merge-duplicates,return=minimal",
    }
    try:
        resp = requests.post(endpoint, headers=headers, json=pending, timeout=60)
        if not resp.ok:
            print(f"  opinion_claims rejected payload: {resp.text[:1000]}")
        resp.raise_for_status()
        return len(pending)
    except Exception as e:
        print(f"  opinion_claims upload error: {e}")
        return 0


def _row(article):
    row = {k: article.get(k) for k in ARTICLE_COLUMNS}
    event_id = _resolve_event_id(article)
    if event_id is not None:
        row["event_id"] = event_id
    return row


CRAWL_COLUMNS = (
    "crawl_id", "url", "source", "seed", "title", "text", "english_text",
    "words", "depth", "fetched_at",
    # Enrichment (populated for spider-type feeds; null for raw Spider-Mode saves).
    "summary", "sentiment", "relevance_score", "category",
    "organizations", "entities", "topics", "key_points", "risks", "opportunities",
    "brands", "car_models", "embedding",
)


def _crawl_row(r, override=None):
    row = {k: r.get(k) for k in CRAWL_COLUMNS}
    event_id = _resolve_event_id(r, override)
    if event_id is not None:
        row["event_id"] = event_id
    return row


def save_crawl_pages(rows, batch_size=50, event_id=None):
    """Upsert raw spider pages into the `crawl_pages` table (on_conflict url).

    Returns the number of rows sent. Runs synchronously (call via a thread from
    async code). No-ops with a warning if creds are missing.
    """
    if not config.SUPABASE_URL or not config.SUPABASE_SERVICE_KEY:
        print("Supabase credentials not set, skipping crawl save.")
        return 0

    headers = {
        "apikey": config.SUPABASE_SERVICE_KEY,
        "Authorization": f"Bearer {config.SUPABASE_SERVICE_KEY}",
        "Content-Type": "application/json",
        "Prefer": "resolution=merge-duplicates,return=representation",
    }
    endpoint = f"{config.SUPABASE_URL}/rest/v1/crawl_pages?on_conflict=url"

    sent = 0
    for i in range(0, len(rows), batch_size):
        chunk = rows[i:i + batch_size]
        _attach_embeddings(chunk)
        batch = [_crawl_row(r, event_id) for r in chunk]
        try:
            resp = requests.post(endpoint, headers=headers, json=batch, timeout=30)
            resp.raise_for_status()
            sent += len(batch)
            save_opinion_claims(
                "crawl_pages", resp.json(), chunk, event_id=event_id,
            )
        except Exception as e:
            print(f"  crawl_pages upload error: {e}")
    return sent


def save_articles(articles, batch_size=50):
    """Upsert articles into the Supabase `articles` table.

    Returns the number of rows sent. No-ops with a warning if creds are missing.
    """
    if not config.SUPABASE_URL or not config.SUPABASE_SERVICE_KEY:
        print("Supabase credentials not set, skipping upload.")
        return 0

    headers = {
        "apikey": config.SUPABASE_SERVICE_KEY,
        "Authorization": f"Bearer {config.SUPABASE_SERVICE_KEY}",
        "Content-Type": "application/json",
        "Prefer": "resolution=merge-duplicates,return=representation",
    }
    endpoint = f"{config.SUPABASE_URL}/rest/v1/articles?on_conflict=url"

    sent = 0
    for i in range(0, len(articles), batch_size):
        chunk = articles[i:i + batch_size]
        _attach_embeddings(chunk)
        batch = [_row(a) for a in chunk]
        try:
            resp = requests.post(endpoint, headers=headers, json=batch, timeout=30)
            resp.raise_for_status()
            sent += len(batch)
            save_opinion_claims("articles", resp.json(), chunk)
            print(f"  Uploaded batch {i // batch_size + 1} ({len(batch)} articles)")
        except Exception as e:
            print(f"  Supabase upload error for batch {i // batch_size + 1}: {e}")
    return sent


def delete_all_articles():
    """Delete all rows from the Supabase `articles` table."""
    if not config.SUPABASE_URL or not config.SUPABASE_SERVICE_KEY:
        print("Supabase credentials not set, skipping article delete.")
        return 0

    headers = {
        "apikey": config.SUPABASE_SERVICE_KEY,
        "Authorization": f"Bearer {config.SUPABASE_SERVICE_KEY}",
        "Accept": "application/json",
        "Prefer": "return=minimal",
    }
    endpoint = f"{config.SUPABASE_URL}/rest/v1/articles"

    try:
        resp = requests.delete(endpoint, headers=headers, params={"id": "gte.0"}, timeout=30)
        resp.raise_for_status()
        return 1
    except Exception as e:
        print(f"  article delete error: {e}")
        return 0
