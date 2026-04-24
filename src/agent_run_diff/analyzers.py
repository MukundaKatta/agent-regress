"""The 7 regression analyzers, wired together by ``analyze``.

Each analyzer is a pure function over two lists of ``Run``. Together they
produce a ``RegressionReport``. All thresholds are configurable via
``Thresholds``; defaults are transparent (1.3x bloat detection, 0.7 output
drift F1, etc.) rather than tuned to a proprietary metric.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from agent_run_diff.models import (
    CaseRegression,
    RegressionReport,
    Run,
    Step,
    ToolFailureDiff,
)


# ---------- Thresholds ----------


@dataclass(frozen=True)
class Thresholds:
    step_ratio: float = 1.3          # step_count_current / step_count_baseline
    latency_ratio: float = 1.3       # wall-clock ratio
    cost_ratio: float = 1.3          # USD ratio
    output_drift_f1: float = 0.7     # flag if F1(baseline_output, current_output) < this
    min_absolute_latency_ms: float = 100.0  # don't flag latency diffs on trivially short runs
    min_absolute_cost_usd: float = 0.001    # don't flag cost diffs on trivially cheap runs


DEFAULTS = Thresholds()


# ---------- Token-F1 (re-implemented here for zero deps) ----------


def _tokenize(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", text.lower())


def _token_f1(a: str, b: str) -> float:
    ta = _tokenize(a)
    tb = _tokenize(b)
    if not ta and not tb:
        return 1.0
    if not ta or not tb:
        return 0.0
    expected_counts: dict[str, int] = {}
    for t in tb:
        expected_counts[t] = expected_counts.get(t, 0) + 1
    overlap = 0
    for t in ta:
        if expected_counts.get(t, 0) > 0:
            overlap += 1
            expected_counts[t] -= 1
    precision = overlap / len(ta)
    recall = overlap / len(tb)
    if precision + recall == 0:
        return 0.0
    return (2 * precision * recall) / (precision + recall)


# ---------- Helpers ----------


def _index_runs(runs: list[Run]) -> dict[str, Run]:
    """When duplicate case_ids exist within a set, keep the last occurrence."""
    out: dict[str, Run] = {}
    for r in runs:
        out[r.case_id] = r
    return out


def _error_signature(step: Step) -> str:
    """A short, comparable signature for an error message.

    Collapses numbers and UUIDs so transient, case-specific IDs don't explode
    the signature space. ``Timeout after 5300ms connecting to X-abc-123`` and
    ``Timeout after 4200ms connecting to X-def-456`` hash to the same signature.
    """
    if not step.error:
        return ""
    s = step.error.strip()
    # Collapse ID-like hex/uuid runs first (longer match wins), then any digits.
    # \b\d+\b doesn't match "1000" inside "1000ms" because "m" is a word char, so
    # we use the non-boundary form.
    s = re.sub(r"[a-fA-F0-9\-]{8,}", "ID", s)
    s = re.sub(r"\d+", "N", s)
    s = re.sub(r"\s+", " ", s)
    return s[:160]


# ---------- The 7 analyzers ----------


def analyze_success_loss(
    base: dict[str, Run], curr: dict[str, Run]
) -> tuple[list[CaseRegression], list[CaseRegression]]:
    """1. Cases that passed in baseline but not in current (regression),
    plus cases that flipped the other way (improvement)."""
    losses: list[CaseRegression] = []
    gains: list[CaseRegression] = []
    for case_id in sorted(set(base) & set(curr)):
        b = base[case_id]
        c = curr[case_id]
        if b.succeeded and not c.succeeded:
            losses.append(
                CaseRegression(
                    case_id=case_id,
                    reasons=[f"status: {b.status} → {c.status}"],
                    baseline_succeeded=True,
                    current_succeeded=False,
                )
            )
        elif not b.succeeded and c.succeeded:
            gains.append(
                CaseRegression(
                    case_id=case_id,
                    reasons=[f"status: {b.status} → {c.status}"],
                    baseline_succeeded=False,
                    current_succeeded=True,
                )
            )
    return losses, gains


def analyze_new_errors(base: list[Run], curr: list[Run]) -> list[str]:
    """2. Error signatures appearing in current but not in baseline."""
    base_sigs: set[str] = set()
    for r in base:
        if r.error:
            base_sigs.add(_error_signature(Step(index=-1, type="run", error=r.error)))
        for s in r.steps:
            if s.error:
                base_sigs.add(_error_signature(s))
    curr_sigs: set[str] = set()
    for r in curr:
        if r.error:
            curr_sigs.add(_error_signature(Step(index=-1, type="run", error=r.error)))
        for s in r.steps:
            if s.error:
                curr_sigs.add(_error_signature(s))
    new_only = sorted(curr_sigs - base_sigs - {""})
    return new_only


def analyze_tool_failures(base: list[Run], curr: list[Run]) -> list[ToolFailureDiff]:
    """3. Tool names that have more failures in current than baseline."""
    base_counts: dict[str, int] = {}
    curr_counts: dict[str, int] = {}
    curr_errors_by_tool: dict[str, list[str]] = {}

    for r in base:
        for s in r.failed_tool_calls:
            if s.tool_name:
                base_counts[s.tool_name] = base_counts.get(s.tool_name, 0) + 1
    for r in curr:
        for s in r.failed_tool_calls:
            if s.tool_name:
                curr_counts[s.tool_name] = curr_counts.get(s.tool_name, 0) + 1
                curr_errors_by_tool.setdefault(s.tool_name, []).append(
                    _error_signature(s)
                )

    diffs: list[ToolFailureDiff] = []
    for tool, cur_n in curr_counts.items():
        base_n = base_counts.get(tool, 0)
        if cur_n > base_n:
            # Sample up to 3 distinct error signatures for this tool
            seen: set[str] = set()
            samples: list[str] = []
            for sig in curr_errors_by_tool.get(tool, []):
                if sig and sig not in seen:
                    samples.append(sig)
                    seen.add(sig)
                if len(samples) >= 3:
                    break
            diffs.append(
                ToolFailureDiff(
                    tool_name=tool,
                    baseline_failures=base_n,
                    current_failures=cur_n,
                    new_error_samples=samples,
                )
            )
    diffs.sort(key=lambda d: (-(d.current_failures - d.baseline_failures), d.tool_name))
    return diffs


def analyze_output_drift(
    base: dict[str, Run], curr: dict[str, Run], thresholds: Thresholds
) -> list[CaseRegression]:
    """4. For cases where both runs succeeded, token-F1 on final_output below
    the drift threshold. Cases where status differs are the domain of #1."""
    drifts: list[CaseRegression] = []
    for case_id in sorted(set(base) & set(curr)):
        b = base[case_id]
        c = curr[case_id]
        if not (b.succeeded and c.succeeded):
            continue
        f1 = _token_f1(b.final_output or "", c.final_output or "")
        if f1 < thresholds.output_drift_f1:
            drifts.append(
                CaseRegression(
                    case_id=case_id,
                    reasons=[f"output token-F1 = {f1:.3f} < {thresholds.output_drift_f1}"],
                    baseline_succeeded=True,
                    current_succeeded=True,
                    output_drift_f1=round(f1, 4),
                )
            )
    drifts.sort(key=lambda d: d.output_drift_f1 or 0.0)
    return drifts


