# X (Twitter) source → `crawl_pages`

Searches X and upserts each tweet into Supabase `crawl_pages`, so Spark dedups
and sentiments X chatter alongside the spider crawl and the Reddit source. Same
contract as `reddit/reddit_source.py`: standalone, env/CLI driven, one row per
opinion.

## Why Apify (not direct scraping)

X has **no free read API**, and keyword/hashtag/account/link *search* can't be
done anonymously — Nitter is dead, snscrape is broken, and the public site needs
login + JS. So this calls a third-party **Apify** actor that holds the X session
and runs the search. Pay-as-you-go, no X developer account, and no session
cookies live in this repo.

Default actor:
[`kaitoeasyapi/twitter-x-data-tweet-scraper-pay-per-result-cheapest`](https://apify.com/kaitoeasyapi/twitter-x-data-tweet-scraper-pay-per-result-cheapest)
(override with `X_APIFY_ACTOR`). It takes `searchTerms` as X advanced-search
strings, `lang`, and `maxItems`; date bounds go **inline** in the query
(`since:YYYY-MM-DD_00:00:00_UTC until:...`), which `--since/--until` handle for
you. Field mapping is defensive but tuned to this actor's output.

## Search types → X operators

Every mode maps to a native X search operator (passed as `searchTerms`):

| Mode      | CLI                    | Becomes        |
|-----------|------------------------|----------------|
| keyword   | `-q "electric cars"`   | `electric cars`|
| hashtag   | `--hashtag EV`         | `#EV`          |
| account   | `--account elonmusk`   | `from:elonmusk`|
| link      | `--url carscoops.com`  | `url:"carscoops.com"` |

Mix freely — each becomes its own search term in one run.

## Setup

```bash
pip install -r requirements.txt
```

Required env:

```
SUPABASE_URL           your Supabase project URL
SUPABASE_SERVICE_KEY   service_role key (or SUPABASE_KEY)   # needed to save
APIFY_TOKEN            your Apify API token                  # the scraper
```

Optional env (also settable per-run on the CLI): `X_APIFY_ACTOR`, `X_QUERIES`,
`X_HASHTAGS`, `X_ACCOUNTS`, `X_URLS`, `X_MAX_ITEMS` (50), `X_SORT`
(`Latest`/`Top`), `X_LANG`.

## Usage

```bash
# ad-hoc search (mix modes)
python x_source.py -q "electric cars" --hashtag EV --account elonmusk --max 100

# link search, top results
python x_source.py --url carscoops.com --sort Top

# preview without writing to Supabase
python x_source.py -q "toyota recall" --no-save

# CI/cron via env (no CLI args needed)
X_QUERIES="ford mustang,toyota recall" X_MAX_ITEMS=100 python x_source.py
```

## Output

Each tweet → a `crawl_pages` row: `url`, `source` (`x.com/<handle>`), `seed`
(the matched search term), `title`, `text`, `words`, `depth` 0, `fetched_at`.
Upserts on `url` (merge-duplicates), so re-running won't duplicate.

Rows are saved **raw** (no DeepSeek enrichment), matching the Reddit source. If
you want X tweets enriched like spider-feed rows, reuse `backend/enrich.py`'s
`enrich_records()` before `upsert()`.
