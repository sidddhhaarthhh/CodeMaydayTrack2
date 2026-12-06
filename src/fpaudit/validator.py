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


class NegativeControlResult(BaseModel):
    plan_id: str
    corruption: str
    expected_violation: ViolationType
    rejected: bool
    reasons: list[str]


class ValidationReport(BaseModel):
    total_plans: int
    accepted: int
    rejected: int
    rejection_reasons: dict[str, int]
    determinism_passed: bool
    mutation_check_passed: bool
    negative_controls_passed: bool = False
    negative_controls: list[NegativeControlResult] = []


def _check_plan_gates(
    rec: PlanRecord,
    plan: Floorplan,
    truth: AuditResult,
    plans_by_id: dict[str, Floorplan],
    truth_by_id: dict[str, AuditResult],
    rules: RuleConfig,
) -> list[str]:
    """Run per-plan validation gates and return a list of rejection reasons."""
    reasons: list[str] = []

    # Gate 1: Re-run rule engine and verify stored ground truth matches
    recomputed = audit_floorplan(plan, rules)
    if recomputed.model_dump() != truth.model_dump():
        reasons.append("truth_mismatch")

    # Gate 2: Injection agreement
    intended = set(plan.intended_violations)
    detected = {v.type for v in recomputed.violations}
    if intended != detected:
        reasons.append(
            f"injection_mismatch(intended={sorted(x.value for x in intended)},"
            f"detected={sorted(x.value for x in detected)})"
        )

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

    return reasons


