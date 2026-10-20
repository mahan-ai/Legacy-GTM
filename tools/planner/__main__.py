"""
CLI for tools/planner.

    python3 -m tools.planner plan [--accounts 25] [--apply] [--date YYYY-MM-DD] [--today YYYY-MM-DD]
            [--label planner] [--fixtures DIR] [--no-report] [--cohort PATH]
            [--what-if-live] [--facts PATH ...]
    python3 -m tools.planner writeback <dispatch-report.json> [--plan PATH] [--apply]
            [--force] [--date YYYY-MM-DD] [--label writeback] [--fixtures DIR] [--no-report]
    python3 -m tools.planner loop [--apply] [--max-batches 20] [--label L]
            [--date YYYY-MM-DD] [--fixtures DIR] [--no-report] [--cohort PATH]
    python3 -m tools.planner hookable <research.json> --out PATH

`--cohort PATH` (Luka, 2026-09-15 evening — "I only care about the 25
accounts, I don't want other test data in there"): the accounts stage picks
EXACTLY the cohort file's company record ids, in file order, instead of
ranking the live Available universe; every other account is never even
arrived. The file is tab-separated `record_id\tdomain\tname` per line
(`accounts.read_cohort`). Refused at the CLI, like `--accounts > 25`, when
the cohort has more than `BATCH_CAP` ids. `loop --cohort` runs exactly one
batch on the cohort and stops (a cohort is one batch by definition), never
continuing on to pick other accounts.

`--what-if-live` (2026-10-05, proofs only): the plan reads every Planning
Campaigns-tab row as Live, in memory, with a placeholder id
`whatif-row-<n>` where its id cell is blank, so a proof run shows what the
allocator WOULD send once Luka flips the rows. It is dry-run only: combined
with `--apply` the CLI exits 2 before any read, and `run.plan` refuses the
pair too. Its routing.json carries placeholder ids, so it is never a
dispatch input.

`plan` writes `<date>-plan.json`, `<date>-routing.json`,
`<date>-research.json`, `<date>-refill.json` (refill = picked accounts never
searched, plus emails to re-verify), `<date>-<label>-contact.json` (the
routed picks with no sendable email yet, the contact step's input) and
`<date>-<label>-facts-needed.json` (the accounts whose chains need listing
facts, `[{account_id, domain, names}]`, the listing researcher's input).

`--facts PATH` (repeatable; R3, `context/process/16-research-driven-allocation.md`):
the R1 facts files from `tools.research listings ingest`. With them every
pick walks its chain head's `Fallback` chain to the first row whose listing
facts exist and have not expired (judged now, or at 00:00 UTC on `--date`
when that is later). An account the files give no unexpired
`listing_category` was not researched: its picks keep their heads,
flagged `fill:facts_pending`, as do all picks without `--facts`.
An account's listing facts all come from one file (the newest
`listing_category`'s).

`loop` REFUSES to run (exit 2, `LOOP_NOT_PORTED`, 2026-10-05): `loop.py`
no longer calls the finder (it lists accounts needing a `tools.finder find`
run), but it still has no contact step and stops on lane E >= P. The day
runs through
`context/process/workflows/daily-loop.js` until `loop.py` is ported.

`--fixtures DIR` swaps BOTH network seams for deterministic, network-free
fakes: `sheet.FixtureSheet.from_dir(DIR)` for the sheet, and `_FixtureAttio`
(below) for Attio, loaded from `DIR/attio_accounts.json` +
`attio_people.json` + `attio_enrollments.json`. This is the "dry batch" tier
of `context/process/e2e-tests.md`; the tool's own tests (`test_route_run.py`)
build their fixtures in Python instead of reading files from disk, so this
path exists for a human running a CLI dry batch by hand.

    python3 -m tools.planner plan --accounts 25 --date 2026-09-15 \
        --fixtures tools/planner/fixtures --no-report          # normal demand
    python3 -m tools.planner plan --date 2026-09-15 \
        --fixtures tools/planner/fixtures/no_day --no-report   # demand:no_day_column
    python3 -m tools.planner plan --date 2026-10-05 \
        --fixtures tools/planner/fixtures/allocation_oct_2026 --no-report  # Share % allocation

The second form's directory holds only `sheet_no_day.json` — no
`attio_*.json` needed, since a day-less demand tab stops every lane at node
1 and node 2 never runs. It is its OWN directory, never a second file
dropped into `fixtures/` next to `sheet_sep_2026.json`: both name the same
`'Sep 2026'!A1:BM20` range, and `FixtureSheet.from_dir` refuses a directory
whose files collide on a range key rather than silently letting one shadow
the other.

Never print a secret, an API key, or the gsheets command line: `GsheetsCLI`
already keeps `~/bin/gsheets`'s stderr to one line for exactly this reason,
and nothing below reads or forwards an environment variable.
"""
from __future__ import annotations

