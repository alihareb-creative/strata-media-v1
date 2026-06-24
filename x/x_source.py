"""X (Twitter) source -> crawl_pages.

Searches X via a third-party Apify actor and upserts each tweet as a row in
crawl_pages, so Spark dedups and sentiments X chatter alongside the spider's
crawl and the Reddit source. One tweet = one independent opinion = one row.

WHY Apify: X has no free read API, and keyword/hashtag/account/link *search*
can't be done anonymously (Nitter is dead, snscrape is broken, the public site
needs login + JS). The Apify actor holds the X session and runs the search for
you — pay-as-you-go, no X developer account, no cookies in this repo.

Every search type maps to X's native search operators, passed as `searchTerms`:
  keyword   ->  electric cars
  hashtag   ->  #EV
  account   ->  from:elonmusk
  link      ->  url:carscoops.com
You can mix them on the CLI; each becomes its own search term.

Env:
  SUPABASE_URL, SUPABASE_SERVICE_KEY (or SUPABASE_KEY)   required (to save)
  APIFY_TOKEN                                            required (the scraper)
  X_APIFY_ACTOR     Apify actor id     (default kaitoeasyapi tweet scraper)
  X_QUERIES         comma list of raw keyword queries    (CLI -q overrides)
  X_HASHTAGS        comma list of hashtags               (CLI --hashtag)
  X_ACCOUNTS        comma list of handles (from:)        (CLI --account)
  X_URLS            comma list of links (url:)           (CLI --url)
  X_MAX_ITEMS       max tweets per run   (default 50)
  X_SORT            Latest | Top         (default Latest)
  X_LANG            tweetLanguage, e.g. en               (optional)

Examples:
  python x_source.py -q "electric cars" --hashtag EV --account elonmusk
  python x_source.py --url carscoops.com --max 100 --sort Top
  X_QUERIES="ford mustang,toyota recall" python x_source.py
"""

import argparse
import json
import os
import time

import requests


def _load_dotenv():
    """Load KEY=VALUE pairs from x/.env (if present) into the environment, so
    secrets live in a gitignored file instead of being typed on the CLI."""
    env_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env")
    if not os.path.exists(env_path):
        return
    try:
        with open(env_path, encoding="utf-8") as f:
            for raw in f:
                line = raw.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                key, val = line.split("=", 1)
                key, val = key.strip(), val.strip().strip('"').strip("'")
                if key and key not in os.environ:
                    os.environ[key] = val
    except Exception:
        pass


_load_dotenv()

APIFY_TOKEN = os.environ.get("APIFY_TOKEN", "")
APIFY_ACTOR = os.environ.get(
    "X_APIFY_ACTOR", "kaitoeasyapi~twitter-x-data-tweet-scraper-pay-per-result-cheapest"
)
APIFY_BASE = "https://api.apify.com/v2"

POLL_INTERVAL = int(os.environ.get("X_POLL_INTERVAL", "5"))   # seconds between status checks
MAX_WAIT = int(os.environ.get("X_MAX_WAIT", "600"))           # give up polling after this
_TERMINAL = {"SUCCEEDED", "FAILED", "TIMED-OUT", "ABORTED"}

DEFAULT_MAX_ITEMS = int(os.environ.get("X_MAX_ITEMS", "50"))
DEFAULT_SORT = os.environ.get("X_SORT", "Latest")
DEFAULT_LANG = os.environ.get("X_LANG", "").strip()
MIN_CHARS = 15


def _csv_env(name):
    raw = os.environ.get(name, "").strip()
    return [p.strip() for p in raw.split(",") if p.strip()] if raw else []


