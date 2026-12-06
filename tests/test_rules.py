"""Unit tests for the deterministic rule engine on hand-built plans."""

from fpaudit.models import (
    Corridor,
    Door,
    Exit,
    Floorplan,
    Point2D,
    Rect2D,
    Room,
    ViolationType,
)
from fpaudit.rules import RuleConfig, audit_floorplan, door_swing_arc


def _clean_plan() -> Floorplan:
    return Floorplan(
        plan_id="hand-clean",
        seed=1,
        width_ft=60.0,
        height_ft=30.0,
        rooms=[
            Room(id="R1", label="Office 1", bounds=Rect2D(x=0.0, y=10.0, w=20.0, h=15.0)),
            Room(id="R2", label="Office 2", bounds=Rect2D(x=20.0, y=10.0, w=20.0, h=15.0)),
        ],
        corridors=[
            Corridor(id="C1", bounds=Rect2D(x=0.0, y=4.0, w=50.0, h=6.0), axis="horizontal"),
        ],
        doors=[
            Door(id="D1", position=Point2D(x=10.0, y=10.0), width_ft=3.0, wall_axis="horizontal", swing_side="pos", from_id="R1", to_id="C1"),
            Door(id="D2", position=Point2D(x=30.0, y=10.0), width_ft=3.0, wall_axis="horizontal", swing_side="pos", from_id="R2", to_id="C1"),
            Door(id="D_EX1", position=Point2D(x=50.0, y=7.0), width_ft=3.0, wall_axis="vertical", swing_side="pos", is_exit_door=True, egress_direction="pos", from_id="C1", to_id="OUT"),
        ],
        exits=[
            Exit(id="EX1", position=Point2D(x=50.0, y=7.0), door_id="D_EX1"),
        ],
    )


def test_clean_plan_passes():
    rules = RuleConfig.from_yaml("configs/rules.yaml")
    res = audit_floorplan(_clean_plan(), rules)
    assert res.compliant is True
    assert res.violations == []
    assert res.room_travel_distances_ft["R1"] < 200.0


def test_travel_distance_violation():
    rules = RuleConfig.from_yaml("configs/rules.yaml")
    plan = _clean_plan()
    # Stretch corridor and move exit far away (> 200 ft)
    plan.corridors[0] = Corridor(id="C1", bounds=Rect2D(x=0.0, y=4.0, w=220.0, h=6.0), axis="horizontal")
    plan.doors[2] = Door(id="D_EX1", position=Point2D(x=220.0, y=7.0), width_ft=3.0, wall_axis="vertical", swing_side="pos", is_exit_door=True, egress_direction="pos", from_id="C1", to_id="OUT")
    plan.exits[0] = Exit(id="EX1", position=Point2D(x=220.0, y=7.0), door_id="D_EX1")

    res = audit_floorplan(plan, rules)
    assert res.compliant is False
    types = {v.type for v in res.violations}
    assert ViolationType.TRAVEL_DISTANCE in types
    assert res.room_travel_distances_ft["R1"] > 200.0


def test_inward_exit_door_swing_violation():
    rules = RuleConfig.from_yaml("configs/rules.yaml")
    plan = _clean_plan()
    plan.doors[2].swing_side = "neg"  # swings against egress_direction="pos"
    res = audit_floorplan(plan, rules)
    assert res.compliant is False
    assert len(res.violations) == 1
    assert res.violations[0].type == ViolationType.DOOR_SWING_OBSTRUCTION
    assert res.violations[0].element_ids == ["D_EX1"]


def test_door_swing_corridor_intrusion_violation():
    rules = RuleConfig.from_yaml("configs/rules.yaml")
    plan = _clean_plan()
    # Narrow corridor to 48 in (4 ft, passes 44 in), then swing 3 ft door into corridor -> 12 in left < 36 in
    plan.corridors[0] = Corridor(id="C1", bounds=Rect2D(x=0.0, y=6.0, w=50.0, h=4.0), axis="horizontal")
    plan.doors[0].swing_side = "neg"  # swings downward into C1 (y=6..10)
    arc = door_swing_arc(plan.doors[0])
    assert arc.area > 0
    res = audit_floorplan(plan, rules)
    assert res.compliant is False
    assert any(v.type == ViolationType.DOOR_SWING_OBSTRUCTION for v in res.violations)


def test_clearance_width_violations():
    rules = RuleConfig.from_yaml("configs/rules.yaml")
    plan = _clean_plan()
    plan.corridors[0] = Corridor(id="C1", bounds=Rect2D(x=0.0, y=4.0, w=50.0, h=3.0), axis="horizontal")  # 36 in < 44 in
    plan.doors[0].width_ft = 2.0  # 24 in < 32 in
    res = audit_floorplan(plan, rules)
    types = [v.type for v in res.violations]
    assert types.count(ViolationType.CLEARANCE_WIDTH) == 2


def test_dead_end_violations():
    rules = RuleConfig.from_yaml("configs/rules.yaml")
    plan = _clean_plan()
    plan.corridors[0].is_dead_end = True
    plan.corridors[0].dead_end_length_ft = 30.0  # > 20 ft
    plan.rooms[0].requires_two_exits = True  # only has 1 door
    res = audit_floorplan(plan, rules)
    dead_ends = [v for v in res.violations if v.type == ViolationType.DEAD_END]
    assert len(dead_ends) == 2
