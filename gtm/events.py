"""Event model, JSONL loading and a seeded demo-data generator.

Events follow the shape a product analytics tool such as PostHog exports:
one row per event with a person id, an event name, a timestamp and free-form properties.

Event names this pipeline understands:
  signed_up, api_key_created, docs_viewed, pricing_viewed, dedicated_endpoints_viewed,
  inference_request  (properties: model, status "ok"|"error", http_status, tokens, latency_ms)
"""
from __future__ import annotations

import json
import random
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path


@dataclass
class Event:
    person: str
    event: str
    ts: datetime
    email: str = ""
    company: str = ""
    props: dict = field(default_factory=dict)

    def to_json(self) -> dict:
        return {"person": self.person, "event": self.event, "ts": self.ts.isoformat(),
                "email": self.email, "company": self.company, "props": self.props}

    @classmethod
    def from_json(cls, d: dict) -> "Event":
        ts = datetime.fromisoformat(d["ts"].replace("Z", "+00:00"))
        if ts.tzinfo is None:
            ts = ts.replace(tzinfo=timezone.utc)
        return cls(d["person"], d["event"], ts, d.get("email", ""), d.get("company", ""), d.get("props") or {})


def load_jsonl(path: str | Path) -> list[Event]:
    return [Event.from_json(json.loads(l)) for l in Path(path).read_text().splitlines() if l.strip()]


def save_jsonl(events: list[Event], path: str | Path) -> None:
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text("".join(json.dumps(e.to_json()) + "\n" for e in events))


MODELS = ["openai/gpt-oss-120b", "openai/gpt-oss-20b", "qwen/qwen3-32b", "meta-llama/llama-3.3-70b",
          "deepseek/deepseek-r1"]

# How each kind of signup behaves over the window, with its share of signups.
ARCHETYPES = [
    ("bounced", 0.25),          # signs up, never creates a key
    ("no_first_call", 0.15),    # creates a key, never calls the API
    ("auth_errors", 0.10),      # calls, but every call fails 401/404 (wrong key or model id)
    ("tried_once", 0.20),       # one successful day, then gone
    ("evaluating", 0.15),       # a few successful days, compares models, reads pricing
    ("production", 0.10),       # most days, growing volume
    ("rate_limited", 0.05),     # heavy daily volume and frequent 429s: wants capacity
]

FREE_MAIL = ("gmail.com", "outlook.com", "yahoo.com", "hotmail.com", "proton.me")


def generate(n_people: int = 120, days: int = 14, seed: int = 7,
             now: datetime | None = None) -> list[Event]:
    """Synthetic signups for a serverless inference API. Deterministic for a given seed."""
    rng = random.Random(seed)
    now = now or datetime(2026, 12, 15, tzinfo=timezone.utc)
    start = now - timedelta(days=days)
    names, weights = zip(*ARCHETYPES)
    domains = ["gmail.com", "outlook.com"] + [f"{w}.ai" for w in (
        "vectorly", "agentdesk", "codepilot", "researchhub", "voicestack", "docuflow", "evalcraft",
        "supportbot", "legalmind", "finsight", "medscribe", "tutorly")]
    out: list[Event] = []
    for i in range(n_people):
        kind = rng.choices(names, weights)[0]
        person = f"u{i:04d}"
        domain = rng.choice(domains)
        company = "" if domain in FREE_MAIL else domain.split(".")[0].title()
        email = f"dev{i}@{domain}"
        t0 = start + timedelta(hours=rng.randint(0, 24 * (days - 4)))

        def ev(name, t, **p):
            out.append(Event(person, name, t, email, company, p))

        ev("signed_up", t0)
        if kind == "bounced":
            if rng.random() < 0.5:
                ev("docs_viewed", t0 + timedelta(minutes=3))
            continue
        ev("api_key_created", t0 + timedelta(minutes=rng.randint(2, 40)))
        ev("docs_viewed", t0 + timedelta(minutes=rng.randint(5, 60)))
        if kind == "no_first_call":
            continue
        if kind == "auth_errors":
            for k in range(rng.randint(3, 9)):
                ev("inference_request", t0 + timedelta(hours=1, minutes=k), model=rng.choice(MODELS),
                   status="error", http_status=rng.choice([401, 404]), tokens=0,
                   latency_ms=rng.randint(40, 120))
            continue
        want = {"tried_once": 1, "evaluating": rng.randint(2, 4),
                "production": rng.randint(6, 9), "rate_limited": rng.randint(7, 10)}[kind]
        span = max(1, (now - t0).days)
        day_offsets = sorted(rng.sample(range(span), min(want, span)))
        models = rng.sample(MODELS, 3 if kind == "evaluating" else 1)
        base = {"tried_once": 5, "evaluating": 40, "production": 300, "rate_limited": 900}[kind]
        for j, d in enumerate(day_offsets):
            calls = max(1, int(base * (1 + 0.15 * j) * rng.uniform(0.6, 1.2)))
            stored = min(calls, 40)  # keep a sample of calls; tokens are scaled to the true volume
            for c in range(stored):
                t = t0 + timedelta(days=d, minutes=c * 7)
                limited = kind == "rate_limited" and rng.random() < 0.25
                ok = not limited and rng.random() > 0.02
                ev("inference_request", t, model=rng.choice(models), status="ok" if ok else "error",
                   http_status=200 if ok else (429 if limited else 500),
                   tokens=int(rng.uniform(800, 2500) * calls / stored) if ok else 0,
                   latency_ms=rng.randint(300, 2500))
        last = t0 + timedelta(days=day_offsets[-1])
        if kind in ("evaluating", "production", "rate_limited") and rng.random() < 0.7:
            ev("pricing_viewed", last + timedelta(hours=2))
        if kind in ("production", "rate_limited") and rng.random() < 0.6:
            ev("dedicated_endpoints_viewed", last + timedelta(hours=3))
    out.sort(key=lambda e: e.ts)
    return out
