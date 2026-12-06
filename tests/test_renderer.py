"""Tests for deterministic rendering, degradations, and scale-bar sanity."""

from fpaudit.generator import generate_clean_floorplan, load_difficulty_presets
from fpaudit.renderer import render_floorplan


def test_renderer_determinism_and_scale_bar_sanity(tmp_path):
    presets = load_difficulty_presets("configs/difficulty.yaml")
    for diff in ("easy", "medium", "hard"):
        preset = presets[diff]
        plan = generate_clean_floorplan(f"test_{diff}", seed=123, difficulty=diff, preset=preset)  # type: ignore[arg-type]
        p1 = tmp_path / f"{diff}_1.png"
        p2 = tmp_path / f"{diff}_2.png"

        m1 = render_floorplan(plan, p1, preset=preset)
        m2 = render_floorplan(plan, p2, preset=preset)

        assert p1.exists() and p1.stat().st_size > 1000
        assert m1.image_sha256 == m2.image_sha256
        if preset.scale_bar_style != "none":
            assert abs(m1.measured_scale_bar_px - m1.expected_scale_bar_px) <= 1.0
