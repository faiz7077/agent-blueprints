"""Write qualified accounts to HubSpot: upsert the contact by email, then attach a note.

Dry run by default: writes the exact requests to a JSON file instead of sending them.
Live mode needs a private app token (HUBSPOT_TOKEN) with crm.objects.contacts.write scope.
"""
from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path

import httpx2 as httpx  # the HTTP client the openai SDK already depends on

from .scoring import Account

API = "https://api.hubapi.com"
LEAD_STATUS = {"dedicated_candidate": "NEW", "pql": "NEW", "stuck": "OPEN"}
NOTE_TO_CONTACT = 202  # HubSpot-defined association type: note -> contact


def note_body(a: Account, message: str | None) -> str:
    lines = [f"<b>{a.tier.upper()}</b> score {a.score} | stage {a.stage}",
             f"Signal: {a.diagnosis}", f"Next step: {a.next_step}"]
    if message:
        lines.append(f"Draft first message: {message}")
    return "<br>".join(lines)


def plan(accounts: list[Account], messages: dict[str, str]) -> list[dict]:
    reqs = []
    for a in accounts:
        if a.tier not in LEAD_STATUS or not a.email:
            continue
        props = {"email": a.email, "hs_lead_status": LEAD_STATUS[a.tier]}
        if a.company:
            props["company"] = a.company
        reqs.append({"email": a.email,
                     "contact": {"idProperty": "email", "id": a.email, "properties": props},
                     "note": {"hs_timestamp": datetime.now(timezone.utc).isoformat(),
                              "hs_note_body": note_body(a, messages.get(a.person))}})
    return reqs


def send(reqs: list[dict], token: str | None = None, client: httpx.Client | None = None) -> list[str]:
    token = token or os.environ.get("HUBSPOT_TOKEN")
    if not token:
        raise SystemExit("Set HUBSPOT_TOKEN (a private app token) to sync for real, or drop --live.")
    client = client or httpx.Client(timeout=30)
    h = {"Authorization": f"Bearer {token}"}
    done = []
    for i in range(0, len(reqs), 100):  # batch upsert takes up to 100 inputs
        chunk = reqs[i:i + 100]
        r = client.post(f"{API}/crm/v3/objects/contacts/batch/upsert", headers=h,
                        json={"inputs": [q["contact"] for q in chunk]})
        r.raise_for_status()
        ids = {res.get("properties", {}).get("email"): res["id"] for res in r.json()["results"]}
        for q in chunk:
            cid = ids.get(q["email"])
            if not cid:
                continue
            n = client.post(f"{API}/crm/v3/objects/notes", headers=h, json={
                "properties": q["note"],
                "associations": [{"to": {"id": cid}, "types": [
                    {"associationCategory": "HUBSPOT_DEFINED", "associationTypeId": NOTE_TO_CONTACT}]}]})
            n.raise_for_status()
            done.append(q["email"])
    return done


def write_plan(reqs: list[dict], path: str | Path) -> None:
    Path(path).write_text(json.dumps(reqs, indent=2))
