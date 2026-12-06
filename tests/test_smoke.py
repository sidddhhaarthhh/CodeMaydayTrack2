"""Smoke tests for Phase 1 scaffold."""

from pathlib import Path
import yaml
from fpaudit.cli import build_parser, main


def test_configs_exist_and_parse():
    rules = yaml.safe_load(Path("configs/rules.yaml").read_text(encoding="utf-8"))
    assert "thresholds" in rules
    assert rules["thresholds"]["max_travel_distance_ft"] == 200.0

    diff = yaml.safe_load(Path("configs/difficulty.yaml").read_text(encoding="utf-8"))
    assert "presets" in diff
    assert set(diff["presets"].keys()) == {"easy", "medium", "hard"}


def test_cli_subcommands_parse(tmp_path):
    parser = build_parser()
    for cmd in ["generate", "validate", "build-questions", "evaluate", "report"]:
        ns = parser.parse_args([cmd])
        assert ns.command == cmd
    assert main(["generate", "--num-plans", "2", "--out", str(tmp_path / "gen")]) == 0
