"""Turn raw product events into one account row per person: funnel stage, score, tier and next step.

The rules are deliberately plain so a founder can read and argue with them. Change the constants,
not the code, when your definition of a qualified lead changes.
"""
from __future__ import annotations

import math
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from .events import FREE_MAIL, Event

STAGES = ["signed_up", "key_created", "first_call", "first_success", "repeat_usage"]
REPEAT_DAYS = 3                    # successful calls on this many distinct days = repeat usage
PQL_SCORE = 55                     # minimum score for a product-qualified lead
DEDICATED_TOKENS_PER_DAY = 1_000_000
DEDICATED_429_SHARE = 0.05


@dataclass
class Account:
    person: str
    email: str = ""
    company: str = ""
    stage: str = "signed_up"
    score: int = 0
    tier: str = "inactive"
    signed_up: datetime | None = None
    last_active: datetime | None = None
    ok_calls: int = 0
    error_calls: int = 0
    errors: Counter = field(default_factory=Counter)
    tokens: int = 0
    tokens_per_day_7d: int = 0
    active_days: int = 0
    models: Counter = field(default_factory=Counter)
    viewed_pricing: bool = False
    viewed_dedicated: bool = False
    diagnosis: str = ""
    cause: str = ""        # short, groupable reason for stuck accounts
    next_step: str = ""

    @property
    def work_email(self) -> bool:
        return bool(self.email) and self.email.split("@")[-1].lower() not in FREE_MAIL

    @property
    def top_model(self) -> str:
        return self.models.most_common(1)[0][0] if self.models else ""

    @property
    def share_429(self) -> float:
        total = self.ok_calls + self.error_calls
        return self.errors.get(429, 0) / total if total else 0.0


def build_accounts(events: list[Event], now: datetime) -> list[Account]:
    accts: dict[str, Account] = {}
    days_ok: dict[str, set] = {}
    week_tokens: Counter = Counter()
    for e in events:
        a = accts.setdefault(e.person, Account(e.person))
        a.email = a.email or e.email
        a.company = a.company or e.company
        if e.event == "signed_up":
            a.signed_up = e.ts
        elif e.event == "pricing_viewed":
            a.viewed_pricing = True
        elif e.event == "dedicated_endpoints_viewed":
            a.viewed_dedicated = True
        elif e.event == "inference_request":
            a.last_active = max(a.last_active or e.ts, e.ts)
            if e.props.get("status") == "ok":
                a.ok_calls += 1
                a.tokens += int(e.props.get("tokens") or 0)
                a.models[e.props.get("model", "")] += 1
                days_ok.setdefault(e.person, set()).add(e.ts.date())
                if e.ts >= now - timedelta(days=7):
                    week_tokens[e.person] += int(e.props.get("tokens") or 0)
            else:
                a.error_calls += 1
                a.errors[int(e.props.get("http_status") or 0)] += 1
    seen_key = {e.person for e in events if e.event == "api_key_created"}
    for p, a in accts.items():
        a.active_days = len(days_ok.get(p, ()))
        a.tokens_per_day_7d = week_tokens[p] // 7
        if a.active_days >= REPEAT_DAYS:
            a.stage = "repeat_usage"
        elif a.ok_calls:
            a.stage = "first_success"
        elif a.error_calls:
            a.stage = "first_call"
        elif p in seen_key:
            a.stage = "key_created"
        score(a, now)
        classify(a, now)
    return sorted(accts.values(), key=lambda a: (-a.score, -a.tokens, a.person))


def score(a: Account, now: datetime) -> None:
    s = [0, 10, 20, 30, 45][STAGES.index(a.stage)]
    s += min(a.active_days, 7) * 4
    if a.tokens > 1000:
        s += min(15, int((math.log10(a.tokens) - 3) * 5))
    s += 5 * a.viewed_pricing + 7 * a.viewed_dedicated + 5 * a.work_email
    if a.last_active:
        idle = (now - a.last_active).days
        s += 5 if idle <= 3 else (-10 if idle > 7 else 0)
    a.score = max(0, min(100, s))


def classify(a: Account, now: datetime) -> None:
    code, n = (a.errors.most_common(1)[0] if a.errors else (0, 0))
    if a.stage == "repeat_usage" and (a.tokens_per_day_7d >= DEDICATED_TOKENS_PER_DAY
                                      or (a.share_429 >= DEDICATED_429_SHARE and a.active_days >= 5)):
        a.tier = "dedicated_candidate"
        why = []
        if a.tokens_per_day_7d >= DEDICATED_TOKENS_PER_DAY:
            why.append(f"steady volume of about {a.tokens_per_day_7d / 1e6:.1f}M tokens a day over the last week")
        if a.share_429 >= DEDICATED_429_SHARE:
            why.append(f"{a.share_429:.0%} of calls rate limited (429)")
        a.diagnosis = "; ".join(why) + f" on {a.top_model}"
        a.next_step = ("Founder call: size a dedicated endpoint for their production workload "
                       "(same API, reserved capacity, no re-platforming).")
    elif a.stage in ("first_success", "repeat_usage") and a.score >= PQL_SCORE:
        a.tier = "pql"
        a.diagnosis = (f"{a.active_days} active days, {a.ok_calls} successful calls, "
                       f"models: {', '.join(m for m, _ in a.models.most_common(3))}")
        if a.viewed_pricing:
            a.diagnosis += "; viewed pricing"
        a.next_step = "Discovery call: what workload, what volume, what would make them move it here."
    elif a.stage == "first_call":
        a.tier = "stuck"
        if code == 401:
            a.cause = "401: API key missing or wrong"
            a.diagnosis = f"all {a.error_calls} calls returned 401: API key missing or wrong in the request"
            a.next_step = "Send the 3-line quickstart showing where the key goes (Authorization: Bearer)."
        elif code == 404:
            a.cause = "404: model id not found"
            a.diagnosis = f"all {a.error_calls} calls returned 404: model id not found (likely another provider's name)"
            a.next_step = "Send the exact model ids from the catalog and a working curl."
        else:
            a.cause = f"HTTP {code} on every call"
            a.diagnosis = f"{a.error_calls} calls, none succeeded (mostly HTTP {code})"
            a.next_step = "Check the logs for their key and reply with the fix."
    elif a.stage == "key_created":
        a.tier = "stuck"
        a.cause = "created a key, never called the API"
        a.diagnosis = "created an API key but never made a call"
        a.next_step = "Send a copy-paste quickstart for the model they are most likely to want."
    elif a.stage == "first_success":
        a.tier = "nurture"
        idle = (now - a.last_active).days if a.last_active else 0
        a.diagnosis = f"succeeded on {a.active_days} day(s), idle for {idle} days"
        a.next_step = "Ask what they were testing; offer an agent blueprint for that use case."
    else:
        a.tier = "inactive"
        a.diagnosis = "signed up, no API key"
        a.next_step = "Leave to the onboarding email sequence."


def funnel(accounts: list[Account]) -> list[tuple[str, int]]:
    """How many people reached at least each stage."""
    reached = Counter(STAGES.index(a.stage) for a in accounts)
    total = len(accounts)
    rows = []
    for i, name in enumerate(STAGES):
        rows.append((name, total))
        total -= reached.get(i, 0)
    return rows
