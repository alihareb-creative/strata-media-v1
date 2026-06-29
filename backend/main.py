"""FastAPI service that orchestrates the pipeline.

The four stages live in their own modules:
  scraper  -> carnews/spiders/carnews_rss.py (Scrapy)
  enricher -> enrich.py
  saver    -> store.py

This API triggers the jobs and exposes configured feeds to the dashboard.
"""

import asyncio
import json
import os
import subprocess
import sys
import uuid
import tempfile
from datetime import datetime, timezone
from pathlib import Path

import requests
from fastapi import BackgroundTasks, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse

import config
from articles_store import get_article_stats, list_articles
from feeds_store import bootstrap_feeds, create_feed, delete_feed, diagnose_feed_setup, list_feeds, update_feed
from pipeline_runs import create_pipeline_run, list_pipeline_runs, update_pipeline_run
from events_store import create_event, get_event, list_events, update_event
from events_ai import suggest_event

BASE_DIR = Path(__file__).resolve().parent
STORAGE_DIR = BASE_DIR.parent / "storage"

# Deep-crawl size for spider-type feeds in the batch pipeline (env-overridable).
SPIDER_FEED_DEPTH = int(os.environ.get("SPIDER_FEED_DEPTH", "2"))
SPIDER_FEED_PAGES = int(os.environ.get("SPIDER_FEED_PAGES", "300"))


def _load_text_asset(filename, fallback=""):
    path = STORAGE_DIR / filename
    try:
        return path.read_text(encoding="utf-8").strip()
    except Exception:
        return fallback.strip()


COPILOT_SYSTEM_PROMPT = _load_text_asset("copilot_system_prompt.txt")

