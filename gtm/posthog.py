"""Pull events from PostHog with a HogQL query through the Query API.

Needs a personal API key with query read access (POSTHOG_API_KEY), the project id
(POSTHOG_PROJECT_ID) and the host (POSTHOG_HOST: https://us.posthog.com, https://eu.posthog.com
or a self-hosted URL).
"""
from __future__ import annotations

import json
import os
from datetime import datetime, timezone

import httpx2 as httpx  # the HTTP client the openai SDK already depends on

from .events import Event

EVENT_NAMES = ("signed_up", "api_key_created", "docs_viewed", "pricing_viewed",
               "dedicated_endpoints_viewed", "inference_request")


def build_query(days: int = 14, limit: int = 50000) -> str:
    names = ", ".join(f"'{n}'" for n in EVENT_NAMES)
    return (
        "SELECT distinct_id, event, timestamp, person.properties.email, person.properties.company, properties\n"
        f"FROM events\nWHERE event IN ({names}) AND timestamp > now() - INTERVAL {int(days)} DAY\n"
        f"ORDER BY timestamp\nLIMIT {int(limit)}"
    )


def rows_to_events(columns: list[str], rows: list[list]) -> list[Event]:
    idx = {c: i for i, c in enumerate(columns)}

    def get(r, *names):
        return next((r[idx[n]] for n in names if n in idx), None)

    out = []
    for r in rows:
        props = get(r, "properties") or {}
        if isinstance(props, str):
            props = json.loads(props or "{}")
        ts = datetime.fromisoformat(str(get(r, "timestamp")).replace("Z", "+00:00"))
        if ts.tzinfo is None:
            ts = ts.replace(tzinfo=timezone.utc)
        out.append(Event(str(get(r, "distinct_id")), str(get(r, "event")), ts,
                         get(r, "person.properties.email", "email") or "",
                         get(r, "person.properties.company", "company") or "", props))
    return out


def fetch(days: int = 14, client: httpx.Client | None = None) -> list[Event]:
    host = os.environ.get("POSTHOG_HOST", "https://us.posthog.com").rstrip("/")
    project_id, api_key = os.environ.get("POSTHOG_PROJECT_ID"), os.environ.get("POSTHOG_API_KEY")
    if not (project_id and api_key):
        raise SystemExit("Set POSTHOG_API_KEY and POSTHOG_PROJECT_ID (and POSTHOG_HOST if not US cloud).")
    client = client or httpx.Client(timeout=60)
    r = client.post(f"{host}/api/projects/{project_id}/query/",
                    headers={"Authorization": f"Bearer {api_key}"},
                    json={"query": {"kind": "HogQLQuery", "query": build_query(days)}})
    r.raise_for_status()
    body = r.json()
    return rows_to_events(body["columns"], body["results"])
