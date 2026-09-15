"""
`python3 -m tools.finder run ...` — the only entry point. Argparse-only
dispatch to `run.main`, mirroring `tools/ingest/run.py`'s own subcommand
shape so the two tools feel the same from the command line.
"""
from __future__ import annotations

import sys

from . import run

USAGE = (
    'usage: python3 -m tools.finder run (--accounts N | --account DOMAIN) '
    '[--apply] [--label TEXT] [--cap-usd FLOAT] [--demand PATH] '
    '[--fixtures DIR] [--no-report] [--no-llm]'
)


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if not argv or argv[0] != 'run':
        print(USAGE, file=sys.stderr)
        return 2
    return run.main(argv[1:])


if __name__ == '__main__':
    sys.exit(main())
