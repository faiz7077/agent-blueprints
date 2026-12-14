"""python -m gtm {demo-data,run} ...

  demo-data   write seeded synthetic product events (no accounts needed)
  run         score events from a file or PostHog, draft outreach, and plan or send the HubSpot sync
"""
from __future__ import annotations

import argparse
import csv
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path

from . import hubspot, outreach, posthog
from .events import generate, load_jsonl, save_jsonl
from .scoring import build_accounts, funnel

TIER_ORDER = ["dedicated_candidate", "pql", "stuck", "nurture", "inactive"]


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="python -m gtm", description="Product signals to qualified leads.")
    sub = p.add_subparsers(dest="cmd", required=True)
    d = sub.add_parser("demo-data", help="write seeded synthetic events")
    d.add_argument("--out", default="data/demo-events.jsonl")
    d.add_argument("--people", type=int, default=120)
    d.add_argument("--seed", type=int, default=7)
    r = sub.add_parser("run", help="score accounts, draft outreach, plan or send the HubSpot sync")
    src = r.add_mutually_exclusive_group(required=True)
    src.add_argument("--events", help="JSONL events file")
    src.add_argument("--posthog", action="store_true", help="pull events from PostHog (env vars)")
    r.add_argument("--days", type=int, default=14, help="PostHog lookback window")
    r.add_argument("--out", default="out", help="folder for the report, CSV, drafts and HubSpot plan")
    r.add_argument("--llm", choices=["openrouter", "groq", "huggingface"], default=None,
                   help="rewrite drafts for tone with this provider (facts are checked)")
    r.add_argument("--live", action="store_true", help="send to HubSpot instead of writing the plan")
    return p


def report(accounts, now) -> str:
    tiers = Counter(a.tier for a in accounts)
    lines = [f"# GTM signal report ({now:%Y-%m-%d})", "", "## Funnel", "",
             "| Stage reached | People | % of signups |", "|---|---|---|"]
    total = len(accounts) or 1
    for name, n in funnel(accounts):
        lines.append(f"| {name} | {n} | {n / total:.0%} |")
    lines += ["", "## Who needs a human", "", "| Tier | People |", "|---|---|"]
    lines += [f"| {t} | {tiers.get(t, 0)} |" for t in TIER_ORDER]
    stuck = Counter(a.cause for a in accounts if a.tier == "stuck")
    lines += ["", "## Why activation failed (stuck accounts)", ""]
    lines += [f"- {n} people: {why}" for why, n in stuck.most_common()]
    lines += ["", "## Top accounts", "", "| Score | Tier | Email | Company | Signal | Next step |",
              "|---|---|---|---|---|---|"]
    top = sorted((a for a in accounts if a.tier in ("dedicated_candidate", "pql")),
                 key=lambda a: (TIER_ORDER.index(a.tier), -a.score, -a.tokens))
    for a in top[:15]:
        lines.append(f"| {a.score} | {a.tier} | {a.email} | {a.company or '-'} | {a.diagnosis} | {a.next_step} |")
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.cmd == "demo-data":
        ev = generate(args.people, seed=args.seed)
        save_jsonl(ev, args.out)
        print(f"wrote {len(ev)} events for {args.people} people to {args.out}")
        return 0
    events = posthog.fetch(args.days) if args.posthog else load_jsonl(args.events)
    now = datetime.now(timezone.utc) if args.posthog else \
        (max(e.ts for e in events) + timedelta(hours=1))
    accounts = build_accounts(events, now)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    client = model = None
    if args.llm:
        from blueprints.providers import PROVIDERS, load_env, make_client
        load_env()
        prov = PROVIDERS[args.llm]
        client, model = make_client(prov), prov.cheap_model
    messages = {}
    for a in accounts:
        m = outreach.draft(a)
        if m:
            messages[a.person] = outreach.rewrite(m, client, model) if client else m

    with (out / "accounts.csv").open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["person", "email", "company", "tier", "score", "stage", "active_days", "ok_calls",
                    "tokens_per_day_7d", "top_model", "diagnosis", "next_step"])
        for a in accounts:
            w.writerow([a.person, a.email, a.company, a.tier, a.score, a.stage, a.active_days, a.ok_calls,
                        a.tokens_per_day_7d, a.top_model, a.diagnosis, a.next_step])
    (out / "report.md").write_text(report(accounts, now))
    (out / "outreach.md").write_text("".join(
        f"## {a.email} ({a.tier}, score {a.score})\n\n{messages[a.person]}\n\n"
        for a in accounts if a.person in messages))
    reqs = hubspot.plan(accounts, messages)
    if args.live:
        sent = hubspot.send(reqs)
        print(f"HubSpot: upserted {len(sent)} contacts with notes")
    else:
        hubspot.write_plan(reqs, out / "hubspot_plan.json")
        print(f"HubSpot dry run: {len(reqs)} contact upserts + notes planned in {out / 'hubspot_plan.json'}")
    tiers = Counter(a.tier for a in accounts)
    print(f"{len(accounts)} accounts: " + ", ".join(f"{t} {tiers.get(t, 0)}" for t in TIER_ORDER))
    print(f"report: {out / 'report.md'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
