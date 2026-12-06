"""Procedural 2D floorplan generator and parametric violation injector."""

from __future__ import annotations

import copy
import random
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel

from fpaudit.models import (
    Corridor,
    Door,
    Exit,
    Floorplan,
    Furniture,
    Point2D,
    Rect2D,
    Room,
    ViolationType,
)
from fpaudit.rules import RuleConfig


class DifficultyPreset(BaseModel):
    room_count_min: int = 4
    room_count_max: int = 6
    simultaneous_violations_min: int = 1
    simultaneous_violations_max: int = 1
    scale_bar_style: Literal["imperial", "metric", "none"] = "imperial"
    rotation_deg: float = 0.0
    label_density: Literal["full", "minimal", "none"] = "full"
    scan_noise_std: float = 0.0
    blur_radius: float = 0.0
    line_weight_jitter: float = 0.0
    distractor_furniture: bool = False


def load_difficulty_presets(path: str | Path) -> dict[str, DifficultyPreset]:
    data = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    return {k: DifficultyPreset(**v) for k, v in data.get("presets", {}).items()}


def generate_clean_floorplan(
    plan_id: str,
    seed: int,
    difficulty: Literal["easy", "medium", "hard"],
    preset: DifficultyPreset,
) -> Floorplan:
    """Generate a compliant, deterministic 2D floorplan with rooms, corridor, doors, and exits."""
    rng = random.Random(seed)
    num_rooms = rng.randint(preset.room_count_min, preset.room_count_max)
    top_count = (num_rooms + 1) // 2
    bot_count = num_rooms - top_count

    room_w = float(rng.choice([14, 16, 18]))
    room_h = float(rng.choice([12, 14]))
    corr_h = 6.0  # 72 inches (>= 44 in)
    corr_w = max(top_count, max(bot_count, 1)) * room_w + 10.0

    # Vertical layout: bottom rooms (y=2..2+room_h), corridor (y=2+room_h..2+room_h+corr_h), top rooms
    margin = 4.0
    bot_y = margin
    corr_y = bot_y + room_h
    top_y = corr_y + corr_h

    rooms: list[Room] = []
    doors: list[Door] = []
    furniture: list[Furniture] = []

    room_idx = 1
    door_idx = 1
    furn_idx = 1

    def add_furniture_for_room(r: Rect2D) -> None:
        nonlocal furn_idx
        if not preset.distractor_furniture:
            return
        kind = rng.choice(["desk", "table", "chair"])
        fw = min(4.0, r.w * 0.3)
        fh = min(3.0, r.h * 0.3)
        fx = r.x + (r.w - fw) * 0.5
        fy = r.y + (r.h - fh) * 0.5
        furniture.append(
            Furniture(
                id=f"F{furn_idx}",
                kind=kind,  # type: ignore[arg-type]
                bounds=Rect2D(x=fx, y=fy, w=fw, h=fh),
            )
        )
        furn_idx += 1

    # Top row rooms (doors swing +y into the room)
    for i in range(top_count):
        rx = margin + i * room_w
        bounds = Rect2D(x=rx, y=top_y, w=room_w, h=room_h)
        rid = f"R{room_idx}"
        rooms.append(Room(id=rid, label=f"Room {room_idx}", bounds=bounds))
        doors.append(
            Door(
                id=f"D{door_idx}",
                position=Point2D(x=rx + room_w / 2.0, y=top_y),
                width_ft=3.0,
                wall_axis="horizontal",
                swing_side="pos",
                from_id=rid,
                to_id="C1",
            )
        )
        add_furniture_for_room(bounds)
        room_idx += 1
        door_idx += 1

    # Bottom row rooms (doors swing -y into the room)
    for i in range(bot_count):
        rx = margin + i * room_w
        bounds = Rect2D(x=rx, y=bot_y, w=room_w, h=room_h)
        rid = f"R{room_idx}"
        rooms.append(Room(id=rid, label=f"Room {room_idx}", bounds=bounds))
        doors.append(
            Door(
                id=f"D{door_idx}",
                position=Point2D(x=rx + room_w / 2.0, y=corr_y),
                width_ft=3.0,
                wall_axis="horizontal",
                swing_side="neg",
                from_id=rid,
                to_id="C1",
            )
        )
        add_furniture_for_room(bounds)
        room_idx += 1
        door_idx += 1

    corridors = [
        Corridor(
            id="C1",
            bounds=Rect2D(x=margin, y=corr_y, w=corr_w, h=corr_h),
            axis="horizontal",
        )
    ]

    exit_door = Door(
        id="D_EX1",
        position=Point2D(x=margin + corr_w, y=corr_y + corr_h / 2.0),
        width_ft=3.0,
        wall_axis="vertical",
        swing_side="pos",
        is_exit_door=True,
        egress_direction="pos",
        from_id="C1",
        to_id="OUT",
    )
    doors.append(exit_door)
    exits = [Exit(id="EX1", position=exit_door.position, door_id=exit_door.id)]

    total_w = margin * 2 + corr_w + 10.0
    total_h = margin * 2 + room_h * 2 + corr_h

    return Floorplan(
        plan_id=plan_id,
        seed=seed,
        difficulty=difficulty,
        width_ft=total_w,
        height_ft=total_h,
        rooms=rooms,
        corridors=corridors,
        doors=doors,
        exits=exits,
        furniture=furniture,
        metadata={"preset": preset.model_dump()},
    )


