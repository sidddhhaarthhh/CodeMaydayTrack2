"""Tests for procedural generator, violation injector, and paired plans."""

from fpaudit.generator import generate_dataset, load_difficulty_presets
from fpaudit.rules import RuleConfig, audit_floorplan


def test_generated_pairs_match_intended_and_fixed_passes():
    rules = RuleConfig.from_yaml("configs/rules.yaml")
    presets = load_difficulty_presets("configs/difficulty.yaml")
    plans = generate_dataset(num_plans=12, seed=42, rules=rules, presets=presets)
    assert len(plans) == 12

    for i in range(0, len(plans), 2):
        viol = plans[i]
        fixed = plans[i + 1]

        res_fixed = audit_floorplan(fixed, rules)
        assert res_fixed.compliant is True, f"Fixed plan {fixed.plan_id} failed: {res_fixed.violations}"

        res_viol = audit_floorplan(viol, rules)
        detected_types = {v.type for v in res_viol.violations}
        intended_types = set(viol.intended_violations)
        assert detected_types == intended_types, (
            f"Mismatch on {viol.plan_id}: detected={detected_types}, intended={intended_types}"
        )


def test_generator_determinism():
    rules = RuleConfig.from_yaml("configs/rules.yaml")
    presets = load_difficulty_presets("configs/difficulty.yaml")
    p1 = generate_dataset(num_plans=6, seed=99, rules=rules, presets=presets)
    p2 = generate_dataset(num_plans=6, seed=99, rules=rules, presets=presets)
    assert [p.model_dump_json() for p in p1] == [p.model_dump_json() for p in p2]
