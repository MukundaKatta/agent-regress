"""Analyzer tests — one per regression axis, plus the aggregator."""

from __future__ import annotations

from agent_run_diff.analyzers import (
    DEFAULTS,
    Thresholds,
    analyze,
    analyze_cost_bloat,
    analyze_latency_bloat,
    analyze_new_errors,
    analyze_output_drift,
    analyze_step_bloat,
    analyze_success_loss,
    analyze_tool_failures,
)
from agent_run_diff.models import Run, Step


def _run(
    case_id: str,
    status: str = "success",
    steps: list[Step] | None = None,
    final_output: str = "",
    latency_ms: float = 0,
    cost_usd: float = 0,
    run_error: str | None = None,
) -> Run:
    return Run(
        run_id=f"run-{case_id}",
        case_id=case_id,
        status=status,
        final_output=final_output,
        steps=steps or [],
        total_latency_ms=latency_ms,
        total_cost_usd=cost_usd,
        error=run_error,
    )


def _step(tool: str | None = None, error: str | None = None, latency: float = 0, cost: float = 0) -> Step:
    return Step(index=0, type="tool_call", tool_name=tool, error=error, latency_ms=latency, cost_usd=cost)


# ---------- success loss ----------


def test_success_loss_flags_pass_to_fail() -> None:
    base = {"c1": _run("c1", status="success")}
    curr = {"c1": _run("c1", status="failed")}
    losses, gains = analyze_success_loss(base, curr)
    assert len(losses) == 1
    assert losses[0].case_id == "c1"
    assert gains == []


def test_success_loss_flags_gains() -> None:
    base = {"c1": _run("c1", status="failed")}
    curr = {"c1": _run("c1", status="success")}
    losses, gains = analyze_success_loss(base, curr)
    assert losses == []
    assert len(gains) == 1


def test_success_loss_ignores_missing_cases() -> None:
    base = {"c1": _run("c1", status="success")}
    curr = {"c2": _run("c2", status="success")}
    losses, gains = analyze_success_loss(base, curr)
    assert losses == [] and gains == []


# ---------- new errors ----------


def test_new_errors_surfaces_only_new_signatures() -> None:
    base = [_run("c1", steps=[_step(tool="fetch", error="Timeout after 1000ms")])]
    curr = [
        _run("c1", steps=[_step(tool="fetch", error="Timeout after 5000ms")]),  # same sig (numbers collapsed)
        _run("c2", steps=[_step(tool="llm", error="Rate limit exceeded")]),
    ]
    new_sigs = analyze_new_errors(base, curr)
    assert any("Rate limit exceeded" in s for s in new_sigs)
    assert not any("Timeout" in s for s in new_sigs)


def test_new_errors_handles_run_level_error() -> None:
    base: list[Run] = []
    curr = [_run("c1", status="error", run_error="KeyError: 'foo'")]
    new_sigs = analyze_new_errors(base, curr)
    assert any("KeyError" in s for s in new_sigs)


# ---------- tool failures ----------


def test_tool_failure_diff_shows_rises() -> None:
    base = [_run("c1", steps=[_step(tool="fetch", error="x")])]
    curr = [
        _run("c1", steps=[_step(tool="fetch", error="x")]),
        _run("c2", steps=[_step(tool="fetch", error="y")]),
        _run("c3", steps=[_step(tool="fetch", error="z")]),
    ]
    diffs = analyze_tool_failures(base, curr)
    assert len(diffs) == 1
    assert diffs[0].tool_name == "fetch"
    assert diffs[0].baseline_failures == 1
    assert diffs[0].current_failures == 3


def test_tool_failure_diff_no_rise_no_report() -> None:
    base = [_run("c1", steps=[_step(tool="fetch", error="x")])]
    curr = [_run("c1", steps=[_step(tool="fetch", error="y")])]
    assert analyze_tool_failures(base, curr) == []


# ---------- output drift ----------


def test_output_drift_flagged_when_below_threshold() -> None:
    base = {"c1": _run("c1", status="success", final_output="the quick brown fox")}
    curr = {"c1": _run("c1", status="success", final_output="completely different words here nothing")}
    drifts = analyze_output_drift(base, curr, Thresholds(output_drift_f1=0.9))
    assert len(drifts) == 1


def test_output_drift_skipped_when_status_differs() -> None:
    base = {"c1": _run("c1", status="success", final_output="a")}
    curr = {"c1": _run("c1", status="failed", final_output="a")}
    # status difference belongs to success_loss, not drift
    assert analyze_output_drift(base, curr, DEFAULTS) == []


# ---------- step bloat ----------


def test_step_bloat_flagged_above_ratio() -> None:
    base = {"c1": _run("c1", steps=[_step() for _ in range(2)])}
    curr = {"c1": _run("c1", steps=[_step() for _ in range(6)])}
    bloat = analyze_step_bloat(base, curr, Thresholds(step_ratio=1.3))
    assert len(bloat) == 1
    assert bloat[0][3] == 3.0


def test_step_bloat_skipped_when_baseline_zero_steps() -> None:
    base = {"c1": _run("c1", steps=[])}
    curr = {"c1": _run("c1", steps=[_step() for _ in range(5)])}
    assert analyze_step_bloat(base, curr, DEFAULTS) == []


# ---------- latency bloat ----------


def test_latency_bloat_flagged() -> None:
    base = {"c1": _run("c1", latency_ms=1000)}
    curr = {"c1": _run("c1", latency_ms=2000)}
    out = analyze_latency_bloat(base, curr, Thresholds(latency_ratio=1.5, min_absolute_latency_ms=100))
    assert len(out) == 1
    assert out[0][3] == 2.0


def test_latency_bloat_below_floor_skipped() -> None:
    base = {"c1": _run("c1", latency_ms=10)}
    curr = {"c1": _run("c1", latency_ms=100)}  # 10x but below floor
    out = analyze_latency_bloat(base, curr, Thresholds(latency_ratio=1.3, min_absolute_latency_ms=100))
    assert out == []


# ---------- cost bloat ----------


def test_cost_bloat_flagged() -> None:
    base = {"c1": _run("c1", cost_usd=0.10)}
    curr = {"c1": _run("c1", cost_usd=0.25)}
    out = analyze_cost_bloat(base, curr, Thresholds(cost_ratio=2.0, min_absolute_cost_usd=0.001))
    assert len(out) == 1


# ---------- aggregator ----------


def test_analyze_aggregates_and_flags_has_regressions() -> None:
    base = [_run("c1", status="success", final_output="hello world")]
    curr = [_run("c1", status="failed", final_output="hello world")]
    r = analyze(base, curr)
    assert r.has_regressions
    assert len(r.success_losses) == 1
    assert r.baseline_pass_rate == 1.0
    assert r.current_pass_rate == 0.0


def test_analyze_clean_run_reports_no_regressions() -> None:
    base = [_run("c1", status="success", final_output="hi")]
    curr = [_run("c1", status="success", final_output="hi")]
    r = analyze(base, curr)
    assert not r.has_regressions


def test_analyze_baseline_only_cases_counted_as_regression() -> None:
    base = [_run("c1", status="success"), _run("c2", status="success")]
    curr = [_run("c1", status="success")]
    r = analyze(base, curr)
    # c2 vanished from the current run; treated as a regression signal
    assert "c2" in r.baseline_only_cases
    assert r.has_regressions
