"""CLI smoke tests."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from agent_run_diff.cli import main


def _write_runs(path: Path, runs: list[dict]) -> None:
    path.write_text("\n".join(json.dumps(r) for r in runs))


def test_cli_clean_run_exits_zero(tmp_path: Path, capsys: pytest.CaptureFixture) -> None:
    base = tmp_path / "base.jsonl"
    curr = tmp_path / "curr.jsonl"
    _write_runs(base, [{"run_id": "r1", "case_id": "c1", "status": "success", "final_output": "hi"}])
    _write_runs(curr, [{"run_id": "r2", "case_id": "c1", "status": "success", "final_output": "hi"}])
    rc = main([str(base), str(curr)])
    assert rc == 0
    out = capsys.readouterr().out
    assert "No regressions detected" in out


def test_cli_regression_exits_one(tmp_path: Path, capsys: pytest.CaptureFixture) -> None:
    base = tmp_path / "base.jsonl"
    curr = tmp_path / "curr.jsonl"
    _write_runs(base, [{"run_id": "r1", "case_id": "c1", "status": "success", "final_output": "hello"}])
    _write_runs(
        curr,
        [{"run_id": "r2", "case_id": "c1", "status": "failed", "final_output": "error"}],
    )
    rc = main([str(base), str(curr)])
    assert rc == 1
    out = capsys.readouterr().out
    assert "Success losses" in out


def test_cli_json_format(tmp_path: Path, capsys: pytest.CaptureFixture) -> None:
    base = tmp_path / "base.jsonl"
    curr = tmp_path / "curr.jsonl"
    _write_runs(base, [{"run_id": "r1", "case_id": "c1", "status": "success"}])
    _write_runs(curr, [{"run_id": "r2", "case_id": "c1", "status": "failed"}])
    rc = main([str(base), str(curr), "--format", "json"])
    assert rc == 1
    data = json.loads(capsys.readouterr().out)
    assert data["has_regressions"] is True
    assert data["success_losses"]


def test_cli_custom_cost_threshold(tmp_path: Path, capsys: pytest.CaptureFixture) -> None:
    base = tmp_path / "base.jsonl"
    curr = tmp_path / "curr.jsonl"
    # 1.05x cost — below default 1.3x threshold
    _write_runs(
        base,
        [{"run_id": "r1", "case_id": "c1", "status": "success", "total_cost_usd": 1.00}],
    )
    _write_runs(
        curr,
        [{"run_id": "r2", "case_id": "c1", "status": "success", "total_cost_usd": 1.05}],
    )
    # At default 1.3 no cost bloat. Lower threshold to 1.04 → triggers.
    rc = main([str(base), str(curr), "--cost-ratio", "1.04", "--format", "json"])
    assert rc == 1
    data = json.loads(capsys.readouterr().out)
    assert data["cost_bloat"]


def test_cli_missing_file_exits_two(tmp_path: Path) -> None:
    base = tmp_path / "base.jsonl"
    base.write_text("{}")
    rc = main([str(base), "/does/not/exist.jsonl"])
    assert rc == 2


def test_cli_bad_json_exits_two(tmp_path: Path) -> None:
    base = tmp_path / "base.jsonl"
    curr = tmp_path / "curr.jsonl"
    base.write_text("{ broken")
    curr.write_text("{}")
    rc = main([str(base), str(curr)])
    assert rc == 2
