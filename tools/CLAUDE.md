# tools/ — the law every station obeys

Every station in every tool accounts for its rows: `arrived = passed + stopped`.
Every stop carries a code from the closed per-stage list in that tool's
`reasons.py` — a new way to drop a row means adding the code first, and an
unknown code raises `LedgerError`. The stopped row keeps its id and reason in
the run report, never only a tally. Every run writes
`tools/<tool>/runs/<date>-<label>.json` — printing is not persisting. The
report is written even when a stage does not balance; the CLI then prints
the ledger and exits 1.

Shared implementation: `tools/ingest/ledger.py`, `tools/ingest/report.py`.
Source: `context/process/e2e-tests.md`.

## Code failures go to Better Stack (2026-10-19)

`tools/observe.py` (stdlib only) sends code failures to Better Stack's error
tracker, app `gtm-python`; `BETTERSTACK_DSN_PY` in `.env`, no-op without it.
CLI mains end `sys.exit(observe.run(main, tool=...))`; the Lambdas call
`observe.report(e, ...)` in their catch blocks. For a silent failure (nothing
threw, the result is wrong) call `observe.problem("fixed message", **ctx)`.
Read errors through the `betterstack` MCP.

Silent-failure checks live (2026-10-24), each a fixed message in #bugs:
`ledger: a stage does not balance` (report.write_report, every tool);
`dispatch: routed leads never reached the sending provider`, `dispatch: pushes
failed`, `dispatch: a failed push left an enrollment it could not close`,
`dispatch: pushed a lead with no Attio enrollment` (--apply only);
`finder: a paid vendor returned zero finds` (5+ live lookups, 0 found).
Test files, `--selftest`, pytest and `OBSERVE_OFF=1` never report.
