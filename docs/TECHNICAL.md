# Technical Report — Floorplan Egress Auditor

## 1. Design Decisions

- **Deterministic Geometry-First Ground Truth:** Rather than labelling images with LLMs or manual annotation, every floorplan is represented as an explicit 2D coordinate model (`src/fpaudit/models.py`) in real-world feet. The rule engine (`src/fpaudit/rules.py`) constructs a `shapely` + `networkx` walkable navigation graph and quarter-circle door swing geometries to compute exact, reproducible violations.
- **Paired Counterfactual Twins:** Every violating plan is paired with a compliant fixed twin (`*_viol` and `*_fixed`). This prevents models from relying on superficial visual priors and directly tests whether they understand the underlying spatial rule.
- **Zero-Server Static Outputs:** Rendering uses `matplotlib` (`Agg` backend) + `Pillow` (no system-level `cairo` dependency), and reporting outputs a self-contained static HTML dashboard (`dashboard.html`) alongside `docs/FINDINGS.md`.
- **Strict JSON Evaluation:** All model adapters are prompted for strict JSON. Parse failures are explicitly counted as incorrect and logged rather than silently ignored.

## 2. Core Assumptions

1. **Benchmark Rule Set (Non-Legal):** Thresholds in `configs/rules.yaml` (`max_travel_distance_ft: 200.0`, `min_corridor_width_in: 44.0`, `min_accessible_route_width_in: 36.0`, `min_door_clear_width_in: 32.0`, `max_dead_end_ft: 20.0`, `wheelchair_turning_circle_in: 60.0`) are simplified, illustrative benchmark values and **do not** constitute legal or building-code compliance advice.
2. **Walkable Travel Distance Definition:** Travel distance from a room is measured from the room's farthest corner to its door, plus the shortest `networkx` path along corridor centerlines to the nearest `EXIT`.
3. **Door Swing Modelling:** Each door's 90-degree swing arc is modelled as a 16-segment `shapely` quarter-circle polygon. Exit doors swinging against `egress_direction` are flagged immediately; interior doors are flagged if their swing arc intrudes into a corridor and reduces remaining clear width below `min_accessible_route_width_in`.
4. **Offline Demo Baselines:** Because no API credentials are bundled, `make demo` evaluates three zero-credential adapters (`mock`, `random`, `majority`) to verify the full pipeline end to end. Real multimodal evaluation is supported via `make eval-real` when `ANTHROPIC_API_KEY` is exported.
5. **Validation Rejections & Negative Controls:** In a normal generation run, 0 plans are rejected because the violation injector and rule engine share the same geometry model (`src/fpaudit/models.py`) and coordinate conventions. To prove the validation gates actively catch inconsistencies, `fpaudit validate` also runs 4 **negative controls** (deliberately corrupting valid plans by flipping an exit door swing, narrowing a corridor below 44 in, removing a required second exit, and moving an exit door past `max_travel_distance_ft`) and logs their rejections to `validation/failures.log` and `validation/summary.md`.

## 3. Reused Components & Pinned Stack

| Component | Version | Purpose |
| --- | --- | --- |
| Python | 3.11+ | Runtime |
| `shapely` | 2.0.6 | 2D polygon geometry, intersections, door swing arcs |
| `networkx` | 3.4.2 | Walkable navigation graph & shortest-path travel distance |
| `numpy` | 2.1.3 | Deterministic Gaussian scan noise |
| `pydantic` | 2.10.3 | Typed geometry, rule config, and audit schemas |
| `PyYAML` | 6.0.2 | Parameterised `rules.yaml` and `difficulty.yaml` |
| `Pillow` | 11.0.0 | Image rotation, Gaussian blur, PNG export |
| `matplotlib` | 3.9.3 | Vector-to-raster architectural floorplan rendering (`Agg`) |
| `anthropic` | 0.40.0 | Optional Claude Vision multimodal adapter |
| `pytest` | 8.3.4 | Unit, determinism, mutation, and end-to-end tests |

## 4. Task Variation Strategy (`configs/difficulty.yaml`)

Tasks vary across three difficulty presets (`easy`, `medium`, `hard`) along structural and visual axes:
- **Structural:** room count (`4–6` up to `8–12`), simultaneous violations (`1` up to `2–3`), and distractor furniture (`desk`, `table`, `chair`).
- **Visual Degradations:** scale-bar units (`imperial` vs. `metric`), image rotation (`0°`, `90°`, `15°` tilt), label density (`full` vs. `minimal`), Gaussian blur (`0.0` to `0.9`), line-weight jitter (`0.0` to `0.5`), and scan noise (`0.0` to `10.0` std).

## 5. Model Choices & Adapter Architecture

All models implement `ModelAdapter.predict(question: Question) -> str` in `src/fpaudit/adapters.py`:
- `mock`: Synthetic reference baseline simulating difficulty-dependent accuracy decay and realistic failure modes (e.g. lower recall on `CLEARANCE_WIDTH` under blur/noise).
- `random`: Seeded uniform random baseline.
- `majority`: Constant majority-class baseline.
- `anthropic`: Real multimodal Claude Vision adapter (`claude-3-5-sonnet-20241022` by default), activated only when `ANTHROPIC_API_KEY` is set.

## 6. Limitations

- Floorplans currently use rectilinear room-and-corridor layouts rather than arbitrary CAD polygons or multi-story stairwells.
- `measure` questions query travel distance from `R1` to the nearest exit; multi-room measurement aggregation is a natural extension.

## 7. Declared Tools and Models

- **AI Coding Agent:** Antigravity (Google DeepMind) — Gemini 4 Hydrogen (Medium), used for scaffolding, code generation, test authoring, and documentation in this repository.
- **Optional Multimodal Evaluation Model:** Anthropic Claude (`claude-3-5-sonnet-20241022` via `anthropic==0.40.0`), invoked only when `ANTHROPIC_API_KEY` is provided by the user.
- **Deterministic Libraries:** `shapely`, `networkx`, `numpy`, `pydantic`, `PyYAML`, `Pillow`, `matplotlib`, `pytest` (all pinned in `requirements.txt`).
