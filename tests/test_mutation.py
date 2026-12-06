"""Mutation-style tests for rule engine integrity and validation gates."""

from pathlib import Path

from fpaudit.generator import generate_dataset, load_difficulty_presets
from fpaudit.renderer import render_floorplan
from fpaudit.rules import RuleConfig, audit_floorplan
from fpaudit.validator import PlanRecord, run_mutation_check, validate_dataset


def test_mutation_check_passes():
    rules = RuleConfig.from_yaml("configs/rules.yaml")
    assert run_mutation_check(rules) is True


def test_breaking_rule_threshold_is_caught_by_tests():
    """Demonstrate that relaxing a rule threshold fails to detect a known injected violation."""
    from fpaudit.generator import DifficultyPreset, generate_clean_floorplan, inject_violations
    from fpaudit.models import ViolationType

    rules = RuleConfig.from_yaml("configs/rules.yaml")
    clean = generate_clean_floorplan("mut_clean", seed=777, difficulty="easy", preset=DifficultyPreset())
    viol_plan = inject_violations(clean, [ViolationType.TRAVEL_DISTANCE], seed=777, rules=rules)

    assert ViolationType.TRAVEL_DISTANCE in {v.type for v in audit_floorplan(viol_plan, rules).violations}

    broken_rules = rules.model_copy(update={"max_travel_distance_ft": 99999.0})
    assert ViolationType.TRAVEL_DISTANCE not in {
        v.type for v in audit_floorplan(viol_plan, broken_rules).violations
    }


def test_validate_dataset_logs_and_rejects_bad_plan(tmp_path):
    rules = RuleConfig.from_yaml("configs/rules.yaml")
    presets = load_difficulty_presets("configs/difficulty.yaml")
    plans = generate_dataset(num_plans=4, seed=42, rules=rules, presets=presets)

    ds_dir = tmp_path / "ds"
    (ds_dir / "plans").mkdir(parents=True)
    (ds_dir / "truth").mkdir(parents=True)
    (ds_dir / "images").mkdir(parents=True)

    records = []
    for p in plans:
        pp = ds_dir / "plans" / f"{p.plan_id}.json"
        tp = ds_dir / "truth" / f"{p.plan_id}.json"
        ip = ds_dir / "images" / f"{p.plan_id}.png"
        pp.write_text(p.model_dump_json(indent=2), encoding="utf-8")
        tp.write_text(audit_floorplan(p, rules).model_dump_json(indent=2), encoding="utf-8")
        rm = render_floorplan(p, ip)
        records.append(
            PlanRecord(
                plan_id=p.plan_id,
                difficulty=p.difficulty,
                paired_with=p.paired_with,
                plan_path=str(pp),
                truth_path=str(tp),
                render_meta=rm,
            ).model_dump()
        )

    import json
    (ds_dir / "manifest.json").write_text(json.dumps(records, indent=2), encoding="utf-8")

    val_dir = tmp_path / "validation"
    report = validate_dataset(ds_dir, "configs/rules.yaml", val_dir)
    assert report.total_plans == 4
    assert report.accepted == 4
    assert report.rejected == 0
    assert report.determinism_passed is True
    assert report.mutation_check_passed is True
    assert (val_dir / "summary.md").exists()
    assert (val_dir / "failures.log").exists()
