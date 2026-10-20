"""
`python3 -m tools.finder <run|find|identity|contact|presence|prepull> ...` — argparse-only dispatch.

Each subcommand is imported only when it is asked for, so `find` (and
`identity`, the free homepage check that lives in `find.py`) never loads
the email modules the old `run` path needs, and a missing `contact`
module (WP-B builds it, contract C4) is a clear message, not a crash of
the other two.
"""
from __future__ import annotations

import sys

USAGE = (
    'usage: python3 -m tools.finder <command> ...\n'
    '  find    (--accounts-file PATH | --account DOMAIN) --label L [--cap-usd N] '
    '[--fixtures DIR] [--no-model]\n'
    '  identity (--accounts-file PATH | --account DOMAIN) --label L [--fixtures DIR] [--no-icp] '
    '[--icp-recheck] [--icp-cap-usd N]   (free; the ICP pre-check ~$0.0002/account)\n'
    '  contact --picks PATH --label L [--apply] [--cap-usd N]\n'
    '  presence --needed PATH --label L [--cap-usd N] [--fixtures DIR] [--today YYYY-MM-DD]\n'
    '  prepull --list FIND_TXT --label L [--cap-usd N]   (batched pulls; off unless '
    'persona_pulls.batch.enabled)\n'
    '  run     (--accounts N | --account DOMAIN) [--apply] [--label TEXT] [--cap-usd FLOAT] '
    '[--demand PATH] [--fixtures DIR] [--no-report] [--no-llm]'
)

_CONTACT_MISSING = 'contact: tools/finder/contact.py is not installed yet (WP-B builds it, contract C4)'


def _contact(rest: list[str]) -> int:
    try:
        from . import contact
    except ModuleNotFoundError as error:
        if error.name != f'{__package__}.contact':
            raise
        print(_CONTACT_MISSING, file=sys.stderr)
        return 2
    return contact.main(rest)


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    command, rest = (argv[0], argv[1:]) if argv else (None, [])
    if command == 'run':
        from . import run
        return run.main(rest)
    if command == 'find':
        from . import find
        return find.main(rest)
    if command == 'identity':
        from . import find
        return find.identity_main(rest)
    if command == 'contact':
        return _contact(rest)
    if command == 'presence':
        from . import presence
        return presence.main(rest)
    if command == 'prepull':
        from . import prepull
        return prepull.main(rest)
    print(USAGE, file=sys.stderr)
    return 2


if __name__ == '__main__':
    from tools import observe  # code failures -> Better Stack (2026-10-19)
    sys.exit(observe.run(main, tool='finder'))