def inject_violations(
    clean_plan: Floorplan,
    violation_types: list[ViolationType],
    seed: int,
    rules: RuleConfig,
) -> Floorplan:
    """Apply parametric mutations to inject the exact requested violation types."""
    rng = random.Random(seed + 1009)
    plan = copy.deepcopy(clean_plan)
    plan.intended_violations = list(violation_types)

    c1 = plan.corridors[0]

    for vtype in violation_types:
        if vtype == ViolationType.TRAVEL_DISTANCE:
            # Extend corridor C1 and move EX1 far enough that R1 exceeds max_travel_distance_ft
            extra_len = max(rules.max_travel_distance_ft + 30.0 - c1.bounds.w, 60.0)
            new_w = c1.bounds.w + extra_len
            c1.bounds = Rect2D(x=c1.bounds.x, y=c1.bounds.y, w=new_w, h=c1.bounds.h)
            ex_door = next(d for d in plan.doors if d.id == "D_EX1")
            ex_door.position = Point2D(x=c1.bounds.x + new_w, y=ex_door.position.y)
            plan.exits[0].position = ex_door.position
            plan.width_ft = max(plan.width_ft, c1.bounds.x + new_w + 10.0)

        elif vtype == ViolationType.DOOR_SWING_OBSTRUCTION:
            # Flip exit door D_EX1 to swing inward against egress
            ex_door = next(d for d in plan.doors if d.id == "D_EX1")
            ex_door.swing_side = "neg" if ex_door.egress_direction == "pos" else "pos"

        elif vtype == ViolationType.CLEARANCE_WIDTH:
            # Narrow corridor C1 below min_corridor_width_in (e.g., 30 in = 2.5 ft)
            # Keep doors on C1 boundaries by adjusting C1 height and shifting bottom rooms/doors if needed
            narrow_ft = round(rng.uniform(2.2, 2.8), 2)
            old_y = c1.bounds.y
            old_h = c1.bounds.h
            delta = old_h - narrow_ft
            c1.bounds = Rect2D(x=c1.bounds.x, y=old_y, w=c1.bounds.w, h=narrow_ft)
            # Shift top-row rooms & doors down by delta so they remain flush with C1
            top_y_old = old_y + old_h
            for r in plan.rooms:
                if abs(r.bounds.y - top_y_old) < 1e-3:
                    r.bounds = Rect2D(x=r.bounds.x, y=r.bounds.y - delta, w=r.bounds.w, h=r.bounds.h)
            for d in plan.doors:
                if d.wall_axis == "horizontal" and abs(d.position.y - top_y_old) < 1e-3:
                    d.position = Point2D(x=d.position.x, y=d.position.y - delta)
                elif d.id == "D_EX1":
                    d.position = Point2D(x=d.position.x, y=c1.bounds.y + narrow_ft / 2.0)
                    plan.exits[0].position = d.position

        elif vtype == ViolationType.DEAD_END:
            # Add a dead-end corridor spur C_DE extending left from C1 longer than max_dead_end_ft
            de_len = round(rules.max_dead_end_ft + rng.uniform(8.0, 18.0), 1)
            de_w = 5.0  # >= 44 in so no clearance violation
            de_x = c1.bounds.x - de_len
            if de_x < 2.0:
                shift = 2.0 - de_x
                # Shift entire plan right so coordinates stay positive
                for r in plan.rooms:
                    r.bounds = Rect2D(x=r.bounds.x + shift, y=r.bounds.y, w=r.bounds.w, h=r.bounds.h)
                for c in plan.corridors:
                    c.bounds = Rect2D(x=c.bounds.x + shift, y=c.bounds.y, w=c.bounds.w, h=c.bounds.h)
                for d in plan.doors:
                    d.position = Point2D(x=d.position.x + shift, y=d.position.y)
                for ex in plan.exits:
                    ex.position = Point2D(x=ex.position.x + shift, y=ex.position.y)
                for f in plan.furniture:
                    f.bounds = Rect2D(x=f.bounds.x + shift, y=f.bounds.y, w=f.bounds.w, h=f.bounds.h)
                plan.width_ft += shift
                de_x = c1.bounds.x - de_len

            plan.corridors.append(
                Corridor(
                    id="C_DE",
                    bounds=Rect2D(x=de_x, y=c1.bounds.y, w=de_len, h=de_w),
                    axis="horizontal",
                    is_dead_end=True,
                    dead_end_length_ft=de_len,
                )
            )

    return plan


def generate_dataset(
    num_plans: int,
    seed: int,
    rules: RuleConfig,
    presets: dict[str, DifficultyPreset],
) -> list[Floorplan]:
    """Generate paired violating + fixed-twin floorplans across difficulty levels."""
    rng = random.Random(seed)
    all_vtypes = list(ViolationType)
    difficulties: list[Literal["easy", "medium", "hard"]] = ["easy", "medium", "hard"]

    num_pairs = max(1, num_plans // 2)
    plans: list[Floorplan] = []

    for idx in range(num_pairs):
        diff = difficulties[idx % len(difficulties)]
        preset = presets[diff]
        pair_seed = seed * 100 + idx
        base_id = f"plan_{idx + 1:03d}_{diff}"

        clean = generate_clean_floorplan(
            plan_id=f"{base_id}_fixed",
            seed=pair_seed,
            difficulty=diff,
            preset=preset,
        )

        k = rng.randint(preset.simultaneous_violations_min, preset.simultaneous_violations_max)
        chosen = rng.sample(all_vtypes, k=min(k, len(all_vtypes)))

        viol = inject_violations(clean, chosen, seed=pair_seed, rules=rules)
        viol.plan_id = f"{base_id}_viol"
        viol.paired_with = clean.plan_id
        clean.paired_with = viol.plan_id

        plans.append(viol)
        plans.append(clean)

    return plans
