"""Model adapters and strict JSON response parser."""

from __future__ import annotations

import base64
import json
import os
import random
import re
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Any

from fpaudit.models import ViolationType
from fpaudit.questions import Question

ALL_VTYPES = [v.value for v in ViolationType]


def parse_json_response(raw: str) -> tuple[dict[str, Any] | None, str | None]:
    """Parse strict JSON (with tolerance for markdown ```json fences)."""
    text = raw.strip()
    fence = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, flags=re.DOTALL)
    if fence:
        text = fence.group(1).strip()
    elif not text.startswith("{"):
        brace = re.search(r"(\{.*\})", text, flags=re.DOTALL)
        if brace:
            text = brace.group(1).strip()
    try:
        obj = json.loads(text)
        if not isinstance(obj, dict):
            return None, "json_not_object"
        return obj, None
    except json.JSONDecodeError as exc:
        return None, f"json_decode_error: {exc.msg}"


class ModelAdapter(ABC):
    name: str

    @abstractmethod
    def predict(self, question: Question) -> str:
        """Return a JSON string prediction for the given visual question."""


class RandomAdapter(ModelAdapter):
    name = "random"

    def __init__(self, seed: int = 42) -> None:
        self.rng = random.Random(seed)

    def predict(self, question: Question) -> str:
        qt = question.question_type
        if qt == "detect":
            has_v = self.rng.choice([True, False])
            vtypes = self.rng.sample(ALL_VTYPES, k=self.rng.randint(1, 2)) if has_v else []
            return json.dumps({"has_violation": has_v, "violation_types": vtypes})
        if qt == "count":
            return json.dumps({"count": self.rng.randint(0, 2)})
        if qt == "localise":
            return json.dumps({"element_ids": [self.rng.choice(["R1", "C1", "D_EX1", "C_DE"])]})
        if qt == "measure":
            return json.dumps({"distance_ft": round(self.rng.uniform(40.0, 240.0), 1)})
        return json.dumps({"compliant_plan": self.rng.choice(["A", "B"])})


class MajorityAdapter(ModelAdapter):
    name = "majority"

    def predict(self, question: Question) -> str:
        qt = question.question_type
        if qt == "detect":
            return json.dumps({"has_violation": False, "violation_types": []})
        if qt == "count":
            return json.dumps({"count": 0})
        if qt == "localise":
            return json.dumps({"element_ids": ["C1"]})
        if qt == "measure":
            return json.dumps({"distance_ft": 95.0})
        return json.dumps({"compliant_plan": "A"})


class MockAdapter(ModelAdapter):
    """Synthetic reference adapter simulating difficulty-sensitive visual performance."""

    name = "mock"

    def __init__(self, seed: int = 42) -> None:
        self.rng = random.Random(seed + 77)

    def predict(self, question: Question) -> str:
        diff = question.difficulty
        acc_by_diff = {"easy": 0.9, "medium": 0.72, "hard": 0.52}
        p_correct = acc_by_diff.get(diff, 0.7)
        ref = question.reference_answer
        qt = question.question_type

        if qt == "detect":
            ref_types = list(ref["violation_types"])
            pred_types = []
            for vt in ref_types:
                # Simulate higher recall on door swing, lower on clearance under noise/blur
                vt_p = p_correct - (0.12 if vt == "CLEARANCE_WIDTH" and diff != "easy" else 0.0)
                if self.rng.random() < vt_p:
                    pred_types.append(vt)
            # Occasional false positive on hard plans
            if diff == "hard" and self.rng.random() < 0.15:
                fp = self.rng.choice(ALL_VTYPES)
                if fp not in pred_types:
                    pred_types.append(fp)
            return json.dumps({"has_violation": len(pred_types) > 0, "violation_types": sorted(pred_types)})

        if qt == "count":
            val = ref["count"] if self.rng.random() < p_correct else max(0, ref["count"] + self.rng.choice([-1, 1]))
            return json.dumps({"count": val})

        if qt == "localise":
            if self.rng.random() < p_correct:
                return json.dumps({"element_ids": ref["element_ids"]})
            return json.dumps({"element_ids": ["R1"]})

        if qt == "measure":
            sigma = {"easy": 6.0, "medium": 16.0, "hard": 32.0}.get(diff, 15.0)
            est = max(5.0, round(ref["distance_ft"] + self.rng.gauss(0.0, sigma), 1))
            return json.dumps({"distance_ft": est})

        # paired_compare
        ans = ref["compliant_plan"] if self.rng.random() < (p_correct + 0.05) else ("B" if ref["compliant_plan"] == "A" else "A")
        return json.dumps({"compliant_plan": ans})


class AnthropicAdapter(ModelAdapter):
    """Optional real multimodal adapter using Anthropic Claude Vision API."""

    name = "anthropic"

    def __init__(self, model: str | None = None) -> None:
        api_key = os.environ.get("ANTHROPIC_API_KEY", "").strip()
        if not api_key:
            raise RuntimeError(
                "ANTHROPIC_API_KEY environment variable is not set. "
                "Set it to run the 'anthropic' adapter (see .env.example)."
            )
        import anthropic

        self.client = anthropic.Anthropic(api_key=api_key)
        self.model = model or os.environ.get("ANTHROPIC_MODEL", "claude-3-5-sonnet-20241022")

    def predict(self, question: Question) -> str:
        content: list[dict[str, Any]] = []
        for idx, p in enumerate(question.image_paths):
            b64 = base64.standard_b64encode(Path(p).read_bytes()).decode("ascii")
            if len(question.image_paths) > 1:
                content.append({"type": "text", "text": f"Plan {'A' if idx == 0 else 'B'}:"})
            content.append(
                {
                    "type": "image",
                    "source": {"type": "base64", "media_type": "image/png", "data": b64},
                }
            )
        content.append({"type": "text", "text": question.prompt})

        resp = self.client.messages.create(
            model=self.model,
            max_tokens=300,
            temperature=0.0,
            messages=[{"role": "user", "content": content}],
        )
        return resp.content[0].text


def get_adapter(name: str, seed: int = 42) -> ModelAdapter:
    key = name.strip().lower()
    if key == "mock":
        return MockAdapter(seed=seed)
    if key == "random":
        return RandomAdapter(seed=seed)
    if key == "majority":
        return MajorityAdapter()
    if key == "anthropic":
        return AnthropicAdapter()
    raise ValueError(f"Unknown adapter: {name}")
