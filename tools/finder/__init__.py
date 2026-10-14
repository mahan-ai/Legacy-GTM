"""
tools/finder — finds the people at an ICP account, and (later, for picks
only) their work emails.

Two paths, one package:

- `find` (2026-10-05, the current path): the active persona LinkedIn pulls
  (one merged search, M, since 2026-10-14; `persona_pulls.active`) plus
  the firm's own team pages -> persona label -> merge -> a people CSV and an
  accounts CSV for `tools/ingest` to bank in Attio. No email lookup of any
  kind; finding people and finding contact data are separate steps with
  separate costs (`context/process/02-find-people.md`).
- `run` (2026-09, kept for history and replays): roster -> rank ->
  convention -> finders -> verify, the email-first finder.

`contact` (contract C4, built by WP-B in `contact.py`) looks up and verifies
emails for the planner's picks only.

Both paths share the spine in `models.py`, `reasons.py`, `config.py`,
`budget.py`, `apify.py` and `http.py`, on top of `tools/ingest/ledger.py`
and `tools/ingest/report.py` (tool-agnostic on purpose, so this package
reuses them unmodified).
"""
