"""Supabase-backed event management.

An "event" is the top-level partition for everything in Strata: feeds,
crawl_pages, articles and pipeline_runs all carry an event_id. The dashboard
talks to FastAPI, which talks to Supabase with the service key.
"""

import re

import requests

import config

EVENT_COLUMNS = (
    "id,slug,name,event_date,location,description,target_audience,"
    "keywords,hashtags,created_at,updated_at"
)


def _headers():
    return {
        "apikey": config.SUPABASE_SERVICE_KEY,
        "Authorization": f"Bearer {config.SUPABASE_SERVICE_KEY}",
        "Content-Type": "application/json",
        "Accept": "application/json",
    }


def _endpoint():
    return f"{config.SUPABASE_URL.rstrip('/')}/rest/v1/events"


def _configured():
    return bool(config.SUPABASE_URL and config.SUPABASE_SERVICE_KEY)


def _slugify(name):
    base = re.sub(r"[^a-z0-9]+", "-", (name or "").strip().lower()).strip("-")
    return base or "event"


def _as_list(value):
    if value is None:
        return []
    if isinstance(value, list):
        return [str(v).strip() for v in value if str(v).strip()]
    return [s.strip() for s in str(value).split(",") if s.strip()]


def _normalize(row):
    return {
        "id": row.get("id"),
        "slug": row.get("slug"),
        "name": row.get("name"),
        "event_date": row.get("event_date"),
        "location": row.get("location") or "",
        "description": row.get("description") or "",
        "target_audience": row.get("target_audience") or [],
        "keywords": row.get("keywords") or [],
        "hashtags": row.get("hashtags") or [],
        "created_at": row.get("created_at"),
        "updated_at": row.get("updated_at"),
    }


def list_events():
    if not _configured():
        return []
    try:
        resp = requests.get(
            _endpoint(),
            headers=_headers(),
            params={"select": EVENT_COLUMNS, "order": "created_at.desc"},
            timeout=30,
        )
        resp.raise_for_status()
        rows = resp.json()
        return [_normalize(r) for r in rows] if isinstance(rows, list) else []
    except Exception:
        return []


def get_event(id_or_slug):
    if not _configured() or id_or_slug in (None, ""):
        return None
    key = "id" if str(id_or_slug).isdigit() else "slug"
    try:
        resp = requests.get(
            _endpoint(),
            headers=_headers(),
            params={"select": EVENT_COLUMNS, key: f"eq.{id_or_slug}", "limit": 1},
            timeout=15,
        )
        resp.raise_for_status()
        rows = resp.json()
        if isinstance(rows, list) and rows:
            return _normalize(rows[0])
    except Exception:
        pass
    return None


def _unique_slug(name):
    base = _slugify(name)
    existing = {e.get("slug") for e in list_events()}
    if base not in existing:
        return base
    i = 2
    while f"{base}-{i}" in existing:
        i += 1
    return f"{base}-{i}"


def create_event(payload):
    if not _configured():
        return None
    payload = payload or {}
    name = (payload.get("name") or "").strip()
    if not name:
        return None

    record = {
        "slug": _unique_slug(name),
        "name": name,
        "event_date": (payload.get("event_date") or None) or None,
        "location": (payload.get("location") or "").strip() or None,
        "description": (payload.get("description") or "").strip() or None,
        "target_audience": _as_list(payload.get("target_audience")),
        "keywords": _as_list(payload.get("keywords")),
        "hashtags": _as_list(payload.get("hashtags")),
    }

    try:
        resp = requests.post(
            _endpoint(),
            headers={**_headers(), "Prefer": "return=representation"},
            json=record,
            timeout=30,
        )
        resp.raise_for_status()
        rows = resp.json() if resp.content else None
        if isinstance(rows, list) and rows:
            return _normalize(rows[0])
        if isinstance(rows, dict) and rows:
            return _normalize(rows)
    except Exception:
        return None
    return None


def update_event(event_id, payload):
    if not _configured():
        return None
    payload = payload or {}
    record = {}
    for key in ("name", "event_date", "location", "description"):
        if key in payload:
            value = payload.get(key)
            record[key] = (str(value).strip() or None) if value is not None else None
    for key in ("target_audience", "keywords", "hashtags"):
        if key in payload:
            record[key] = _as_list(payload.get(key))
    if not record:
        return get_event(event_id)

    try:
        resp = requests.patch(
            _endpoint(),
            headers={**_headers(), "Prefer": "return=representation"},
            params={"id": f"eq.{event_id}"},
            json=record,
            timeout=30,
        )
        resp.raise_for_status()
        rows = resp.json() if resp.content else None
        if isinstance(rows, list) and rows:
            return _normalize(rows[0])
    except Exception:
        return None
    return get_event(event_id)
