"""Validation gates for generated floorplans, ground truth, and renders."""

from __future__ import annotations

import copy
import json
import tempfile
from collections import Counter
from pathlib import Path

from pydantic import BaseModel

from fpaudit.generator import DifficultyPreset, generate_clean_floorplan, inject_violations
from fpaudit.models import AuditResult, Floorplan, Rect2D, ViolationType
from fpaudit.renderer import RenderMeta, render_floorplan
from fpaudit.rules import RuleConfig, audit_floorplan


class PlanRecord(BaseModel):
    plan_id: str
    difficulty: str
    paired_with: str | None
    plan_path: str
    truth_path: str
    render_meta: RenderMeta


class ValidationReport(BaseModel):
    total_plans: int
    accepted: int
    rejected: int
    rejection_reasons: dict[str, int]
    determinism_passed: bool
    mutation_check_passed: bool


def run_mutation_check(rules: RuleConfig) -> bool:
    """Deliberately perturb a clean plan and verify the rule engine catches every mutation."""
    preset = DifficultyPreset()
    clean = generate_clean_floorplan("mut_clean", seed=777, difficulty="easy", preset=preset)
    if not audit_floorplan(clean, rules).compliant:
        return False

    # Mutate 1: narrow corridor below threshold
    m_corr = copy.deepcopy(clean)
    b = m_corr.corridors[0].bounds
    m_corr.corridors[0].bounds = Rect2D(x=b.x, y=b.y, w=b.w, h=2.0)  # 24 in < 44 in
    r1 = audit_floorplan(m_corr, rules)
    if ViolationType.CLEARANCE_WIDTH not in {v.type for v in r1.violations}:
        return False

    # Mutate 2: flip exit door inward
    m_door = inject_violations(clean, [ViolationType.DOOR_SWING_OBSTRUCTION], seed=777, rules=rules)
    r2 = audit_floorplan(m_door, rules)
    if ViolationType.DOOR_SWING_OBSTRUCTION not in {v.type for v in r2.violations}:
        return False

    # Mutate 3: excessive travel distance
    m_trav = inject_violations(clean, [ViolationType.TRAVEL_DISTANCE], seed=777, rules=rules)
    r3 = audit_floorplan(m_trav, rules)
    if ViolationType.TRAVEL_DISTANCE not in {v.type for v in r3.violations}:
        return False

    # Mutate 4: dead-end corridor
    m_de = inject_violations(clean, [ViolationType.DEAD_END], seed=777, rules=rules)
    r4 = audit_floorplan(m_de, rules)
    if ViolationType.DEAD_END not in {v.type for v in r4.violations}:
        return False

    return True


