"""DeepSeek-backed prefill for the event onboarding wizard.

Takes the free-text description (plus anything the user already typed) and
returns a JSON object pre-filling the fields it can confidently infer. Fields
it cannot derive are returned null / empty -- never a generic placeholder.
"""

import json

import requests

import config

SUGGEST_SYSTEM_PROMPT = (
    "You set up a media-monitoring event. From the description, fill the JSON below.\n"
    "Rules:\n"
    "- name, event_date, location: only when clearly implied; otherwise null (no guessing). "
    "event_date as ISO YYYY-MM-DD ONLY if an explicit date is stated, else null.\n"
    "- target_audience, keywords, hashtags: infer the most relevant from the topic "
    "(use [] only if truly nothing applies). hashtags WITHOUT the leading '#'.\n"
    "- sources: PROACTIVELY suggest the best REAL sources to monitor for this topic — the top "
    "websites/publications, the biggest influencers, and the key social accounts/pages. Aim for "
    "6-12. Use real, well-known outlets and real official handles. term_type: 'link' for a website "
    "URL, 'account' for an X/Twitter handle or influencer, 'page' for a Facebook page.\n"
    "Respond with a single JSON object and nothing else.\n\n"
    "Schema:\n"
    "{\n"
    '  "name": string|null,\n'
    '  "event_date": string|null,\n'
    '  "location": string|null,\n'
    '  "target_audience": string[],         // audience segments\n'
    '  "keywords": string[],\n'
    '  "hashtags": string[],\n'
    '  "sources": [\n'
    '    { "platform": "web"|"x"|"facebook", "term_type": "link"|"account"|"page", "value": string }\n'
    "  ]\n"
    "}"
)


def _strip_code_fences(text):
    text = (text or "").strip()
    if text.startswith("```"):
        text = text.split("\n", 1)[-1] if "\n" in text else text
        if text.endswith("```"):
            text = text[: -3]
    return text.strip()


def _coerce(parsed):
    def _str_or_none(v):
        v = (str(v).strip() if v is not None else "")
        return v or None

    def _str_list(v):
        if not isinstance(v, list):
            return []
        return [str(x).strip().lstrip("#") for x in v if str(x).strip()]

    sources = []
    for s in parsed.get("sources") or []:
        if not isinstance(s, dict):
            continue
        value = (s.get("value") or "").strip()
        if not value:
            continue
        platform = s.get("platform") if s.get("platform") in ("web", "x", "facebook") else "web"
        term_type = s.get("term_type") if s.get("term_type") in ("link", "account", "page", "keyword", "hashtag") else "link"
        sources.append({"platform": platform, "term_type": term_type, "value": value})

    return {
        "name": _str_or_none(parsed.get("name")),
        "event_date": _str_or_none(parsed.get("event_date")),
        "location": _str_or_none(parsed.get("location")),
        "target_audience": _str_list(parsed.get("target_audience")),
        "keywords": _str_list(parsed.get("keywords")),
        "hashtags": _str_list(parsed.get("hashtags")),
        "sources": sources,
    }


def suggest_event(payload):
    """Return {suggestion: {...}} or {error: ...}."""
    if not config.DEEPSEEK_API_KEY:
        return {"error": "DEEPSEEK_API_KEY not set"}

    payload = payload or {}
    description = str(payload.get("description", "")).strip()[:4000]
    if not description:
        return {"error": "Provide a description to generate suggestions."}

    prefilled = {
        k: payload.get(k)
        for k in ("name", "event_date", "location", "target_audience")
        if payload.get(k)
    }
    user_prompt = (
        f"Description:\n{description}\n\n"
        f"Already filled by the user (do not overwrite, leave as-is):\n"
        f"{json.dumps(prefilled) if prefilled else '(none)'}"
    )

    try:
        resp = requests.post(
            "https://api.deepseek.com/chat/completions",
            headers={
                "Authorization": f"Bearer {config.DEEPSEEK_API_KEY}",
                "Content-Type": "application/json",
            },
            json={
                "model": "deepseek-chat",
                "messages": [
                    {"role": "system", "content": SUGGEST_SYSTEM_PROMPT},
                    {"role": "user", "content": user_prompt},
                ],
                "response_format": {"type": "json_object"},
                "temperature": 0.2,
                "max_tokens": 700,
            },
            timeout=60,
        )
        resp.raise_for_status()
        raw = resp.json()["choices"][0]["message"]["content"]
        parsed = json.loads(_strip_code_fences(raw))
        return {"suggestion": _coerce(parsed)}
    except Exception as e:
        return {"error": f"DeepSeek request failed: {e}"}