import argparse

BATCH_CAP = 25  # accounts per batch, the hard rule of 2026-09-15
import json
import os
import sys
from datetime import date

from ..ingest.attio import Attio
from . import accounts as accounts_mod
from . import loop as loop_mod, run, sheet


class _FixtureAttio:
    """Network-free Attio stand-in for `--fixtures DIR`. Loads the three
    JSON files once and answers the handful of methods
    `accounts.py`/`fill.py`/`research.py` call: `.query`, `.referencing`,
    `.by_ids`, `.merge`, `.resolve_by`, `.dry_run` — counting writes instead
    of performing them, exactly like the real `Attio(dry_run=True)`.

    Each fixture file's top level is `{"<object>": [records...]}` — e.g.
    `attio_accounts.json` is `{"companies": [...]}` — the same shape every
    fixture under `fixtures/` actually is (verified against the files
    themselves, not the docstring this replaces, which called them "a plain
    list of Attio-shaped records": `json.load(f)` on that shape returns a
    ONE-KEY DICT, and `list(dict)[:limit]` silently returns `['companies']`
    — a one-element list of a string — instead of raising, so `query()`
    handed back garbage no caller checked for).
    """

    def __init__(self, directory: str, *, dry_run: bool = True) -> None:
        self.dry_run = dry_run
        self.writes_skipped = 0
        self.writes = 0

        def load(name: str, key: str) -> list[dict]:
            path = os.path.join(directory, name)
            if not os.path.exists(path):
                return []
            with open(path) as f:
                doc = json.load(f)
            return doc.get(key, []) if isinstance(doc, dict) else doc

        self._by_object = {
            'companies': load('attio_accounts.json', 'companies'),
            'people': load('attio_people.json', 'people'),
            'campaign_enrollments': load('attio_enrollments.json', 'campaign_enrollments'),
        }

    def _records(self, obj: str) -> list[dict]:
        return self._by_object.get(obj, [])

    def query(self, obj: str, filter: dict | None = None, limit: int = 500) -> list[dict]:
        # No filter evaluation — the fixture set is small and pre-scoped by
        # whoever built the JSON files; every record of the object is a
        # candidate, same as a real query with a permissive filter.
        return list(self._records(obj))[:limit]

    def by_ids(self, obj: str, ids) -> dict[str, dict]:
        wanted = set(ids)
        return {Attio.record_id(r): r for r in self._records(obj)
                if Attio.record_id(r) in wanted}

    def referencing(self, obj: str, attribute: str, ids,
                    target_object: str = 'people') -> list[dict]:
        wanted = set(i for i in ids if i)
        out = []
        for record in self._records(obj):
            for entry in (record.get('values') or {}).get(attribute) or []:
                if entry.get('target_record_id') in wanted:
                    out.append(record)
                    break
        return out

    def resolve_by(self, obj: str, attribute: str, value: str) -> dict | None:
        for record in self._records(obj):
            if Attio.value(record, attribute) == value:
                return record
        return None

    def merge(self, obj: str, record_id: str, values: dict) -> dict | None:
        if self.dry_run:
            self.writes_skipped += 1
            return None
        self.writes += 1
        return None


def _build_attio(args):
    if args.fixtures:
        return _FixtureAttio(args.fixtures, dry_run=not args.apply)
    return Attio(dry_run=not args.apply)


def _build_sheet(args):
    if args.fixtures:
        return sheet.FixtureSheet.from_dir(args.fixtures)
    return sheet.GsheetsCLI(dry_run=not args.apply)


def _parse_date(value: str | None) -> date:
    return date.fromisoformat(value) if value else date.today()


def _print_summary(attio, apply: bool) -> None:
    print(f"applied: {apply}")
    skipped = getattr(attio, 'writes_skipped', None)
    if not apply and skipped is not None:
        print(f"attio writes skipped: {skipped}")


