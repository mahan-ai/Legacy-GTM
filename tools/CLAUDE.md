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