def validate_dataset(
    in_dir: str | Path,
    rules_path: str | Path,
    out_dir: str | Path,
) -> ValidationReport:
    """Run all validation gates on a generated dataset and write logs to out_dir."""
    in_path = Path(in_dir)
    out_path = Path(out_dir)
    out_path.mkdir(parents=True, exist_ok=True)

    rules = RuleConfig.from_yaml(rules_path)
    manifest_raw = json.loads((in_path / "manifest.json").read_text(encoding="utf-8"))
    records = [PlanRecord(**item) for item in manifest_raw]

    plans_by_id: dict[str, Floorplan] = {}
    truth_by_id: dict[str, AuditResult] = {}
    for rec in records:
        plans_by_id[rec.plan_id] = Floorplan.model_validate_json(
            Path(rec.plan_path).read_text(encoding="utf-8")
        )
        truth_by_id[rec.plan_id] = AuditResult.model_validate_json(
            Path(rec.truth_path).read_text(encoding="utf-8")
        )

    failures: list[str] = []
    reason_counts: Counter[str] = Counter()
    accepted_records: list[PlanRecord] = []

    for rec in records:
        plan = plans_by_id[rec.plan_id]
        truth = truth_by_id[rec.plan_id]
        reasons: list[str] = []

        # Gate 1: Re-run rule engine and verify stored ground truth matches
        recomputed = audit_floorplan(plan, rules)
        if recomputed.model_dump() != truth.model_dump():
            reasons.append("truth_mismatch")

        # Gate 2: Injection agreement
        intended = set(plan.intended_violations)
        detected = {v.type for v in recomputed.violations}
        if intended != detected:
            reasons.append(f"injection_mismatch(intended={sorted(x.value for x in intended)},detected={sorted(x.value for x in detected)})")

        # Gate 3: Paired-plan fixed twin check
        if plan.paired_with and plan.paired_with in truth_by_id:
            twin = plans_by_id[plan.paired_with]
            twin_truth = truth_by_id[plan.paired_with]
            if not twin.intended_violations and not twin_truth.compliant:
                reasons.append("paired_fixed_twin_not_compliant")

        # Gate 4: Render scale-bar sanity
        rm = rec.render_meta
        if rm.scale_bar_style != "none":
            if abs(rm.measured_scale_bar_px - rm.expected_scale_bar_px) > 2.0:
                reasons.append("scale_bar_tolerance_exceeded")

        if reasons:
            for r in reasons:
                reason_counts[r.split("(")[0]] += 1
            failures.append(f"{rec.plan_id}: {', '.join(reasons)}")
        else:
            accepted_records.append(rec)

    # Gate 5: Determinism check on first plan
    determinism_passed = False
    if records:
        first_rec = records[0]
        first_plan = plans_by_id[first_rec.plan_id]
        with tempfile.TemporaryDirectory() as tmp:
            tmp_png = Path(tmp) / "det.png"
            det_meta = render_floorplan(first_plan, tmp_png)
            det_truth = audit_floorplan(first_plan, rules)
            determinism_passed = (
                det_meta.image_sha256 == first_rec.render_meta.image_sha256
                and det_truth.model_dump_json(indent=2)
                == truth_by_id[first_rec.plan_id].model_dump_json(indent=2)
            )

    # Gate 6: Mutation test
    mutation_passed = run_mutation_check(rules)

    # Write failures.log
    failures_file = out_path / "failures.log"
    if failures:
        failures_file.write_text("\n".join(failures) + "\n", encoding="utf-8")
    else:
        failures_file.write_text("# 0 validation failures recorded.\n", encoding="utf-8")

    # Write validated_manifest.json
    (in_path / "validated_manifest.json").write_text(
        json.dumps([r.model_dump() for r in accepted_records], indent=2),
        encoding="utf-8",
    )

    # Write summary.md
    summary_lines = [
        "# Validation Summary",
        "",
        "| Metric | Value |",
        "| --- | --- |",
        f"| Plans generated | {len(records)} |",
        f"| Plans accepted | {len(accepted_records)} |",
        f"| Plans rejected | {len(records) - len(accepted_records)} |",
        f"| Determinism check (JSON + PNG SHA-256) | {'PASS' if determinism_passed else 'FAIL'} |",
        f"| Mutation check (rule sensitivity) | {'PASS' if mutation_passed else 'FAIL'} |",
        "",
        "## Rejection Reasons",
        "",
    ]
    if reason_counts:
        summary_lines.append("| Reason | Count |")
        summary_lines.append("| --- | --- |")
        for k, v in sorted(reason_counts.items()):
            summary_lines.append(f"| `{k}` | {v} |")
    else:
        summary_lines.append("No rejections — 100% of generated plans passed all validation gates.")

    (out_path / "summary.md").write_text("\n".join(summary_lines) + "\n", encoding="utf-8")

    return ValidationReport(
        total_plans=len(records),
        accepted=len(accepted_records),
        rejected=len(records) - len(accepted_records),
        rejection_reasons=dict(reason_counts),
        determinism_passed=determinism_passed,
        mutation_check_passed=mutation_passed,
    )
