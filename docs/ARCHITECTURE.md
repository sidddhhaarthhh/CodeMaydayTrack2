# Architecture — Floorplan Egress Auditor

The benchmark is structured into three decoupled layers so that **ground truth is 100% deterministic** and **never depends on an LLM or human annotation**.

```mermaid
flowchart TB
    subgraph L1["1. Generation Layer"]
        CFG_D["configs/difficulty.yaml"] --> GEN["Procedural Layout Generator (generator.py)"]
        GEN --> INJ["Parametric Violation Injector (generator.py)"]
        INJ --> PAIR["Paired Plans: Violating + Fixed Twin"]
        PAIR --> REN["2D Architectural Renderer + Degradations (renderer.py)"]
    end

    subgraph L2["2. Truth & Validation Layer"]
        CFG_R["configs/rules.yaml"] --> ENG["Geometry & Rule Engine: Shapely + NetworkX (rules.py)"]
        PAIR --> ENG
        ENG --> GT["Exact Ground Truth JSON (AuditResult)"]
        GT --> VAL["Validation Gates: Injection Agreement, Twin Check, Determinism, Scale-Bar, Mutation (validator.py)"]
        REN --> VAL
        VAL --> LOGS["validation/summary.md & failures.log"]
    end

    subgraph L3["3. Evaluation & Reporting Layer"]
        VAL --> QB["Visual QA Builder: detect, count, localise, measure, paired_compare (questions.py)"]
        QB --> ADP["Model Adapters: mock, random, majority, anthropic (adapters.py)"]
        ADP --> EVAL["Strict JSON Parser & Scorer (evaluator.py)"]
        EVAL --> RES["results.json"]
        RES --> REP["Reporter (reporter.py)"]
        REP --> FIND["docs/FINDINGS.md"]
        REP --> DASH["Static HTML Dashboard (dashboard.html)"]
    end
```