def build_search_terms(queries, hashtags, accounts, urls):
    """Turn each search mode into an X search operator string."""
    terms = []
    for q in queries:
        terms.append(q.strip())
    for h in hashtags:
        h = h.strip().lstrip("#")
        if h:
            terms.append(f"#{h}")
    for a in accounts:
        a = a.strip().lstrip("@")
        if a:
            terms.append(f"from:{a}")
    for u in urls:
        u = u.strip()
        if u:
            terms.append(f'url:"{u}"')
    # de-dupe, keep order
    seen, out = set(), []
    for t in terms:
        if t and t not in seen:
            seen.add(t)
            out.append(t)
    return out


def _run_log_tail(run_id, tail=20):
    """Fetch and print the tail of a run's log (to explain failures/empty runs)."""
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
    """Return all items from an Apify dataset by id."""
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


def run_apify(search_terms, max_items, sort, lang, since="", until=""):
    """Start the Apify actor, poll the run by id, then fetch its dataset.

    More reliable than run-sync: we get the run id up front, watch its status to
    a terminal state (instead of a blind timeout), surface the log if it doesn't
    succeed, and read results from the run's own dataset by id.
    """
    if not APIFY_TOKEN:
        raise RuntimeError("APIFY_TOKEN is not set — cannot reach the X scraper.")
    if not search_terms:
        return []

    # kaitoeasyapi takes date bounds INLINE in the query string (not start/end).
    terms = list(search_terms)
    if since or until:
        bound = ""
        if since:
            bound += f" since:{since}_00:00:00_UTC"
        if until:
            bound += f" until:{until}_00:00:00_UTC"
        terms = [t + bound for t in terms]

    payload = {
        "searchTerms": terms,
        "maxItems": max_items,
        "sort": sort,
    }
    if lang:
        payload["lang"] = lang

    # 1. Start the run (async) — get its id + the dataset it will write to.
    start = requests.post(
        f"{APIFY_BASE}/acts/{APIFY_ACTOR}/runs",
        params={"token": APIFY_TOKEN},
        headers={"Content-Type": "application/json"},
        data=json.dumps(payload),
        timeout=60,
    )
    if not start.ok:
        raise RuntimeError(f"Apify run start failed {start.status_code}: {start.text[:200]}")
    run = start.json().get("data", {})
    run_id = run.get("id")
    dataset_id = run.get("defaultDatasetId")
    status = run.get("status")
    print(f"Apify run {run_id} started -> dataset {dataset_id}")

    # 2. Poll the run by id until it reaches a terminal status (or we time out).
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

    # 3. Read results from the run's dataset by id.
    return fetch_dataset(dataset_id)


def _first(d, *keys, default=""):
    for k in keys:
        v = d.get(k)
        if v:
            return v
    return default


def tweet_to_row(item, crawl_id, fetched_at):
    """Map an Apify tweet item to a crawl_pages row (defensive about fields)."""
    if item.get("noResults") or item.get("noResult"):
        return None  # actor sentinel for a search term that matched nothing
    author = item.get("author") or {}
    if isinstance(author, str):
        author = {"userName": author}
    handle = _first(author, "userName", "screen_name", "username") or _first(
        item, "username", "userName"
    )
    text = _first(item, "text", "fullText", "full_text", "rawContent")
    text = (text or "").strip()
    if len(text) < MIN_CHARS:
        return None

    tweet_id = _first(item, "id", "id_str", "tweetId")
    url = _first(item, "url", "twitterUrl", "tweetUrl")
    if not url and handle and tweet_id:
        url = f"https://x.com/{handle}/status/{tweet_id}"
    if not url:
        return None

    return {
        "crawl_id": crawl_id,
        "url": url,
        "source": f"x.com/{handle}" if handle else "x.com",
        "seed": _first(item, "searchTerm", default="x-search"),
        "title": (f"@{handle}: " if handle else "") + text[:200],
        "text": text,
        "words": len(text.split()),
        "depth": 0,
        "fetched_at": fetched_at,
    }