def analyze_step_bloat(
    base: dict[str, Run], curr: dict[str, Run], thresholds: Thresholds
) -> list[tuple[str, int, int, float]]:
    """5. Step-count ratio above threshold (current / baseline)."""
    out: list[tuple[str, int, int, float]] = []
    for case_id in sorted(set(base) & set(curr)):
        b = base[case_id]
        c = curr[case_id]
        if b.step_count == 0:
            continue
        ratio = c.step_count / b.step_count
        if ratio >= thresholds.step_ratio:
            out.append((case_id, b.step_count, c.step_count, round(ratio, 3)))
    out.sort(key=lambda x: -x[3])
    return out


def analyze_latency_bloat(
    base: dict[str, Run], curr: dict[str, Run], thresholds: Thresholds
) -> list[tuple[str, float, float, float]]:
    """6. Wall-clock latency ratio above threshold (with a minimum absolute
    floor to avoid flagging trivially short runs)."""
    out: list[tuple[str, float, float, float]] = []
    for case_id in sorted(set(base) & set(curr)):
        b = base[case_id]
        c = curr[case_id]
        if b.total_latency_ms < thresholds.min_absolute_latency_ms or b.total_latency_ms == 0:
            continue
        ratio = c.total_latency_ms / b.total_latency_ms
        if ratio >= thresholds.latency_ratio:
            out.append(
                (case_id, round(b.total_latency_ms, 1), round(c.total_latency_ms, 1), round(ratio, 3))
            )
    out.sort(key=lambda x: -x[3])
    return out


def analyze_cost_bloat(
    base: dict[str, Run], curr: dict[str, Run], thresholds: Thresholds
) -> list[tuple[str, float, float, float]]:
    """7. Cost ratio above threshold (with a minimum absolute floor)."""
    out: list[tuple[str, float, float, float]] = []
    for case_id in sorted(set(base) & set(curr)):
        b = base[case_id]
        c = curr[case_id]
        if b.total_cost_usd < thresholds.min_absolute_cost_usd or b.total_cost_usd == 0:
            continue
        ratio = c.total_cost_usd / b.total_cost_usd
        if ratio >= thresholds.cost_ratio:
            out.append(
                (case_id, round(b.total_cost_usd, 6), round(c.total_cost_usd, 6), round(ratio, 3))
            )
    out.sort(key=lambda x: -x[3])
    return out


# ---------- Aggregator ----------


def analyze(
    baseline: list[Run],
    current: list[Run],
    thresholds: Thresholds | None = None,
) -> RegressionReport:
    """Run all 7 analyzers against a (baseline, current) pair and aggregate."""
    t = thresholds or DEFAULTS

    base_idx = _index_runs(baseline)
    curr_idx = _index_runs(current)

    losses, gains = analyze_success_loss(base_idx, curr_idx)

    report = RegressionReport(
        success_losses=losses,
        success_gains=gains,
        new_error_signatures=analyze_new_errors(baseline, current),
        tool_failure_diffs=analyze_tool_failures(baseline, current),
        output_drifts=analyze_output_drift(base_idx, curr_idx, t),
        step_bloat=analyze_step_bloat(base_idx, curr_idx, t),
        latency_bloat=analyze_latency_bloat(base_idx, curr_idx, t),
        cost_bloat=analyze_cost_bloat(base_idx, curr_idx, t),
        baseline_only_cases=sorted(set(base_idx) - set(curr_idx)),
        current_only_cases=sorted(set(curr_idx) - set(base_idx)),
    )

    if base_idx:
        report.baseline_pass_rate = sum(1 for r in base_idx.values() if r.succeeded) / len(base_idx)
    if curr_idx:
        report.current_pass_rate = sum(1 for r in curr_idx.values() if r.succeeded) / len(curr_idx)

    report.baseline_total_cost_usd = round(sum(r.total_cost_usd for r in baseline), 6)
    report.current_total_cost_usd = round(sum(r.total_cost_usd for r in current), 6)
    report.baseline_total_latency_ms = round(sum(r.total_latency_ms for r in baseline), 1)
    report.current_total_latency_ms = round(sum(r.total_latency_ms for r in current), 1)

    return report
