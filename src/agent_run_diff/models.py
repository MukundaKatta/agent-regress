"""Dataclasses for agent runs and regression reports."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class Step:
    """One step inside an agent run.

    ``type`` is a free-form string ("tool_call", "llm_call", "thought", etc.).
    We only inspect ``tool_name`` / ``error`` / ``latency_ms`` during analysis;
    other fields are preserved for reporting.
    """

    index: int
    type: str
    tool_name: str | None = None
    tool_args: dict = field(default_factory=dict)
    tool_result: Any = None
    error: str | None = None
    tokens_in: int = 0
    tokens_out: int = 0
    cost_usd: float = 0.0
    latency_ms: float = 0.0


@dataclass
class Run:
    """A single agent run against one test case.

    ``case_id`` is the matching key between baseline and current sets. If your
    traces don't have a natural ``case_id``, the loader defaults to ``run_id``
    (meaning each run is its own unique case).
    """

    run_id: str
    case_id: str
    status: str = "unknown"  # "success" | "failed" | "error" | anything else
    final_output: str = ""
    steps: list[Step] = field(default_factory=list)
    total_tokens_in: int = 0
    total_tokens_out: int = 0
    total_cost_usd: float = 0.0
    total_latency_ms: float = 0.0
    error: str | None = None
    meta: dict = field(default_factory=dict)

    @property
    def step_count(self) -> int:
        return len(self.steps)

    @property
    def tool_calls(self) -> list[Step]:
        return [s for s in self.steps if s.tool_name]

    @property
    def failed_tool_calls(self) -> list[Step]:
        return [s for s in self.tool_calls if s.error]

    @property
    def succeeded(self) -> bool:
        return self.status == "success"


@dataclass
class ToolFailureDiff:
    tool_name: str
    baseline_failures: int
    current_failures: int
    new_error_samples: list[str] = field(default_factory=list)


@dataclass
class CaseRegression:
    case_id: str
    reasons: list[str] = field(default_factory=list)
    baseline_succeeded: bool = False
    current_succeeded: bool = False
    output_drift_f1: float | None = None


@dataclass
class RegressionReport:
    # Success loss
    success_losses: list[CaseRegression] = field(default_factory=list)
    success_gains: list[CaseRegression] = field(default_factory=list)

    # Errors
    new_error_signatures: list[str] = field(default_factory=list)

    # Tool failures
    tool_failure_diffs: list[ToolFailureDiff] = field(default_factory=list)

    # Output drift
    output_drifts: list[CaseRegression] = field(default_factory=list)

    # Bloat diffs
    step_bloat: list[tuple[str, int, int, float]] = field(default_factory=list)
    latency_bloat: list[tuple[str, float, float, float]] = field(default_factory=list)
    cost_bloat: list[tuple[str, float, float, float]] = field(default_factory=list)

    # Set-level diffs
    baseline_only_cases: list[str] = field(default_factory=list)
    current_only_cases: list[str] = field(default_factory=list)

    # Aggregates
    baseline_pass_rate: float = 0.0
    current_pass_rate: float = 0.0
    baseline_total_cost_usd: float = 0.0
    current_total_cost_usd: float = 0.0
    baseline_total_latency_ms: float = 0.0
    current_total_latency_ms: float = 0.0

    @property
    def has_regressions(self) -> bool:
        return bool(
            self.success_losses
            or self.new_error_signatures
            or self.tool_failure_diffs
            or self.output_drifts
            or self.step_bloat
            or self.latency_bloat
            or self.cost_bloat
            or self.baseline_only_cases
        )
