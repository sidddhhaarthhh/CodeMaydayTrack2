"""Deterministic geometry & building-code benchmark rule engine."""

from __future__ import annotations

import math
from pathlib import Path

import networkx as nx
import yaml
from pydantic import BaseModel
from shapely.geometry import Polygon

from fpaudit.models import (
    AuditResult,
    Corridor,
    Door,
    Floorplan,
    Point2D,
    Violation,
    ViolationType,
)


class RuleConfig(BaseModel):
    max_travel_distance_ft: float = 200.0
    min_corridor_width_in: float = 44.0
    min_accessible_route_width_in: float = 36.0
    min_door_clear_width_in: float = 32.0
    max_dead_end_ft: float = 20.0
    wheelchair_turning_circle_in: float = 60.0

    @classmethod
    def from_yaml(cls, path: str | Path) -> "RuleConfig":
        data = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
        return cls(**data.get("thresholds", {}))


def door_hinge_and_angles(door: Door) -> tuple[Point2D, float, float]:
    """Return (hinge_point, start_angle_deg, end_angle_deg) for a door swing arc."""
    r = door.width_ft
    if door.wall_axis == "horizontal":
        hinge = Point2D(x=door.position.x - r / 2.0, y=door.position.y)
        if door.swing_side == "pos":
            return hinge, 0.0, 90.0
        return hinge, 270.0, 360.0
    else:
        hinge = Point2D(x=door.position.x, y=door.position.y - r / 2.0)
        if door.swing_side == "pos":
            return hinge, 0.0, 90.0
        return hinge, 90.0, 180.0


def door_swing_arc(door: Door, segments: int = 16) -> Polygon:
    """Model a door's 90-degree swing arc as a Shapely quarter-circle polygon."""
    hinge, a0, a1 = door_hinge_and_angles(door)
    r = door.width_ft
    pts = [(hinge.x, hinge.y)]
    for i in range(segments + 1):
        ang = math.radians(a0 + (a1 - a0) * (i / segments))
        pts.append((hinge.x + r * math.cos(ang), hinge.y + r * math.sin(ang)))
    pts.append((hinge.x, hinge.y))
    return Polygon(pts)


def _dist(a: Point2D, b: Point2D) -> float:
    return math.hypot(a.x - b.x, a.y - b.y)


def build_navigation_graph(plan: Floorplan) -> nx.Graph:
    """Build a walkable navigation graph connecting rooms, doors, corridors, and exits."""
    g = nx.Graph()

    corridor_map: dict[str, Corridor] = {c.id: c for c in plan.corridors}
    door_map: dict[str, Door] = {d.id: d for d in plan.doors}

    for room in plan.rooms:
        c = room.bounds.center
        g.add_node(f"room:{room.id}", pos=(c.x, c.y), kind="room", obj_id=room.id)

    for corr in plan.corridors:
        c = corr.bounds.center
        g.add_node(f"corr:{corr.id}", pos=(c.x, c.y), kind="corridor", obj_id=corr.id)

    # Connect overlapping/adjacent corridors via their shared boundary midpoint
    corr_list = plan.corridors
    for i in range(len(corr_list)):
        for j in range(i + 1, len(corr_list)):
            c1, c2 = corr_list[i], corr_list[j]
            inter = c1.bounds.polygon.buffer(0.05).intersection(c2.bounds.polygon.buffer(0.05))
            if not inter.is_empty:
                rep = inter.representative_point()
                mid_node = f"junc:{c1.id}:{c2.id}"
                g.add_node(mid_node, pos=(rep.x, rep.y), kind="junction")
                g.add_edge(f"corr:{c1.id}", mid_node, weight=_dist(c1.bounds.center, Point2D(x=rep.x, y=rep.y)))
                g.add_edge(f"corr:{c2.id}", mid_node, weight=_dist(c2.bounds.center, Point2D(x=rep.x, y=rep.y)))

    # Connect doors to their endpoints (rooms or corridors)
    for door in plan.doors:
        d_node = f"door:{door.id}"
        g.add_node(d_node, pos=(door.position.x, door.position.y), kind="door", obj_id=door.id)
        for target_id in (door.from_id, door.to_id):
            if target_id in corridor_map:
                corr = corridor_map[target_id]
                # Project door onto corridor centerline for accurate walkable distance
                if corr.axis == "horizontal":
                    proj = Point2D(x=door.position.x, y=corr.bounds.center.y)
                else:
                    proj = Point2D(x=corr.bounds.center.x, y=door.position.y)
                proj_node = f"cproj:{corr.id}:{door.id}"
                g.add_node(proj_node, pos=(proj.x, proj.y), kind="corridor_point")
                g.add_edge(d_node, proj_node, weight=_dist(door.position, proj))
                g.add_edge(proj_node, f"corr:{corr.id}", weight=_dist(proj, corr.bounds.center))
            elif any(r.id == target_id for r in plan.rooms):
                room = next(r for r in plan.rooms if r.id == target_id)
                g.add_edge(d_node, f"room:{room.id}", weight=_dist(door.position, room.bounds.center))

    # Connect corridor projections along the same corridor directly so paths don't detour via center
    for corr in plan.corridors:
        c_nodes = [n for n in g.nodes if n.startswith(f"cproj:{corr.id}:")]
        # Also include any junction nodes touching this corridor
        j_nodes = [n for n in g.nodes if n.startswith("junc:") and corr.id in n.split(":")]
        pts = c_nodes + j_nodes
        if corr.axis == "horizontal":
            pts.sort(key=lambda n: g.nodes[n]["pos"][0])
        else:
            pts.sort(key=lambda n: g.nodes[n]["pos"][1])
        for a, b in zip(pts, pts[1:]):
            pa = Point2D(x=g.nodes[a]["pos"][0], y=g.nodes[a]["pos"][1])
            pb = Point2D(x=g.nodes[b]["pos"][0], y=g.nodes[b]["pos"][1])
            g.add_edge(a, b, weight=_dist(pa, pb))

    # Connect exits to their exit door
    for ex in plan.exits:
        ex_node = f"exit:{ex.id}"
        g.add_node(ex_node, pos=(ex.position.x, ex.position.y), kind="exit", obj_id=ex.id)
        if ex.door_id in door_map:
            door = door_map[ex.door_id]
            g.add_edge(ex_node, f"door:{door.id}", weight=_dist(ex.position, door.position))

    return g


