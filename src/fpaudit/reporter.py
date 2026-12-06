"""Findings markdown and static HTML dashboard generator."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any


def generate_findings_md(results: dict[str, Any], out_path: str | Path) -> None:
    """Write docs/FINDINGS.md strictly from computed evaluation results."""
    adapters = results.get("adapters", {})
    lines = [
        "# Evaluation Findings",
        "",
        f"Evaluated on **{results.get('num_questions', 0)}** visual QA tasks (seed `{results.get('seed', 42)}`).",
        "",
        "> **Note on Baselines vs. Real Multimodal Models:** The `mock`, `random`, and `majority` adapters are deterministic, zero-credential baselines used to verify the evaluation pipeline and establish interpretability floors. Real multimodal model results (e.g. `anthropic`) are populated when running `make eval-real` with `ANTHROPIC_API_KEY` set.",
        "",
        "## 1. Overall Model Comparison",
        "",
        "| Adapter | Detect Acc | Macro F1 | Count Acc | Localise Acc | Measure MAE (ft) | Measure Tol Acc | Paired Compare Acc | Parse Fail Rate |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]

    for name, m in adapters.items():
        mae = f"{m['measure_mae_ft']:.2f}" if m["measure_mae_ft"] is not None else "N/A"
        lines.append(
            f"| `{name}` | {m['detect_binary_acc']:.1%} | {m['detect_macro_f1']:.3f} | "
            f"{m['count_exact_acc']:.1%} | {m['localise_exact_acc']:.1%} | {mae} | "
            f"{m['measure_within_tol_acc']:.1%} | {m['paired_compare_acc']:.1%} | {m['parse_failure_rate']:.1%} |"
        )

    lines.extend(["", "## 2. Per-Violation-Type F1 Breakdown", ""])
    lines.append("| Adapter | TRAVEL_DISTANCE | DOOR_SWING_OBSTRUCTION | CLEARANCE_WIDTH | DEAD_END |")
    lines.append("| --- | ---: | ---: | ---: | ---: |")
    for name, m in adapters.items():
        pv = m["per_violation_type"]
        lines.append(
            f"| `{name}` | {pv['TRAVEL_DISTANCE']['f1']:.3f} | "
            f"{pv['DOOR_SWING_OBSTRUCTION']['f1']:.3f} | "
            f"{pv['CLEARANCE_WIDTH']['f1']:.3f} | "
            f"{pv['DEAD_END']['f1']:.3f} |"
        )

    lines.extend(["", "## 3. Accuracy by Difficulty Level", ""])
    lines.append("| Adapter | Easy | Medium | Hard |")
    lines.append("| --- | ---: | ---: | ---: |")
    for name, m in adapters.items():
        bd = m["accuracy_by_difficulty"]
        lines.append(
            f"| `{name}` | {bd.get('easy', 0.0):.1%} | {bd.get('medium', 0.0):.1%} | {bd.get('hard', 0.0):.1%} |"
        )

    lines.extend(
        [
            "",
            "## 4. Real Multimodal Model Results (`make eval-real`)",
            "",
        ]
    )
    if "anthropic" in adapters:
        lines.append("Real `anthropic` adapter results are included in the tables above.")
    else:
        lines.append(
            "No real API model was run in this offline demo (`ANTHROPIC_API_KEY` not set). "
            "Run `make eval-real` with `ANTHROPIC_API_KEY` exported to append live multimodal results."
        )

    Path(out_path).parent.mkdir(parents=True, exist_ok=True)
    Path(out_path).write_text("\n".join(lines) + "\n", encoding="utf-8")


def generate_dashboard_html(results: dict[str, Any], out_path: str | Path) -> None:
    """Generate a self-contained static HTML dashboard from results JSON."""
    adapters = results.get("adapters", {})
    rows_html = []
    for name, m in adapters.items():
        mae = f"{m['measure_mae_ft']:.2f} ft" if m["measure_mae_ft"] is not None else "N/A"
        bd = m["accuracy_by_difficulty"]
        rows_html.append(
            f"<tr>"
            f"<td><strong>{name}</strong></td>"
            f"<td>{m['detect_binary_acc']:.1%}</td>"
            f"<td>{m['detect_macro_f1']:.3f}</td>"
            f"<td>{m['count_exact_acc']:.1%}</td>"
            f"<td>{m['localise_exact_acc']:.1%}</td>"
            f"<td>{mae}</td>"
            f"<td>{m['paired_compare_acc']:.1%}</td>"
            f"<td>{bd.get('easy', 0.0):.1%} / {bd.get('medium', 0.0):.1%} / {bd.get('hard', 0.0):.1%}</td>"
            f"</tr>"
        )

    bar_blocks = []
    for name, m in adapters.items():
        pct = round(m["detect_macro_f1"] * 100, 1)
        bar_blocks.append(
            f'<div class="bar-row"><span class="bar-label">{name}</span>'
            f'<div class="bar-track"><div class="bar-fill" style="width:{pct}%">{m["detect_macro_f1"]:.3f}</div></div></div>'
        )

    html = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8" />
<title>Floorplan Egress Auditor — Benchmark Dashboard</title>
<style>
  body {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; margin: 2rem auto; max-width: 1080px; color: #111827; background: #f9fafb; padding: 0 1rem; }}
  h1 {{ margin-bottom: 0.25rem; }}
  .subtitle {{ color: #4b5563; margin-bottom: 1.5rem; }}
  .card {{ background: #ffffff; border: 1px solid #e5e7eb; border-radius: 10px; padding: 1.25rem; margin-bottom: 1.5rem; box-shadow: 0 1px 2px rgba(0,0,0,0.04); }}
  table {{ width: 100%; border-collapse: collapse; font-size: 0.92rem; }}
  th, td {{ text-align: left; padding: 0.6rem 0.75rem; border-bottom: 1px solid #e5e7eb; }}
  th {{ background: #f3f4f6; font-weight: 600; }}
  .bar-row {{ display: flex; align-items: center; margin: 0.5rem 0; }}
  .bar-label {{ width: 110px; font-weight: 600; }}
  .bar-track {{ flex: 1; background: #e5e7eb; border-radius: 6px; overflow: hidden; height: 24px; }}
  .bar-fill {{ background: #2563eb; color: #fff; font-size: 0.82rem; line-height: 24px; padding-left: 8px; white-space: nowrap; }}
</style>
</head>
<body>
  <h1>Floorplan Egress Auditor — Evaluation Dashboard</h1>
  <div class="subtitle">Questions evaluated: <strong>{results.get("num_questions", 0)}</strong> | Seed: <code>{results.get("seed", 42)}</code></div>

  <div class="card">
    <h2>Detection Macro F1 by Adapter</h2>
    {"".join(bar_blocks)}
  </div>

  <div class="card">
    <h2>Detailed Benchmark Metrics</h2>
    <table>
      <thead>
        <tr>
          <th>Adapter</th>
          <th>Detect Acc</th>
          <th>Macro F1</th>
          <th>Count Acc</th>
          <th>Localise Acc</th>
          <th>Measure MAE</th>
          <th>Paired Compare</th>
          <th>Easy / Med / Hard</th>
        </tr>
      </thead>
      <tbody>
        {"".join(rows_html)}
      </tbody>
    </table>
  </div>
</body>
</html>
"""
    out_file = Path(out_path)
    out_file.parent.mkdir(parents=True, exist_ok=True)
    out_file.write_text(html, encoding="utf-8")


def write_reports(results_path: str | Path, findings_path: str | Path, dashboard_path: str | Path) -> None:
    results = json.loads(Path(results_path).read_text(encoding="utf-8"))
    generate_findings_md(results, findings_path)
    generate_dashboard_html(results, dashboard_path)