def cmd_plan(args) -> int:
    attio = _build_attio(args)
    gsheet = _build_sheet(args)
    # --date names the files; --today (default --date) is the planner's day
    # for the rules, the daily totals and the sheet's day column (bug 32).
    file_date = _parse_date(args.date)
    today = _parse_date(args.today) if args.today else file_date

    if args.what_if_live:
        print('WHAT-IF: Planning rows read as Live in memory (placeholder ids); '
              'dry run only, never a dispatch input')
    report = run.plan(
        attio=attio, sheet=gsheet, today=today, accounts=args.accounts,
        apply=args.apply, label=args.label, write_run_report=not args.no_report,
        cohort_path=args.cohort, what_if_live=args.what_if_live,
        facts_paths=args.facts, file_date=file_date,
    )

    print(report.get('ledger_rendered', ''))

    report_ok = args.no_report or bool(report.get('artifacts', {}).get('run_report'))
    if not report.get('balanced', False) or not report_ok:
        return 1

    artifacts = report.get('artifacts', {})
    for key in ('plan', 'routing', 'research', 'refill', 'contact'):
        print(f"{key}: {artifacts.get(key)}")
    print(f"facts-needed: {artifacts.get('facts_needed')}")
    print(f"presence-needed: {artifacts.get('presence_needed')} "
          f"({(report.get('report') or {}).get('presence_needed', 0)} to read)")
    by_channel = (report.get('report') or {}).get('picks_by_channel')
    if by_channel:
        print('picks by channel: ' + ', '.join(f'{ch} {n}' for ch, n in by_channel.items()))
    split = (report.get('report') or {}).get('size_split')
    if split:
        targets, got = split.get('targets') or {}, split.get('picked') or {}
        bands = list(targets) + sorted(b for b in got if b not in targets)
        print('accounts by size: ' + ', '.join(
            f"{b} {got.get(b, 0)}" + (f" of {targets[b]}" if b in targets else '') for b in bands)
            + (f"; SHORT: {', '.join(split['short'])} had too few eligible accounts"
               if split.get('short') else ''))

    _print_summary(attio, args.apply)
    return 0


def cmd_writeback(args) -> int:
    attio = _build_attio(args)
    gsheet = _build_sheet(args)
    today = _parse_date(args.date)

    with open(args.dispatch_report) as f:
        dispatch_report = json.load(f)

    plan_path = args.plan
    if not plan_path:
        report_date = (dispatch_report.get('run_id') or dispatch_report.get('started') or '')[:10]
        report_date = report_date or today.isoformat()
        plan_path = os.path.join(run.runs_dir(), f'{report_date}-plan.json')

    if not os.path.exists(plan_path):
        # The write-back cannot be computed from the dispatch report alone
        # (see writeback.went_ids) — print the missing path and stop.
        print(plan_path)
        return 1

    with open(plan_path) as f:
        plan_doc = json.load(f)

    report = run.writeback(
        attio=attio, sheet=gsheet, dispatch_report=dispatch_report, plan_doc=plan_doc,
        today=today, apply=args.apply, force=args.force, label=args.label,
        write_run_report=not args.no_report,
    )

    print(report.get('ledger_rendered', ''))

    report_ok = args.no_report or bool(report.get('run_report'))
    if not report.get('balanced', False) or not report_ok:
        return 1

    print(f"run_report: {report.get('run_report')}")
    _print_summary(attio, args.apply)
    return 0


LOOP_NOT_PORTED = (
    'loop is not ported to the 2026-10-05 chain and refuses to run: it no longer calls '
    'the finder (it only lists accounts needing a `tools.finder find` run), but it has no '
    'contact step and stops on lane E >= P instead of the daily total. The day runs '
    'through context/process/workflows/daily-loop.js.'
)


