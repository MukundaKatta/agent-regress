"""Command-line entry point for agent-run-diff."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Sequence

from agent_run_diff import __version__
from agent_run_diff.analyzers import DEFAULTS, Thresholds, analyze
from agent_run_diff.parser import parse_runs_file
from agent_run_diff.reporter import render_json, render_markdown


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="agent-run-diff",
        description=(
            "Compare baseline vs current agent runs and surface regressions "
            "as structured reasons: success loss, new errors, failed tool "
            "calls, output drift, step bloat, latency bloat, cost bloat."
        ),
    )
    parser.add_argument("baseline", help="JSONL or JSON-array file of baseline runs.")
    parser.add_argument("current", help="JSONL or JSON-array file of current runs.")
    parser.add_argument(
        "--format",
        choices=["markdown", "json"],
        default="markdown",
        help="Output format (default: markdown).",
    )

    group = parser.add_argument_group("thresholds")
    group.add_argument(
        "--step-ratio",
        type=float,
        default=DEFAULTS.step_ratio,
        help=f"Flag step bloat if current/baseline >= this (default: {DEFAULTS.step_ratio}).",
    )
    group.add_argument(
        "--latency-ratio",
        type=float,
        default=DEFAULTS.latency_ratio,
        help=f"Flag latency bloat ratio (default: {DEFAULTS.latency_ratio}).",
    )
    group.add_argument(
        "--cost-ratio",
        type=float,
        default=DEFAULTS.cost_ratio,
        help=f"Flag cost bloat ratio (default: {DEFAULTS.cost_ratio}).",
    )
    group.add_argument(
        "--output-drift-f1",
        type=float,
        default=DEFAULTS.output_drift_f1,
        help=(
            f"Flag output drift if token-F1 between baseline/current final_output "
            f"< this (default: {DEFAULTS.output_drift_f1})."
        ),
    )
    group.add_argument(
        "--min-latency-ms",
        type=float,
        default=DEFAULTS.min_absolute_latency_ms,
        help="Skip latency bloat analysis when baseline latency is below this floor.",
    )
    group.add_argument(
        "--min-cost-usd",
        type=float,
        default=DEFAULTS.min_absolute_cost_usd,
        help="Skip cost bloat analysis when baseline cost is below this floor.",
    )

    parser.add_argument(
        "--version",
        action="version",
        version=f"agent-run-diff {__version__}",
    )
    args = parser.parse_args(argv)

    baseline_path = Path(args.baseline)
    current_path = Path(args.current)
    for p in (baseline_path, current_path):
        if not p.exists():
            print(f"error: file not found: {p}", file=sys.stderr)
            return 2

    try:
        baseline_runs = parse_runs_file(baseline_path)
        current_runs = parse_runs_file(current_path)
    except Exception as exc:  # noqa: BLE001 — surface any parsing issue to the user
        print(f"error: failed to parse runs: {exc}", file=sys.stderr)
        return 2

    if not baseline_runs and not current_runs:
        print("error: no runs found in either file", file=sys.stderr)
        return 2

    thresholds = Thresholds(
        step_ratio=args.step_ratio,
        latency_ratio=args.latency_ratio,
        cost_ratio=args.cost_ratio,
        output_drift_f1=args.output_drift_f1,
        min_absolute_latency_ms=args.min_latency_ms,
        min_absolute_cost_usd=args.min_cost_usd,
    )
    report = analyze(baseline_runs, current_runs, thresholds=thresholds)

    if args.format == "json":
        sys.stdout.write(render_json(report) + "\n")
    else:
        sys.stdout.write(render_markdown(report))

    return 1 if report.has_regressions else 0


if __name__ == "__main__":
    raise SystemExit(main())
