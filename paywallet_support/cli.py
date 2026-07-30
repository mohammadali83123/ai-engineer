"""Command-line entry point.

Two modes:
  - one-off:   python -m paywallet_support.cli --customer cust_001 --question "how do I freeze my card?"
  - batch:     python -m paywallet_support.cli --file materials/questions.txt

Batch mode prints the route taken alongside each reply so the decisions are
visible at a glance — that transparency is the point of the exercise.
"""

from __future__ import annotations

import argparse
from pathlib import Path

from .engine import SupportEngine
from .llm import build_composer


def _print_reply(engine: SupportEngine, customer_id: str, question: str, show_route: bool) -> None:
    reply = engine.answer(customer_id, question)
    print(f"\n[{customer_id}] Q: {question}")
    if show_route:
        print(f"    route: {reply.decision.route.value}  —  {reply.decision.reason}")
        if reply.decision.handoff_note:
            print(f"    handoff: {reply.decision.handoff_note}")
    print(f"    A: {reply.text}")


def _run_file(engine: SupportEngine, path: Path, show_route: bool) -> None:
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if "|" not in line:
            print(f"skipping malformed line: {line!r}")
            continue
        customer_id, question = (part.strip() for part in line.split("|", 1))
        _print_reply(engine, customer_id, question, show_route)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="PayWallet grounded support answerer")
    parser.add_argument("--customer", help="customer id for a one-off question")
    parser.add_argument("--question", help="a single question to answer")
    parser.add_argument("--file", help="path to a questions file (customerId | question per line)")
    parser.add_argument("--no-route", action="store_true", help="hide the route/decision trace")
    parser.add_argument(
        "--llm",
        action="store_true",
        help="use Claude to phrase replies (needs `pip install anthropic` + ANTHROPIC_API_KEY); "
        "default is the deterministic stub",
    )
    args = parser.parse_args(argv)

    engine = SupportEngine.default(composer=build_composer(args.llm))
    show_route = not args.no_route

    if args.file:
        _run_file(engine, Path(args.file), show_route)
    elif args.customer and args.question:
        _print_reply(engine, args.customer, args.question, show_route)
    else:
        parser.error("provide either --file, or both --customer and --question")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
