"""
Tests for `loop.py`, the daily batch driver:

    python3 -m tools.planner.test_loop

Stdlib only, no network, NO SUBPROCESS, never `apply=True`. Same
FAILURES-list style as the package's other three suites.

Both of the loop's seams are replaced with fakes, which is the whole point
of having them: `_FakePlanner` stands in for `run.plan` (writing the same
four artifacts a real plan writes, into a tmp dir) and `_FakeRunner` stands
in for `run_child` (recording every argv, returning a scripted exit code and
a scripted dispatch report on stdout, and creating the `*-people.csv` a real
finder child would have written). Every assertion below is therefore about
the DRIVER — which steps it runs, in what order, with what argv, and how it
accounts for the result — never about the tools it drives, which have their
own suites.

The argv assertions are load-bearing, not decoration: `--apply` is the only
thing in this repo that writes, so "a dry loop passed `--apply` to a child"
is the one bug that would spend money and send email without anyone asking,
and it cannot be caught by reading the loop's own report.
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
from datetime import date

from . import loop as loop_mod, reasons, sheet as sheet_mod

FAILURES: list[str] = []
TODAY = date(2026, 9, 15)


def check(label: str, got, want) -> None:
    if got != want:
        FAILURES.append(f"{label}\n     got  {got!r}\n     want {want!r}")


def check_true(label: str, ok: bool, detail=None) -> None:
    if not ok:
        suffix = f' — {detail!r}' if detail else ''
        FAILURES.append(f"{label}  (false){suffix}")


def check_in(label: str, needle, haystack) -> None:
    if needle not in haystack:
        FAILURES.append(f"{label}\n     {needle!r} not in {haystack!r}")


# ------------------------------------------------------------------- fakes

# One Campaigns row per lane, enough for `writeback.lane_by_campaign_id`
# (which reads only the id and the approach token off the name) to fold a
# dispatch report's `by_campaign` counts back into lanes.
CAMPAIGN_IDS = {'podcast': 'c-pod', 'mentorship': 'c-men',
                'sales': 'c-sales', 'content': 'c-content'}


def _fixture_sheet(lanes: list[tuple[str, int, int]]) -> sheet_mod.FixtureSheet:
    """A month tab with `Sep 15` as the day column, one row per lane
    `(label, P, E)`, plus a Campaigns tab carrying one row per lane — the
    exact two ranges `run_loop` reads. Header layout mirrors the real sheet:
    row 1 is the merged day header, row 2 is `P`/`E`, rows 3.. are the
    lanes."""
    rows = [['Lane', 'Sep 15', ''], ['', 'P', 'E']]
    rows += [[label, planned, executed] for label, planned, executed in lanes]
    rows.append(['Total', '', ''])
    campaigns = [['name', 'id', 'niche', 'sub', 'level', 'persona', 'size', 'h', 'vars', 'live']]
    for lane, cid in CAMPAIGN_IDS.items():
        campaigns.append([f'{lane}/Ops/L3/Manager/11-250/{lane}-uc', cid, 'PM', '', 'L3',
                          'Manager', '11-250', '', '', 'TRUE'])
    return sheet_mod.FixtureSheet({
        sheet_mod.DEMAND_RANGE_FMT.format(tab='Sep 2026'): rows,
        sheet_mod.CAMPAIGNS_RANGE: campaigns,
    })


class _FakePlanner:
    """`run.plan`'s contract, as much of it as the loop actually reads.

    `batches` is a list of per-call specs: `{'picks': [(record_id, lane)],
    'refill': [domain], 'accounts_picked': int, 'balanced': bool}`. The
    LAST spec repeats forever, so a test that wants every batch to look the
    same passes one.
    """

    def __init__(self, specs: list[dict]):
        self.specs = specs
        self.calls: list[dict] = []

    def __call__(self, *, attio, sheet, today, accounts, apply, label,
                 write_run_report, report_dir, out_dir, progress=None):
        spec = self.specs[min(len(self.calls), len(self.specs) - 1)]
        self.calls.append({'accounts': accounts, 'apply': apply, 'label': label,
                           'out_dir': out_dir})
        os.makedirs(out_dir, exist_ok=True)
        picks = [{'record_id': rid, 'lane': lane, 'queued': True, 'hold': False,
                  'account_id': f'acct-{rid}'}
                 for rid, lane in spec.get('picks', [])]
        plan_path = os.path.join(out_dir, 'plan.json')
        routing_path = os.path.join(out_dir, 'routing.json')
        refill_path = os.path.join(out_dir, 'refill.json')
        with open(plan_path, 'w') as f:
            json.dump({'date': today.isoformat(), 'picks': picks, 'accounts': []}, f)
        with open(routing_path, 'w') as f:
            json.dump({}, f)
        with open(refill_path, 'w') as f:
            json.dump({'refill_accounts': [{'domain': d} for d in spec.get('refill', [])],
                       'reverify_people': []}, f)
        return {
            'tool': 'planner', 'run_id': f'{today.isoformat()}-{label}',
            'balanced': spec.get('balanced', True),
            'unbalanced': spec.get('unbalanced', []),
            'report': {
                'accounts_requested': spec.get('accounts_requested', accounts),
                'accounts_picked': spec.get('accounts_picked', len(picks)),
                'picks': len(picks),
                'routed': spec.get('routed', len(picks)),
            },
            'artifacts': {'plan': plan_path, 'routing': routing_path,
                           'refill': refill_path, 'research': None,
                           'run_report': os.path.join(out_dir, 'run.json')},
        }


def _dispatch_stdout(stopped: list[tuple[str, str]] | None = None,
                      balanced: bool = True, routed: dict | None = None) -> str:
    """What `tools.ingest.dispatch execute` prints: progress lines, then the
    report as a top-level JSON object starting on its own line.

    `routed` is `{lane: n}` — the positive count dispatch keeps per campaign
    and totals in `routed`, which is the ceiling the loop clamps its E
    carry-forward to. A fake that routes nobody therefore credits nobody,
    exactly like the real thing."""
    routed = {'podcast': 99, 'mentorship': 99, 'sales': 99, 'content': 99} \
        if routed is None else routed
    by_campaign = {CAMPAIGN_IDS[lane]: {'name': lane, 'routed': n}
                    for lane, n in routed.items() if n}
    doc = {
        'applied': False,
        'routed': sum(routed.values()), 'pushed': sum(routed.values()),
        'held_preflight': 0, 'held_missing_variables': 0,
        'already_in_instantly': 0, 'failures': [],
        'by_campaign': by_campaign,
        'stages': [{'name': 'dispatch', 'arrived': 0, 'passed': 0,
                     'stopped': [{'id': rid, 'reason': reason, 'detail': ''}
                                 for rid, reason in (stopped or [])], 'flags': []}],
        'balanced': balanced,
        'unbalanced': [] if balanced else ['push: arrived 3 != passed 1 + stopped 1'],
        'run_report': None,
    }
    return '  [queue: 0 people]\n' + json.dumps(doc, indent=1) + '\nDRY RUN\n'


class _FakeRunner:
    """Every child the loop would have spawned, recorded and scripted.

    `fail` maps a substring of the module name (`tools.finder`,
    `tools.ingest.run`, `tools.ingest.dispatch`) to the exit code to return
    for it. Finder calls also write the `*-people.csv` a real child would
    have written, into `finder_dir`, so the concatenation step runs for
    real.
    """

    def __init__(self, *, finder_dir: str, fail: dict | None = None,
                 dispatch_stdout=None, people_rows: int = 2):
        self.finder_dir = finder_dir
        self.fail = fail or {}
        self.dispatch_stdout = dispatch_stdout or (lambda n: _dispatch_stdout())
        self.people_rows = people_rows
        self.calls: list[list[str]] = []
        self.dispatches = 0

    def _code(self, argv: list[str]) -> int:
        joined = ' '.join(argv)
        for needle, code in self.fail.items():
            if needle in joined:
                return code
        return 0

    def __call__(self, argv: list[str]) -> loop_mod.Child:
        self.calls.append(list(argv))
        joined = ' '.join(argv)
        stdout = ''
        if 'tools.finder' in joined:
            label = argv[argv.index('--label') + 1]
            stem = f'{TODAY.isoformat()}-{loop_mod.slugify(label)}'
            os.makedirs(self.finder_dir, exist_ok=True)
            with open(os.path.join(self.finder_dir, f'{stem}-people.csv'), 'w') as f:
                f.write('email,first_name,last_name,company_domain\n')
                for i in range(self.people_rows):
                    f.write(f'p{i}@{label}.com,A,B,{label}.com\n')
            with open(os.path.join(self.finder_dir, f'{stem}.json'), 'w') as f:
                json.dump({'tool': 'finder', 'cost': {'total_usd': 0.25}}, f)
        elif 'tools.ingest.dispatch' in joined:
            self.dispatches += 1
            stdout = self.dispatch_stdout(self.dispatches)
        elif 'tools.ingest.run' in joined:
            stdout = 'ledger: balanced\nrun report: /dev/null/none.json\n'
        return loop_mod.Child(argv=list(argv), returncode=self._code(argv),
                               stdout=stdout, stderr='boom\n' if self._code(argv) else '')


def _run(tmp: str, *, planner, runner, lanes, apply=False, max_batches=20,
         label='test') -> tuple[int, dict, list[str]]:
    printed: list[str] = []
    exit_code, report = loop_mod.run_loop(
        attio=object(), sheet=_fixture_sheet(lanes), today=TODAY, apply=apply,
        max_batches=max_batches, label=label, planner=planner, runner=runner,
        out_dir=os.path.join(tmp, 'planner-runs'),
        report_dir=os.path.join(tmp, 'planner-runs'),
        finder_dir=os.path.join(tmp, 'finder-runs'),
        ingest_dir=os.path.join(tmp, 'ingest-runs'),
        say=printed.append,
    )
    return exit_code, report, printed


def _stage(report: dict, name: str) -> dict:
    return next(s for s in report['stages'] if s['name'] == name)


# ------------------------------------------------------------------- tests

def test_kpi_met_stops_the_day() -> None:
    """Two people a batch against a P of 4: the loop runs exactly two
    batches, stops on `kpi`, and every lane PASSES the `lanes` stage."""
    with tempfile.TemporaryDirectory() as tmp:
        planner = _FakePlanner([
            {'picks': [('p1', 'podcast'), ('p2', 'podcast')], 'accounts_picked': 25},
            {'picks': [('p3', 'podcast'), ('p4', 'podcast')], 'accounts_picked': 25},
            {'picks': [('p5', 'podcast'), ('p6', 'podcast')], 'accounts_picked': 25},
        ])
        runner = _FakeRunner(finder_dir=os.path.join(tmp, 'finder-runs'))
        code, report, printed = _run(tmp, planner=planner, runner=runner,
                                      lanes=[('Podcast', 4, 0)])

        check('exit 0 when the KPI is met', code, 0)
        check('stop cause', report['report']['stop_cause'], 'kpi')
        check('two batches, no more', report['report']['batches_run'], 2)
        lanes = _stage(report, 'lanes')
        check('the lane arrived once', lanes['arrived'], 1)
        check('... and passed', lanes['passed'], 1)
        check('... with nothing stopped', lanes['stopped'], [])
        batches = _stage(report, 'batches')
        check('both batches passed', (batches['arrived'], batches['passed']), (2, 2))
        check('E reached P', report['report']['kpi'][0]['executed'], 4)
        check_true('one compact line per batch',
                   len([p for p in printed if p.startswith('batch ')]) == 2,
                   [p for p in printed if p.startswith('batch ')])


def test_two_empty_batches_exhaust_supply() -> None:
    """A plan that fills nobody, twice running, is the end of the bench —
    not a reason to keep spending the day on it."""
    with tempfile.TemporaryDirectory() as tmp:
        planner = _FakePlanner([{'picks': [], 'accounts_picked': 3}])
        runner = _FakeRunner(finder_dir=os.path.join(tmp, 'finder-runs'))
        code, report, _printed = _run(tmp, planner=planner, runner=runner,
                                       lanes=[('Podcast', 10, 0)])

        check('stop cause', report['report']['stop_cause'], 'supply_exhausted')
        check('stopped after exactly two empty batches',
              report['report']['batches_run'], 2)
        check('supply exhaustion is not a hard failure', code, 0)
        stopped = _stage(report, 'lanes')['stopped']
        check('the short lane says why the loop stopped feeding it',
              [(s['reason'], s['detail']) for s in stopped],
              [('loop:supply_exhausted', '0/10')])
        check('the batches themselves passed — nothing broke',
              _stage(report, 'batches')['passed'], 2)


def test_failing_child_stops_the_batch_and_exits_1() -> None:
    """A non-zero dispatch child with NO parseable report at all (a real
    crash, nothing printed and nothing landed in `ingest_dir`) is still a
    hard stop: the batch carries the reason for the step that failed, the
    loop ends there, and the exit code says so. (A non-zero dispatch child
    that DID print a balanced report is a different case, no longer a
    stop — see `test_balanced_dispatch_report_with_campaign_problem_is_
    not_a_stop`, dispatch's own exit-code table, `tools/ingest/CLAUDE.md`,
    2026-09-15.)"""
    with tempfile.TemporaryDirectory() as tmp:
        planner = _FakePlanner([{'picks': [('p1', 'podcast')], 'accounts_picked': 25}])
        runner = _FakeRunner(finder_dir=os.path.join(tmp, 'finder-runs'),
                              fail={'tools.ingest.dispatch': 1},
                              dispatch_stdout=lambda n: '')
        code, report, printed = _run(tmp, planner=planner, runner=runner,
                                      lanes=[('Podcast', 10, 0)])

        check('exit 1 on a hard stop', code, 1)
        check('stop cause', report['report']['stop_cause'], 'hard')
        stopped = _stage(report, 'batches')['stopped']
        check('the batch stopped with the dispatch reason',
              [s['reason'] for s in stopped], ['loop:dispatch_failed'])
        check('... carrying the child\'s own last stderr line',
              stopped[0]['detail'], 'boom')
        check('one batch only', report['report']['batches_run'], 1)
        check_true('the compact line shows the stop',
                   any('STOPPED loop:dispatch_failed' in p for p in printed), printed)

    with tempfile.TemporaryDirectory() as tmp:
        planner = _FakePlanner([{'picks': [('p1', 'podcast')], 'refill': ['a.com'],
                                 'accounts_picked': 25}])
        runner = _FakeRunner(finder_dir=os.path.join(tmp, 'finder-runs'),
                              fail={'tools.finder': 2})
        code, report, _printed = _run(tmp, planner=planner, runner=runner,
                                       lanes=[('Podcast', 10, 0)])
        check('a failed finder stops the batch at refill', code, 1)
        check('... with the refill reason',
              [s['reason'] for s in _stage(report, 'batches')['stopped']],
              ['loop:refill_failed'])
        check('... and never reaches dispatch', runner.dispatches, 0)


def _dispatch_stdout_with_campaign_problem(n=0) -> str:
    """A BALANCED dispatch report (`execute()` already routed every
    affected lead around the failing campaign, per
    `route:campaign_failed_preflight`) that also carries a pre-flight
    campaign failure — the shape dispatch prints on exit 1 when some
    campaigns failed but the rest still took their leads
    (`tools/ingest/CLAUDE.md`'s exit-code table)."""
    doc = loop_mod._parse_json_object(_dispatch_stdout())
    doc['preflight'] = {
        'ok': False,
        'campaigns': {
            'c-pod': {'name': 'podcast-campaign', 'ok': False,
                     'failures': ['bcc_list lacks crm@naironai.com']},
        },
        'leads': {'failures': []},
    }
    return '  [queue: 0 people]\n' + json.dumps(doc, indent=1) + '\nDRY RUN\n'


def test_balanced_dispatch_report_with_campaign_problem_is_not_a_stop() -> None:
    """Exit 1 on a dispatch child no longer means the batch failed
    (dispatch's own CLI, 2026-09-15: exit 1 now means "unbalanced" or
    "every routed campaign failed pre-flight" — `tools/ingest/CLAUDE.md`).
    `execute()` already routes a lead around a failing campaign before it
    ever prints this report (`route:campaign_failed_preflight`), so a
    BALANCED report with a campaign problem is a COMPLETED batch: no
    `batches` stop, the day keeps going, and the problem lands in the
    batch row's `warnings` instead."""
    with tempfile.TemporaryDirectory() as tmp:
        planner = _FakePlanner([{'picks': [('p1', 'podcast')], 'accounts_picked': 25}])
        runner = _FakeRunner(finder_dir=os.path.join(tmp, 'finder-runs'),
                              fail={'tools.ingest.dispatch': 1},
                              dispatch_stdout=_dispatch_stdout_with_campaign_problem)
        code, report, printed = _run(tmp, planner=planner, runner=runner,
                                     lanes=[('Podcast', 10, 0)], max_batches=1)

        check('not a hard stop', report['report']['stop_cause'] == 'hard', False)
        stopped = _stage(report, 'batches')['stopped']
        check('the batch is not stopped despite dispatch exiting 1', stopped, [])
        row = report['report']['batches'][0]
        check('batch.stop stays None', row['stop'], None)
        check('the campaign problem lands in warnings',
              [w['name'] for w in row['warnings']], ['podcast-campaign'])
        check('the failure text rides along',
              row['warnings'][0]['failures'], ['bcc_list lacks crm@naironai.com'])
        check_true('the printed line notes the warning, not a stop',
                   any('campaign problem(s) routed around' in p for p in printed), printed)
        check_true('never prints STOPPED for this batch',
                   not any('STOPPED' in p for p in printed), printed)


def test_unbalanced_dispatch_report_is_its_own_stop() -> None:
    """A child that exits 0 while its ledger does not balance is the exact
    leak the law exists to catch — it must not be counted as a good batch."""
    with tempfile.TemporaryDirectory() as tmp:
        planner = _FakePlanner([{'picks': [('p1', 'podcast')], 'accounts_picked': 25}])
        runner = _FakeRunner(finder_dir=os.path.join(tmp, 'finder-runs'),
                              dispatch_stdout=lambda n: _dispatch_stdout(balanced=False))
        code, report, _printed = _run(tmp, planner=planner, runner=runner,
                                       lanes=[('Podcast', 10, 0)])
        check('exit 1', code, 1)
        check('the batch stopped loop:unbalanced',
              [s['reason'] for s in _stage(report, 'batches')['stopped']],
              ['loop:unbalanced'])


def test_refill_runs_only_when_the_plan_is_short_and_node_3_named_accounts() -> None:
    """Three cases, one rule: refill when `filled < still needed` AND the
    refill list is non-empty. Anything else spends vendor money for nothing."""
    def finder_calls(runner) -> list[str]:
        return [c[c.index('--account') + 1] for c in runner.calls if 'tools.finder' in ' '.join(c)]

    # (a) short, and node 3 named two accounts -> refill runs
    with tempfile.TemporaryDirectory() as tmp:
        planner = _FakePlanner([{'picks': [('p1', 'podcast')], 'refill': ['a.com', 'b.com'],
                                 'accounts_picked': 25}])
        runner = _FakeRunner(finder_dir=os.path.join(tmp, 'finder-runs'))
        _code, report, _printed = _run(tmp, planner=planner, runner=runner,
                                        lanes=[('Podcast', 10, 0)], max_batches=1)
        check('the finder ran on both named accounts', finder_calls(runner), ['a.com', 'b.com'])
        row = report['report']['batches'][0]
        check('the batch row records the refill', row['refill']['ran'], True)
        check('... with each finder run\'s cost', row['refill']['cost_usd'], 0.5)
        check('... and the concatenated people count', row['refill']['people_rows'], 4)
        check('the ingest child ran once',
              len([c for c in runner.calls if 'tools.ingest.run' in ' '.join(c)]), 1)
        check('the plan ran twice: dry, then again after the refill',
              [c['label'].rsplit('-', 1)[-1] for c in planner.calls], ['dry', 'refilled'])

    # (b) short, but node 3 named nobody -> no refill, and no ingest either
    with tempfile.TemporaryDirectory() as tmp:
        planner = _FakePlanner([{'picks': [('p1', 'podcast')], 'refill': [],
                                 'accounts_picked': 25}])
        runner = _FakeRunner(finder_dir=os.path.join(tmp, 'finder-runs'))
        _code, report, _printed = _run(tmp, planner=planner, runner=runner,
                                        lanes=[('Podcast', 10, 0)], max_batches=1)
        check('no finder child with an empty refill list', finder_calls(runner), [])
        check('no ingest child either',
              [c for c in runner.calls if 'tools.ingest.run' in ' '.join(c)], [])
        check('the batch row says refill never ran',
              report['report']['batches'][0]['refill']['ran'], False)

    # (c) the plan already fills everything the lanes still need -> no refill
    with tempfile.TemporaryDirectory() as tmp:
        planner = _FakePlanner([{'picks': [('p1', 'podcast'), ('p2', 'podcast')],
                                 'refill': ['a.com'], 'accounts_picked': 25}])
        runner = _FakeRunner(finder_dir=os.path.join(tmp, 'finder-runs'))
        _code, report, _printed = _run(tmp, planner=planner, runner=runner,
                                        lanes=[('Podcast', 2, 0)], max_batches=1)
        check('a plan that meets the need never refills', finder_calls(runner), [])
        check('one plan call, not two', len(planner.calls), 1)


def test_dry_refill_is_capped_at_five_domains() -> None:
    """The finder bills the vendors with or without `--apply`, so a dry day
    never turns into a full-price one."""
    with tempfile.TemporaryDirectory() as tmp:
        domains = [f'a{i}.com' for i in range(9)]
        planner = _FakePlanner([{'picks': [], 'refill': domains, 'accounts_picked': 25}])
        runner = _FakeRunner(finder_dir=os.path.join(tmp, 'finder-runs'))
        _code, report, _printed = _run(tmp, planner=planner, runner=runner,
                                        lanes=[('Podcast', 10, 0)], max_batches=1)
        row = report['report']['batches'][0]
        check('capped at DRY_REFILL_DOMAINS', len(row['refill']['accounts']),
              loop_mod.DRY_REFILL_DOMAINS)
        check_true('and the cap is said out loud, not silent',
                   any('dry run: refill capped' in n for n in row['refill']['notes']),
                   row['refill']['notes'])


def test_batch_size_can_never_exceed_25() -> None:
    """A plan that picked more than `BATCH_CAP` accounts means the cap was
    widened somewhere: the loop raises rather than dispatching it."""
    with tempfile.TemporaryDirectory() as tmp:
        planner = _FakePlanner([{'picks': [('p1', 'podcast')], 'accounts_picked': 26}])
        runner = _FakeRunner(finder_dir=os.path.join(tmp, 'finder-runs'))
        raised = None
        try:
            _run(tmp, planner=planner, runner=runner, lanes=[('Podcast', 10, 0)])
        except loop_mod.LoopError as e:
            raised = str(e)
        check_true('LoopError on an over-size batch', raised is not None, raised)
        check_in('... naming the rule', 'batches are 25 accounts, no more', raised or '')
        check('the plan is always asked for exactly 25',
              {c['accounts'] for c in planner.calls}, {25})
        check('nothing was dispatched', runner.dispatches, 0)

    check('the CLI and the loop agree on the cap',
          __import__('tools.planner.__main__', fromlist=['BATCH_CAP']).BATCH_CAP,
          loop_mod.BATCH_CAP)


def test_dry_mode_never_passes_apply_to_a_child() -> None:
    """The money test. Every argv the loop produced, and every in-process
    plan call, must be dry."""
    with tempfile.TemporaryDirectory() as tmp:
        planner = _FakePlanner([{'picks': [('p1', 'podcast')], 'refill': ['a.com'],
                                 'accounts_picked': 25}])
        runner = _FakeRunner(finder_dir=os.path.join(tmp, 'finder-runs'))
        _code, _report, _printed = _run(tmp, planner=planner, runner=runner,
                                         lanes=[('Podcast', 10, 0)], max_batches=1)

        with_apply = [c for c in runner.calls if '--apply' in c]
        check('no child was given --apply', with_apply, [])
        check('nor was the in-process plan', [c['apply'] for c in planner.calls], [False, False])
        check_true('the finder is still capped in dollars',
                   all('--cap-usd' in c for c in runner.calls if 'tools.finder' in ' '.join(c)),
                   runner.calls)
        check_true('dispatch is told which planner run it is finishing',
                   any('--planner-run' in c for c in runner.calls), runner.calls)


def test_max_batches_is_the_ceiling() -> None:
    """The day stops at `--max-batches` even while a lane is short, and the
    lane says that is why."""
    with tempfile.TemporaryDirectory() as tmp:
        planner = _FakePlanner([
            {'picks': [('p1', 'podcast')], 'accounts_picked': 25},
            {'picks': [('p2', 'podcast')], 'accounts_picked': 25},
            {'picks': [('p3', 'podcast')], 'accounts_picked': 25},
        ])
        runner = _FakeRunner(finder_dir=os.path.join(tmp, 'finder-runs'))
        code, report, _printed = _run(tmp, planner=planner, runner=runner,
                                       lanes=[('Podcast', 50, 0)], max_batches=2)
        check('ran exactly --max-batches batches', report['report']['batches_run'], 2)
        check('stop cause', report['report']['stop_cause'], 'max_batches')
        check('the short lane blames the ceiling, not the supply',
              [(s['reason'], s['detail']) for s in _stage(report, 'lanes')['stopped']],
              [('loop:max_batches', '2/50')])
        check('a ceiling is not a failure', code, 0)


def test_the_same_person_is_never_counted_twice() -> None:
    """In a dry loop nothing writes `sweep_state`, so the same 25 accounts
    come back every batch. Counting their picks again would invent executed
    rows — and would hide the end of the bench."""
    with tempfile.TemporaryDirectory() as tmp:
        planner = _FakePlanner([{'picks': [('p1', 'podcast'), ('p2', 'podcast')],
                                 'accounts_picked': 25}])
        runner = _FakeRunner(finder_dir=os.path.join(tmp, 'finder-runs'))
        _code, report, _printed = _run(tmp, planner=planner, runner=runner,
                                        lanes=[('Podcast', 10, 0)])
        rows = report['report']['batches']
        check('batch 1 counts both people', rows[0]['routed_new_people'], 2)
        check('batch 2 counts nobody new', rows[1]['routed_new_people'], 0)
        check('so E stays at 2', report['report']['kpi'][0]['executed'], 2)
        check('and the repeat reads as exhausted supply',
              report['report']['stop_cause'], 'supply_exhausted')


def test_dispatch_stops_are_subtracted_from_e() -> None:
    """Someone dispatch stopped never went, whatever the plan hoped."""
    with tempfile.TemporaryDirectory() as tmp:
        planner = _FakePlanner([{'picks': [('p1', 'podcast'), ('p2', 'podcast')],
                                 'accounts_picked': 25}])
        runner = _FakeRunner(
            finder_dir=os.path.join(tmp, 'finder-runs'),
            dispatch_stdout=lambda n: _dispatch_stdout(
                stopped=[('p2', 'gate:hook_not_approved')], routed={'podcast': 2}))
        _code, report, _printed = _run(tmp, planner=planner, runner=runner,
                                        lanes=[('Podcast', 10, 0)], max_batches=1)
        check('only the person who was not held counts',
              report['report']['batches'][0]['executed_new_by_lane'], {'podcast': 1})


def test_nobody_is_credited_when_dispatch_routed_nobody() -> None:
    """The leak the first live run found: dispatch reported `routed: 0`
    while its queue read arrived thousands of OTHER people, so six picks it
    never arrived survived `went_ids`\' subtraction. `routed` is the
    ceiling — zero routed means zero executed, whatever the plan hoped."""
    with tempfile.TemporaryDirectory() as tmp:
        planner = _FakePlanner([{'picks': [('p1', 'content'), ('p2', 'content')],
                                 'accounts_picked': 25}])
        runner = _FakeRunner(finder_dir=os.path.join(tmp, 'finder-runs'),
                              dispatch_stdout=lambda n: _dispatch_stdout(routed={}))
        _code, report, _printed = _run(tmp, planner=planner, runner=runner,
                                        lanes=[('Content advice', 10, 0)], max_batches=1)
        check('nobody is credited', report['report']['batches'][0]['executed_new_by_lane'], {})
        check('E stays where it was', report['report']['kpi'][0]['executed'], 0)
        check_true('and the run report says why, by batch',
                   any('dispatch routed nobody' in n for n in report['report']['notes']),
                   report['report']['notes'])


def test_e_is_capped_by_the_by_campaign_counts() -> None:
    """When the plan-side subtraction and dispatch\'s own per-campaign
    counts disagree, the smaller number wins and the disagreement is
    recorded — under-counting costs a batch, over-counting fakes a send."""
    with tempfile.TemporaryDirectory() as tmp:
        planner = _FakePlanner([{'picks': [('p1', 'sales'), ('p2', 'sales'), ('p3', 'sales')],
                                 'accounts_picked': 25}])
        runner = _FakeRunner(finder_dir=os.path.join(tmp, 'finder-runs'),
                              dispatch_stdout=lambda n: _dispatch_stdout(routed={'sales': 2}))
        _code, report, _printed = _run(tmp, planner=planner, runner=runner,
                                        lanes=[('Sales', 10, 0)], max_batches=1)
        row = report['report']['batches'][0]
        check('capped at what dispatch routed', row['executed_new_by_lane'], {'sales': 2})
        check('the cross-check is recorded beside it',
              row['executed_by_lane_cross_check'], {'sales': 2})
        check_true('the disagreement is a note, not a silent trim',
                   any('took the smaller' in n for n in report['report']['notes']),
                   report['report']['notes'])


def test_vocabulary_is_closed_and_new() -> None:
    """Both new stages exist in `reasons.py`, and adding them did not touch
    the seven that were already there."""
    check('batches reasons', sorted(reasons.REASONS['batches']),
          ['loop:dispatch_failed', 'loop:ingest_failed', 'loop:plan_failed',
           'loop:refill_failed', 'loop:unbalanced'])
    check('lanes reasons', sorted(reasons.REASONS['lanes']),
          ['loop:kpi_short', 'loop:max_batches', 'loop:supply_exhausted'])
    for stage in ('demand', 'accounts', 'fill', 'route', 'research', 'writeback', 'sweep'):
        check_in(f'{stage} still in the vocabulary', stage, reasons.REASONS)
    check('both new stages are in PLANNER_STAGES',
          [s for s in ('batches', 'lanes') if s in reasons.PLANNER_STAGES],
          ['batches', 'lanes'])


TESTS = [
    test_kpi_met_stops_the_day,
    test_two_empty_batches_exhaust_supply,
    test_failing_child_stops_the_batch_and_exits_1,
    test_balanced_dispatch_report_with_campaign_problem_is_not_a_stop,
    test_unbalanced_dispatch_report_is_its_own_stop,
    test_refill_runs_only_when_the_plan_is_short_and_node_3_named_accounts,
    test_dry_refill_is_capped_at_five_domains,
    test_batch_size_can_never_exceed_25,
    test_dry_mode_never_passes_apply_to_a_child,
    test_max_batches_is_the_ceiling,
    test_the_same_person_is_never_counted_twice,
    test_dispatch_stops_are_subtracted_from_e,
    test_nobody_is_credited_when_dispatch_routed_nobody,
    test_e_is_capped_by_the_by_campaign_counts,
    test_vocabulary_is_closed_and_new,
]


def run_all() -> int:
    for test in TESTS:
        try:
            test()
        except Exception as e:  # noqa: BLE001 — a raise is a failure, reported like one
            FAILURES.append(f'{test.__name__} raised {type(e).__name__}: {e}')
    if FAILURES:
        print(f'{len(FAILURES)} FAILURE(S):')
        for f in FAILURES:
            print(f'- {f}')
        return 1
    print(f'{len(TESTS)} test functions OK, 0 failures')
    return 0


if __name__ == '__main__':
    sys.exit(run_all())
