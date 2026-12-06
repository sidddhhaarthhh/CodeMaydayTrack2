"""End-to-end tests for question builder, adapters, evaluator, and reporter."""

import json
from fpaudit.adapters import parse_json_response
from fpaudit.cli import main


def test_parse_json_response_variants():
    obj, err = parse_json_response('{"count": 2}')
    assert obj == {"count": 2} and err is None

    obj2, err2 = parse_json_response('```json\n{"compliant_plan": "A"}\n```')
    assert obj2 == {"compliant_plan": "A"} and err2 is None

    obj3, err3 = parse_json_response("I think plan A is better.")
    assert obj3 is None and err3 is not None


def test_full_end_to_end_cli_pipeline(tmp_path):
    ds = tmp_path / "demo"
    val = tmp_path / "validation"
    q_file = ds / "questions.json"
    res_file = ds / "results.json"
    findings = tmp_path / "FINDINGS.md"
    dash = ds / "dashboard.html"

    assert main(["generate", "--num-plans", "6", "--seed", "42", "--out", str(ds)]) == 0
    assert main(["validate", "--in", str(ds), "--out", str(val)]) == 0
    assert main(["build-questions", "--in", str(ds), "--out", str(q_file)]) == 0
    assert main(["evaluate", "--questions", str(q_file), "--adapters", "mock,random,majority", "--seed", "42", "--out", str(res_file)]) == 0
    assert main(["report", "--results", str(res_file), "--findings", str(findings), "--dashboard", str(dash)]) == 0

    qs = json.loads(q_file.read_text(encoding="utf-8"))
    qtypes = {q["question_type"] for q in qs}
    assert qtypes == {"detect", "count", "localise", "measure", "paired_compare"}

    res = json.loads(res_file.read_text(encoding="utf-8"))
    assert set(res["adapters"].keys()) == {"mock", "random", "majority"}
    assert findings.exists() and "Evaluation Findings" in findings.read_text(encoding="utf-8")
    assert dash.exists() and "Evaluation Dashboard" in dash.read_text(encoding="utf-8")
