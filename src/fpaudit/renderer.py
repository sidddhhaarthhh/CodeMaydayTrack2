"""Deterministic 2D architectural floorplan renderer with difficulty degradations."""

from __future__ import annotations

import hashlib
import io
import math
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.patches as patches
import matplotlib.pyplot as plt
import numpy as np
from PIL import Image, ImageFilter
from pydantic import BaseModel

from fpaudit.generator import DifficultyPreset
from fpaudit.models import Floorplan
from fpaudit.rules import door_hinge_and_angles


class RenderMeta(BaseModel):
    plan_id: str
    image_path: str
    image_sha256: str
    width_px: int
    height_px: int
    pixels_per_foot: float
    scale_bar_style: str
    scale_bar_ft: float
    expected_scale_bar_px: float
    measured_scale_bar_px: float


def render_floorplan(
    plan: Floorplan,
    out_path: str | Path,
    preset: DifficultyPreset | None = None,
    dpi: int = 120,
) -> RenderMeta:
    """Render a Floorplan to a deterministic PNG with optional visual degradations."""
    if preset is None:
        raw_preset = plan.metadata.get("preset")
        preset = DifficultyPreset(**raw_preset) if raw_preset else DifficultyPreset()

    rng = np.random.default_rng(plan.seed)
    out_file = Path(out_path)
    out_file.parent.mkdir(parents=True, exist_ok=True)

    pad = 4.0
    world_w = plan.width_ft + pad * 2
    world_h = plan.height_ft + pad * 2 + 5.0  # extra bottom space for scale bar

    fig_w = 10.0
    fig_h = max(4.5, fig_w * (world_h / world_w))
    fig, ax = plt.subplots(figsize=(fig_w, fig_h), dpi=dpi)
    fig.patch.set_facecolor("white")
    ax.set_facecolor("white")

    # Exact aspect and limits
    x0, x1 = -pad, plan.width_ft + pad
    y0, y1 = -pad - 4.0, plan.height_ft + pad
    ax.set_xlim(x0, x1)
    ax.set_ylim(y0, y1)
    ax.set_aspect("equal", adjustable="box")
    ax.axis("off")

    base_lw = 2.0
    def lw() -> float:
        if preset.line_weight_jitter <= 0:
            return base_lw
        return float(max(0.8, base_lw + rng.uniform(-preset.line_weight_jitter, preset.line_weight_jitter)))

    # Draw corridors
    for corr in plan.corridors:
        b = corr.bounds
        rect = patches.Rectangle(
            (b.x, b.y),
            b.w,
            b.h,
            linewidth=lw(),
            edgecolor="#1f2937",
            facecolor="#f3f4f6",
            zorder=1,
        )
        ax.add_patch(rect)
        if preset.label_density != "none":
            ax.text(
                b.x + b.w / 2.0,
                b.y + b.h / 2.0,
                corr.id,
                ha="center",
                va="center",
                fontsize=8,
                color="#4b5563",
                fontweight="bold",
                zorder=4,
            )

    # Draw rooms
    for room in plan.rooms:
        b = room.bounds
        rect = patches.Rectangle(
            (b.x, b.y),
            b.w,
            b.h,
            linewidth=lw(),
            edgecolor="#111827",
            facecolor="#ffffff",
            zorder=2,
        )
        ax.add_patch(rect)
        if preset.label_density == "full":
            ax.text(
                b.x + b.w / 2.0,
                b.y + b.h / 2.0,
                f"{room.id}\n({room.label})",
                ha="center",
                va="center",
                fontsize=8,
                color="#111827",
                zorder=5,
            )
        elif preset.label_density == "minimal":
            ax.text(
                b.x + b.w / 2.0,
                b.y + b.h / 2.0,
                room.id,
                ha="center",
                va="center",
                fontsize=8,
                color="#111827",
                zorder=5,
            )

    # Draw distractor furniture
    for furn in plan.furniture:
        b = furn.bounds
        f_rect = patches.Rectangle(
            (b.x, b.y),
            b.w,
            b.h,
            linewidth=0.9,
            edgecolor="#9ca3af",
            facecolor="#e5e7eb",
            linestyle="-",
            zorder=3,
        )
        ax.add_patch(f_rect)

    # Draw doors + swing arcs
    for door in plan.doors:
        hinge, a0, a1 = door_hinge_and_angles(door)
        r = door.width_ft
        color = "#059669" if door.is_exit_door else "#2563eb"

        # Clear wall gap under door
        if door.wall_axis == "horizontal":
            ax.plot(
                [door.position.x - r / 2.0, door.position.x + r / 2.0],
                [door.position.y, door.position.y],
                color="white",
                linewidth=base_lw + 1.5,
                zorder=4,
            )
        else:
            ax.plot(
                [door.position.x, door.position.x],
                [door.position.y - r / 2.0, door.position.y + r / 2.0],
                color="white",
                linewidth=base_lw + 1.5,
                zorder=4,
            )

        # Door leaf (open at 90 degrees -> at end angle a1 or a0 depending on side)
        leaf_ang = math.radians(a1 if door.swing_side == "pos" else a0)
        if door.wall_axis == "horizontal" and door.swing_side == "neg":
            leaf_ang = math.radians(270.0)
        elif door.wall_axis == "vertical" and door.swing_side == "neg":
            leaf_ang = math.radians(180.0)

        ax.plot(
            [hinge.x, hinge.x + r * math.cos(leaf_ang)],
            [hinge.y, hinge.y + r * math.sin(leaf_ang)],
            color=color,
            linewidth=1.8,
            zorder=6,
        )
        arc = patches.Arc(
            (hinge.x, hinge.y),
            width=2 * r,
            height=2 * r,
            angle=0.0,
            theta1=a0,
            theta2=a1,
            color=color,
            linestyle="--",
            linewidth=1.1,
            zorder=6,
        )
        ax.add_patch(arc)

        if preset.label_density != "none":
            ax.text(
                door.position.x,
                door.position.y + (1.2 if door.wall_axis == "vertical" else 0.6),
                door.id,
                fontsize=6.5,
                color=color,
                ha="center",
                va="bottom",
                zorder=7,
            )

    # Draw exits
    for ex in plan.exits:
        ax.scatter([ex.position.x], [ex.position.y], color="#059669", s=45, zorder=8)
        ax.text(
            ex.position.x + 1.2,
            ex.position.y,
            f"EXIT ({ex.id})",
            fontsize=8,
            fontweight="bold",
            color="#059669",
            ha="left",
            va="center",
            zorder=8,
        )

    # Draw scale bar and measure pixel transform
    scale_bar_ft = 0.0
    expected_px = 0.0
    measured_px = 0.0
    fig.canvas.draw()
    p0 = ax.transData.transform((0.0, 0.0))
    p1 = ax.transData.transform((1.0, 0.0))
    px_per_ft = float(abs(p1[0] - p0[0]))

    if preset.scale_bar_style != "none":
        if preset.scale_bar_style == "imperial":
            scale_bar_ft = 20.0
            label_txt = "20 ft"
        else:
            # 5 meters = 16.4042 ft
            scale_bar_ft = 16.4042
            label_txt = "5 m (16.4 ft)"

        sb_x = 0.0
        sb_y = -pad - 1.5
        ax.plot([sb_x, sb_x + scale_bar_ft], [sb_y, sb_y], color="#111827", linewidth=2.5, zorder=9)
        ax.plot([sb_x, sb_x], [sb_y - 0.5, sb_y + 0.5], color="#111827", linewidth=2.0, zorder=9)
        ax.plot(
            [sb_x + scale_bar_ft, sb_x + scale_bar_ft],
            [sb_y - 0.5, sb_y + 0.5],
            color="#111827",
            linewidth=2.0,
            zorder=9,
        )
        ax.text(
            sb_x + scale_bar_ft / 2.0,
            sb_y - 1.0,
            label_txt,
            ha="center",
            va="top",
            fontsize=8,
            color="#111827",
            zorder=9,
        )

        fig.canvas.draw()
        sp0 = ax.transData.transform((sb_x, sb_y))
        sp1 = ax.transData.transform((sb_x + scale_bar_ft, sb_y))
        measured_px = float(abs(sp1[0] - sp0[0]))
        expected_px = float(scale_bar_ft * px_per_ft)

    # Title / plan id header
    ax.text(
        0.0,
        plan.height_ft + pad - 1.2,
        f"Plan: {plan.plan_id} | Difficulty: {plan.difficulty}",
        fontsize=8.5,
        color="#374151",
        ha="left",
        va="top",
    )

    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=dpi, facecolor="white")
    plt.close(fig)
    buf.seek(0)

    img = Image.open(buf).convert("RGB")

    # Apply visual degradations deterministically
    if preset.rotation_deg != 0.0:
        img = img.rotate(preset.rotation_deg, expand=True, fillcolor=(255, 255, 255))

    if preset.blur_radius > 0.0:
        img = img.filter(ImageFilter.GaussianBlur(radius=preset.blur_radius))

    if preset.scan_noise_std > 0.0:
        arr = np.asarray(img, dtype=np.float32)
        noise = rng.normal(0.0, preset.scan_noise_std, size=arr.shape)
        arr = np.clip(arr + noise, 0, 255).astype(np.uint8)
        img = Image.fromarray(arr)

    img.save(out_file, format="PNG")
    sha256 = hashlib.sha256(out_file.read_bytes()).hexdigest()

    return RenderMeta(
        plan_id=plan.plan_id,
        image_path=str(out_file.as_posix()),
        image_sha256=sha256,
        width_px=img.width,
        height_px=img.height,
        pixels_per_foot=round(px_per_ft, 4),
        scale_bar_style=preset.scale_bar_style,
        scale_bar_ft=round(scale_bar_ft, 4),
        expected_scale_bar_px=round(expected_px, 2),
        measured_scale_bar_px=round(measured_px, 2),
    )
