"""Facebook source -> crawl_pages.

Searches Facebook via a third-party Apify actor and upserts each matching post
as a row in crawl_pages, so Spark dedups and sentiments FB chatter alongside the
spider crawl, Reddit, and X. Same architecture as x_source.py.

WHY env-configurable actor: unlike X, Facebook has no clean keyword-search API,
and the available Apify FB-search actors differ in their input schema (the query
field might be `searchQueries`, `keywords`, `queries`, ...). So the actor id and
its input field names are env-driven — pick an actor on the Apify store and point
these at it; no code change needed:

  FB_APIFY_ACTOR    Apify actor id (e.g. apidojo~facebook-posts-scraper)
  FB_QUERY_FIELD    actor input field that takes the queries  (default searchQueries)
  FB_MAX_FIELD      actor input field that caps results       (default maxItems)

Env:
  SUPABASE_URL, SUPABASE_SERVICE_KEY (or SUPABASE_KEY)   required (to save)
  APIFY_TOKEN                                            required (shared with X)
  FB_APIFY_ACTOR / FB_QUERY_FIELD / FB_MAX_FIELD         the actor wiring (above)
  FB_QUERIES, FB_HASHTAGS, FB_ACCOUNTS, FB_LINKS         comma-list defaults
  FB_MAX_ITEMS      max posts per run   (default 50)

Examples:
  python fb_source.py -q "bmw m4" --hashtag bmw --no-save
  FB_APIFY_ACTOR=apidojo~facebook-posts-scraper python fb_source.py -q "ford"
"""

import argparse
import os
import time

import requests

import config  # noqa: F401  importing loads backend/.env into the environment
from store import save_crawl_pages

APIFY_TOKEN = os.environ.get("APIFY_TOKEN", "")
# Default to a keyword/hashtag posts-search actor. Swap via FB_APIFY_ACTOR for a
# different shape, e.g. cleansyntax~facebook-profile-posts-scraper (profiles) or
# apify~facebook-comments-scraper (a post's comments).
APIFY_ACTOR = os.environ.get("FB_APIFY_ACTOR", "scraper_one~facebook-posts-search")
QUERY_FIELD = os.environ.get("FB_QUERY_FIELD", "searchQueries")
MAX_FIELD = os.environ.get("FB_MAX_FIELD", "maxItems")
APIFY_BASE = "https://api.apify.com/v2"

POLL_INTERVAL = int(os.environ.get("FB_POLL_INTERVAL", "5"))
MAX_WAIT = int(os.environ.get("FB_MAX_WAIT", "600"))
_TERMINAL = {"SUCCEEDED", "FAILED", "TIMED-OUT", "ABORTED"}

DEFAULT_MAX_ITEMS = int(os.environ.get("FB_MAX_ITEMS", "50"))
MIN_CHARS = 15


def _csv_env(name):
    raw = os.environ.get(name, "").strip()
    return [p.strip() for p in raw.split(",") if p.strip()] if raw else []


def build_search_terms(queries, hashtags, accounts, links):
    """Turn each field into a Facebook search query string."""
    terms = []
    terms += [q.strip() for q in queries if q.strip()]
    terms += [f"#{h.strip().lstrip('#')}" for h in hashtags if h.strip()]
    terms += [a.strip().lstrip("@") for a in accounts if a.strip()]
    terms += [l.strip() for l in links if l.strip()]
    seen, out = set(), []
    for t in terms:
        if t and t not in seen:
            seen.add(t)
            out.append(t)
    return out


def _run_log_tail(run_id, tail=20):
    try:
        r = requests.get(
            f"{APIFY_BASE}/actor-runs/{run_id}/log",
            params={"token": APIFY_TOKEN}, timeout=30,
        )
        if r.ok and r.text.strip():
            print("  --- run log (tail) ---")
            for line in r.text.strip().splitlines()[-tail:]:
                print("   " + line)
    except Exception as exc:
        print(f"  (could not fetch run log: {exc})")


def fetch_dataset(dataset_id):
    if not dataset_id:
        return []
    r = requests.get(
        f"{APIFY_BASE}/datasets/{dataset_id}/items",
        params={"token": APIFY_TOKEN, "clean": "true", "format": "json"},
        timeout=120,
    )
    r.raise_for_status()
    items = r.json()
    return items if isinstance(items, list) else []


