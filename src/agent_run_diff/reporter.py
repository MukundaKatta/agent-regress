"""Render the RegressionReport as Markdown (humans) or JSON (CI)."""

from __future__ import annotations

import json
from dataclasses import asdict

from agent_run_diff.models import RegressionReport


def _pct(f: float) -> str:
    return f"{f * 100:.0f}%"


def _delta_pct(before: float, after: float) -> str:
    if before == 0 and after == 0:
        return "0%"
    delta = (after - before) * 100
    sign = "+" if delta >= 0 else ""
    return f"{sign}{delta:.0f}pp"


def render_markdown(r: RegressionReport) -> str:
    lines: list[str] = []
    lines.append("# Agent Regression Report")
    lines.append("")
    lines.append(
        f"Pass rate: baseline **{_pct(r.baseline_pass_rate)}** → "
        f"current **{_pct(r.current_pass_rate)}** "
        f"({_delta_pct(r.baseline_pass_rate, r.current_pass_rate)})"
    )
    lines.append(
        f"Total latency: {r.baseline_total_latency_ms:,.0f} ms → "
        f"{r.current_total_latency_ms:,.0f} ms"
    )
    lines.append(
        f"Total cost:    ${r.baseline_total_cost_usd:,.4f} → "
        f"${r.current_total_cost_usd:,.4f}"
    )
    lines.append("")
    lines.append("## Summary")
    lines.append("")
    lines.append(f"- Success losses:    **{len(r.success_losses)}**")
    lines.append(f"- Success gains:     {len(r.success_gains)}")
    lines.append(f"- New error kinds:   **{len(r.new_error_signatures)}**")
    lines.append(f"- Tool failure rises: **{len(r.tool_failure_diffs)}**")
    lines.append(f"- Output drifts:     **{len(r.output_drifts)}**")
    lines.append(f"- Step bloat cases:  **{len(r.step_bloat)}**")
    lines.append(f"- Latency bloat:     **{len(r.latency_bloat)}**")
    lines.append(f"- Cost bloat:        **{len(r.cost_bloat)}**")
    if r.baseline_only_cases:
        lines.append(f"- Cases in baseline only (missing from current): **{len(r.baseline_only_cases)}**")
    if r.current_only_cases:
        lines.append(f"- Cases in current only (new): {len(r.current_only_cases)}")
    lines.append("")

    if r.success_losses:
        lines.append("## Success losses (was passing, now not)")
        lines.append("")
        for c in r.success_losses:
            lines.append(f"- `{c.case_id}` — {'; '.join(c.reasons) or '(no reason)'}")
        lines.append("")

    if r.new_error_signatures:
        lines.append("## New error signatures")
        lines.append("")
        for sig in r.new_error_signatures:
            lines.append(f"- `{sig}`")
        lines.append("")

    if r.tool_failure_diffs:
        lines.append("## Tool failures rising")
        lines.append("")
        lines.append("| Tool | Baseline failures | Current failures | Sample error signatures |")
        lines.append("| --- | ---: | ---: | --- |")
        for d in r.tool_failure_diffs:
            samples = "<br/>".join(f"`{s}`" for s in d.new_error_samples) or "-"
            lines.append(
                f"| {d.tool_name} | {d.baseline_failures} | "
                f"**{d.current_failures}** | {samples} |"
            )
        lines.append("")

    if r.output_drifts:
        lines.append("## Output drift (both still passing, but text changed a lot)")
        lines.append("")
        lines.append("| Case | Token-F1 |")
        lines.append("| --- | ---: |")
        for c in r.output_drifts:
            lines.append(f"| `{c.case_id}` | {c.output_drift_f1} |")
        lines.append("")

    if r.step_bloat:
        lines.append("## Step bloat")
        lines.append("")
        lines.append("| Case | Baseline steps | Current steps | Ratio |")
        lines.append("| --- | ---: | ---: | ---: |")
        for case_id, b, c, ratio in r.step_bloat:
            lines.append(f"| `{case_id}` | {b} | {c} | **{ratio}x** |")
        lines.append("")

    if r.latency_bloat:
        lines.append("## Latency bloat")
        lines.append("")
        lines.append("| Case | Baseline (ms) | Current (ms) | Ratio |")
        lines.append("| --- | ---: | ---: | ---: |")
        for case_id, b, c, ratio in r.latency_bloat:
            lines.append(f"| `{case_id}` | {b:,.0f} | {c:,.0f} | **{ratio}x** |")
        lines.append("")

    if r.cost_bloat:
        lines.append("## Cost bloat")
        lines.append("")
        lines.append("| Case | Baseline (USD) | Current (USD) | Ratio |")
        lines.append("| --- | ---: | ---: | ---: |")
        for case_id, b, c, ratio in r.cost_bloat:
            lines.append(f"| `{case_id}` | ${b:.4f} | ${c:.4f} | **{ratio}x** |")
        lines.append("")

    if r.baseline_only_cases:
        lines.append("## Cases missing from current run")
        lines.append("")
        for cid in r.baseline_only_cases:
            lines.append(f"- `{cid}`")
        lines.append("")

    if r.success_gains:
        lines.append("## Success gains (was failing, now passing)")
        lines.append("")
        for c in r.success_gains:
            lines.append(f"- `{c.case_id}`")
        lines.append("")

    if not r.has_regressions:
        lines.append("_No regressions detected._")
        lines.append("")

    return "\n".join(lines) + "\n"


def render_json(r: RegressionReport) -> str:
    payload = {
        "has_regressions": r.has_regressions,
        "baseline_pass_rate": r.baseline_pass_rate,
        "current_pass_rate": r.current_pass_rate,
        "baseline_total_cost_usd": r.baseline_total_cost_usd,
        "current_total_cost_usd": r.current_total_cost_usd,
        "baseline_total_latency_ms": r.baseline_total_latency_ms,
        "current_total_latency_ms": r.current_total_latency_ms,
        "success_losses": [asdict(c) for c in r.success_losses],
        "success_gains": [asdict(c) for c in r.success_gains],
        "new_error_signatures": r.new_error_signatures,
        "tool_failure_diffs": [asdict(d) for d in r.tool_failure_diffs],
        "output_drifts": [asdict(c) for c in r.output_drifts],
        "step_bloat": [
            {"case_id": cid, "baseline": b, "current": c, "ratio": ratio}
            for cid, b, c, ratio in r.step_bloat
        ],
        "latency_bloat": [
            {"case_id": cid, "baseline_ms": b, "current_ms": c, "ratio": ratio}
            for cid, b, c, ratio in r.latency_bloat
        ],
        "cost_bloat": [
            {"case_id": cid, "baseline_usd": b, "current_usd": c, "ratio": ratio}
            for cid, b, c, ratio in r.cost_bloat
        ],
        "baseline_only_cases": r.baseline_only_cases,
        "current_only_cases": r.current_only_cases,
    }
    return json.dumps(payload, indent=2)
