"""Visual QA task builder from validated floorplans and ground truth."""

from __future__ import annotations

import json
import random
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field

from fpaudit.models import AuditResult, ViolationType
from fpaudit.validator import PlanRecord

QuestionType = Literal["detect", "count", "localise", "measure", "paired_compare"]


class Question(BaseModel):
    question_id: str
    question_type: QuestionType
    plan_id: str
    difficulty: str
    image_paths: list[str]
    prompt: str
    reference_answer: dict[str, Any]
    metadata: dict[str, Any] = Field(default_factory=dict)


def build_questions(in_dir: str | Path, out_path: str | Path, seed: int = 42) -> list[Question]:
    """Generate verifiable visual QA tasks from validated plans."""
    in_path = Path(in_dir)
    manifest_file = in_path / "validated_manifest.json"
    if not manifest_file.exists():
        manifest_file = in_path / "manifest.json"

    records = [PlanRecord(**item) for item in json.loads(manifest_file.read_text(encoding="utf-8"))]
    truth_by_id: dict[str, AuditResult] = {
        rec.plan_id: AuditResult.model_validate_json(Path(rec.truth_path).read_text(encoding="utf-8"))
        for rec in records
    }
    rec_by_id: dict[str, PlanRecord] = {rec.plan_id: rec for rec in records}

    rng = random.Random(seed)
    questions: list[Question] = []
    q_idx = 1

    def next_qid() -> str:
        nonlocal q_idx
        qid = f"Q{q_idx:04d}"
        q_idx += 1
        return qid

    seen_pairs: set[tuple[str, str]] = set()

    for rec in records:
        truth = truth_by_id[rec.plan_id]
        img = rec.render_meta.image_path
        vtypes = sorted({v.type.value for v in truth.violations})

        # 1. detect
        questions.append(
            Question(
                question_id=next_qid(),
                question_type="detect",
                plan_id=rec.plan_id,
                difficulty=rec.difficulty,
                image_paths=[img],
                prompt=(
                    "Audit this 2D floorplan for fire-egress and accessibility violations "
                    "(TRAVEL_DISTANCE, DOOR_SWING_OBSTRUCTION, CLEARANCE_WIDTH, DEAD_END). "
                    'Return strict JSON only: {"has_violation": bool, "violation_types": [str, ...]}.'
                ),
                reference_answer={
                    "has_violation": not truth.compliant,
                    "violation_types": vtypes,
                },
            )
        )

        # 2. count (DOOR_SWING_OBSTRUCTION)
        door_swing_count = sum(
            1 for v in truth.violations if v.type == ViolationType.DOOR_SWING_OBSTRUCTION
        )
        questions.append(
            Question(
                question_id=next_qid(),
                question_type="count",
                plan_id=rec.plan_id,
                difficulty=rec.difficulty,
                image_paths=[img],
                prompt=(
                    "How many DOOR_SWING_OBSTRUCTION violations are present in this floorplan? "
                    'Return strict JSON only: {"count": int}.'
                ),
                reference_answer={"count": door_swing_count},
            )
        )

        # 3. localise (only on violating plans)
        if truth.violations:
            elem_ids = sorted({eid for v in truth.violations for eid in v.element_ids})
            questions.append(
                Question(
                    question_id=next_qid(),
                    question_type="localise",
                    plan_id=rec.plan_id,
                    difficulty=rec.difficulty,
                    image_paths=[img],
                    prompt=(
                        "Which labeled room, corridor, or door ID(s) have a code violation in this plan? "
                        'Return strict JSON only: {"element_ids": [str, ...]}.'
                    ),
                    reference_answer={"element_ids": elem_ids},
                )
            )

        # 4. measure (shortest travel distance from R1)
        if "R1" in truth.room_travel_distances_ft:
            dist_ft = truth.room_travel_distances_ft["R1"]
            questions.append(
                Question(
                    question_id=next_qid(),
                    question_type="measure",
                    plan_id=rec.plan_id,
                    difficulty=rec.difficulty,
                    image_paths=[img],
                    prompt=(
                        "What is the shortest walkable travel distance from Room R1 (farthest corner) "
                        "to the nearest EXIT, in feet? "
                        'Return strict JSON only: {"distance_ft": float}.'
                    ),
                    reference_answer={"distance_ft": dist_ft},
                    metadata={"room_id": "R1"},
                )
            )

        # 5. paired_compare
        if rec.paired_with and rec.paired_with in rec_by_id:
            pair_key = tuple(sorted((rec.plan_id, rec.paired_with)))
            if pair_key not in seen_pairs:
                seen_pairs.add(pair_key)
                other = rec_by_id[rec.paired_with]
                t1 = truth
                t2 = truth_by_id[other.plan_id]
                if t1.compliant != t2.compliant:
                    if rng.random() < 0.5:
                        plan_a, plan_b = rec, other
                        ans = "A" if t1.compliant else "B"
                    else:
                        plan_a, plan_b = other, rec
                        ans = "A" if t2.compliant else "B"

                    questions.append(
                        Question(
                            question_id=next_qid(),
                            question_type="paired_compare",
                            plan_id=f"{pair_key[0]}__vs__{pair_key[1]}",
                            difficulty=rec.difficulty,
                            image_paths=[plan_a.render_meta.image_path, plan_b.render_meta.image_path],
                            prompt=(
                                "Compare Plan A (first image) and Plan B (second image). "
                                "Which plan is compliant with all fire-egress and accessibility rules? "
                                'Return strict JSON only: {"compliant_plan": "A" | "B"}.'
                            ),
                            reference_answer={"compliant_plan": ans},
                            metadata={"plan_a": plan_a.plan_id, "plan_b": plan_b.plan_id},
                        )
                    )

    out_file = Path(out_path)
    out_file.parent.mkdir(parents=True, exist_ok=True)
    out_file.write_text(
        json.dumps([q.model_dump() for q in questions], indent=2),
        encoding="utf-8",
    )
    return questions
