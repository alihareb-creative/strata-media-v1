import json
import os
import subprocess
import sys
from pathlib import Path

from fastapi import BackgroundTasks, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from supabase import Client, create_client

app = FastAPI()
BASE_DIR = Path(__file__).resolve().parent


class ScrapeRequest(BaseModel):
    feeds: list[str] | None = None


app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

SUPABASE_URL = os.environ.get("SUPABASE_URL")
SUPABASE_KEY = os.environ.get("SUPABASE_SERVICE_KEY")
supabase: Client | None = None

if SUPABASE_URL and SUPABASE_KEY:
    try:
        supabase = create_client(SUPABASE_URL, SUPABASE_KEY)
    except Exception as e:
        print("Warning: Could not initialize Supabase client. Check credentials.", e)
else:
    print("Warning: SUPABASE_URL or SUPABASE_SERVICE_KEY is missing; uploads will be skipped.")


def run_scraper_pipeline(feeds: list[str] | None = None):
    try:
        print("1. Starting Scrapy...")
        env = os.environ.copy()
        if feeds:
            env["CARNEWS_FEEDS_JSON"] = json.dumps(feeds)

        subprocess.run(
            [sys.executable, "-m", "scrapy", "crawl", "carnews_rss", "-O", "articles.json"],
            check=True,
            cwd=BASE_DIR,
            env=env,
        )

        print("2. Running Enrichment pipeline...")
        subprocess.run(
            [sys.executable, "enrich.py"],
            check=True,
            cwd=BASE_DIR,
            env=env,
        )

        if not supabase:
            print("Skipping Supabase upload because the client is not configured.")
            return

        print("3. Uploading to Supabase...")
        with open(BASE_DIR / "enriched_articles.json", "r", encoding="utf-8") as f:
            data = json.load(f)

        for article in data:
            try:
                supabase.table("articles").upsert(
                    {
                        "url": article.get("url"),
                        "source": article.get("source"),
                        "feed": article.get("feed"),
                        "title": article.get("title"),
                        "author": article.get("author"),
                        "published": article.get("published"),
                        "text": article.get("text"),
                        "fetched_at": article.get("fetched_at"),
                        "summary": article.get("summary"),
                        "sentiment": article.get("sentiment"),
                        "relevance_score": article.get("relevance_score"),
                        "category": article.get("category"),
                        "brands": article.get("brands", []),
                        "car_models": article.get("car_models", []),
                    },
                    on_conflict="url",
                ).execute()
            except Exception as e:
                print(f"Failed to upload {article.get('title')}: {e}")

        print("Pipeline complete.")
    except subprocess.CalledProcessError as e:
        print(f"Pipeline failed: {e}")


@app.get("/")
def health_check():
    return {"status": "healthy", "service": "Strata Scraper API"}


@app.post("/scrape")
def trigger_scrape(background_tasks: BackgroundTasks, request: ScrapeRequest | None = None):
    feeds = request.feeds if request and request.feeds else None
    background_tasks.add_task(run_scraper_pipeline, feeds)
    return {
        "message": "Scraper pipeline has been triggered in the background.",
        "feeds": feeds or [],
    }
