# Floorplan Egress Auditor (`fpaudit`)

**Innodata AI Hackathon — Track 2 (Visual Problem & Model Evaluation)**

Automated procedural benchmark for evaluating whether multimodal AI models can audit 2D architectural floorplans for fire-egress and accessibility violations.

> **Disclaimer:** The thresholds in `configs/rules.yaml` are simplified, illustrative benchmark values ONLY. They do **not** constitute legal, architectural, or building-code compliance advice. Real-world code limits vary by occupancy group, sprinklering, construction type, and jurisdiction.

## Quick Start

```bash
# Local setup
make setup
make test
make demo

# Docker
make docker-demo
```

## CLI Subcommands

- `python -m fpaudit generate`
- `python -m fpaudit validate`
- `python -m fpaudit build-questions`
- `python -m fpaudit evaluate`
- `python -m fpaudit report`
