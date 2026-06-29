"""Extract and persist opinion claims for existing corpus rows.

Safe to rerun: claim_key makes writes idempotent. This calls the configured
enrichment model, so run it deliberately after applying schema.sql and
vector_search.sql.
"""

import sys
import time

import requests

import config
from embeddings import embed_one, to_pgvector
from enrich import enrich_article
from store import save_opinion_claims

PAGE = 100


def _headers():
    return {
        "apikey": config.SUPABASE_SERVICE_KEY,
        "Authorization": f"Bearer {config.SUPABASE_SERVICE_KEY}",
    }


def _existing_source_ids(table, row_ids):
    if not row_ids:
        return set()
    response = requests.get(
        f"{config.SUPABASE_URL.rstrip('/')}/rest/v1/opinion_claims",
        headers=_headers(),
        params={
            "select": "source_row_id",
            "source_table": f"eq.{table}",
            "source_row_id": f"in.({','.join(str(value) for value in row_ids)})",
        },
        timeout=60,
    )
    response.raise_for_status()
    return {
        int(row["source_row_id"]) for row in response.json()
        if row.get("source_row_id") is not None
    }


def backfill(table):
    total_claims = 0
    offset = 0
    while True:
        response = requests.get(
            f"{config.SUPABASE_URL.rstrip('/')}/rest/v1/{table}",
            headers=_headers(),
            params={
                "select": "id,url,title,text,english_text,event_id",
                "order": "id.asc",
                "limit": str(PAGE),
                "offset": str(offset),
            },
            timeout=60,
        )
        response.raise_for_status()
        rows = response.json()
        if not rows:
            break
        existing_ids = _existing_source_ids(
            table, [row["id"] for row in rows],
        )
        pending_rows = [
            row for row in rows if int(row["id"]) not in existing_ids
        ]
        enriched = []
        for row in pending_rows:
            result = enrich_article(row, config.DEEPSEEK_API_KEY)
            enriched.append({**row, "opinion_claims": (result or {}).get("opinion_claims", [])})
            if result and result.get("english_text"):
                translated_embedding = to_pgvector(embed_one(
                    f"{row.get('title') or ''}\n\n{result['english_text']}",
                ))
                patch = {"english_text": result["english_text"]}
                if translated_embedding:
                    patch["embedding"] = translated_embedding
                update = requests.patch(
                    f"{config.SUPABASE_URL.rstrip('/')}/rest/v1/{table}",
                    headers={**_headers(), "Content-Type": "application/json"},
                    params={"id": f"eq.{row['id']}"},
                    json=patch,
                    timeout=60,
                )
                update.raise_for_status()
            time.sleep(0.5)
        saved_rows = [
            row for row in rows if int(row["id"]) not in existing_ids
        ]
        total_claims += save_opinion_claims(table, saved_rows, enriched)
        offset += len(rows)
        print(
            f"{table}: processed {offset} rows "
            f"({len(existing_ids)} already indexed), saved {total_claims} claims"
        )
    return total_claims


def main():
    if not config.SUPABASE_URL or not config.SUPABASE_SERVICE_KEY:
        sys.exit("SUPABASE_URL / SUPABASE_SERVICE_KEY not set")
    if not config.DEEPSEEK_API_KEY:
        sys.exit("DEEPSEEK_API_KEY not set")
    try:
        from embeddings import _get_model
        _get_model()
    except Exception as exc:
        sys.exit(
            "Embedding preflight failed before any enrichment calls: "
            f"{exc}\nInstall backend dependencies with the same Python "
            "interpreter, then rerun."
        )
    total = sum(backfill(table) for table in ("crawl_pages", "articles"))
    print(f"Done: {total} opinion claims saved")


if __name__ == "__main__":
    main()
