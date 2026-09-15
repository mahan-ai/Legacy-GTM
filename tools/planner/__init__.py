"""
tools/planner — see tools/planner/CLAUDE.md for the node map.

Exposes exactly one thing at the package level: `writeback`, the adapter
`tools.ingest.dispatch.planner_writeback` looks for after an `--apply
dispatch execute --planner-run <id>` (its own docstring's CONTRACT). Kept to
this one import, and `writeback.py` itself imports nothing from `run.py`,
`loop.py` or `__main__.py` at module load — `run.py` imports THIS package's
`writeback` submodule at its own top level, so anything heavier here would
be a real circular import, not just an unnecessary one.
"""
from __future__ import annotations

from .writeback import writeback

__all__ = ['writeback']
