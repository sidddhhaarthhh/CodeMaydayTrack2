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
    assert report.negative_controls_passed is True
    assert (val_dir / "summary.md").exists()
    assert (val_dir / "failures.log").exists()
    assert "## Negative Controls" in (val_dir / "summary.md").read_text(encoding="utf-8")


def test_negative_controls_all_rejected(tmp_path):
    """Take 4 valid plans, deliberately corrupt each, run validate_dataset, and assert each is rejected."""
    import copy
    import json
    from fpaudit.generator import DifficultyPreset, generate_clean_floorplan
    from fpaudit.models import Door, Point2D, Rect2D, ViolationType

    rules = RuleConfig.from_yaml("configs/rules.yaml")
    preset = DifficultyPreset()

    p1_valid = generate_clean_floorplan("neg_01_door_swing", seed=901, difficulty="easy", preset=preset)
    p2_valid = generate_clean_floorplan("neg_02_corridor_width", seed=902, difficulty="easy", preset=preset)
    p3_valid = generate_clean_floorplan("neg_03_remove_second_exit", seed=903, difficulty="easy", preset=preset)
    p3_valid.rooms[0].requires_two_exits = True
    p3_valid.doors.append(
        Door(
            id="D_R1_2",
            position=Point2D(x=p3_valid.rooms[0].bounds.x + p3_valid.rooms[0].bounds.w * 0.75, y=p3_valid.rooms[0].bounds.y),
            width_ft=3.0,
            wall_axis="horizontal",
            swing_side="pos",
            from_id=p3_valid.rooms[0].id,
            to_id="C1",
        )
    )
    p4_valid = generate_clean_floorplan("neg_04_travel_distance", seed=904, difficulty="easy", preset=preset)

    corrupted_pairs = [
        (p1_valid, copy.deepcopy(p1_valid), ViolationType.DOOR_SWING_OBSTRUCTION),
        (p2_valid, copy.deepcopy(p2_valid), ViolationType.CLEARANCE_WIDTH),
        (p3_valid, copy.deepcopy(p3_valid), ViolationType.DEAD_END),
        (p4_valid, copy.deepcopy(p4_valid), ViolationType.TRAVEL_DISTANCE),
    ]

    # 1. Flip exit door swing
    ex_door1 = next(d for d in corrupted_pairs[0][1].doors if d.is_exit_door)
    ex_door1.swing_side = "neg" if ex_door1.egress_direction == "pos" else "pos"

    # 2. Shorten corridor below width minimum
    b2 = corrupted_pairs[1][1].corridors[0].bounds
    corrupted_pairs[1][1].corridors[0].bounds = Rect2D(x=b2.x, y=b2.y, w=b2.w, h=2.0)

    # 3. Remove second exit
    corrupted_pairs[2][1].doors = [d for d in corrupted_pairs[2][1].doors if d.id != "D_R1_2"]

    # 4. Move door so travel distance exceeds limit
    c4 = corrupted_pairs[3][1].corridors[0]
    far_x = c4.bounds.x + rules.max_travel_distance_ft + 40.0
    c4.bounds = Rect2D(x=c4.bounds.x, y=c4.bounds.y, w=far_x - c4.bounds.x, h=c4.bounds.h)
    ex_door4 = next(d for d in corrupted_pairs[3][1].doors if d.is_exit_door)
    ex_door4.position = Point2D(x=far_x, y=ex_door4.position.y)
    corrupted_pairs[3][1].exits[0].position = ex_door4.position

    ds_dir = tmp_path / "neg_ds"
    (ds_dir / "plans").mkdir(parents=True)
    (ds_dir / "truth").mkdir(parents=True)
    (ds_dir / "images").mkdir(parents=True)

    records = []
    for valid_p, corrupt_p, _ in corrupted_pairs:
        pp = ds_dir / "plans" / f"{corrupt_p.plan_id}.json"
        tp = ds_dir / "truth" / f"{corrupt_p.plan_id}.json"
        ip = ds_dir / "images" / f"{corrupt_p.plan_id}.png"
        pp.write_text(corrupt_p.model_dump_json(indent=2), encoding="utf-8")
        # Keep the valid plan's stored ground truth so validator detects the corruption
        tp.write_text(audit_floorplan(valid_p, rules).model_dump_json(indent=2), encoding="utf-8")
        rm = render_floorplan(corrupt_p, ip)
        records.append(
            PlanRecord(
                plan_id=corrupt_p.plan_id,
                difficulty=corrupt_p.difficulty,
                paired_with=None,
                plan_path=str(pp),
                truth_path=str(tp),
                render_meta=rm,
            ).model_dump()
        )

    (ds_dir / "manifest.json").write_text(json.dumps(records, indent=2), encoding="utf-8")
    val_dir = tmp_path / "neg_val"
    report = validate_dataset(ds_dir, "configs/rules.yaml", val_dir)

    assert report.total_plans == 4
    assert report.accepted == 0
    assert report.rejected == 4

    log_text = (val_dir / "failures.log").read_text(encoding="utf-8")
    for _, corrupt_p, expected_vt in corrupted_pairs:
        matching_lines = [ln for ln in log_text.splitlines() if ln.startswith(f"{corrupt_p.plan_id}:")]
        assert len(matching_lines) == 1, f"Missing rejection line for {corrupt_p.plan_id}"
        assert expected_vt.value in matching_lines[0], (
            f"Expected {expected_vt.value} in rejection for {corrupt_p.plan_id}: {matching_lines[0]}"
        )
