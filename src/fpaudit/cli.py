"""CLI entrypoint for floorplan-egress-auditor."""

from __future__ import annotations

import argparse
import sys
from typing import Sequence


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="fpaudit",
        description="Procedural 2D floorplan fire-egress & accessibility benchmark.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_gen = sub.add_parser("generate", help="Generate procedural floorplans and ground truth.")
    p_gen.add_argument("--num-plans", type=int, default=20)
    p_gen.add_argument("--seed", type=int, default=42)
    p_gen.add_argument("--rules", default="configs/rules.yaml")
    p_gen.add_argument("--difficulty", default="configs/difficulty.yaml")
    p_gen.add_argument("--out", default="outputs/demo")

    p_val = sub.add_parser("validate", help="Run validation gates on generated plans.")
    p_val.add_argument("--in", dest="in_dir", default="outputs/demo")
    p_val.add_argument("--rules", default="configs/rules.yaml")
    p_val.add_argument("--out", default="validation")

    p_q = sub.add_parser("build-questions", help="Build visual QA tasks from validated plans.")
    p_q.add_argument("--in", dest="in_dir", default="outputs/demo")
    p_q.add_argument("--out", default="outputs/demo/questions.json")

    p_eval = sub.add_parser("evaluate", help="Evaluate model adapters on visual QA tasks.")
    p_eval.add_argument("--questions", default="outputs/demo/questions.json")
    p_eval.add_argument("--adapters", default="mock,random,majority")
    p_eval.add_argument("--seed", type=int, default=42)
    p_eval.add_argument("--out", default="outputs/demo/results.json")

    p_rep = sub.add_parser("report", help="Generate findings markdown and static HTML dashboard.")
    p_rep.add_argument("--results", default="outputs/demo/results.json")
    p_rep.add_argument("--findings", default="docs/FINDINGS.md")
    p_rep.add_argument("--dashboard", default="outputs/demo/dashboard.html")

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    print(f"fpaudit: '{args.command}' is scaffolded and ready for implementation.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
