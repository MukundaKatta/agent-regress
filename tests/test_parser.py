"""Parser tests — cover snake_case, camelCase, and common field aliases."""

from __future__ import annotations

import json
from pathlib import Path

from agent_run_diff.parser import parse_run, parse_runs_file, parse_runs_text


def test_parse_minimal_snake_case() -> None:
    r = parse_run(
        {
            "run_id": "r1",
            "case_id": "login-flow",
            "status": "success",
            "final_output": "done",
        }
    )
    assert r is not None
    assert r.run_id == "r1"
    assert r.case_id == "login-flow"
    assert r.succeeded


def test_parse_camel_case_aliases() -> None:
    r = parse_run({"runId": "r1", "caseId": "case-a", "status": "passed"})
    assert r is not None
    assert r.run_id == "r1"
    assert r.case_id == "case-a"
    assert r.succeeded


def test_parse_defaults_case_id_to_run_id() -> None:
    r = parse_run({"run_id": "r42", "status": "success"})
    assert r is not None
    assert r.case_id == "r42"


def test_parse_steps_and_totals_computed() -> None:
    r = parse_run(
        {
            "run_id": "r",
            "case_id": "c",
            "status": "success",
            "steps": [
                {"type": "tool_call", "tool_name": "fetch", "latency_ms": 500, "cost_usd": 0.02},
                {"type": "tool_call", "tool_name": "summarize", "latency_ms": 800, "cost_usd": 0.05},
            ],
        }
    )
    assert r is not None
    assert r.step_count == 2
    assert r.total_latency_ms == 1300
    assert abs(r.total_cost_usd - 0.07) < 1e-9


def test_parse_final_output_non_string_stringified() -> None:
    r = parse_run({"run_id": "r", "case_id": "c", "output": {"foo": "bar"}})
    assert r is not None
    assert '"foo"' in r.final_output


def test_parse_step_error_from_dict() -> None:
    r = parse_run(
        {
            "run_id": "r",
            "case_id": "c",
            "steps": [{"tool_name": "x", "error": {"message": "boom"}}],
        }
    )
    assert r is not None
    assert r.steps[0].error == "boom"


def test_parse_jsonl_file(tmp_path: Path) -> None:
    p = tmp_path / "runs.jsonl"
    p.write_text(
        "\n".join(
            [
                json.dumps({"run_id": "r1", "case_id": "c1", "status": "success"}),
                json.dumps({"run_id": "r2", "case_id": "c2", "status": "failed"}),
                "",  # blank line tolerated
            ]
        )
    )
    runs = parse_runs_file(p)
    assert len(runs) == 2
    assert {r.case_id for r in runs} == {"c1", "c2"}


def test_parse_json_array() -> None:
    text = json.dumps([{"run_id": "a", "case_id": "x"}, {"run_id": "b", "case_id": "y"}])
    runs = parse_runs_text(text)
    assert len(runs) == 2


def test_parse_status_aliases() -> None:
    assert parse_run({"run_id": "r", "status": "passed"}).succeeded
    assert parse_run({"run_id": "r", "status": "OK"}).succeeded
    assert not parse_run({"run_id": "r", "status": "failed"}).succeeded
