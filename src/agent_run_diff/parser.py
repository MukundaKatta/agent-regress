"""Lenient parser for run traces.

Accepts JSONL (one run per line) or a JSON array. Recognizes a flexible
set of field names so traces from different agent frameworks load cleanly:

- ``case_id`` | ``caseId`` | ``test_id`` | ``testId`` | falls back to ``run_id``
- ``status`` | ``outcome`` | ``result.status``
- ``final_output`` | ``finalOutput`` | ``output``
- ``steps`` | ``trace`` | ``events``
- per step: ``tool_name`` | ``toolName`` | ``name``; ``error`` | ``error.message``;
  ``latency_ms`` | ``latencyMs`` | ``duration_ms``; ``cost_usd`` | ``costUsd``
- totals: ``total_cost_usd`` | ``totalCostUsd`` | summed from steps if missing
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Iterable

from agent_run_diff.models import Run, Step


def _pick(d: dict, *keys: str, default: Any = None) -> Any:
    """Return the first non-None value among the given keys."""
    for k in keys:
        if "." in k:
            parts = k.split(".")
            cur: Any = d
            for p in parts:
                if isinstance(cur, dict) and p in cur:
                    cur = cur[p]
                else:
                    cur = None
                    break
            if cur is not None:
                return cur
        elif k in d and d[k] is not None:
            return d[k]
    return default


def _normalize_status(raw: Any) -> str:
    if raw is None:
        return "unknown"
    s = str(raw).strip().lower()
    if s in ("success", "succeeded", "pass", "passed", "ok", "done"):
        return "success"
    if s in ("failed", "fail", "failure"):
        return "failed"
    if s in ("error", "errored", "exception"):
        return "error"
    return s


def _parse_step(raw: dict, index: int) -> Step:
    tool_name = _pick(raw, "tool_name", "toolName", "name", default=None)
    error = _pick(raw, "error.message", "error", default=None)
    if isinstance(error, dict):
        error = error.get("message") or error.get("type") or json.dumps(error)[:200]
    if error is not None:
        error = str(error)
    return Step(
        index=index,
        type=str(_pick(raw, "type", "kind", default="step")),
        tool_name=str(tool_name) if tool_name else None,
        tool_args=_pick(raw, "tool_args", "toolArgs", "input", "arguments", default={}) or {},
        tool_result=_pick(raw, "tool_result", "toolResult", "output", "result"),
        error=error,
        tokens_in=int(_pick(raw, "tokens_in", "tokensIn", "input_tokens", default=0) or 0),
        tokens_out=int(_pick(raw, "tokens_out", "tokensOut", "output_tokens", default=0) or 0),
        cost_usd=float(_pick(raw, "cost_usd", "costUsd", "cost", default=0) or 0),
        latency_ms=float(
            _pick(raw, "latency_ms", "latencyMs", "duration_ms", "durationMs", default=0) or 0
        ),
    )


def parse_run(payload: dict) -> Run | None:
    """Parse a single run payload. Returns None if the input isn't usable."""
    if not isinstance(payload, dict):
        return None

    run_id_raw = _pick(payload, "run_id", "runId", "id")
    if run_id_raw is None:
        return None
    run_id = str(run_id_raw)

    # Default case_id to run_id when no explicit matching key is given.
    case_id = str(_pick(payload, "case_id", "caseId", "test_id", "testId", default=run_id))
    status = _normalize_status(_pick(payload, "status", "outcome", "result.status"))
    final_output = _pick(payload, "final_output", "finalOutput", "output", default="")
    if not isinstance(final_output, str):
        final_output = json.dumps(final_output, separators=(",", ":"), ensure_ascii=False)

    raw_steps = _pick(payload, "steps", "trace", "events", default=[]) or []
    steps = [_parse_step(s, idx) for idx, s in enumerate(raw_steps) if isinstance(s, dict)]

    # Totals: prefer explicit fields; fall back to summing steps.
    total_tokens_in = int(
        _pick(payload, "total_tokens_in", "totalTokensIn", default=sum(s.tokens_in for s in steps))
        or 0
    )
    total_tokens_out = int(
        _pick(
            payload,
            "total_tokens_out",
            "totalTokensOut",
            default=sum(s.tokens_out for s in steps),
        )
        or 0
    )
    total_cost_usd = float(
        _pick(payload, "total_cost_usd", "totalCostUsd", default=sum(s.cost_usd for s in steps))
        or 0
    )
    total_latency_ms = float(
        _pick(
            payload,
            "total_latency_ms",
            "totalLatencyMs",
            default=sum(s.latency_ms for s in steps),
        )
        or 0
    )

    error_msg = _pick(payload, "error.message", "error", default=None)
    if isinstance(error_msg, dict):
        error_msg = error_msg.get("message") or error_msg.get("type")
    if error_msg is not None:
        error_msg = str(error_msg)

    return Run(
        run_id=run_id,
        case_id=case_id,
        status=status,
        final_output=final_output,
        steps=steps,
        total_tokens_in=total_tokens_in,
        total_tokens_out=total_tokens_out,
        total_cost_usd=total_cost_usd,
        total_latency_ms=total_latency_ms,
        error=error_msg,
        meta={k: v for k, v in payload.items() if k not in _KNOWN_KEYS},
    )


_KNOWN_KEYS = frozenset(
    {
        "run_id",
        "runId",
        "id",
        "case_id",
        "caseId",
        "test_id",
        "testId",
        "status",
        "outcome",
        "result",
        "final_output",
        "finalOutput",
        "output",
        "steps",
        "trace",
        "events",
        "total_tokens_in",
        "totalTokensIn",
        "total_tokens_out",
        "totalTokensOut",
        "total_cost_usd",
        "totalCostUsd",
        "total_latency_ms",
        "totalLatencyMs",
        "error",
    }
)


def parse_runs_file(path: str | Path) -> list[Run]:
    """Parse a JSONL or JSON-array file of runs."""
    p = Path(path)
    text = p.read_text(encoding="utf-8")
    runs = parse_runs_text(text)
    return runs


def parse_runs_text(text: str) -> list[Run]:
    stripped = text.strip()
    if not stripped:
        return []
    if stripped.startswith("["):
        return _parse_runs_from_iter(json.loads(stripped))
    lines = [ln for ln in text.split("\n") if ln.strip()]
    return _parse_runs_from_iter(json.loads(ln) for ln in lines)


def _parse_runs_from_iter(it: Iterable[Any]) -> list[Run]:
    runs: list[Run] = []
    for payload in it:
        r = parse_run(payload)
        if r is not None:
            runs.append(r)
    return runs
