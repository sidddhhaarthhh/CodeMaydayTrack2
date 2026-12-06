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

    if args.command == "generate":
        import json
        from pathlib import Path
        from fpaudit.generator import generate_dataset, load_difficulty_presets
        from fpaudit.renderer import render_floorplan
        from fpaudit.rules import RuleConfig, audit_floorplan
        from fpaudit.validator import PlanRecord

        out_dir = Path(args.out)
        (out_dir / "plans").mkdir(parents=True, exist_ok=True)
        (out_dir / "truth").mkdir(parents=True, exist_ok=True)
        (out_dir / "images").mkdir(parents=True, exist_ok=True)

        rules = RuleConfig.from_yaml(args.rules)
        presets = load_difficulty_presets(args.difficulty)
        plans = generate_dataset(args.num_plans, args.seed, rules, presets)

        manifest = []
        for p in plans:
            pp = out_dir / "plans" / f"{p.plan_id}.json"
            tp = out_dir / "truth" / f"{p.plan_id}.json"
            ip = out_dir / "images" / f"{p.plan_id}.png"
            pp.write_text(p.model_dump_json(indent=2), encoding="utf-8")
            truth = audit_floorplan(p, rules)
            tp.write_text(truth.model_dump_json(indent=2), encoding="utf-8")
            rm = render_floorplan(p, ip)
            manifest.append(
                PlanRecord(
                    plan_id=p.plan_id,
                    difficulty=p.difficulty,
                    paired_with=p.paired_with,
                    plan_path=str(pp.as_posix()),
                    truth_path=str(tp.as_posix()),
                    render_meta=rm,
                ).model_dump()
            )
        (out_dir / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
        print(f"Generated {len(plans)} floorplans in {out_dir}")
        return 0

    if args.command == "validate":
        from fpaudit.validator import validate_dataset

        rep = validate_dataset(args.in_dir, args.rules, args.out)
        print(
            f"Validated {rep.total_plans} plans: {rep.accepted} accepted, "
            f"{rep.rejected} rejected | determinism={rep.determinism_passed} | "
            f"mutation={rep.mutation_check_passed} | negative_controls={rep.negative_controls_passed}"
        )
        return (
            0
            if rep.accepted > 0
            and rep.determinism_passed
            and rep.mutation_check_passed
            and rep.negative_controls_passed
            else 1
        )

    if args.command == "build-questions":
        from fpaudit.questions import build_questions

        qs = build_questions(args.in_dir, args.out)
        print(f"Built {len(qs)} visual QA tasks -> {args.out}")
        return 0

    if args.command == "evaluate":
        from fpaudit.evaluator import evaluate_adapters

        names = [a.strip() for a in args.adapters.split(",") if a.strip()]
        res = evaluate_adapters(args.questions, names, seed=args.seed, out_path=args.out)
        print(f"Evaluated {len(names)} adapters on {res['num_questions']} questions -> {args.out}")
        return 0

    if args.command == "report":
        from fpaudit.reporter import write_reports

        write_reports(args.results, args.findings, args.dashboard)
        print(f"Wrote findings -> {args.findings} and dashboard -> {args.dashboard}")
        return 0

    return 1


if __name__ == "__main__":
    sys.exit(main())
