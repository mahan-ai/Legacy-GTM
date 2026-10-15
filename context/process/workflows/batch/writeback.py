"""After dispatch: make the day's executed numbers (E) on the planner sheet
match what actually went, for every email AND LinkedIn lane. P = planned,
E = executed (Luka). The planner reads remaining = P - E per channel, so a
wrong or blank E makes every later batch see the wrong demand (10-09: a blank
LinkedIn E gave 61 LinkedIn picks against a plan of 12).

    python3 context/process/workflows/batch/writeback.py <day YYYY-MM-DD> [--adjust Email:content=-2 ...] [--note '...'] [--again] [--apply]

Since 2026-10-15 (Luka) every E cell of the month tabs is a SUMIFS formula
over the Batches tab, which batch_log.py rebuilds from Attio at every batch
step. So once that tab exists this script NEVER writes an E value (that
would overwrite the formula; see FALLBACK below for before it exists). Truth is Attio campaign_enrollments with enrolled_date == day, by
channel and lane (first path segment of campaign_name; li/... uses the
second), counted the same way batch_log.py counts them.

Anyone dispatched and then paused before sending is subtracted with --adjust
(2026-10-09: Kearny and Hispanic Housing, `--adjust Email:content=-2`); the
flag repeats, and each one becomes a persisted Adjustment row on the Batches
tab (`batch_log.py adjust`). An adjustment already recorded for this day and
lane with the same number is skipped (a re-run after a failed sync must not
subtract twice; --again adds it anyway). The record is
tools/planner/runs/<day>-writeback-adjust.json.

--apply: each --adjust -> `batch_log.py adjust --apply`, then
`batch_log.py sync --apply --strict`, then `batch_log.py verify --day <day>`;
exit 1 if any of them fails or verify finds a mismatch. Without --apply:
`batch_log.py sync` (prints what it would write) and verify, exit 0. Both
then print E per lane, read back from the month tab, next to Attio.

FALLBACK until `batch_log.py setup --apply` has run (no Batches tab yet, so
E are still plain values nothing else updates): it writes E the old way,
Attio + every --adjust, with force, and says so loudly. Without it a dispatch
in that gap left E stale and the next batch over-allocated.
"""
from __future__ import annotations

import collections
import json
import os
import subprocess
import sys
from datetime import date, datetime, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..', '..', '..', '..'))
BATCH_LOG = os.path.join(HERE, 'batch_log.py')
LANE = {'podcast': 'Podcast', 'mentorship': 'Mentorship', 'sales': 'Sales', 'content': 'Content'}


def attio_counts(day: date, attio=None) -> collections.Counter:
    """Enrollments of `day` keyed by models.lane_key(channel, lane)."""
    from tools.ingest.attio import Attio
    from tools.planner import models
    a = attio or Attio(dry_run=True)
    enr = [e for e in a.query('campaign_enrollments', {'enrolled_date': {'$gte': day.isoformat()}})
           if str(Attio.value(e, 'enrolled_date') or '')[:10] == day.isoformat()]
    c = collections.Counter()
    for e in enr:
        name = str(Attio.value(e, 'campaign_name') or '')
        lane = name.split('/')[0].lower()
        if lane == 'li':
            lane = (name.split('/') + [''])[1].lower()
        c[(Attio.value(e, 'channel') or 'Email', lane)] += 1
    print(day, 'enrollments', len(enr), dict(c))
    return collections.Counter({models.lane_key(ch, l): n for (ch, l), n in c.items() if l in LANE})


def parse_adjusts(argv: list[str]) -> list[tuple[str, int]]:
    out = []
    for i, a in enumerate(argv):
        if a == '--adjust':
            key, n = argv[i + 1].rsplit('=', 1)
            out.append((key, int(n)))
    return out


def batch_log(args: list[str]) -> int:
    """One batch_log.py command, its output straight to ours."""
    if not os.path.exists(BATCH_LOG):
        print('batch_log: batch_log.py not found')
        return 2
    sys.stdout.flush()
    env = dict(os.environ, PYTHONPATH=os.pathsep.join(x for x in (ROOT, os.environ.get('PYTHONPATH')) if x))
    return subprocess.run([sys.executable, BATCH_LOG, *args], cwd=ROOT, env=env).returncode


def adjust_record(day: date) -> str:
    return os.path.join(ROOT, 'tools/planner/runs', f'{day.isoformat()}-writeback-adjust.json')


def read_record(day: date) -> list[dict]:
    try:
        with open(adjust_record(day)) as f:
            return json.load(f).get('adjustments') or []
    except (OSError, ValueError):
        return []


def write_record(day: date, rows: list[dict]) -> None:
    p = adjust_record(day)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p + '.tmp', 'w') as f:
        json.dump({'day': day.isoformat(), 'adjustments': rows}, f, indent=1)
    os.replace(p + '.tmp', p)


