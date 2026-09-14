"""
tools/finder — turns a ranked roster into people with verified work emails.

Five stations (roster, rank, convention, finders, verify), specified in
`context/process/02-find-people.md`. This package is built in parallel
units against the shared shapes in `models.py` and the shared reason
vocabulary in `reasons.py`, on top of `tools/ingest/ledger.py` and
`tools/ingest/report.py` (tool-agnostic on purpose, so this package reuses
them unmodified).
"""
