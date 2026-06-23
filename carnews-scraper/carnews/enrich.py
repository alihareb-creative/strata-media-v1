import csv
import json
import os
import time

import requests

INPUT_FILE = "articles.json"
OUTPUT_JSON = "enriched_articles.json"
OUTPUT_CSV = "enriched_articles.csv"
MIN_TEXT_LENGTH = 200
DEEPSEEK_API_KEY = os.environ.get("DEEPSEEK_API_KEY", "")


def clean_articles(articles):
    seen_urls = set()
    cleaned = []
    for article in articles:
        url = article.get("url", "")
        text = article.get("text", "")
        if url in seen_urls:
            continue
        if len(text) < MIN_TEXT_LENGTH:
            continue
        if not article.get("title"):
            continue
        seen_urls.add(url)
        cleaned.append(article)
    print(f"Cleaned: {len(articles)} -> {len(cleaned)} articles")
    return cleaned


def enrich_article(article, api_key):
    title = article.get("title", "")
    text = article.get("text", "")[:2000]

    if not api_key:
        return {
            "summary": "",
            "car_models": [],
            "brands": [],
            "sentiment": "unknown",
            "category": "other",
            "relevance_score": 0,
        }

    prompt = f"""Analyze this car news article and return ONLY a JSON object, no explanation.

Title: {title}
Text: {text}

Return this exact JSON structure:
{{
  "summary": "2 sentence summary",
  "car_models": ["list", "of", "car", "models", "mentioned"],
  "brands": ["list", "of", "brands"],
  "sentiment": "positive|negative|neutral",
  "category": "review|event|recall|auction|race|tech|industry|other",
  "relevance_score": 1-10
}}"""

    try:
        response = requests.post(
            "https://api.deepseek.com/chat/completions",
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
            },
            json={
                "model": "deepseek-chat",
                "messages": [{"role": "user", "content": prompt}],
                "max_tokens": 400,
                "temperature": 0.1,
            },
            timeout=30,
        )
        response.raise_for_status()
        content = response.json()["choices"][0]["message"]["content"]

        content = content.strip()
        if content.startswith("```"):
            content = content.split("```")[1]
            if content.startswith("json"):
                content = content[4:]
        content = content.strip()

        return json.loads(content)
    except Exception as e:
        print(f"Failed: {e}")
        return {
            "summary": "",
            "car_models": [],
            "brands": [],
            "sentiment": "unknown",
            "category": "other",
            "relevance_score": 0,
        }


def main():
    with open(INPUT_FILE, "r", encoding="utf-8") as f:
        articles = json.load(f)

    articles = clean_articles(articles)

    enriched = []
    for i, article in enumerate(articles):
        print(f"[{i + 1}/{len(articles)}] {article.get('title', '')[:60]}...")
        enrichment = enrich_article(article, DEEPSEEK_API_KEY)
        enriched.append({**article, **enrichment})
        time.sleep(0.5)

    with open(OUTPUT_JSON, "w", encoding="utf-8") as f:
        json.dump(enriched, f, indent=2, ensure_ascii=False)
    print(f"Saved {OUTPUT_JSON}")

    csv_fields = [
        "title",
        "url",
        "source",
        "author",
        "published",
        "sentiment",
        "category",
        "relevance_score",
        "summary",
        "car_models",
        "brands",
    ]

    with open(OUTPUT_CSV, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=csv_fields, extrasaction="ignore")
        writer.writeheader()
        for article in enriched:
            row = dict(article)
            row["car_models"] = ", ".join(article.get("car_models", []))
            row["brands"] = ", ".join(article.get("brands", []))
            writer.writerow(row)
    print(f"Saved {OUTPUT_CSV}")
    print(f"Done. {len(enriched)} articles enriched.")


if __name__ == "__main__":
    main()
