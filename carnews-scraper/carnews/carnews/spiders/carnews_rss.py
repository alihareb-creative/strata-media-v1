r"""
Car-news spider: RSS discovery -> article fetch -> trafilatura extraction.
"""

import json
import os
from datetime import datetime, timezone
from urllib.parse import urlparse

import scrapy
import trafilatura

DEFAULT_FEEDS = [
    "https://www.motor1.com/rss/news/all/",
    "https://www.carscoops.com/feed/",
    "https://www.autoblog.com/rss.xml",
    "https://www.bmwblog.com/feed/",
]


def load_feeds():
    raw_feeds = os.environ.get("CARNEWS_FEEDS_JSON")
    if not raw_feeds:
        return DEFAULT_FEEDS

    try:
        feeds = json.loads(raw_feeds)
    except json.JSONDecodeError:
        return DEFAULT_FEEDS

    cleaned = [feed.strip() for feed in feeds if isinstance(feed, str) and feed.strip()]
    return cleaned or DEFAULT_FEEDS


class CarNewsRssSpider(scrapy.Spider):
    name = "carnews_rss"

    custom_settings = {
        "DOWNLOAD_DELAY": 1.0,
        "CONCURRENT_REQUESTS_PER_DOMAIN": 2,
        "ROBOTSTXT_OBEY": True,
        "USER_AGENT": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/124.0 Safari/537.36"
        ),
        "RETRY_TIMES": 2,
    }

    def start_requests(self):
        for feed in load_feeds():
            yield scrapy.Request(feed, callback=self.parse_feed)

    def parse(self, response):
        return self.parse_feed(response)

    def parse_feed(self, response):
        response.selector.remove_namespaces()
        links = response.xpath("//item/link/text()").getall()
        links += response.xpath("//entry/link/@href").getall()

        self.logger.info("Feed %s -> %d article links", response.url, len(links))

        for url in links:
            url = url.strip()
            if url:
                yield response.follow(
                    url,
                    callback=self.parse_article,
                    meta={"feed": response.url},
                )

    def parse_article(self, response):
        extracted = trafilatura.extract(
            response.text,
            url=response.url,
            output_format="json",
            with_metadata=True,
            include_comments=False,
        )
        if not extracted:
            self.logger.debug("No extractable content: %s", response.url)
            return

        doc = json.loads(extracted)
        text = (doc.get("text") or "").strip()
        if len(text) < 300:
            return

        yield {
            "url": response.url,
            "source": urlparse(response.url).netloc,
            "feed": response.meta.get("feed"),
            "title": doc.get("title"),
            "author": doc.get("author"),
            "published": doc.get("date"),
            "text": text,
            "fetched_at": datetime.now(timezone.utc).isoformat(),
        }
