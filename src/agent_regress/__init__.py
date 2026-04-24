"""agent-regress: compare baseline vs current agent runs and surface regressions.

Takes two sets of run traces (baseline, current), matches them by case id, and
produces a structured report across 7 axes: success loss, new errors, failed
tool calls, output drift, step bloat, latency bloat, cost bloat.
"""

from agent_regress.analyzers import Thresholds, analyze
from agent_regress.models import (
    RegressionReport,
    Run,
    Step,
    ToolFailureDiff,
)
from agent_regress.parser import parse_run, parse_runs_file
from agent_regress.reporter import render_json, render_markdown

__all__ = [
    "Run",
    "Step",
    "RegressionReport",
    "ToolFailureDiff",
    "Thresholds",
    "analyze",
    "parse_run",
    "parse_runs_file",
    "render_json",
    "render_markdown",
]

__version__ = "0.1.0"