def upsert(rows):
    supabase_url = os.environ.get("SUPABASE_URL", "").rstrip("/")
    supabase_key = os.environ.get("SUPABASE_SERVICE_KEY") or os.environ.get("SUPABASE_KEY", "")
    if not supabase_url or not supabase_key:
        print("Supabase creds not set — skipping save.")
        return 0
    headers = {
        "apikey": supabase_key,
        "Authorization": f"Bearer {supabase_key}",
        "Content-Type": "application/json",
        "Prefer": "resolution=merge-duplicates",
    }
    sent = 0
    for i in range(0, len(rows), 50):
        batch = rows[i:i + 50]
        resp = requests.post(
            f"{supabase_url}/rest/v1/crawl_pages?on_conflict=url",
            headers=headers, data=json.dumps(batch), timeout=30,
        )
        if resp.ok:
            sent += len(batch)
        else:
            print(f"  upsert error {resp.status_code}: {resp.text[:120]}")
    return sent


def search_x(queries=None, hashtags=None, accounts=None, urls=None,
             max_items=DEFAULT_MAX_ITEMS, sort=DEFAULT_SORT, lang=DEFAULT_LANG,
             since="", until="", save=True):
    """Search X and (optionally) save tweets to crawl_pages. Returns rows."""
    terms = build_search_terms(
        queries or [], hashtags or [], accounts or [], urls or []
    )
    if not terms:
        print("No search terms — nothing to do.")
        return []

    print(f"X search via {APIFY_ACTOR}: {terms} (max {max_items}, sort {sort})")
    items = run_apify(terms, max_items, sort, lang, since, until)
    print(f"Apify returned {len(items)} items")

    fetched_at = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    crawl_id = f"x-{fetched_at[:10]}"
    rows, seen = [], set()
    for item in items:
        row = tweet_to_row(item, crawl_id, fetched_at)
        if row and row["url"] not in seen:
            seen.add(row["url"])
            rows.append(row)

    print(f"Mapped {len(rows)} tweets to crawl_pages rows")
    if save and rows:
        saved = upsert(rows)
        print(f"Upserted {saved} rows to crawl_pages")
    return rows


def _parse_args():
    p = argparse.ArgumentParser(description="Scrape X (Twitter) into crawl_pages via Apify.")
    p.add_argument("-q", "--query", action="append", default=[], help="raw keyword query (repeatable)")
    p.add_argument("--hashtag", action="append", default=[], help="hashtag without # (repeatable)")
    p.add_argument("--account", "--from", dest="account", action="append", default=[], help="handle, from: search (repeatable)")
    p.add_argument("--url", action="append", default=[], help="link/url: search (repeatable)")
    p.add_argument("--max", type=int, default=DEFAULT_MAX_ITEMS, help="max tweets per run")
    p.add_argument("--sort", default=DEFAULT_SORT, choices=["Latest", "Top"], help="result ordering")
    p.add_argument("--lang", default=DEFAULT_LANG, help="tweetLanguage, e.g. en")
    p.add_argument("--since", default="", help="start date YYYY-MM-DD")
    p.add_argument("--until", default="", help="end date YYYY-MM-DD")
    p.add_argument("--no-save", action="store_true", help="print results, don't write to Supabase")
    return p.parse_args()


def main():
    args = _parse_args()
    # CLI args win; otherwise fall back to env defaults so it works in CI/cron.
    queries = args.query or _csv_env("X_QUERIES")
    hashtags = args.hashtag or _csv_env("X_HASHTAGS")
    accounts = args.account or _csv_env("X_ACCOUNTS")
    urls = args.url or _csv_env("X_URLS")

    rows = search_x(
        queries=queries, hashtags=hashtags, accounts=accounts, urls=urls,
        max_items=args.max, sort=args.sort, lang=args.lang,
        since=args.since, until=args.until, save=not args.no_save,
    )
    if args.no_save:
        for r in rows[:20]:
            print(f"  {r['source']:24} {r['url']}")
            print(f"      {r['text'][:120]}")


if __name__ == "__main__":
    main()
