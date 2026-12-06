# Floorplan Egress Auditor (`fpaudit`)

**Innodata AI Hackathon — Track 2 (Visual Problem & Model Evaluation)**

An automated, deterministic benchmark pipeline that procedurally generates 2D architectural floorplans with injected fire-egress and accessibility violations, computes exact geometric ground truth, renders plans with tunable visual degradations, and evaluates multimodal AI models on verifiable visual QA tasks.

> **Disclaimer:** The thresholds in [`configs/rules.yaml`](configs/rules.yaml) are simplified, illustrative benchmark values ONLY. They do **not** constitute legal, architectural, or building-code compliance advice. Real-world limits vary by occupancy group, sprinklering, construction type, and jurisdiction.

---

## Quick Start

### Local

```bash
make setup
make test
make demo
```

### Docker (Clean Reproducible Environment)

```bash
make docker-demo
```

### Optional Real Multimodal Evaluation

Copy `.env.example` to `.env`, set `ANTHROPIC_API_KEY`, and run:

```bash
export ANTHROPIC_API_KEY=sk-ant-...
make eval-real
```

---

## Repository Layout

```text
floorplan-egress-auditor/
├── configs/
│   ├── rules.yaml            # Parameterised benchmark rule thresholds
│   └── difficulty.yaml       # Easy / medium / hard structural & visual presets
├── src/fpaudit/
│   ├── models.py             # Pydantic geometry & audit schemas
│   ├── rules.py              # Deterministic Shapely + NetworkX rule engine
│   ├── generator.py          # Seeded procedural layout generator & violation injector
│   ├── renderer.py           # Matplotlib/Pillow 2D renderer + scale-bar sanity check
│   ├── validator.py          # Automated validation gates & mutation check
│   ├── questions.py          # 5-type visual QA builder
│   ├── adapters.py           # Model adapters (mock, random, majority, anthropic)
│   ├── evaluator.py          # Strict JSON parser & benchmark scorer
│   ├── reporter.py           # Markdown findings & static HTML dashboard generator
│   └── cli.py                # `fpaudit` CLI entrypoint
├── tests/                    # Unit, generator, renderer, mutation, and E2E tests
├── samples/                  # Committed sample plans, images, truth, and results
├── validation/               # Committed validation summary, failure log, and pytest log
├── docs/
│   ├── ARCHITECTURE.md       # 3-layer Mermaid architecture diagram
│   ├── TECHNICAL.md          # Design decisions, assumptions, declared tools/models
│   └── FINDINGS.md           # Auto-generated evaluation findings
├── Dockerfile
├── Makefile
├── pyproject.toml
└── requirements.txt          # Pinned dependencies
```

---

## Hackathon Requirements Checklist

| Requirement | How It Is Met | Evidence |
| --- | --- | --- |
| Runnable source code | Clean Python 3.11+ package, pinned `requirements.txt`, `Dockerfile`, `Makefile` | [`pyproject.toml`](pyproject.toml), [`Dockerfile`](Dockerfile) |
| Deterministic ground truth | Pure `shapely` + `networkx` rule engine; zero LLM/human labels | [`src/fpaudit/rules.py`](src/fpaudit/rules.py) |
| Procedural generator & paired twins | Seeded generator + parametric injector emitting `*_viol` and `*_fixed` twins | [`src/fpaudit/generator.py`](src/fpaudit/generator.py) |
| Sample outputs | Committed PNGs, plan/truth JSONs, questions, results, and dashboard | [`samples/`](samples/) |
| Validation evidence | Automated `validate` gates, `summary.md`, `failures.log`, `pytest_output.log` | [`validation/`](validation/) |
| Technical explanation | Design decisions, assumptions, variation strategy, declared tools & models | [`docs/TECHNICAL.md`](docs/TECHNICAL.md) |
| Architecture & findings | 3-layer Mermaid diagram and auto-generated findings report | [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md), [`docs/FINDINGS.md`](docs/FINDINGS.md) |
| One-command walkthrough demo | `make demo` or `make docker-demo` completes end to end in under ~30 seconds | [`Makefile`](Makefile) |

---

## Reproducing Results

Running `make demo` executes the full 5-stage pipeline with fixed seed `42`:

1. `python -m fpaudit generate --num-plans 20 --seed 42 --out outputs/demo`
2. `python -m fpaudit validate --in outputs/demo --out validation`
3. `python -m fpaudit build-questions --in outputs/demo --out outputs/demo/questions.json`
4. `python -m fpaudit evaluate --questions outputs/demo/questions.json --adapters mock,random,majority --seed 42 --out outputs/demo/results.json`
5. `python -m fpaudit report --results outputs/demo/results.json --findings docs/FINDINGS.md --dashboard outputs/demo/dashboard.html`