def sheet_e(day: date, client=None) -> dict[str, tuple[str, int]] | str:
    """{lane_key: (row label, E)} read back from the month tab (read only),
    or why it could not be read."""
    from tools.planner import models, sheet as sh
    try:
        res = sh.read_demand(client or sh.GsheetsCLI(dry_run=True), day, include_unplanned=True)
    except Exception as e:  # noqa: BLE001 - the printout is a convenience; verify is the check
        return f'{type(e).__name__}: {str(e)[:200]}'
    dem = res[0] if isinstance(res, tuple) else res
    return {models.lane_key(d.channel, d.lane): (d.label, d.executed) for d in dem}


def legacy_write(day: date, adjusts: list[tuple[str, int]], apply: bool, attio=None, client=None) -> int:
    """The pre-2026-10-15 writeback (E = Attio + adjusts, force), for the
    gap before `batch_log.py setup --apply` creates the Batches tab and the
    E formulas. sheet.write_executed itself refuses once that tab exists."""
    from tools.planner import models, sheet as sh
    print('WARNING: the Batches tab does not exist yet (batch_log.py setup --apply has not run), so E is '
          'still plain values: writing E the old way (Attio + --adjust, force).')
    ex = attio_counts(day, attio)
    for key, n in adjusts:
        ex[key] += n
    client = client or sh.GsheetsCLI(dry_run=not apply)
    res = sh.read_demand(client, day, include_unplanned=True)
    dem = res[0] if isinstance(res, tuple) else res
    out = sh.write_executed(client, day, dem, {models.lane_key(d.channel, d.lane): ex.get(models.lane_key(d.channel, d.lane), 0)
                                               for d in dem}, apply=apply, force=True)
    print([(o['label'], o['cell'], o['previous'], o['value'], o['written']) for o in out])
    for key, n in adjusts:
        print(f'after setup, keep this correction as an Adjustment row: python3 {os.path.relpath(BATCH_LOG, ROOT)} '
              f"adjust --day {day.isoformat()} --lane {key} --n {n} --note '...' --apply")
    bad = [o for o in out if o.get('stop') not in (None, 'writeback:nothing_executed')]
    for o in bad:
        print(f"E {o['label']}: {o['stop']} {o.get('detail') or ''}".rstrip())
    if not apply:
        print('dry run: nothing written')
        return 0
    return 1 if bad else 0


def main(argv: list[str] | None = None, *, attio=None, client=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    day = date.fromisoformat(argv[0])
    apply = '--apply' in argv
    note = argv[argv.index('--note') + 1] if '--note' in argv else 'writeback --adjust (paused before sending)'
    adjusts = parse_adjusts(argv)
    rc = 0

    from tools.planner import sheet as sh
    state = sh.e_cells_are_formulas(client or sh.GsheetsCLI(dry_run=True), day)
    if state is False:
        return legacy_write(day, adjusts, apply, attio, client)
    if state is None:
        print('WARNING: neither the Batches tab nor the month tab could be read; trying the sync anyway')

    done = read_record(day)
    for key, n in adjusts:
        prior = [r for r in done if r.get('lane') == key and r.get('n') == n]
        if prior and '--again' not in argv:
            print(f'adjust {key} {n:+d}: already recorded for {day} at {prior[-1].get("at")}, skipped '
                  f'(--again adds it anyway)')
            continue
        code = batch_log(['adjust', '--day', day.isoformat(), '--lane', key, '--n', str(n), '--note', note]
                         + (['--apply'] if apply else []))
        if code:
            print(f'adjust {key} {n:+d}: batch_log.py adjust exited {code}')
            rc = 1
        elif apply:
            done.append({'lane': key, 'n': n, 'note': note,
                         'at': datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')})
            write_record(day, done)

    code = batch_log(['sync', '--apply', '--strict'] if apply else ['sync'])
    if code:
        print(f'batch_log.py sync exited {code}')
        rc = 1
    vcode = batch_log(['verify', '--day', day.isoformat()])
    print(f"verify {day}: {'OK' if vcode == 0 else f'MISMATCH or failure (exit {vcode})'}")

    attio_n = attio_counts(day, attio)
    e = sheet_e(day, client)
    if isinstance(e, str):
        print(f'month tab E not read back: {e}')
    else:
        print('lane | E (month tab) | Attio')
        for key in sorted(set(e) | set(attio_n)):
            label, ev = e.get(key, (key, None))
            print(f"{label} | {'-' if ev is None else ev} | {attio_n.get(key, 0)}")
    if not apply:
        print('dry run: nothing written' + (f'; {len(adjusts)} adjustment(s) not recorded' if adjusts else ''))
        return 0
    return 1 if rc or vcode else 0


if __name__ == '__main__':
    sys.exit(main())