app = FastAPI(title="Strata Scraper API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


def _load_pipeline_stats(stats_file: Path):
    if not stats_file.exists():
        return {}
    try:
        return json.loads(stats_file.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _run_spider_feeds(run_id: str, event_id=None) -> int:
    """Deep-crawl every spider-type feed and save raw pages to `crawl_pages`.

    Runs after the RSS pipeline. Spider feeds skip Scrapy/enrich entirely and
    go through the same engine as Spider Mode, landing in the separate
    crawl_pages table. Returns the total number of pages saved.
    """
    try:
        records = config.load_source_records()
    except Exception as exc:
        print(f"Spider phase: could not load feeds: {exc}")
        return 0

    spider_feeds = [
        r for r in records
        if r.get("enabled", True)
        and (r.get("source_type") or "").strip().lower() == "spider"
        and (r.get("url") or "").strip()
    ]
    if not spider_feeds:
        return 0

    from spider import crawl_seed
    from store import save_crawl_pages
    from enrich import enrich_records

    update_pipeline_run(
        run_id,
        status="running",
        stage="spider",
        message=f"Deep-crawling {len(spider_feeds)} spider source(s)...",
    )

    total_saved = 0
    for feed in spider_feeds:
        seed = feed["url"].strip()
        try:
            rows, _stats = asyncio.run(
                crawl_seed(seed, SPIDER_FEED_DEPTH, SPIDER_FEED_PAGES)
            )
            rows = enrich_records(rows)  # DeepSeek-enrich each crawled article
            saved = save_crawl_pages(rows, event_id=event_id)
            total_saved += saved
            print(f"  Spider {seed}: {len(rows)} article pages, {saved} saved.")
        except Exception as exc:
            print(f"  Spider {seed} failed: {exc}")
    return total_saved


def run_scraper_pipeline(run_id: str, event_id=None):
    """Scrape -> enrich -> save. enrich.py performs the Supabase upsert."""
    env = os.environ.copy()
    env["PIPELINE_RUN_ID"] = run_id
    if event_id not in (None, ""):
        env["PIPELINE_EVENT_ID"] = str(event_id)
    with tempfile.TemporaryDirectory(prefix=f"run-{run_id}-", dir=STORAGE_DIR) as run_dir:
        run_path = Path(run_dir)
        raw_file = run_path / "articles.raw.json"
        enriched_file = run_path / "articles.enriched.json"
        stats_file = run_path / "pipeline.stats.json"
        env["PIPELINE_WORKDIR"] = str(run_path)
        env["PIPELINE_RAW_FILE"] = str(raw_file)
        env["PIPELINE_ENRICHED_FILE"] = str(enriched_file)
        env["PIPELINE_STATS_FILE"] = str(stats_file)

        try:
            update_pipeline_run(run_id, status="running", stage="scrape", message="Starting scrape...")
            print("1. Scraping configured sources...")
            subprocess.run(
                ["scrapy", "crawl", "carnews_rss", "-O", str(raw_file)],
                cwd=BASE_DIR,
                check=True,
                env=env,
            )
            update_pipeline_run(run_id, stage="enrich", message="Scrape complete. Enriching articles...")
            print("2. Enriching + saving...")
            subprocess.run([sys.executable, "enrich.py"], cwd=BASE_DIR, check=True, env=env)
            stats = _load_pipeline_stats(stats_file)

            print("3. Deep-crawling spider feeds...")
            crawl_saved = _run_spider_feeds(run_id, event_id)

            update_pipeline_run(
                run_id,
                status="success",
                stage="done",
                message="Pipeline complete.",
                articles_scraped=int(stats.get("articles_scraped") or 0),
                articles_cleaned=int(stats.get("articles_cleaned") or 0),
                articles_saved=int(stats.get("articles_saved") or 0),
                crawl_pages=crawl_saved,
                finished_at=datetime.now(timezone.utc).isoformat(),
            )
            print("Pipeline complete!")
        except subprocess.CalledProcessError as e:
            update_pipeline_run(
                run_id,
                status="failed",
                stage="error",
                message="Pipeline failed.",
                error=str(e),
                finished_at=datetime.now(timezone.utc).isoformat(),
            )
            print(f"Pipeline failed: {e}")
        except Exception as e:
            update_pipeline_run(
                run_id,
                status="failed",
                stage="error",
                message="Pipeline crashed.",
                error=str(e),
                finished_at=datetime.now(timezone.utc).isoformat(),
            )
            print(f"Pipeline crashed: {e}")


@app.get("/")
def root():
    return {"service": "Strata Spider API", "ok": True, "see": "/api/health"}


@app.get("/api/health")
def health_check():
    return {"status": "healthy", "service": "Strata Scraper API"}


@app.get("/api/feeds")
def get_feeds(event_id: int = None):
    """Configured sources for the dashboard, optionally scoped to one event."""
    feeds = list_feeds(event_id) if event_id else bootstrap_feeds()
    source = feeds[0].get("source", "supabase") if feeds else "supabase"
    return {"feeds": feeds, "source": source}


@app.get("/api/pipeline-runs")
def get_pipeline_runs(limit: int = 10, event_id: int | None = None):
    return {"runs": list_pipeline_runs(limit=max(1, min(int(limit), 25)), event_id=event_id)}


@app.get("/api/articles")
def get_articles(
    search: str | None = None,
    sentiment: str | None = None,
    category: str | None = None,
    limit: int = 24,
    offset: int = 0,
    sort: str = "published.desc",
    event_id: int | None = None,
):
    return list_articles(
        search=search,
        sentiment=sentiment,
        category=category,
        limit=limit,
        offset=offset,
        sort=sort,
        event_id=event_id,
    )


@app.get("/api/articles/stats")
def get_articles_stats(
    search: str | None = None,
    category: str | None = None,
    event_id: int | None = None,
):
    return get_article_stats(search=search, category=category, event_id=event_id)


@app.post("/api/feeds")
def add_feed(payload: dict):
    """Create or update a feed record in Supabase."""
    feed = create_feed(payload or {})
    if not feed:
        detail = diagnose_feed_setup()
        return {
            "error": "Unable to create feed. Check Supabase credentials and URL.",
            "detail": detail or "The feed request did not return a row.",
        }
    return {"feed": feed}


@app.put("/api/feeds/{feed_id}")
def edit_feed(feed_id: int, payload: dict):
    """Update a feed record in Supabase."""
    feed = update_feed(feed_id, payload or {})
    if not feed:
        detail = diagnose_feed_setup()
        return {
            "error": "Unable to update feed. Check Supabase credentials and URL.",
            "detail": detail or "The update request did not return a row.",
        }
    return {"feed": feed}


@app.delete("/api/feeds/{feed_id}")
def remove_feed(feed_id: int):
    """Delete a feed record from Supabase."""
    if not delete_feed(feed_id):
        detail = diagnose_feed_setup()
        return {
            "error": "Unable to delete feed. Check Supabase credentials and URL.",
            "detail": detail or "The delete request failed.",
        }
    return {"ok": True}


@app.get("/api/events")
def get_events():
    """List all events (newest first)."""
    return {"events": list_events()}


@app.get("/api/events/{id_or_slug}")
def get_single_event(id_or_slug: str):
    event = get_event(id_or_slug)
    if not event:
        return {"error": "Event not found"}
    return {"event": event}


@app.post("/api/events")
def add_event(payload: dict):
    """Create an event, then save its suggested sources into feeds (deduped)."""
    payload = payload or {}
    event = create_event(payload)
    if not event:
        return {"error": "Unable to create event. A name is required; check Supabase credentials."}

    saved_sources = 0
    for src in (payload.get("sources") or []):
        if not isinstance(src, dict):
            continue
        value = str(src.get("value") or src.get("url") or "").strip()
        if not value:
            continue
        feed = create_feed({
            "url": value,
            "name": src.get("name") or value,
            "platform": src.get("platform") or "web",
            "term_type": src.get("term_type") or "link",
            "event_id": event["id"],
        })
        if feed:
            saved_sources += 1

    return {"event": event, "saved_sources": saved_sources}


@app.put("/api/events/{event_id}")
def edit_event(event_id: int, payload: dict):
    event = update_event(event_id, payload or {})
    if not event:
        return {"error": "Unable to update event."}
    return {"event": event}


@app.post("/api/events/suggest")
def suggest_event_endpoint(payload: dict):
    """AI prefill: turn a description into suggested event fields + sources."""
    return suggest_event(payload or {})


@app.post("/scrape")
def trigger_scrape(background_tasks: BackgroundTasks, payload: dict = None):
    event_id = (payload or {}).get("event_id")
    run = create_pipeline_run(
        status="queued", stage="queued", message="Queued for execution.", event_id=event_id,
    )
    run_id = run["id"] if run else uuid.uuid4().hex
    background_tasks.add_task(run_scraper_pipeline, run_id, event_id)
    return {
        "message": "Scraper pipeline triggered. It will upload to Supabase when finished.",
        "run_id": run_id,
    }


def _as_terms(value):
    """Accept a list or a comma/newline-separated string -> list of terms."""
    if value is None:
        return []
    items = value if isinstance(value, list) else str(value).replace("\n", ",").split(",")
    return [str(s).strip() for s in items if str(s).strip()]


@app.post("/api/x/search")
def x_search(payload: dict):
    """Search X (Twitter) via Apify and upsert matching tweets into crawl_pages.

    Body: {queries, hashtags, accounts, urls} (each a string or list),
    plus optional max_items, sort ("Latest"/"Top"), save (bool).
    Runs synchronously — the search takes ~30s+, so the UI should show a spinner.
    """
    payload = payload or {}
    queries = _as_terms(payload.get("queries") or payload.get("query"))
    hashtags = _as_terms(payload.get("hashtags") or payload.get("hashtag"))
    accounts = _as_terms(payload.get("accounts") or payload.get("account"))
    urls = _as_terms(payload.get("urls") or payload.get("url"))
    if not (queries or hashtags or accounts or urls):
        return {"error": "Provide at least one keyword, hashtag, account, or link."}

    try:
        max_items = max(1, min(int(payload.get("max_items") or 50), 500))
    except Exception:
        max_items = 50
    sort = "Top" if str(payload.get("sort", "")).lower() == "top" else "Latest"
    save = bool(payload.get("save", True))
    enrich = bool(payload.get("enrich", True))

    try:
        import x_source
        rows = x_source.search_x(
            queries=queries, hashtags=hashtags, accounts=accounts, urls=urls,
            max_items=max_items, sort=sort, save=save, enrich=enrich,
            event_id=payload.get("event_id"),
        )
    except Exception as e:
        return {"error": f"X search failed: {e}"}

    return {
        "count": len(rows),
        "saved": save,
        "enriched": enrich,
        "tweets": [
            {"url": r["url"], "source": r["source"], "title": r["title"],
             "text": r["text"][:400], "words": r["words"],
             "sentiment": r.get("sentiment"), "category": r.get("category"),
             "summary": r.get("summary")}
            for r in rows[:60]
        ],
    }


@app.post("/api/fb/search")
def fb_search(payload: dict):
    """Search Facebook via Apify and upsert matching posts into crawl_pages.

    Body: {queries, hashtags, accounts, links} (each a string or list),
    plus optional max_items, save (bool), enrich (bool). Runs synchronously.
    """
    payload = payload or {}
    queries = _as_terms(payload.get("queries") or payload.get("query"))
    hashtags = _as_terms(payload.get("hashtags") or payload.get("hashtag"))
    accounts = _as_terms(payload.get("accounts") or payload.get("account"))
    links = _as_terms(payload.get("links") or payload.get("link"))
    if not (queries or hashtags or accounts or links):
        return {"error": "Provide at least one keyword, hashtag, page, or link."}

    try:
        max_items = max(1, min(int(payload.get("max_items") or 50), 500))
    except Exception:
        max_items = 50
    save = bool(payload.get("save", True))
    enrich = bool(payload.get("enrich", True))

    try:
        import fb_source
        rows = fb_source.search_fb(
            queries=queries, hashtags=hashtags, accounts=accounts, links=links,
            max_items=max_items, save=save, enrich=enrich,
            event_id=payload.get("event_id"),
        )
    except Exception as e:
        return {"error": f"Facebook search failed: {e}"}

    return {
        "count": len(rows),
        "saved": save,
        "enriched": enrich,
        "posts": [
            {"url": r["url"], "source": r["source"], "title": r["title"],
             "text": r["text"][:400], "words": r["words"],
             "sentiment": r.get("sentiment"), "category": r.get("category"),
             "summary": r.get("summary")}
            for r in rows[:60]
        ],
    }


@app.get("/api/spider/stream")
async def spider_stream(seed: str, depth: int = 2, pages: int = 300, save: int = 0):
    """Server-Sent Events: live deep crawl for the Spider Mode page."""
    depth = max(1, min(int(depth), 4))
    pages = max(10, min(int(pages), 2000))

    async def gen():
        try:
            from spider import deep_crawl_stream
            from store import save_crawl_pages
        except Exception as e:
            yield f"data: {json.dumps({'type': 'error', 'message': f'Spider engine unavailable: {e}'})}\n\n"
            return

        crawl_id = uuid.uuid4().hex
        fetched_at = datetime.now(timezone.utc).isoformat()
        buffer, saved = [], 0

        async def flush():
            nonlocal buffer, saved
            if not buffer:
                return saved
            rows, buffer = buffer, []
            saved += await asyncio.to_thread(save_crawl_pages, rows)
            return saved

        try:
            async for ev in deep_crawl_stream(seed, depth, pages):
                if ev.get("type") == "node":
                    text = ev.pop("_text", "")
                    if save and ev.get("is_article") and text:
                        buffer.append(
                            {
                                "crawl_id": crawl_id,
                                "url": ev["url"],
                                "source": ev.get("source"),
                                "seed": seed,
                                "title": ev.get("title"),
                                "text": text,
                                "words": ev.get("words"),
                                "depth": ev.get("depth"),
                                "fetched_at": fetched_at,
                            }
                        )
                        if len(buffer) >= 50:
                            s = await flush()
                            yield f"data: {json.dumps({'type': 'saved', 'count': s})}\n\n"
                    yield f"data: {json.dumps(ev)}\n\n"
                elif ev.get("type") == "done":
                    if save:
                        s = await flush()
                        ev["stats"]["saved"] = s
                        yield f"data: {json.dumps({'type': 'saved', 'count': s})}\n\n"
                    yield f"data: {json.dumps(ev)}\n\n"
                else:
                    yield f"data: {json.dumps(ev)}\n\n"
        except Exception as e:
            yield f"data: {json.dumps({'type': 'error', 'message': str(e)})}\n\n"

    return StreamingResponse(
        gen(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@app.delete("/api/articles")
def delete_articles():
    """Delete all stored articles from Supabase."""
    from store import delete_all_articles

    deleted = delete_all_articles()
    if not deleted:
        detail = "Check Supabase credentials and URL."
        return {
            "error": "Unable to delete articles.",
            "detail": detail,
        }
    return {"ok": True}


def _retrieve_context(question, event_id=None, k=10):
    """Semantic search: embed the question and pull the top-k corpus rows."""
    from embeddings import embed_query, to_pgvector
    literal = to_pgvector(embed_query(question))
    if not literal or not config.SUPABASE_URL or not config.SUPABASE_SERVICE_KEY:
        return []
    try:
        resp = requests.post(
            f"{config.SUPABASE_URL.rstrip('/')}/rest/v1/rpc/match_corpus",
            headers={
                "apikey": config.SUPABASE_SERVICE_KEY,
                "Authorization": f"Bearer {config.SUPABASE_SERVICE_KEY}",
                "Content-Type": "application/json",
            },
            json={"query_embedding": literal, "match_event_id": event_id, "match_count": k},
            timeout=30,
        )
        resp.raise_for_status()
        rows = resp.json()
        return rows if isinstance(rows, list) else []
    except Exception as e:
        print(f"  retrieval error: {e}")
        return []


@app.post("/api/chat")
async def chat(payload: dict):
    """Intelligence Copilot -> semantic retrieval over the corpus -> DeepSeek."""
    if not config.DEEPSEEK_API_KEY:
        return {"error": "DEEPSEEK_API_KEY not set"}

    question = str(payload.get("question", "")).strip()[:2000]
    if not question:
        return {"error": "Empty question"}

    event_id = payload.get("event_id")
    from opinion_analysis import analyze_claims
    analysis_filters = payload.get("filters")
    claim_analysis = await asyncio.to_thread(
        analyze_claims, question, event_id, analysis_filters,
    )
    themes = claim_analysis.get("themes") or []
    filters_attached = bool(
        isinstance(analysis_filters, dict)
        and analysis_filters.get("enabled") is True
    )
    hits = [] if themes or filters_attached else _retrieve_context(
        question, event_id=event_id, k=10,
    )

    if themes:
        theme_context = []
        for index, theme in enumerate(themes, 1):
            quotes = "\n".join(
                f'      - "{item.get("quote", "")}" ({item.get("speaker_type", "unknown")}; '
                f'{item.get("url") or "no URL"})'
                for item in theme.get("evidence") or []
            )
            theme_context.append(
                f"{index}. {theme.get('theme')} | aspect={theme.get('aspect')} | "
                f"sentiment={theme.get('sentiment')} | "
                f"independent_sources={theme.get('mentions')}\n{quotes}"
            )
        user_prompt = (
            f"Claim analysis mode: {claim_analysis.get('mode')}.\n"
            f"Applied filters: {json.dumps(claim_analysis.get('filters') or {}, sort_keys=True)}.\n"
            f"Filtered source population: {claim_analysis.get('population')} distinct rows.\n"
            "Themes below were clustered from atomic, evidence-backed opinion claims. "
            "Counts are distinct source rows. Do not change, extrapolate, or invent counts.\n\n"
            + "\n\n".join(theme_context)
            + f"\n\nQuestion: {question}"
        )
    elif filters_attached:
        user_prompt = (
            "No evidence-backed opinion claims matched the attached filters. "
            "State that clearly, do not broaden the scope, and suggest removing "
            f"one filter if appropriate.\n\nQuestion: {question}"
        )
    elif hits:
        context = "\n\n".join(
            f"{i + 1}. [{h.get('source', '?')} | {h.get('sentiment') or 'n/a'} | "
            f"{h.get('category') or 'n/a'} | relevance {round(float(h.get('similarity') or 0), 2)}] "
            f"{h.get('title', '')}\n   {(h.get('content') or '')[:600]}"
            for i, h in enumerate(hits)
        )
        user_prompt = (
            f"Top {len(hits)} excerpts most relevant to the question (semantic search "
            f"over the event corpus):\n\n{context}\n\nQuestion: {question}"
        )
    else:
        # Fallback: the slice the client sent (e.g. before embeddings are backfilled).
        articles = (payload.get("articles") or [])[:80]
        total = int(payload.get("total") or len(articles))
        context = "\n".join(
            f"{i + 1}. [{a.get('source', '?')} | {a.get('sentiment', 'neutral')} | "
            f"{a.get('category', 'other')} | score {a.get('relevance_score', '?')}] "
            f"{a.get('title', '')}\n   {a.get('summary', '')}"
            for i, a in enumerate(articles)
        )
        user_prompt = (
            f"There are {total} articles in the current view.\n\n"
            f"{context or '(none)'}\n\nQuestion: {question}"
        )

    try:
        resp = requests.post(
            "https://api.deepseek.com/chat/completions",
            headers={"Authorization": f"Bearer {config.DEEPSEEK_API_KEY}"},
            json={
                "model": "deepseek-chat",
                "messages": [
                    {"role": "system", "content": COPILOT_SYSTEM_PROMPT},
                    {"role": "user", "content": user_prompt},
                ],
                "temperature": 0.3,
                "max_tokens": 700,
            },
            timeout=60,
        )
        resp.raise_for_status()
        return {"reply": resp.json()["choices"][0]["message"]["content"].strip()}
    except Exception as e:
        return {"error": f"DeepSeek request failed: {e}"}
