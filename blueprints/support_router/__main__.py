"""python -m blueprints.support_router {ask,eval,report} ..."""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

from ..providers import PROVIDERS, load_env, make_client
from ..usage import UsageLog, load, report
from .agent import SupportAgent
from .kb import Retriever, load_sections


def grade(answer, expect: list[str]) -> bool:
    """An empty `expect` means the right behaviour is a handoff; otherwise every substring must appear."""
    if not expect:
        return not answer.ok
    return answer.ok and all(e.lower() in answer.text.lower() for e in expect)


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="python -m blueprints.support_router",
                                description="Multi-model support agent over your Markdown docs.")
    sub = p.add_subparsers(dest="cmd", required=True)
    for name, helptext in [("ask", "answer one question"), ("eval", "answer every question in a JSONL file")]:
        sp = sub.add_parser(name, help=helptext)
        sp.add_argument("--provider", choices=sorted(PROVIDERS), default="groq")
        sp.add_argument("--docs", required=True, help="folder of Markdown docs to answer from")
        sp.add_argument("--log", default=None, help="usage log path (default: usage/<timestamp>.jsonl)")
        sp.add_argument("--cheap-model", default=None, help="override the provider's cheap model")
        sp.add_argument("--strong-model", default=None, help="override the provider's strong model")
        sp.add_argument("--exclude", action="append", default=[], metavar="GLOB",
                        help="leave docs matching this glob out of retrieval (repeatable)")
    sub.choices["ask"].add_argument("question")
    sub.choices["eval"].add_argument("questions", help='JSONL: {"question": ..., "expect": [substrings] or [] for handoff}')
    rp = sub.add_parser("report", help="activation and usage report for a usage log")
    rp.add_argument("log")
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.cmd == "report":
        print(json.dumps(report(load(args.log)), indent=2))
        return 0
    load_env()
    prov = PROVIDERS[args.provider]
    if args.cheap_model or args.strong_model:
        from dataclasses import replace
        prov = replace(prov, cheap_model=args.cheap_model or prov.cheap_model,
                       strong_model=args.strong_model or prov.strong_model)
    log_path = args.log or f"usage/{time.strftime('%Y%m%d-%H%M%S')}.jsonl"
    agent = SupportAgent(make_client(prov), prov, Retriever(load_sections(args.docs, tuple(args.exclude))), UsageLog(log_path))
    items = [{"question": args.question}] if args.cmd == "ask" else \
        [json.loads(l) for l in Path(args.questions).read_text().splitlines() if l.strip()]
    passed = graded = 0
    for item in items:
        a = agent.ask(item["question"])
        tag = f"{a.route}->{a.model}" + (" (escalated)" if a.escalated else "") + ("" if a.ok else " HANDOFF")
        verdict = ""
        if "expect" in item:
            graded += 1
            good = grade(a, item["expect"])
            passed += good
            verdict = " PASS" if good else " FAIL"
        print(f"\nQ: {item['question']}\n[{tag}, {a.latency_s}s]{verdict}\n{a.text}")
    if graded:
        print(f"\nscore: {passed}/{graded} graded questions passed")
    print(f"\nusage log: {log_path}\nreport:    python -m blueprints.support_router report {log_path}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
