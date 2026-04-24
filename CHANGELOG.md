# Changelog

## [0.1.0] - 2026-04-24

### Added
- Initial release.
- CLI `agent-run-diff baseline.jsonl current.jsonl` reports regressions across 7 signals: success loss, new error signatures, tool failure rises, output drift (token-F1), step bloat, latency bloat, cost bloat.
- Library API: `parse_run`, `parse_runs_file`, `parse_runs_text`, `analyze`, `render_markdown`, `render_json`, `Thresholds`, `Run`, `Step`, `RegressionReport`, `ToolFailureDiff`.
- Lenient trace parser: snake_case and camelCase, multiple field aliases, auto-sums totals from steps when absent.
- Configurable thresholds via CLI flags or `Thresholds` dataclass; absolute floors prevent noise on trivially-short / trivially-cheap runs.
- Output formats: Markdown (human) and JSON (CI). Exit code 1 on any regression.
- Zero runtime dependencies.

### Scope notes
- Output drift is token-F1 only, not semantic similarity. Labeled as such in all code paths and docs.
- No framework integration. The tool reads traces you already have; it does not run your agent or call any model.
