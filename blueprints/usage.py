"""Per-call usage log (JSONL) and the activation report built from it."""
from __future__ import annotations

import json
import statistics
import time
from collections import Counter, defaultdict
from pathlib import Path


class UsageLog:
    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def record(self, **event) -> None:
        event.setdefault("ts", time.time())
        with self.path.open("a") as f:
            f.write(json.dumps(event) + "\n")


def load(path: str | Path) -> list[dict]:
    return [json.loads(line) for line in Path(path).read_text().splitlines() if line.strip()]


def _pct(values: list[float], q: float) -> float:
    if not values:
        return 0.0
    values = sorted(values)
    return values[min(len(values) - 1, int(round(q * (len(values) - 1))))]


def report(events: list[dict]) -> dict:
    """Summarize a usage log: what ran, what it cost in tokens, and where it failed.

    "Activated" means at least one question got a successful answer end to end.
    When nothing succeeded, `blockers` lists the most common error reasons, which is
    usually the first thing to fix (a missing key, a wrong model name, a rate limit).
    """
    calls = [e for e in events if e.get("kind") == "call"]
    answers = [e for e in events if e.get("kind") == "answer"]
    by_model: dict[str, dict] = defaultdict(lambda: {"calls": 0, "errors": 0, "prompt_tokens": 0,
                                                     "completion_tokens": 0, "latencies": []})
    for c in calls:
        m = by_model[f'{c["provider"]}:{c["model"]}']
        m["calls"] += 1
        m["errors"] += 0 if c.get("ok") else 1
        m["prompt_tokens"] += c.get("prompt_tokens") or 0
        m["completion_tokens"] += c.get("completion_tokens") or 0
        if c.get("ok"):
            m["latencies"].append(c.get("latency_s", 0.0))
    models = {k: {"calls": v["calls"], "errors": v["errors"], "prompt_tokens": v["prompt_tokens"],
                  "completion_tokens": v["completion_tokens"],
                  "p50_latency_s": round(_pct(v["latencies"], 0.5), 2),
                  "p95_latency_s": round(_pct(v["latencies"], 0.95), 2)} for k, v in by_model.items()}
    ok_answers = [a for a in answers if a.get("ok")]
    errors = Counter(c.get("error", "unknown") for c in calls if not c.get("ok"))
    return {
        "questions": len(answers),
        "answered": len(ok_answers),
        "activated": bool(ok_answers),
        "routes": dict(Counter(a.get("route") for a in answers)),
        "escalated_after_cheap_answer": sum(1 for a in answers if a.get("escalated")),
        "models": models,
        "blockers": errors.most_common(3),
        "median_answer_latency_s": round(statistics.median([a["latency_s"] for a in ok_answers]), 2) if ok_answers else None,
    }