def cmd_loop(args) -> int:
    """Refuses (exit 2) until `loop.py` is ported to find -> contact ->
    daily totals (`LOOP_NOT_PORTED` says why). `loop.run_loop` stays for
    its tests and for the port; nothing reaches it from the CLI."""
    print(f'LOOP REFUSED — {LOOP_NOT_PORTED}', file=sys.stderr)
    return 2


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog='python3 -m tools.planner')
    sub = parser.add_subparsers(dest='command', required=True)

    p_plan = sub.add_parser('plan')
    p_plan.add_argument('--accounts', type=int, default=25)
    p_plan.add_argument('--apply', action='store_true')
    p_plan.add_argument('--date', default=None)
    # The real run day when --date is a fixed plan date kept for file names.
    p_plan.add_argument('--today', default=None)
    p_plan.add_argument('--label', default='planner')
    p_plan.add_argument('--fixtures', default=None)
    p_plan.add_argument('--no-report', action='store_true')
    # --cohort PATH (Luka, 2026-09-15): the accounts stage picks exactly
    # this file's company record ids instead of ranking the live universe.
    # Never combined with --accounts to widen the batch — see main()'s own
    # BATCH_CAP check, which reads the cohort file to enforce the same
    # 25-account rule --accounts already gets.
    p_plan.add_argument('--cohort', default=None)
    # Proofs only: Planning rows read as Live in memory; refused with --apply.
    p_plan.add_argument('--what-if-live', dest='what_if_live', action='store_true')
    # R1 facts files (repeatable): with them the plan walks each chain.
    p_plan.add_argument('--facts', action='append', default=None, metavar='PATH')
    p_plan.set_defaults(func=cmd_plan)

    p_wb = sub.add_parser('writeback')
    p_wb.add_argument('dispatch_report')
    p_wb.add_argument('--plan', dest='plan', default=None)
    p_wb.add_argument('--apply', action='store_true')
    p_wb.add_argument('--force', action='store_true')
    p_wb.add_argument('--date', default=None)
    p_wb.add_argument('--label', default='writeback')
    p_wb.add_argument('--fixtures', default=None)
    p_wb.add_argument('--no-report', action='store_true')
    p_wb.set_defaults(func=cmd_writeback)

    p_loop = sub.add_parser('loop')
    p_loop.add_argument('--apply', action='store_true')
    p_loop.add_argument('--max-batches', dest='max_batches', type=int,
                        default=loop_mod.MAX_BATCHES_DEFAULT)
    p_loop.add_argument('--label', default=None)
    p_loop.add_argument('--date', default=None)
    p_loop.add_argument('--fixtures', default=None)
    p_loop.add_argument('--no-report', action='store_true')
    # No --accounts: the batch size is `loop.BATCH_CAP`, never a flag.
    # --cohort PATH: batch 1 runs on exactly this cohort, and the loop
    # stops after it (a cohort is one batch by definition) — see
    # `loop.run_loop`'s own docstring.
    p_loop.add_argument('--cohort', default=None)
    p_loop.set_defaults(func=cmd_loop)

    # 2026-10-08: the batch workflow's hook input — the research entries
    # with an email OR on LinkedIn (`research.hookable`). Local files only.
    p_hook = sub.add_parser('hookable')
    p_hook.add_argument('research', help="a plan's research.json")
    p_hook.add_argument('--out', required=True)
    p_hook.set_defaults(func=cmd_hookable)

    return parser


def cmd_hookable(args) -> int:
    """Write the research entries a hook can reach (an email on file, or a
    LinkedIn pick) to `--out`, and print the count per channel."""
    from .research import hookable
    with open(args.research) as f:
        entries = json.load(f)
    if not isinstance(entries, list):
        print(f'{args.research}: not a JSON list of research entries', file=sys.stderr)
        return 2
    keep = hookable(entries)
    with open(args.out, 'w') as f:
        f.write(json.dumps(keep, indent=1))
        f.write('\n')
    by = {}
    for e in keep:
        by[e.get('channel') or 'Email'] = by.get(e.get('channel') or 'Email', 0) + 1
    print(f'hookable: {len(keep)} of {len(entries)} -> {args.out} '
          + ', '.join(f'{ch} {n}' for ch, n in sorted(by.items())))
    return 0


def main(argv=None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if getattr(args, 'what_if_live', False) and args.apply:
        # Placeholder ids must never reach Attio, the sheet or dispatch.
        parser.error('--what-if-live is dry-run only; it never runs with --apply')
    if getattr(args, 'accounts', None) is not None and args.accounts > BATCH_CAP:
        # Luka, 2026-09-15: batches of 25 accounts, no more; the daily KPI is
        # met by running more batches, never a bigger one (decisions.md).
        parser.error(f'--accounts {args.accounts}: batches are {BATCH_CAP} accounts, no more '
                     f'(context/process/decisions.md, 2026-09-15); run more batches instead')
    for path in getattr(args, 'facts', None) or []:
        if not os.path.isfile(path):
            parser.error(f'--facts {path}: no such file')
    if getattr(args, 'cohort', None):
        # Same rule, the cohort's own size in place of --accounts: a cohort
        # IS the batch (Luka, 2026-09-15 evening), so a cohort file longer
        # than BATCH_CAP is refused here exactly like --accounts > 25,
        # before any Attio read ever happens.
        cohort_ids = accounts_mod.read_cohort(args.cohort)
        if len(cohort_ids) > BATCH_CAP:
            parser.error(f'--cohort {args.cohort}: {len(cohort_ids)} accounts; batches are '
                         f'{BATCH_CAP} accounts, no more (context/process/decisions.md, '
                         f'2026-09-15)')
    return args.func(args)


if __name__ == '__main__':
    from tools import observe  # code failures -> Better Stack (2026-10-19)
    sys.exit(observe.run(main, tool='planner'))
