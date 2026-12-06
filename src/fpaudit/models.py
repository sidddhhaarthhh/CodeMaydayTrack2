"""Pydantic geometry and audit data models for floorplan-egress-auditor."""

from __future__ import annotations

from enum import Enum
from typing import Any, Literal

from pydantic import BaseModel, Field
from shapely.geometry import Point, Polygon, box


class ViolationType(str, Enum):
    TRAVEL_DISTANCE = "TRAVEL_DISTANCE"
    DOOR_SWING_OBSTRUCTION = "DOOR_SWING_OBSTRUCTION"
    CLEARANCE_WIDTH = "CLEARANCE_WIDTH"
    DEAD_END = "DEAD_END"


class Point2D(BaseModel):
    x: float
    y: float

    def to_shapely(self) -> Point:
        return Point(self.x, self.y)


class Rect2D(BaseModel):
    x: float
    y: float
    w: float
    h: float

    @property
    def polygon(self) -> Polygon:
        return box(self.x, self.y, self.x + self.w, self.y + self.h)

    @property
    def center(self) -> Point2D:
        return Point2D(x=self.x + self.w / 2.0, y=self.y + self.h / 2.0)

    @property
    def corners(self) -> list[Point2D]:
        return [
            Point2D(x=self.x, y=self.y),
            Point2D(x=self.x + self.w, y=self.y),
            Point2D(x=self.x + self.w, y=self.y + self.h),
            Point2D(x=self.x, y=self.y + self.h),
        ]


class Room(BaseModel):
    id: str
    label: str
    bounds: Rect2D
    requires_two_exits: bool = False


class Corridor(BaseModel):
    id: str
    bounds: Rect2D
    axis: Literal["horizontal", "vertical"] = "horizontal"
    is_dead_end: bool = False
    dead_end_length_ft: float = 0.0

    @property
    def clear_width_ft(self) -> float:
        return self.bounds.h if self.axis == "horizontal" else self.bounds.w

    @property
    def length_ft(self) -> float:
        return self.bounds.w if self.axis == "horizontal" else self.bounds.h


class Door(BaseModel):
    id: str
    position: Point2D
    width_ft: float = 3.0  # 36 inches default
    wall_axis: Literal["horizontal", "vertical"] = "horizontal"
    swing_side: Literal["pos", "neg"] = "pos"
    is_exit_door: bool = False
    egress_direction: Literal["pos", "neg"] | None = None
    from_id: str
    to_id: str


class Exit(BaseModel):
    id: str
    position: Point2D
    door_id: str


class Furniture(BaseModel):
    id: str
    kind: Literal["desk", "table", "bed", "chair"]
    bounds: Rect2D


class Floorplan(BaseModel):
    plan_id: str
    seed: int
    difficulty: Literal["easy", "medium", "hard"] = "easy"
    width_ft: float
    height_ft: float
    rooms: list[Room] = Field(default_factory=list)
    corridors: list[Corridor] = Field(default_factory=list)
    doors: list[Door] = Field(default_factory=list)
    exits: list[Exit] = Field(default_factory=list)
    furniture: list[Furniture] = Field(default_factory=list)
    intended_violations: list[ViolationType] = Field(default_factory=list)
    paired_with: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class Violation(BaseModel):
    id: str
    type: ViolationType
    location: str
    measured_value: float
    threshold: float
    unit: str
    element_ids: list[str]
    description: str


class AuditResult(BaseModel):
    plan_id: str
    compliant: bool
    violations: list[Violation] = Field(default_factory=list)
    room_travel_distances_ft: dict[str, float] = Field(default_factory=dict)