def run_apify(search_terms, max_items):
    """Start the configured FB actor, poll the run by id, then fetch its dataset."""
    if not APIFY_TOKEN:
        raise RuntimeError("APIFY_TOKEN is not set — cannot reach the Facebook scraper.")
    if not APIFY_ACTOR:
        raise RuntimeError(
            "FB_APIFY_ACTOR is not set — pick a Facebook search actor on Apify "
            "(e.g. apidojo~facebook-posts-scraper) and set FB_APIFY_ACTOR."
        )
    if not search_terms:
        return []

    payload = {QUERY_FIELD: search_terms, MAX_FIELD: max_items}

    start = requests.post(
        f"{APIFY_BASE}/acts/{APIFY_ACTOR}/runs",
        params={"token": APIFY_TOKEN},
        headers={"Content-Type": "application/json"},
        json=payload,
        timeout=60,
    )
    if not start.ok:
        raise RuntimeError(f"Apify run start failed {start.status_code}: {start.text[:200]}")
    run = start.json().get("data", {})
    run_id = run.get("id")
    dataset_id = run.get("defaultDatasetId")
    status = run.get("status")
    print(f"Apify run {run_id} started -> dataset {dataset_id}")

    waited = 0
    while status not in _TERMINAL and waited < MAX_WAIT:
        time.sleep(POLL_INTERVAL)
        waited += POLL_INTERVAL
        r = requests.get(
            f"{APIFY_BASE}/actor-runs/{run_id}",
            params={"token": APIFY_TOKEN}, timeout=30,
        )
        r.raise_for_status()
        run = r.json().get("data", {})
        status = run.get("status")
        print(f"  run {run_id}: {status} ({waited}s)")

    if status != "SUCCEEDED":
        print(f"Run ended as {status} — pulling log for context.")
        _run_log_tail(run_id)

    return fetch_dataset(dataset_id)


def _first(d, *keys, default=""):
    for k in keys:
        v = d.get(k)
        if v:
            return v
    return default


def post_to_row(item, crawl_id, fetched_at):
    """Map an Apify Facebook post item to a crawl_pages row (defensive)."""
    if item.get("noResults") or item.get("error"):
        return None

    author = item.get("user") or item.get("author") or item.get("pageInfo") or {}
    if isinstance(author, str):
        author = {"name": author}
    page = (
        _first(author, "name", "userName", "username")
        or _first(item, "pageName", "facebookName", "ownerName", "user_username")
    )

    text = _first(item, "text", "postText", "message", "content", "caption", "description")
    text = (text or "").strip()
    if len(text) < MIN_CHARS:
        return None

    url = _first(item, "url", "postUrl", "facebookUrl", "link", "permalink", "topLevelUrl")
    post_id = _first(item, "postId", "id", "legacyId")
    if not url and post_id:
        url = f"https://www.facebook.com/{post_id}"
    if not url:
        return None

    return {
        "crawl_id": crawl_id,
        "url": url,
        "source": f"facebook.com/{page}" if page else "facebook.com",
        "seed": _first(item, "searchQuery", "query", "inputUrl", default="fb-search"),
        "title": (f"{page}: " if page else "") + text[:200],
        "text": text,
        "words": len(text.split()),
        "depth": 0,
        "fetched_at": fetched_at,
    }


def search_fb(queries=None, hashtags=None, accounts=None, links=None,
              max_items=DEFAULT_MAX_ITEMS, save=True, enrich=True, event_id=None):
    """Search Facebook and (optionally) enrich + save posts to crawl_pages."""
    terms = build_search_terms(
        queries or [], hashtags or [], accounts or [], links or []
    )
    if not terms:
        print("No search terms — nothing to do.")
        return []

    print(f"FB search via {APIFY_ACTOR or '(unset)'}: {terms} (max {max_items})")
    items = run_apify(terms, max_items)
    print(f"Apify returned {len(items)} items")

    fetched_at = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    crawl_id = f"fb-{fetched_at[:10]}"
    rows, seen = [], set()
    for item in items:
        row = post_to_row(item, crawl_id, fetched_at)
        if row and row["url"] not in seen:
            seen.add(row["url"])
            rows.append(row)

    print(f"Mapped {len(rows)} posts to crawl_pages rows")

    if enrich and rows:
        from enrich import enrich_records
        print(f"Enriching {len(rows)} posts with DeepSeek...")
        rows = enrich_records(rows)

    if save and rows:
        saved = save_crawl_pages(rows, event_id=event_id)
        print(f"Upserted {saved} rows to crawl_pages")
    return rows


def _parse_args():
    p = argparse.ArgumentParser(description="Scrape Facebook into crawl_pages via Apify.")
    p.add_argument("-q", "--query", action="append", default=[], help="keyword query (repeatable)")
    p.add_argument("--hashtag", action="append", default=[], help="hashtag without # (repeatable)")
    p.add_argument("--account", action="append", default=[], help="page/profile name (repeatable)")
    p.add_argument("--link", action="append", default=[], help="link to search (repeatable)")
    p.add_argument("--max", type=int, default=DEFAULT_MAX_ITEMS, help="max posts per run")
    p.add_argument("--no-save", action="store_true", help="print results, don't write to Supabase")
    p.add_argument("--no-enrich", action="store_true", help="skip DeepSeek enrichment")
    return p.parse_args()


def main():
    args = _parse_args()
    queries = args.query or _csv_env("FB_QUERIES")
    hashtags = args.hashtag or _csv_env("FB_HASHTAGS")
    accounts = args.account or _csv_env("FB_ACCOUNTS")
    links = args.link or _csv_env("FB_LINKS")

    rows = search_fb(
        queries=queries, hashtags=hashtags, accounts=accounts, links=links,
        max_items=args.max, save=not args.no_save, enrich=not args.no_enrich,
    )
    if args.no_save:
        for r in rows[:20]:
            print(f"  {r['source']:28} {r['url']}")
            print(f"      {r['text'][:120]}")


if __name__ == "__main__":
    main()