def run_negative_controls(rules: RuleConfig) -> list[NegativeControlResult]:
    """Take 4 valid plans, deliberately corrupt each, and verify the validator rejects all 4."""
    from fpaudit.models import Door, Point2D

    preset = DifficultyPreset()
    results: list[NegativeControlResult] = []

    def eval_corrupted(
        plan_id: str,
        corruption: str,
        expected_vtype: ViolationType,
        valid_plan: Floorplan,
        corrupt_plan: Floorplan,
    ) -> NegativeControlResult:
        valid_truth = audit_floorplan(valid_plan, rules)
        dummy_meta = RenderMeta(
            plan_id=plan_id,
            image_path=f"{plan_id}.png",
            image_sha256="0" * 64,
            width_px=100,
            height_px=100,
            pixels_per_foot=10.0,
            scale_bar_style="none",
            scale_bar_ft=0.0,
            expected_scale_bar_px=0.0,
            measured_scale_bar_px=0.0,
        )
        rec = PlanRecord(
            plan_id=plan_id,
            difficulty=corrupt_plan.difficulty,
            paired_with=None,
            plan_path="",
            truth_path="",
            render_meta=dummy_meta,
        )
        reasons = _check_plan_gates(
            rec=rec,
            plan=corrupt_plan,
            truth=valid_truth,
            plans_by_id={plan_id: corrupt_plan},
            truth_by_id={plan_id: valid_truth},
            rules=rules,
        )
        has_expected = any(expected_vtype.value in r for r in reasons)
        return NegativeControlResult(
            plan_id=plan_id,
            corruption=corruption,
            expected_violation=expected_vtype,
            rejected=bool(reasons) and has_expected,
            reasons=reasons,
        )

    # 1. Flip an exit door swing
    p1_valid = generate_clean_floorplan("neg_01_door_swing", seed=901, difficulty="easy", preset=preset)
    p1_bad = copy.deepcopy(p1_valid)
    ex_door = next(d for d in p1_bad.doors if d.is_exit_door)
    ex_door.swing_side = "neg" if ex_door.egress_direction == "pos" else "pos"
    results.append(
        eval_corrupted(
            "neg_01_door_swing",
            "Flipped exit door D_EX1 swing inward against egress",
            ViolationType.DOOR_SWING_OBSTRUCTION,
            p1_valid,
            p1_bad,
        )
    )

    # 2. Narrow a corridor below the width minimum
    p2_valid = generate_clean_floorplan("neg_02_corridor_width", seed=902, difficulty="easy", preset=preset)
    p2_bad = copy.deepcopy(p2_valid)
    b = p2_bad.corridors[0].bounds
    p2_bad.corridors[0].bounds = Rect2D(x=b.x, y=b.y, w=b.w, h=2.0)  # 24 in < 44 in
    results.append(
        eval_corrupted(
            "neg_02_corridor_width",
            "Shortened corridor C1 clear width to 24 in (< 44 in)",
            ViolationType.CLEARANCE_WIDTH,
            p2_valid,
            p2_bad,
        )
    )

    # 3. Remove a second exit from a room requiring two exits
    p3_valid = generate_clean_floorplan("neg_03_remove_second_exit", seed=903, difficulty="easy", preset=preset)
    r1 = p3_valid.rooms[0]
    r1.requires_two_exits = True
    p3_valid.doors.append(
        Door(
            id="D_R1_2",
            position=Point2D(x=r1.bounds.x + r1.bounds.w * 0.75, y=r1.bounds.y),
            width_ft=3.0,
            wall_axis="horizontal",
            swing_side="pos",
            from_id=r1.id,
            to_id="C1",
        )
    )
    p3_bad = copy.deepcopy(p3_valid)
    p3_bad.doors = [d for d in p3_bad.doors if d.id != "D_R1_2"]
    results.append(
        eval_corrupted(
            "neg_03_remove_second_exit",
            "Removed second exit door D_R1_2 from Room R1 (requires_two_exits=True)",
            ViolationType.DEAD_END,
            p3_valid,
            p3_bad,
        )
    )

    # 4. Move exit door so travel distance exceeds limit
    p4_valid = generate_clean_floorplan("neg_04_travel_distance", seed=904, difficulty="easy", preset=preset)
    p4_bad = copy.deepcopy(p4_valid)
    c1 = p4_bad.corridors[0]
    far_x = c1.bounds.x + rules.max_travel_distance_ft + 40.0
    c1.bounds = Rect2D(x=c1.bounds.x, y=c1.bounds.y, w=far_x - c1.bounds.x, h=c1.bounds.h)
    ex_door4 = next(d for d in p4_bad.doors if d.id == "D_EX1")
    ex_door4.position = Point2D(x=far_x, y=ex_door4.position.y)
    p4_bad.exits[0].position = ex_door4.position
    results.append(
        eval_corrupted(
            "neg_04_travel_distance",
            "Moved exit door D_EX1 past max_travel_distance_ft (200 ft)",
            ViolationType.TRAVEL_DISTANCE,
            p4_valid,
            p4_bad,
        )
    )

    return results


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
        reasons = _check_plan_gates(rec, plan, truth, plans_by_id, truth_by_id, rules)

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

    # Gate 7: Negative controls (4 deliberately corrupted valid plans)
    neg_controls = run_negative_controls(rules)
    neg_passed = len(neg_controls) == 4 and all(nc.rejected for nc in neg_controls)

    # Write failures.log (normal-run rejections + negative-control rejections)
    log_lines: list[str] = []
    if failures:
        log_lines.append("# Normal-run validation failures:")
        log_lines.extend(failures)
    else:
        log_lines.append("# Normal-run validation failures: 0")
    log_lines.append("")
    log_lines.append("# Negative-control rejections (4 deliberately corrupted valid plans):")
    for nc in neg_controls:
        status = "REJECTED" if nc.rejected else "UNEXPECTED_ACCEPT"
        log_lines.append(f"[{status}] {nc.plan_id} ({nc.corruption}): {', '.join(nc.reasons)}")

    failures_file = out_path / "failures.log"
    failures_file.write_text("\n".join(log_lines) + "\n", encoding="utf-8")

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
        f"| Negative controls (4/4 corrupted plans rejected) | {'PASS' if neg_passed else 'FAIL'} |",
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
        summary_lines.append("No rejections in normal generation — 100% of generated plans passed all validation gates.")

    summary_lines.extend(
        [
            "",
            "## Negative Controls",
            "",
            "Each negative control starts from a valid compliant plan, applies a deliberate corruption without updating stored ground truth or intended violations, and verifies that the validator rejects it:",
            "",
            "| Plan ID | Corruption | Expected Violation | Status | Rejection Reasons |",
            "| --- | --- | --- | --- | --- |",
        ]
    )
    for nc in neg_controls:
        status = "REJECTED" if nc.rejected else "FAIL"
        summary_lines.append(
            f"| `{nc.plan_id}` | {nc.corruption} | `{nc.expected_violation.value}` | {status} | `{', '.join(nc.reasons)}` |"
        )

    (out_path / "summary.md").write_text("\n".join(summary_lines) + "\n", encoding="utf-8")

    return ValidationReport(
        total_plans=len(records),
        accepted=len(accepted_records),
        rejected=len(records) - len(accepted_records),
        rejection_reasons=dict(reason_counts),
        determinism_passed=determinism_passed,
        mutation_check_passed=mutation_passed,
        negative_controls_passed=neg_passed,
        negative_controls=neg_controls,
    )
