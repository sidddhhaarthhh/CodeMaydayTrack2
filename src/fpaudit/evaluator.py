"""Evaluation harness and metric computation for visual QA tasks."""

from __future__ import annotations

import json
from collections import defaultdict
from pathlib import Path
from typing import Any

from fpaudit.adapters import ALL_VTYPES, get_adapter, parse_json_response
from fpaudit.questions import Question


def _prf(tp: int, fp: int, fn: int) -> dict[str, float]:
    prec = tp / (tp + fp) if (tp + fp) > 0 else 0.0
    rec = tp / (tp + fn) if (tp + fn) > 0 else 0.0
    f1 = (2 * prec * rec / (prec + rec)) if (prec + rec) > 0 else 0.0
    return {
        "precision": round(prec, 4),
        "recall": round(rec, 4),
        "f1": round(f1, 4),
        "tp": tp,
        "fp": fp,
        "fn": fn,
    }


def evaluate_adapters(
    questions_path: str | Path,
    adapter_names: list[str],
    seed: int = 42,
    out_path: str | Path | None = None,
) -> dict[str, Any]:
    """Run one or more model adapters over questions and compute all benchmark metrics."""
    raw_q = json.loads(Path(questions_path).read_text(encoding="utf-8"))
    questions = [Question(**item) for item in raw_q]

    results: dict[str, Any] = {
        "num_questions": len(questions),
        "seed": seed,
        "adapters": {},
    }

    for name in adapter_names:
        adapter = get_adapter(name, seed=seed)
        parse_failures: list[dict[str, str]] = []

        # Counters
        detect_total = 0
        detect_has_correct = 0
        vtype_counts = {vt: {"tp": 0, "fp": 0, "fn": 0} for vt in ALL_VTYPES}

        count_total = 0
        count_exact = 0

        localise_total = 0
        localise_exact = 0

        measure_abs_errs: list[float] = []
        measure_rel_errs: list[float] = []
        measure_within_tol = 0
        measure_total = 0

        paired_total = 0
        paired_correct = 0

        diff_stats: dict[str, list[int]] = defaultdict(lambda: [0, 0])  # [correct, total]

        for q in questions:
            raw_resp = adapter.predict(q)
            parsed, err = parse_json_response(raw_resp)
            diff_stats[q.difficulty][1] += 1

            if parsed is None:
                parse_failures.append({"question_id": q.question_id, "error": err or "unknown", "raw": raw_resp[:200]})
                # Count as wrong in all applicable totals
                if q.question_type == "detect":
                    detect_total += 1
                    for vt in q.reference_answer["violation_types"]:
                        vtype_counts[vt]["fn"] += 1
                elif q.question_type == "count":
                    count_total += 1
                elif q.question_type == "localise":
                    localise_total += 1
                elif q.question_type == "measure":
                    measure_total += 1
                elif q.question_type == "paired_compare":
                    paired_total += 1
                continue

            ref = q.reference_answer
            is_correct = False

            if q.question_type == "detect":
                detect_total += 1
                pred_has = bool(parsed.get("has_violation", False))
                if pred_has == ref["has_violation"]:
                    detect_has_correct += 1
                pred_set = set(parsed.get("violation_types", [])) & set(ALL_VTYPES)
                ref_set = set(ref["violation_types"])
                for vt in ALL_VTYPES:
                    if vt in pred_set and vt in ref_set:
                        vtype_counts[vt]["tp"] += 1
                    elif vt in pred_set and vt not in ref_set:
                        vtype_counts[vt]["fp"] += 1
                    elif vt not in pred_set and vt in ref_set:
                        vtype_counts[vt]["fn"] += 1
                is_correct = pred_set == ref_set and pred_has == ref["has_violation"]

            elif q.question_type == "count":
                count_total += 1
                if parsed.get("count") == ref["count"]:
                    count_exact += 1
                    is_correct = True

            elif q.question_type == "localise":
                localise_total += 1
                pred_ids = set(parsed.get("element_ids", []))
                ref_ids = set(ref["element_ids"])
                if pred_ids == ref_ids:
                    localise_exact += 1
                    is_correct = True

            elif q.question_type == "measure":
                measure_total += 1
                try:
                    pred_d = float(parsed.get("distance_ft", -1.0))
                except (TypeError, ValueError):
                    pred_d = -1.0
                ref_d = float(ref["distance_ft"])
                if pred_d >= 0.0:
                    ae = abs(pred_d - ref_d)
                    re = ae / max(ref_d, 1e-6)
                    measure_abs_errs.append(ae)
                    measure_rel_errs.append(re)
                    tol = max(15.0, 0.1 * ref_d)
                    if ae <= tol:
                        measure_within_tol += 1
                        is_correct = True

            elif q.question_type == "paired_compare":
                paired_total += 1
                if parsed.get("compliant_plan") == ref["compliant_plan"]:
                    paired_correct += 1
                    is_correct = True

            if is_correct:
                diff_stats[q.difficulty][0] += 1

        per_vtype = {vt: _prf(c["tp"], c["fp"], c["fn"]) for vt, c in vtype_counts.items()}
        macro_f1 = round(sum(m["f1"] for m in per_vtype.values()) / len(ALL_VTYPES), 4)

        results["adapters"][adapter.name] = {
            "parse_failures": len(parse_failures),
            "parse_failure_rate": round(len(parse_failures) / max(len(questions), 1), 4),
            "parse_failure_log": parse_failures,
            "detect_binary_acc": round(detect_has_correct / max(detect_total, 1), 4),
            "detect_macro_f1": macro_f1,
            "per_violation_type": per_vtype,
            "count_exact_acc": round(count_exact / max(count_total, 1), 4),
            "localise_exact_acc": round(localise_exact / max(localise_total, 1), 4),
            "measure_mae_ft": round(sum(measure_abs_errs) / max(len(measure_abs_errs), 1), 2) if measure_abs_errs else None,
            "measure_mre": round(sum(measure_rel_errs) / max(len(measure_rel_errs), 1), 4) if measure_rel_errs else None,
            "measure_within_tol_acc": round(measure_within_tol / max(measure_total, 1), 4),
            "paired_compare_acc": round(paired_correct / max(paired_total, 1), 4),
            "accuracy_by_difficulty": {
                d: round(c / max(t, 1), 4) for d, (c, t) in sorted(diff_stats.items())
            },
        }

    if out_path is not None:
        out_file = Path(out_path)
        out_file.parent.mkdir(parents=True, exist_ok=True)
        out_file.write_text(json.dumps(results, indent=2), encoding="utf-8")

    return results
