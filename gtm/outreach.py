"""Draft a short, specific first message for each account that needs a human.

Drafts are built from the account row only, so they cannot invent anything.
With --llm, a model rewrites the template for tone; the rewrite is rejected if it drops or changes
a number, a model id or an HTTP status from the original.
"""
from __future__ import annotations

import re

from .scoring import Account

def _dedicated(a: Account) -> str:
    who = a.company or "your team"
    vol = f", about {a.tokens_per_day_7d / 1e6:.1f}M tokens a day" if a.tokens_per_day_7d >= 100_000 else ""
    limit = f", and roughly {a.share_429:.0%} of calls are hitting the rate limit" if a.share_429 >= 0.05 else ""
    return (f"Hi, I noticed {who} has been running {a.top_model} most days this week{vol}{limit}. "
            "At that point a dedicated endpoint usually pays off: reserved capacity and steadier latency "
            "on the same API, so your code doesn't change. Worth 20 minutes to size it together?")


def _pql(a: Account) -> str:
    models = ", ".join(m for m, _ in a.models.most_common(2))
    pricing = " and checked pricing" if a.viewed_pricing else ""
    return (f"Hi, thanks for building with us. I saw you've used {models} on {a.active_days} days{pricing}. "
            "What are you building? If you tell me the workload, I'll send a runnable blueprint for it "
            "and check the best model and limits for your case.")


def _stuck(a: Account) -> str:
    code = a.errors.most_common(1)[0][0] if a.errors else 0
    if code == 401:
        return ("Hi, your first calls came back 401, which almost always means the key isn't in the "
                "Authorization header (Bearer <key>). Here's a 3-line quickstart that works as-is. "
                "If it still fails, reply and I'll look at it with you.")
    if code == 404:
        return ("Hi, your first calls came back 404, which usually means the model id doesn't match our "
                "catalog (ids from other providers differ slightly). Here are the exact ids and a working curl. "
                "Reply if it still fails and I'll check it with you.")
    if a.stage == "key_created":
        return ("Hi, you created an API key but haven't made a call yet. Here's a copy-paste quickstart "
                "that runs in under a minute. What are you hoping to build? I can point you to the right model.")
    return ("Hi, I saw your first calls didn't succeed. If you reply with the error you saw, "
            "I'll find the fix for you.")


BUILDERS = {"dedicated_candidate": _dedicated, "pql": _pql, "stuck": _stuck}


def draft(a: Account) -> str | None:
    build = BUILDERS.get(a.tier)
    return build(a) if build else None


FACT = re.compile(r"\b\d[\d.,]*[MK%]?\b|\b[a-z0-9-]+/[a-z0-9.\-]+\b|\b[45]\d\d\b")


def facts(text: str) -> set[str]:
    return set(FACT.findall(text))


def rewrite(text: str, client, model: str) -> str:
    """Rewrite for tone with an LLM; fall back to the template if any fact changed."""
    r = client.chat.completions.create(model=model, max_tokens=800, messages=[
        {"role": "system", "content": "Rewrite this message to a developer so it sounds like a helpful engineer, "
         "under 80 words. Keep every number, model id and HTTP status exactly. No hype, no emojis."},
        {"role": "user", "content": text}])
    out = (r.choices[0].message.content or "").strip()
    return out if out and facts(text) <= facts(out) else text
