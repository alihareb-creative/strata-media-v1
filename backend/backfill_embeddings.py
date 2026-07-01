"""Backfill missing article embeddings after applying vector_clarity.sql."""

import requests

import config
from embeddings import embed_texts, to_pgvector

PAGE_SIZE = 40


def _headers():
    return {
        "apikey": config.SUPABASE_SERVICE_KEY,
        "Authorization": f"Bearer {config.SUPABASE_SERVICE_KEY}",
        "Content-Type": "application/json",
    }


def main():
    if not config.SUPABASE_URL or not config.SUPABASE_SERVICE_KEY:
        raise SystemExit("SUPABASE_URL and SUPABASE_SERVICE_KEY are required.")

    endpoint = f"{config.SUPABASE_URL.rstrip('/')}/rest/v1/articles"
    total = 0
    while True:
        response = requests.get(
            endpoint,
            headers=_headers(),
            params={
                "select": "id,title,summary,text",
                "embedding": "is.null",
                "limit": str(PAGE_SIZE),
            },
            timeout=30,
        )
        response.raise_for_status()
        rows = response.json() or []
        if not rows:
            break
        texts = [
            "\n\n".join(
                part for part in (row.get("title"), row.get("summary"), row.get("text")) if part
            )[:8000]
            for row in rows
        ]
        vectors = embed_texts(texts)
        if len(vectors) != len(rows):
            raise SystemExit("Embedding model did not return the expected vector count.")
        for row, vector in zip(rows, vectors):
            update = requests.patch(
                endpoint,
                headers=_headers(),
                params={"id": f"eq.{row['id']}"},
                json={"embedding": to_pgvector(vector)},
                timeout=30,
            )
            update.raise_for_status()
            total += 1
        print(f"Embedded {total} articles.")


if __name__ == "__main__":
    main()
