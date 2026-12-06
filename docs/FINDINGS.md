# Evaluation Findings

Evaluated on **80** visual QA tasks (seed `42`).

> **Note on Baselines vs. Real Multimodal Models:** The `mock`, `random`, and `majority` adapters are deterministic, zero-credential baselines used to verify the evaluation pipeline and establish interpretability floors. Real multimodal model results (e.g. `anthropic`) are populated when running `make eval-real` with `ANTHROPIC_API_KEY` set.

## 1. Overall Model Comparison

| Adapter | Detect Acc | Macro F1 | Count Acc | Localise Acc | Measure MAE (ft) | Measure Tol Acc | Paired Compare Acc | Parse Fail Rate |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `mock` | 85.0% | 0.762 | 75.0% | 80.0% | 11.95 | 90.0% | 70.0% | 0.0% |
| `random` | 40.0% | 0.050 | 50.0% | 10.0% | 79.42 | 10.0% | 70.0% | 0.0% |
| `majority` | 50.0% | 0.000 | 75.0% | 10.0% | 61.62 | 15.0% | 40.0% | 0.0% |

## 2. Per-Violation-Type F1 Breakdown

| Adapter | TRAVEL_DISTANCE | DOOR_SWING_OBSTRUCTION | CLEARANCE_WIDTH | DEAD_END |
| --- | ---: | ---: | ---: | ---: |
| `mock` | 0.800 | 0.750 | 1.000 | 0.500 |
| `random` | 0.000 | 0.200 | 0.000 | 0.000 |
| `majority` | 0.000 | 0.000 | 0.000 | 0.000 |

## 3. Accuracy by Difficulty Level

| Adapter | Easy | Medium | Hard |
| --- | ---: | ---: | ---: |
| `mock` | 93.8% | 70.8% | 66.7% |
| `random` | 28.1% | 20.8% | 37.5% |
| `majority` | 43.8% | 41.7% | 37.5% |

## 4. Real Multimodal Model Results (`make eval-real`)

No real API model was run in this offline demo (`ANTHROPIC_API_KEY` not set). Run `make eval-real` with `ANTHROPIC_API_KEY` exported to append live multimodal results.
