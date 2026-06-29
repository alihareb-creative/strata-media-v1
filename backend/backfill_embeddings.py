"""Backfill embeddings for rows that don't have one yet.

Run once after applying vector_search.sql:
    python backfill_embeddings.py

Safe to re-run — it only touches rows where embedding is null.
"""

import sys

import requests

import config
from embeddings import build_doc_text, embed_texts, to_pgvector

PAGE = 50


def _headers():
    return {
        "apikey": config.SUPABASE_SERVICE_KEY,
        "Authorization": f"Bearer {config.SUPABASE_SERVICE_KEY}",
        "Content-Type": "application/json",
    }


def _fetch_missing(table):
    resp = requests.get(
        f"{config.SUPABASE_URL}/rest/v1/{table}",
        headers=_headers(),
        params={
            "select": "id,title,text,english_text",
            "embedding": "is.null",
            "limit": str(PAGE),
        },
        timeout=60,
    )
    resp.raise_for_status()
    return resp.json()


def _update(table, row_id, vector_literal):
    resp = requests.patch(
        f"{config.SUPABASE_URL}/rest/v1/{table}",
        headers=_headers(),
        params={"id": f"eq.{row_id}"},
        json={"embedding": vector_literal},
        timeout=30,
    )
    resp.raise_for_status()


def backfill(table):
    total = 0
    while True:
        rows = _fetch_missing(table)
        if not rows:
            break
        vecs = embed_texts([build_doc_text(r) for r in rows])
        if len(vecs) != len(rows):
            print(f"  {table}: embed returned {len(vecs)} for {len(rows)} rows — stopping.")
            break
        for r, v in zip(rows, vecs):
            literal = to_pgvector(v)
            if literal:
                _update(table, r["id"], literal)
                total += 1
        print(f"  {table}: embedded {total} so far…")
    print(f"{table}: done ({total} rows).")
    return total


def main():
    if not config.SUPABASE_URL or not config.SUPABASE_SERVICE_KEY:
        print("SUPABASE_URL / SUPABASE_SERVICE_KEY not set.")
        sys.exit(1)
    grand = 0
    for table in ("crawl_pages", "articles"):
        grand += backfill(table)
    print(f"All done — {grand} rows embedded.")


if __name__ == "__main__":
    main()
