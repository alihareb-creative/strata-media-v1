"""The SAVER stage: the single Supabase upsert path for enriched articles.

Both the API (main.py) and the CI run go through here, so there is exactly one
place that writes to the database. Upserts on `url` (merge-duplicates), so
re-seeing an article from a feed updates it in place instead of duplicating.
"""

import os

import requests

import config

ARTICLE_COLUMNS = (
    "url", "source", "feed", "title", "author", "published", "text",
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


def _row(article):
    row = {k: article.get(k) for k in ARTICLE_COLUMNS}
    event_id = _resolve_event_id(article)
    if event_id is not None:
        row["event_id"] = event_id
    return row


CRAWL_COLUMNS = (
    "crawl_id", "url", "source", "seed", "title", "text", "words", "depth", "fetched_at",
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
        "Prefer": "resolution=merge-duplicates",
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
        "Prefer": "resolution=merge-duplicates",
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