def compute_room_travel_distance(plan: Floorplan, g: nx.Graph, room_id: str) -> float:
    """Compute shortest walkable path from a room's farthest corner to the nearest exit."""
    room = next(r for r in plan.rooms if r.id == room_id)
    room_doors = [d for d in plan.doors if d.from_id == room.id or d.to_id == room.id]
    if not room_doors or not plan.exits:
        return float("inf")

    exit_nodes = [f"exit:{ex.id}" for ex in plan.exits if f"exit:{ex.id}" in g]
    if not exit_nodes:
        return float("inf")

    best_room_dist = float("inf")
    for door in room_doors:
        d_node = f"door:{door.id}"
        # Distance from farthest corner of the room to this door
        farthest_to_door = max(_dist(corner, door.position) for corner in room.bounds.corners)
        # Shortest path from this door to any exit
        best_to_exit = float("inf")
        for ex_node in exit_nodes:
            try:
                path_len = nx.shortest_path_length(g, source=d_node, target=ex_node, weight="weight")
                if path_len < best_to_exit:
                    best_to_exit = path_len
            except nx.NetworkXNoPath:
                continue
        total = farthest_to_door + best_to_exit
        if total < best_room_dist:
            best_room_dist = total

    return round(best_room_dist, 2)


def audit_floorplan(plan: Floorplan, rules: RuleConfig) -> AuditResult:
    """Run all deterministic building-code benchmark rules on a Floorplan."""
    violations: list[Violation] = []
    v_counter = 1

    def next_id() -> str:
        nonlocal v_counter
        vid = f"V{v_counter:03d}"
        v_counter += 1
        return vid

    g = build_navigation_graph(plan)
    room_distances: dict[str, float] = {}

    # 1. TRAVEL_DISTANCE
    for room in plan.rooms:
        dist_ft = compute_room_travel_distance(plan, g, room.id)
        room_distances[room.id] = dist_ft
        if dist_ft > rules.max_travel_distance_ft:
            violations.append(
                Violation(
                    id=next_id(),
                    type=ViolationType.TRAVEL_DISTANCE,
                    location=room.id,
                    measured_value=dist_ft,
                    threshold=rules.max_travel_distance_ft,
                    unit="ft",
                    element_ids=[room.id],
                    description=(
                        f"Travel distance from {room.id} ({dist_ft:.1f} ft) exceeds "
                        f"limit ({rules.max_travel_distance_ft:.1f} ft)."
                    ),
                )
            )

    # 2. DOOR_SWING_OBSTRUCTION
    for door in plan.doors:
        arc = door_swing_arc(door)
        if (
            door.is_exit_door
            and door.egress_direction is not None
            and door.swing_side != door.egress_direction
        ):
            violations.append(
                Violation(
                    id=next_id(),
                    type=ViolationType.DOOR_SWING_OBSTRUCTION,
                    location=door.id,
                    measured_value=1.0,
                    threshold=0.0,
                    unit="inward_swing_flag",
                    element_ids=[door.id],
                    description=(
                        f"Exit door {door.id} swings against egress direction "
                        f"(swing={door.swing_side}, egress={door.egress_direction})."
                    ),
                )
            )
            continue

        # Check geometric intrusion into any adjacent corridor
        for corr in plan.corridors:
            inter = arc.intersection(corr.bounds.polygon)
            if inter.area > 0.25:
                minx, miny, maxx, maxy = inter.bounds
                intrusion_ft = (maxy - miny) if corr.axis == "horizontal" else (maxx - minx)
                remaining_in = (corr.clear_width_ft - intrusion_ft) * 12.0
                if remaining_in < rules.min_accessible_route_width_in:
                    violations.append(
                        Violation(
                            id=next_id(),
                            type=ViolationType.DOOR_SWING_OBSTRUCTION,
                            location=door.id,
                            measured_value=round(remaining_in, 2),
                            threshold=rules.min_accessible_route_width_in,
                            unit="in",
                            element_ids=[door.id, corr.id],
                            description=(
                                f"Door {door.id} swing arc reduces corridor {corr.id} clear "
                                f"width to {remaining_in:.1f} in (< {rules.min_accessible_route_width_in:.1f} in)."
                            ),
                        )
                    )
                    break

    # 3. CLEARANCE_WIDTH
    for corr in plan.corridors:
        width_in = round(corr.clear_width_ft * 12.0, 2)
        if width_in < rules.min_corridor_width_in:
            violations.append(
                Violation(
                    id=next_id(),
                    type=ViolationType.CLEARANCE_WIDTH,
                    location=corr.id,
                    measured_value=width_in,
                    threshold=rules.min_corridor_width_in,
                    unit="in",
                    element_ids=[corr.id],
                    description=(
                        f"Corridor {corr.id} clear width ({width_in:.1f} in) is below "
                        f"minimum ({rules.min_corridor_width_in:.1f} in)."
                    ),
                )
            )

    for door in plan.doors:
        door_in = round(door.width_ft * 12.0, 2)
        if door_in < rules.min_door_clear_width_in:
            violations.append(
                Violation(
                    id=next_id(),
                    type=ViolationType.CLEARANCE_WIDTH,
                    location=door.id,
                    measured_value=door_in,
                    threshold=rules.min_door_clear_width_in,
                    unit="in",
                    element_ids=[door.id],
                    description=(
                        f"Door {door.id} clear width ({door_in:.1f} in) is below "
                        f"minimum ({rules.min_door_clear_width_in:.1f} in)."
                    ),
                )
            )

    # 4. DEAD_END
    for corr in plan.corridors:
        if corr.is_dead_end and corr.dead_end_length_ft > rules.max_dead_end_ft:
            violations.append(
                Violation(
                    id=next_id(),
                    type=ViolationType.DEAD_END,
                    location=corr.id,
                    measured_value=round(corr.dead_end_length_ft, 2),
                    threshold=rules.max_dead_end_ft,
                    unit="ft",
                    element_ids=[corr.id],
                    description=(
                        f"Dead-end corridor {corr.id} length ({corr.dead_end_length_ft:.1f} ft) "
                        f"exceeds limit ({rules.max_dead_end_ft:.1f} ft)."
                    ),
                )
            )

    for room in plan.rooms:
        if room.requires_two_exits:
            room_doors = [d for d in plan.doors if d.from_id == room.id or d.to_id == room.id]
            if len(room_doors) < 2:
                violations.append(
                    Violation(
                        id=next_id(),
                        type=ViolationType.DEAD_END,
                        location=room.id,
                        measured_value=float(len(room_doors)),
                        threshold=2.0,
                        unit="exits",
                        element_ids=[room.id],
                        description=(
                            f"Room {room.id} requires 2 exits but only has {len(room_doors)}."
                        ),
                    )
                )

    return AuditResult(
        plan_id=plan.plan_id,
        compliant=len(violations) == 0,
        violations=violations,
        room_travel_distances_ft=room_distances,
    )
