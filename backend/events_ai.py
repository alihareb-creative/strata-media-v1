"""DeepSeek-backed prefill for the event creation workflow."""

import json

import requests

import config


SUGGEST_SYSTEM_PROMPT = (
    "You set up a media-monitoring event. From the description, fill the JSON below.\n"
    "Rules:\n"
    "- name, event_date, location: only when clearly implied; otherwise null. "
    "Use ISO YYYY-MM-DD for an explicit date only.\n"
    "- target_audience, keywords, hashtags: infer only relevant values. "
    "Return hashtags without '#'.\n"
    "- sources: suggest 6-12 real, useful sources when possible. Use full URLs "
    "for websites, real handles for X accounts, and real Facebook page names or URLs.\n"
    "- Respond with one JSON object and nothing else.\n\n"
    "Schema:\n"
    "{\n"
    '  "name": string|null,\n'
    '  "event_date": string|null,\n'
    '  "location": string|null,\n'
    '  "target_audience": string[],\n'
    '  "keywords": string[],\n'
    '  "hashtags": string[],\n'
    '  "sources": [\n'
    '    { "platform": "web"|"x"|"facebook", '
    '"term_type": "link"|"account"|"page", "value": string }\n'
    "  ]\n"
    "}"
)


def _strip_code_fences(text):
    text = (text or "").strip()
    if text.startswith("```"):
        text = text.split("\n", 1)[-1] if "\n" in text else text
        if text.endswith("```"):
            text = text[:-3]
    return text.strip()


def _coerce(parsed):
    def string_or_none(value):
        value = str(value).strip() if value is not None else ""
        return value or None

    def string_list(value):
        if not isinstance(value, list):
            return []
        return [str(item).strip().lstrip("#") for item in value if str(item).strip()]

    sources = []
    for source in parsed.get("sources") or []:
        if not isinstance(source, dict):
            continue
        value = str(source.get("value") or "").strip()
        if not value:
            continue
        platform = source.get("platform")
        term_type = source.get("term_type")
        sources.append(
            {
                "platform": platform if platform in {"web", "x", "facebook"} else "web",
                "term_type": term_type if term_type in {"link", "account", "page"} else "link",
                "value": value,
            }
        )

    return {
        "name": string_or_none(parsed.get("name")),
        "event_date": string_or_none(parsed.get("event_date")),
        "location": string_or_none(parsed.get("location")),
        "target_audience": string_list(parsed.get("target_audience")),
        "keywords": string_list(parsed.get("keywords")),
        "hashtags": string_list(parsed.get("hashtags")),
        "sources": sources,
    }


def suggest_event(payload):
    if not config.DEEPSEEK_API_KEY:
        return {"error": "DEEPSEEK_API_KEY is not configured."}

    payload = payload or {}
    description = str(payload.get("description") or "").strip()[:4000]
    if not description:
        return {"error": "Provide a description to generate suggestions."}

    prefilled = {
        key: payload.get(key)
        for key in ("name", "event_date", "location", "target_audience")
        if payload.get(key)
    }
    prompt = (
        f"Description:\n{description}\n\n"
        "Already filled by the user (preserve these values):\n"
        f"{json.dumps(prefilled) if prefilled else '(none)'}"
    )

    try:
        response = requests.post(
            "https://api.deepseek.com/chat/completions",
            headers={
                "Authorization": f"Bearer {config.DEEPSEEK_API_KEY}",
                "Content-Type": "application/json",
            },
            json={
                "model": "deepseek-chat",
                "messages": [
                    {"role": "system", "content": SUGGEST_SYSTEM_PROMPT},
                    {"role": "user", "content": prompt},
                ],
                "response_format": {"type": "json_object"},
                "temperature": 0.2,
                "max_tokens": 900,
            },
            timeout=60,
        )
        response.raise_for_status()
        content = response.json()["choices"][0]["message"]["content"]
        return {"suggestion": _coerce(json.loads(_strip_code_fences(content)))}
    except Exception as exc:
        return {"error": f"DeepSeek request failed: {exc}"}
