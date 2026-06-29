---
title: Strata Spider
emoji: 🕷️
colorFrom: red
colorTo: yellow
sdk: docker
app_port: 7860
pinned: false
---

# Strata Spider Backend

FastAPI service for the Strata Media dashboard's **Spider Mode** (deep-crawl with
live SSE), plus the scrape/chat endpoints. Runs on Hugging Face Spaces (Docker,
Python 3.12 → the Crawl4AI engine is active).

Endpoints:
- `GET /api/health`
- `GET /api/spider/stream?seed=&depth=&pages=` — SSE live crawl
- `GET /api/feeds`
- `POST /api/chat`

The Cloudflare-hosted dashboard points `VITE_SPIDER_URL` at this Space.

## Opinion pattern pipeline

The intelligence endpoint extracts atomic, verbatim-evidence-backed opinions,
embeds them with `BAAI/bge-small-en-v1.5`, and stores them in
`opinion_claims`. Chat questions can filter sentiment and speaker type before
semantic retrieval. Pattern questions cluster paraphrases and count distinct
source rows rather than asking the chat model to estimate prevalence.
Non-English sources retain their original `text` and store a chunked English
translation in `english_text`; embeddings and chat context prefer that version.

Deployment order:

1. Apply `schema.sql` in the Supabase SQL editor.
2. Apply `vector_search.sql`.
3. Deploy/restart the backend.
4. Run `python backfill_opinion_claims.py` from `backend/` once to process
   existing rows. This uses DeepSeek and is idempotent.

Optional tuning variables:

- `CLAIM_CLUSTER_SIMILARITY` (default `0.82`)
- `CLAIM_MIN_QUERY_SIMILARITY` (default `0.35`)
- `CLAIM_ANALYSIS_MAX_ROWS` (default `5000`)

The chat endpoint accepts an optional attached-filter contract. Values are
validated server-side and applied in Postgres before vector ranking:

```json
{
  "filters": {
    "enabled": true,
    "sources": ["example.com"],
    "sentiments": ["positive"],
    "categories": ["review"],
    "speaker_types": ["enthusiast"],
    "exclude_promotional": true
  }
}
```
