"""
**NOT PORTED (2026-10-05): `python3 -m tools.planner loop` refuses to run**
(`__main__.LOOP_NOT_PORTED`). This driver still refills with the email-first
`tools.finder run --account`, ingests without `--accounts-file` (so C2 never
stamps `people_found_at`), has no contact step, and stops on lane E >= P
instead of the channel daily total. The day runs through
`context/process/workflows/daily-loop.js`. `run_loop` is kept for its tests
and as the starting point of a port.

The daily batch driver: a day is a LOOP of 25-account batches, never one big
run (Luka, 2026-09-15, `context/process/decisions.md`; the chain itself is
`context/process/08-whole-loop-run.md`).

One batch is five steps, in this order:

  1. `plan` dry, in-process (`run.plan`, never a shell-out to ourselves) —
     the cheap look at what today's 25 accounts can actually fill.
  2. REFILL, whenever node 3 named any picked account with fewer than 4
     distinct benched-emailable slices (`accounts:refill_needed`) —
     independent of whether the lanes still need more people (Luka,
     2026-09-15: the outcome target is 4 emailable people per account,
     every batch, not just enough to clear today's KPI). The finder runs
     on every named account, up to all 25 picked (`BATCH_CAP`) and capped
     at `DRY_REFILL_DOMAINS` in a dry loop, as a child process, up to
     `REFILL_PARALLEL` at once; their `*-people.csv` outputs are
     concatenated, and `tools.ingest.run` ingests the concatenation. Then
     step 1 runs again over the same 25 accounts, now with a deeper bench.
     Each targeted account's benched-emailable count and distinct-slice
     count are snapshotted before and after, so the batch row can report
     whether it actually reached 4.
  3. `plan` with the loop's own apply flag — the batch's `routing.json`.
  4. `tools.ingest.dispatch execute <routing.json>` as a child process
     (its pre-flight runs inside it).
  5. KPI: E and P per lane, re-read from the sheet, carried forward in
     memory for whatever the sheet cannot yet know.

Why the seams are where they are:

* **The planner is called in-process, everything else is a child.** Calling
  `run.plan` directly keeps one Attio client, one sheet client and one
  `--fixtures` universe for the whole day; shelling out to ourselves would
  re-authenticate and re-read per batch and would make the 25-cap a string
  in an argv instead of an argument. The finder, ingest and dispatch are
  separate tools with their own ledgers and their own run reports — running
  them as processes is what keeps those reports honest and independent, and
  it is exactly the chain `08-whole-loop-run.md` documents by hand.
* **Network only inside the threads.** `ThreadPoolExecutor` runs the finder
  children; every ledger call, every counter and every report row is
  written back on the main thread after the pool drains, so a bookkeeping
  bug can never be a race.
* **`--apply` is never inferred.** Dry is the default and makes zero writes:
  the children are launched WITHOUT `--apply` (they are dry by default),
  `run.plan` is called with `apply=False`, and nothing here ever writes the
  sheet — `tools.planner writeback` is the only thing that writes E.
  The refill finder still spends vendor money even dry (the vendors are
  live either way), so a dry loop caps refill at `DRY_REFILL_DOMAINS`
  domains and says so on the batch line.

Why E is computed the way it is: `writeback.went_ids` is the SAME function
the real write-back uses to decide who actually went, so the loop's
in-memory carry-forward is by construction the same set a later `--apply`
write-back would credit. `went_ids` (fixed 2026-09-16) is now itself the
one place that caps a candidate against dispatch's own positive counts
(`pushed`, and the `push` stage's own `passed` when available) and forces
`went` empty outright when dispatch pushed nobody — see its own docstring
for the 2026-09-15/16 incident that made this necessary. This loop used to
re-derive that cap itself (`_clamp_to_dispatch`, against the dispatch
report's `by_campaign` counts folded to lanes) because `went_ids`'s
subtraction alone could not be trusted; now that `went_ids` already does
the capping, the loop just trusts its output — one source, not two that
can drift apart. `by_campaign` folded to lanes is still recorded on every
batch row as `executed_by_lane_cross_check`, but purely as a read-only
diagnostic now, never as a second gate.

Stops, per the law (`context/process/e2e-tests.md`): stage `batches` (one
row per batch, passes when its dispatch report balanced) and stage `lanes`
(one row per live lane at the end, passes when E >= P). The vocabulary is
in `reasons.py` under `'batches'` and `'lanes'`; a new way for a batch to
die means adding the code there first.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
import importlib
from datetime import date

from ..ingest.ledger import Ledger, LedgerError
from ..ingest import report as report_mod
# The finder names its CSV `<date>-<slugified label>-people.csv` through this
# exact function (`tools.finder.run.run_batch`'s `run_id`), so the loop
# imports it rather than re-implementing the slug and drifting from it.
from ..ingest.report import _slugify as slugify

from . import reasons, run as run_mod, sheet as sheet_mod
from .models import lane_key

# Not `from . import writeback as writeback_mod`: `tools/planner/__init__.py`
# exposes the package-level `tools.planner.writeback` ADAPTER FUNCTION under
# this exact name, which shadows the submodule for any later `getattr`-based
# import (`run.py`'s own docstring has the full explanation). `importlib`
# reaches the submodule in `sys.modules` directly, immune to that shadow.
writeback_mod = importlib.import_module('.writeback', __package__)

BATCH_CAP = 25              # accounts per batch, the hard rule of 2026-09-15
MAX_BATCHES_DEFAULT = 20    # a day is many small batches, not an unbounded spin
REFILL_PARALLEL = 6         # finder children at once
REFILL_CAP_USD = 2.0        # per refilled account, `--cap-usd`
DRY_REFILL_DOMAINS = 5      # a dry loop still bills the vendors: cap it hard
EMPTY_BATCHES_TO_STOP = 2   # two batches that routed nobody new = supply exhausted

PYTHON = sys.executable or 'python3'


class LoopError(RuntimeError):
    """An invariant of the loop itself is broken — a batch bigger than
    `BATCH_CAP`, or the 25-rule drifting between this module and the CLI.
    Never a run outcome (those are ledger stops); always loud."""


# --------------------------------------------------------------- child seam

@dataclass
class Child:
    """One child process, recorded whole. `argv` is kept so a test can
    assert on it — `--apply` must never appear in a dry run's argv."""
    argv: list[str]
    returncode: int
    stdout: str = ''
    stderr: str = ''


def run_child(argv: list[str], *, timeout: int = 3600) -> Child:
    """The default runner: one child process, from the repo root, output
    captured. `python3 -u` on every command line so a long child's progress
    is not lost in a pipe buffer when the loop is killed."""
    result = subprocess.run(argv, cwd=repo_root(), capture_output=True, text=True,
                             check=False, timeout=timeout)
    return Child(argv=list(argv), returncode=result.returncode,
                 stdout=result.stdout or '', stderr=result.stderr or '')


def repo_root() -> str:
    """`<repo>` — two directories above `tools/planner/`."""
    here = os.path.dirname(os.path.abspath(__file__))
    return os.path.dirname(os.path.dirname(here))


# ------------------------------------------------------------------ helpers

def _check_batch_cap() -> None:
    """The 25-account rule is written down in three CLIs (`tools.finder.run`,
    `tools.planner.__main__`, here). Drift between them is exactly how a
    "small fix" would let a 50-account batch through, so the loop refuses to
    start if this module and the planner CLI disagree."""
    from . import __main__ as cli      # plain module import; its __main__ guard keeps main() unrun
    if cli.BATCH_CAP != BATCH_CAP:
        raise LoopError(f'BATCH_CAP drift: loop.py {BATCH_CAP} != __main__.py {cli.BATCH_CAP}')


def _parse_json_object(text: str):
    """The first top-level JSON object printed on its own line, or `None`.

    `tools.ingest.dispatch execute` prints indented progress lines
    (`  [msg]`) and then `json.dumps(report, indent=1)`, whose first line is
    a bare `{` in column 0 — that is the anchor, and `raw_decode` takes it
    from there so trailing output (the DRY RUN line) is ignored.
    """
    start = 0 if text.startswith('{\n') else -1
    if start < 0:
        idx = text.find('\n{\n')
        if idx < 0:
            return None
        start = idx + 1
    try:
        obj, _end = json.JSONDecoder().raw_decode(text[start:])
    except ValueError:
        return None
    return obj if isinstance(obj, dict) else None


def _run_report_path(text: str) -> str | None:
    """`tools.ingest.run run` prints `run report: <path>` — the only way to
    learn where a child's report landed, because `write_report` adds
    `-2`, `-3`… on a filename collision and the caller cannot predict it."""
    for line in text.splitlines():
        if line.startswith('run report: '):
            path = line[len('run report: '):].strip()
            return path or None
    return None


def _newest(paths: list[str]) -> str | None:
    existing = [p for p in paths if os.path.exists(p)]
    if not existing:
        return None
    return max(existing, key=lambda p: os.path.getmtime(p))


def _load_json(path: str | None):
    if not path or not os.path.exists(path):
        return None
    try:
        with open(path) as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def _dispatch_counts(doc: dict) -> dict:
    """The push/held/failed counters, from either shape of the dispatch
    document: the dict `execute()` returns and prints (counters at the top
    level, `by_campaign` included), or the persisted run report, where the
    same counters live under `report` and `by_campaign` does not survive at
    all (`writeback.py`'s docstring)."""
    inner = doc.get('report') if isinstance(doc.get('report'), dict) else {}

    def pick(key, default=0):
        if key in doc:
            return doc[key]
        return inner.get(key, default)

    return {
        'routed': pick('routed'),
        'pushed': pick('pushed'),
        'held_preflight': pick('held_preflight'),
        'held_missing_variables': pick('held_missing_variables'),
        # WP10: dispatch writes both `already_in_campaign` (the
        # provider-neutral name) and `already_in_instantly` for one wave —
        # prefer the new spelling when either shape of the doc carries it,
        # but this function's own OUTPUT key stays `already_in_instantly`
        # (test_loop.py / test_route_run.py fixtures and every downstream
        # reader depend on that name, not on which provider sent the mail).
        'already_in_instantly': (pick('already_in_campaign')
                                 if ('already_in_campaign' in doc or 'already_in_campaign' in inner)
                                 else pick('already_in_instantly')),
        'failed': len(doc.get('failures') or []),
        'by_campaign': doc.get('by_campaign') or {},
    }


def _preflight(doc: dict) -> dict:
    """`doc['preflight']` (the dict `execute()` returns and prints) or
    `doc['report']['preflight']` (the persisted run report's shape,
    `dispatch.Dispatcher.execute`'s `_finish` puts it under `extra`) —
    same two-shapes split `_dispatch_counts` above already handles."""
    if isinstance(doc.get('preflight'), dict):
        return doc['preflight']
    inner = doc.get('report') if isinstance(doc.get('report'), dict) else {}
    pf = inner.get('preflight')
    return pf if isinstance(pf, dict) else {}


def _campaign_warnings(doc: dict) -> list[dict]:
    """Campaign problems pre-flight found, on a dispatch report whose
    LEDGER still balanced. `execute()` already routed every affected
    lead's segment around the failing campaign
    (`route:campaign_failed_preflight`) before this report was ever
    printed, so exit 1 here means "some campaigns need attention", not
    "the batch failed" (`tools/ingest/CLAUDE.md`'s dispatch exit-code
    table) — one entry per failing campaign, its Instantly id, name
    (`None` when it could not even be fetched), and its failure strings,
    for the batch row to carry instead of a hard stop."""
    campaigns = _preflight(doc).get('campaigns') or {}
    return [
        {'campaign_id': cid, 'name': c.get('name'), 'failures': list(c.get('failures') or [])}
        for cid, c in campaigns.items() if not c.get('ok', True)
    ]


def _went_by_lane(plan_doc: dict, went: set, seen: set) -> dict[str, list[str]]:
    """`models.lane_key(channel, lane)` -> the ids that went for the FIRST
    time, sorted — keyed this way (2026-09-16) so a LinkedIn send and an
    Email send in the same lane never collapse onto one KPI counter.
    `pick.get('channel', 'Email')` defaults an older plan doc predating
    this field.

    Dedupe by person, not by batch, because in a dry loop nothing writes
    `sweep_state`, so `pick_accounts` legitimately returns the same 25
    accounts and the same picks every batch. Counting them again would
    invent executed rows and would hide the real end-of-supply signal.
    """
    out: dict[str, list[str]] = {}
    for pick in plan_doc.get('picks', []):
        rid = pick.get('record_id')
        lane = pick.get('lane')
        channel = pick.get('channel', 'Email')
        if rid in went and rid not in seen and lane:
            out.setdefault(lane_key(channel, lane), []).append(rid)
    return {key: sorted(ids) for key, ids in out.items()}


def _by_campaign_lane(by_campaign: dict, lane_of_campaign: dict) -> dict:
    """Cross-check only: the dispatch report's per-campaign `routed` counts,
    folded to lanes through the Campaigns tab's approach column."""
    counts: dict[str, int] = {}
    for cid, stats in (by_campaign or {}).items():
        lane = lane_of_campaign.get(cid)
        if not lane:
            continue
        counts[lane] = counts.get(lane, 0) + int((stats or {}).get('routed', 0) or 0)
    return counts


def _concat_people_csvs(paths: list[str], target: str) -> tuple[int, list[str]]:
    """(data rows written, notes). Headers must be identical — the finder
    writes every CSV through one `handoff.write_csv`, so a mismatch means
    two different finder versions ran and the concatenation would silently
    shift columns."""
    notes: list[str] = []
    header: str | None = None
    rows = 0
    os.makedirs(os.path.dirname(target), exist_ok=True)
    with open(target, 'w') as out:
        for path in paths:
            if not os.path.exists(path):
                notes.append(f'missing: {path}')
                continue
            with open(path) as f:
                lines = f.read().splitlines()
            if not lines:
                notes.append(f'empty: {path}')
                continue
            if header is None:
                header = lines[0]
                out.write(header + '\n')
            elif lines[0] != header:
                raise LoopError(f'{path}: header differs from the first CSV in this batch')
            for line in lines[1:]:
                if line.strip():
                    out.write(line + '\n')
                    rows += 1
    if header is None:
        notes.append('no finder CSV had a header; nothing concatenated')
    return rows, notes


# -------------------------------------------------------------------- state

@dataclass
class LaneState:
    """One live lane's KPI across the whole day. Keyed in the `lanes` dict
    (below) by `models.lane_key(channel, lane)`, never a bare lane —
    2026-09-16: Email 'podcast' and LinkedIn 'podcast' are two lanes with
    two P/E cells on the sheet, so they need two `LaneState`s."""
    lane: str
    label: str
    planned: int
    baseline: int            # E in the sheet before batch 1
    sheet: int               # E in the sheet right now
    channel: str = 'Email'
    carried: int = 0         # people this loop sent that the sheet cannot know yet

    def executed(self, apply: bool) -> int:
        """Dry: the sheet's real E plus what this loop WOULD have added.
        Apply: whichever is larger — the sheet (when the write-back hook
        fired) or the baseline plus our own count (when it did not). Never
        the sum, which would double-count a successful write-back."""
        if not apply:
            return self.sheet + self.carried
        return max(self.sheet, self.baseline + self.carried)

    def source(self, apply: bool) -> str:
        if not apply:
            return 'sheet+carry'
        return 'sheet' if self.sheet >= self.baseline + self.carried else 'carry'

    def met(self, apply: bool) -> bool:
        return self.executed(apply) >= self.planned


@dataclass
class _Batch:
    """Everything one batch produced, in the shape the run report keeps."""
    n: int
    row: dict = field(default_factory=dict)
    stop: str | None = None
    detail: str = ''
    # Campaign pre-flight problems on an otherwise-BALANCED dispatch report
    # (`_campaign_warnings`) — the batch still completes, this is only a
    # note for the run report, never a reason `batch.stop` gets set.
    warnings: list = field(default_factory=list)


# ---------------------------------------------------------------- the loop

def run_loop(*, attio, sheet, today: date, apply: bool = False,
             max_batches: int = MAX_BATCHES_DEFAULT, label: str | None = None,
             planner=None, runner=None, out_dir: str | None = None,
             report_dir: str | None = None, write_run_report: bool = True,
             finder_dir: str | None = None, ingest_dir: str | None = None,
             cohort_path: str | None = None,
             say=print) -> tuple[int, dict]:
    """Run the day. Returns `(exit_code, report)`.

    `planner` defaults to `run.plan` and `runner` to `run_child` — the two
    seams the tests replace with fakes, so the whole driver runs with zero
    network and zero subprocesses. `finder_dir`/`ingest_dir` default to the
    two tools' own committed `runs/` directories (where their children
    really do write) and exist so a test never has to write into them.

    `cohort_path` (Luka, 2026-09-15): a cohort is one batch by definition.
    When given, it is forwarded to every `plan_once` call in batch 1 (so
    node 2 picks exactly the cohort, not the live universe), and the loop
    stops after that one batch regardless of whether the KPI was met —
    never continuing on to pick other accounts. The `lanes` stage still
    passes any lane the single batch DID satisfy; a lane still short gets
    `loop:cohort_done` instead of `loop:kpi_short`/`loop:max_batches`.
    """
    _check_batch_cap()
    planner = planner or run_mod.plan
    runner = runner or run_child
    finder_dir = finder_dir or report_mod.runs_dir('finder')
    ingest_dir = ingest_dir or report_mod.runs_dir('ingest')

    if max_batches < 1:
        raise LoopError(f'--max-batches {max_batches}: a day is at least one batch')

    started = report_mod.now_iso()
    date_str = today.isoformat()
    loop_label = f'loop-{label}' if label else 'loop'
    base_dir = os.path.join(out_dir or run_mod.runs_dir(), f'{date_str}-{loop_label}')
    os.makedirs(base_dir, exist_ok=True)

    errors: list[LedgerError] = []
    led = Ledger('planner', reasons.REASONS, reasons.FLAGS)
    batches_stage = led.stage('batches')
    lanes_stage = led.stage('lanes')

    def ledger_safe(fn, *a, **kw) -> None:
        try:
            fn(*a, **kw)
        except LedgerError as e:
            errors.append(e)

    # One read of the Campaigns tab for the whole day — the tab does not
    # change mid-run, and this is only ever the by_campaign cross-check.
    try:
        lane_of_campaign, _disagreeing = writeback_mod.lane_by_campaign_id(
            sheet_mod.read_campaigns(sheet))
    except Exception as e:                      # noqa: BLE001 — a cross-check never kills a run
        lane_of_campaign = {}
        say(f'  · campaigns tab unreadable for the by_campaign cross-check: {str(e)[:120]}')

    lanes: dict[str, LaneState] = {}
    seen_people: set[str] = set()
    batch_rows: list[dict] = []
    notes: list[str] = []
    empty_streak = 0
    stop_cause: str | None = None
    stop_detail = ''
    batches_run = 0

    def refresh_lanes() -> list:
        """Re-read P and E from the sheet, in place, keeping every lane's
        carry-forward. A lane that disappears from the tab mid-day keeps its
        last known numbers rather than vanishing from the KPI table.

        Keyed by `lane_key(d.channel, d.lane)` (2026-09-16) — the KPI stop
        is per (channel, lane): the day ends only when EVERY live lane on
        BOTH channels has E >= P, which falls out for free once each one
        gets its own `LaneState` under its own key."""
        demands, _stops = sheet_mod.read_demand(sheet, today)
        for d in demands:
            key = lane_key(d.channel, d.lane)
            state = lanes.get(key)
            if state is None:
                lanes[key] = LaneState(lane=d.lane, label=d.label, planned=d.planned,
                                       baseline=d.executed, sheet=d.executed,
                                       channel=d.channel)
            else:
                state.planned = d.planned
                state.sheet = d.executed
        return demands

    def kpi_short() -> list[LaneState]:
        return [s for s in lanes.values() if not s.met(apply)]

    refresh_lanes()
    if not lanes:
        notes.append('no lane has demand today: nothing to run')
        stop_cause = 'no_demand'

    cohort_mode = cohort_path is not None

    while stop_cause is None:
        if cohort_mode:
            # A cohort is one batch by definition (Luka, 2026-09-15): never
            # check the KPI or the batch ceiling to decide whether to keep
            # going, and never run a second batch to close a gap the first
            # one left open.
            if batches_run >= 1:
                stop_cause = 'cohort_done'
                break
        else:
            if not kpi_short():
                stop_cause = 'kpi'
                break
            if batches_run >= max_batches:
                stop_cause = 'max_batches'
                stop_detail = f'{max_batches} batches'
                break

        batches_run += 1
        batch = _Batch(n=batches_run)
        rid = f'batch:{batch.n}'
        ledger_safe(batches_stage.arrive, rid)
        batch_dir = os.path.join(base_dir, f'batch-{batch.n}')
        os.makedirs(batch_dir, exist_ok=True)
        tag = f'{loop_label}-{batch.n}' if label else f'loop-{batch.n}'
        child_reports: list[str] = []

        def plan_once(step: str, plan_apply: bool) -> dict:
            step_dir = os.path.join(batch_dir, step)
            os.makedirs(step_dir, exist_ok=True)
            return planner(
                attio=attio, sheet=sheet, today=today, accounts=BATCH_CAP,
                apply=plan_apply, label=f'{tag}-{step}', write_run_report=True,
                report_dir=step_dir, out_dir=step_dir, cohort_path=cohort_path,
                progress=lambda m: say(f'  · plan/{step}: {m}'),
            )

        # ------------------------------------------------------- step 1: plan
        say(f'  · batch {batch.n}: planning {BATCH_CAP} accounts (dry)')
        plan_report = plan_once('dry', False)
        _assert_batch_size(plan_report, batch.n)
        child_reports.append(plan_report.get('artifacts', {}).get('run_report'))

        # ----------------------------------------------------- step 2: refill
        # Trigger: node 3 named ANY picked account under 4 distinct benched-
        # emailable slices — independent of lane demand (Luka, 2026-09-15).
        # A plan that already meets today's KPI still refills if a picked
        # account is short, because the outcome target is 4 per account,
        # every batch, not merely "enough to clear the KPI".
        refill = {'ran': False, 'accounts': [], 'cost_usd': 0.0, 'people_rows': 0,
                  'ingested': None, 'notes': [],
                  'targeted_accounts': 0,
                  'benched_before': {}, 'benched_before_sum': 0,
                  'benched_after': {}, 'benched_after_sum': 0, 'reached_4': 0}
        entries = _refill_accounts(plan_report)
        if entries:
            capped_entries, cap_notes = _cap_refill_entries(entries, apply)
            refill['notes'] += cap_notes
            domains = [e['domain'] for e in capped_entries]
            before_map = {
                (e.get('record_id') or e['domain']): {
                    'name': e.get('name'), 'domain': e.get('domain'),
                    'benched_emailable': int(e.get('benched_emailable', 0) or 0),
                    'distinct_slices': int(e.get('distinct_slices', 0) or 0),
                }
                for e in capped_entries
            }
            refill['targeted_accounts'] = len(capped_entries)
            refill['benched_before'] = before_map
            refill['benched_before_sum'] = sum(v['benched_emailable'] for v in before_map.values())

            stop, detail = _refill(refill, domains, tag=tag, today=today, apply=apply,
                                    runner=runner, say=say, child_reports=child_reports,
                                    finder_dir=finder_dir)
            if stop:
                batch.stop, batch.detail = stop, detail
            else:
                say(f'  · batch {batch.n}: re-planning after refill')
                plan_report = plan_once('refilled', False)
                _assert_batch_size(plan_report, batch.n)
                child_reports.append(plan_report.get('artifacts', {}).get('run_report'))

                # After-snapshot: the re-plan's OWN picked-accounts list
                # (`plan.json`'s `accounts`, `AccountPick.to_dict()`'s
                # shape) carries every picked account's current bench,
                # win or not — unlike `refill_accounts`, which only lists
                # accounts still under 4 and so would silently drop an
                # account that just reached the target.
                after_doc = _load_json(plan_report.get('artifacts', {}).get('plan')) or {}
                after_by_id = {a.get('record_id'): a for a in after_doc.get('accounts', [])}
                after_map: dict[str, dict] = {}
                for acct_id, before in before_map.items():
                    acc = after_by_id.get(acct_id)
                    after_map[acct_id] = {
                        'name': before['name'], 'domain': before['domain'],
                        'benched_emailable': int(acc.get('benched_emailable', 0) or 0)
                            if acc else before['benched_emailable'],
                        'distinct_slices': int(acc.get('distinct_slices', 0) or 0)
                            if acc else before['distinct_slices'],
                        'found_in_replan': acc is not None,
                    }
                refill['benched_after'] = after_map
                refill['benched_after_sum'] = sum(v['benched_emailable'] for v in after_map.values())
                refill['reached_4'] = sum(1 for v in after_map.values()
                                          if v['distinct_slices'] >= 4)
                if refill['reached_4'] < refill['targeted_accounts']:
                    ledger_safe(batches_stage.flag, rid, 'loop:refill_incomplete',
                                f"{refill['reached_4']}/{refill['targeted_accounts']} "
                                f"targeted account(s) reached 4 benched-emailable slices")

        # ------------------------------------------- step 3: the routing plan
        if batch.stop is None:
            if apply:
                plan_report = plan_once('apply', True)
                _assert_batch_size(plan_report, batch.n)
                child_reports.append(plan_report.get('artifacts', {}).get('run_report'))
            if not plan_report.get('balanced', False):
                batch.stop = 'loop:plan_failed'
                batch.detail = '; '.join(plan_report.get('unbalanced', []))[:200] or 'unbalanced'

        # --------------------------------------------------- step 4: dispatch
        dispatch_doc: dict | None = None
        counts = _dispatch_counts({})
        routing_path = plan_report.get('artifacts', {}).get('routing')
        if batch.stop is None and not routing_path:
            # A plan with no routing artifact cannot be dispatched, and
            # `argv` would carry a `None` straight into `subprocess.run`.
            batch.stop = 'loop:plan_failed'
            batch.detail = 'the plan wrote no routing.json'
        if batch.stop is None:
            argv = [PYTHON, '-u', '-m', 'tools.ingest.dispatch', 'execute', routing_path,
                    '--label', tag]
            if apply:
                argv.append('--apply')
            planner_run = plan_report.get('run_id')
            if planner_run:
                argv += ['--planner-run', planner_run]
            say(f'  · batch {batch.n}: dispatch ({"apply" if apply else "dry"})')
            child = runner(argv)
            dispatch_doc = _parse_json_object(child.stdout) or _load_json(
                _newest([os.path.join(ingest_dir, f'{date_str}-{slugify(tag)}.json')]))
            if dispatch_doc is not None:
                counts = _dispatch_counts(dispatch_doc)
                child_reports.append(dispatch_doc.get('run_report'))
            # Exit 1 alone is no longer a hard stop (dispatch's own CLI,
            # 2026-09-15: exit 1 now means "unbalanced" or "every routed
            # campaign failed pre-flight" — `tools/ingest/CLAUDE.md`'s
            # exit-code table). `execute()` already routes a lead around a
            # failing campaign before this report is ever printed
            # (`route:campaign_failed_preflight`), so a BALANCED report
            # with campaign problems is a completed batch, not a failure —
            # the problems land in `batch.warnings` instead of stopping the
            # day. Only a MISSING report (nothing to read at all, whatever
            # the exit code claims) or an UNBALANCED one still stops it.
            if dispatch_doc is None:
                batch.stop = 'loop:dispatch_failed'
                batch.detail = (_child_detail(child, dispatch_doc) if child.returncode != 0
                               else 'dispatch printed no report to parse')
            elif not dispatch_doc.get('balanced', False):
                batch.stop = 'loop:unbalanced'
                batch.detail = '; '.join(dispatch_doc.get('unbalanced', []))[:200]
            elif child.returncode != 0:
                batch.warnings = _campaign_warnings(dispatch_doc)

        # ------------------------------------------------------- step 5: KPI
        executed_new: dict[str, int] = {}
        cross_check: dict[str, int] = {}
        if dispatch_doc is not None:
            plan_doc = _load_json(plan_report.get('artifacts', {}).get('plan')) or {}
            # `went_ids` is now the one place that decides "who actually
            # went", already capped against dispatch's own positive counts
            # and forced empty when dispatch pushed nobody — see its own
            # docstring. No second clamp here: one source, not two that can
            # drift apart (`tools/planner/CLAUDE.md`).
            went, went_notes = writeback_mod.went_ids(dispatch_doc, plan_doc)
            cross_check = _by_campaign_lane(counts['by_campaign'], lane_of_campaign)
            by_lane = _went_by_lane(plan_doc, went, seen_people)
            executed_new = {lane: len(ids) for lane, ids in by_lane.items()}
            for ids in by_lane.values():
                seen_people |= set(ids)
            notes += [f'batch {batch.n}: {n}' for n in went_notes]
            for lane, n in executed_new.items():
                state = lanes.get(lane)
                if state is not None:
                    state.carried += n

        refresh_lanes()

        routed_new = sum(executed_new.values())
        empty_streak = empty_streak + 1 if routed_new == 0 else 0

        batch.row = {
            'batch': batch.n,
            'accounts_picked': plan_report.get('report', {}).get('accounts_picked', 0),
            'filled': plan_report.get('report', {}).get('picks', 0),
            'routed': plan_report.get('report', {}).get('routed', 0),
            'routed_new_people': routed_new,
            'refill': refill,
            'dispatch': {k: v for k, v in counts.items() if k != 'by_campaign'},
            'dispatch_by_campaign': counts['by_campaign'],
            'executed_new_by_lane': executed_new,
            'executed_by_lane_cross_check': cross_check,
            # Keyed by lane_key, not the bare `s.lane` — an Email 'podcast'
            # and a LinkedIn 'podcast' LaneState would otherwise collide on
            # one dict key and silently overwrite each other (2026-09-16).
            'lanes': {lane_key(s.channel, s.lane): {
                          'lane': s.lane, 'channel': s.channel, 'planned': s.planned,
                          'executed': s.executed(apply), 'source': s.source(apply)}
                      for s in lanes.values()},
            'reports': [p for p in child_reports if p],
            'stop': batch.stop,
            'detail': batch.detail,
            'warnings': batch.warnings,
        }
        batch_rows.append(batch.row)

        if batch.stop:
            ledger_safe(batches_stage.stop, rid, batch.stop, batch.detail[:200])
            stop_cause = 'hard'
            stop_detail = f'batch {batch.n}: {batch.stop}'
        else:
            ledger_safe(batches_stage.pass_on, rid)

        say(_batch_line(batch.row, lanes, apply))

        if stop_cause is None and empty_streak >= EMPTY_BATCHES_TO_STOP:
            stop_cause = 'supply_exhausted'
            stop_detail = f'{EMPTY_BATCHES_TO_STOP} consecutive batches routed nobody new'

    # ------------------------------------------------------------ lanes stage
    lane_reason = {
        'supply_exhausted': 'loop:supply_exhausted',
        'max_batches': 'loop:max_batches',
        'cohort_done': 'loop:cohort_done',
    }.get(stop_cause or '', 'loop:kpi_short')

    for state in lanes.values():
        lid = f'lane:{state.label}'
        ledger_safe(lanes_stage.arrive, lid)
        if state.met(apply):
            ledger_safe(lanes_stage.pass_on, lid)
        else:
            ledger_safe(lanes_stage.stop, lid, lane_reason,
                        f'{state.executed(apply)}/{state.planned}')

    ended = report_mod.now_iso()
    extra = {
        'batches': batch_rows,
        'batches_run': batches_run,
        'max_batches': max_batches,
        'cohort_path': cohort_path,
        'stop_cause': stop_cause,
        'stop_detail': stop_detail,
        'kpi': [{'lane': s.lane, 'label': s.label, 'planned': s.planned,
                 'executed': s.executed(apply), 'source': s.source(apply),
                 'met': s.met(apply)} for s in lanes.values()],
        'notes': notes,
        'artifacts_dir': base_dir,
    }
    kwargs = dict(tool='planner', label=loop_label, ledger=led, started=started,
                  ended=ended, cost={}, applied=apply, extra=extra, ledger_errors=errors)
    if write_run_report:
        report_path, report = report_mod.write_report(directory=report_dir, **kwargs)
    else:
        report_path, report = None, report_mod.build_report(**kwargs)
    report['ledger_rendered'] = led.render()
    report['run_report'] = report_path

    say('')
    say(_kpi_table(lanes, apply))
    say(f'stop: {stop_cause or "none"}' + (f' — {stop_detail}' if stop_detail else ''))
    say(f'run report: {report_path}')

    hard = stop_cause == 'hard'
    report_ok = (not write_run_report) or report_path is not None
    exit_code = 0 if (report['balanced'] and report_ok and not hard) else 1
    return exit_code, report


def _assert_batch_size(plan_report: dict, n: int) -> None:
    """The 25-cap is an invariant, not a preference: a plan that picked more
    accounts than `BATCH_CAP` means someone widened the batch somewhere, and
    the loop refuses to keep running rather than quietly dispatching it."""
    picked = int(plan_report.get('report', {}).get('accounts_picked', 0) or 0)
    requested = int(plan_report.get('report', {}).get('accounts_requested', 0) or 0)
    if picked > BATCH_CAP or requested > BATCH_CAP:
        raise LoopError(
            f'batch {n}: plan requested {requested} and picked {picked} accounts; '
            f'batches are {BATCH_CAP} accounts, no more '
            f'(context/process/decisions.md, 2026-09-15)')


def _refill_accounts(plan_report: dict) -> list[dict]:
    """The picked accounts node 3 named as under 4 distinct benched-emailable
    slices (`accounts:refill_needed`), read off the plan's own refill
    artifact, FULL entries — `record_id`, `name`, `domain`,
    `benched_emailable`, `distinct_slices` (`accounts.pick_accounts`'s
    `refill_candidates` shape) — so the loop can snapshot before/after
    counts per account, not just hand the finder a bare domain list.
    Deduped by domain, first occurrence wins; a malformed (non-dict) entry
    has nothing to key a before/after snapshot on and is skipped."""
    doc = _load_json(plan_report.get('artifacts', {}).get('refill')) or {}
    out: list[dict] = []
    seen: set[str] = set()
    for entry in doc.get('refill_accounts', []):
        if not isinstance(entry, dict):
            continue
        domain = entry.get('domain')
        if not domain or domain in seen:
            continue
        seen.add(domain)
        out.append(entry)
    return out


def _refill_domains(plan_report: dict) -> list[str]:
    """Just the domains, in the same order `_refill_accounts` returns them —
    the shape `tools/finder` is meant to be pointed at by hand in
    `08-whole-loop-run.md`."""
    return [e['domain'] for e in _refill_accounts(plan_report)]


def _cap_refill_entries(entries: list[dict], apply: bool) -> tuple[list[dict], list[str]]:
    """(capped entries, notes). `BATCH_CAP` always applies — up to all 25
    picked accounts, never more — and a DRY loop additionally caps at
    `DRY_REFILL_DOMAINS` because the finder bills the vendors with or
    without `--apply`. A pure function on purpose: it is the one piece of
    the refill trigger worth unit-testing directly, without ever having to
    run the loop itself with `apply=True`."""
    capped = entries[:BATCH_CAP]
    notes: list[str] = []
    if not apply:
        capped = capped[:DRY_REFILL_DOMAINS]
        notes.append(
            f'dry run: refill capped at {DRY_REFILL_DOMAINS} of {len(entries)} '
            f'domains — the finder bills the vendors even without --apply')
    return capped, notes


def _refill(refill: dict, domains: list[str], *, tag: str, today: date, apply: bool,
            runner, say, child_reports: list, finder_dir: str) -> tuple[str | None, str]:
    """Run the finder on `domains` (children, `REFILL_PARALLEL` at a time),
    concatenate their people CSVs, ingest the concatenation. Mutates
    `refill` and returns `(stop_reason, detail)` — `(None, '')` on success.

    The pool does nothing but call the runner: every count, every note and
    every ledger-facing decision happens on this thread, after `map`
    drains."""
    date_str = today.isoformat()
    finder_runs = finder_dir
    refill['ran'] = True
    refill['accounts'] = list(domains)

    def argv_for(domain: str) -> list[str]:
        argv = [PYTHON, '-u', '-m', 'tools.finder', 'run', '--account', domain,
                '--label', f'{tag}-{domain}', '--cap-usd', str(REFILL_CAP_USD)]
        if apply:
            argv.append('--apply')
        return argv

    say(f'  · refill: finder on {len(domains)} account(s), {REFILL_PARALLEL} at a time')
    with ThreadPoolExecutor(max_workers=REFILL_PARALLEL) as pool:
        children = list(pool.map(lambda d: runner(argv_for(d)), domains))

    csv_paths: list[str] = []
    for domain, child in zip(domains, children):
        slug = slugify(f'{tag}-{domain}')
        run_id = f'{date_str}-{slug}'
        finder_report = _load_json(_newest([
            os.path.join(finder_runs, f'{run_id}.json'),
            os.path.join(finder_runs, f'{run_id}-2.json'),
        ]))
        if finder_report:
            child_reports.append(os.path.join(finder_runs, f'{run_id}.json'))
            refill['cost_usd'] = round(
                refill['cost_usd'] + float((finder_report.get('cost') or {})
                                            .get('total_usd', 0) or 0), 4)
        if child.returncode != 0:
            return 'loop:refill_failed', f'{domain}: finder exited {child.returncode}; ' \
                                          f'{_child_detail(child, finder_report)}'
        csv_paths.append(os.path.join(finder_runs, f'{run_id}-people.csv'))

    target = os.path.join(finder_runs, f'{date_str}-{slugify(tag)}-people.csv')
    try:
        rows, notes = _concat_people_csvs(csv_paths, target)
    except LoopError as e:
        # Two finder children disagreeing on their CSV header is a broken
        # refill, not a broken loop — it belongs in the batch's ledger row
        # with a reason, like every other way a step can fail.
        return 'loop:refill_failed', str(e)[:200]
    refill['people_rows'] = rows
    refill['notes'] += notes
    refill['csv'] = target
    if rows == 0:
        refill['notes'].append('the finder found nobody new; skipping ingest')
        return None, ''

    argv = [PYTHON, '-u', '-m', 'tools.ingest.run', 'run', target,
            '--source', 'finder', '--no-llm', '--label', tag]
    if apply:
        argv.append('--apply')
    say(f'  · refill: ingesting {rows} row(s)')
    child = runner(argv)
    ingest_report_path = _run_report_path(child.stdout)
    ingest_report = _load_json(ingest_report_path)
    if ingest_report_path:
        child_reports.append(ingest_report_path)
    if child.returncode != 0:
        return 'loop:ingest_failed', f'ingest exited {child.returncode}; ' \
                                      f'{_child_detail(child, ingest_report)}'
    refill['ingested'] = _queued(ingest_report)
    return None, ''


def _queued(ingest_report: dict | None) -> int | None:
    """How many people the ingest child actually staged — the `queue`
    stage's `passed` count, the one number that means "reached the bench"."""
    if not ingest_report:
        return None
    for stage in ingest_report.get('stages', []):
        if stage.get('name') == 'queue':
            return stage.get('passed')
    return None


def _child_detail(child: Child, doc: dict | None) -> str:
    """One line of evidence for a failed child: its last stderr line, or the
    report's own unbalanced/pre-flight verdict when stderr was empty."""
    for line in reversed((child.stderr or '').splitlines()):
        if line.strip():
            return line.strip()[:200]
    if doc:
        if doc.get('unbalanced'):
            return '; '.join(doc['unbalanced'])[:200]
        pf = doc.get('preflight') or {}
        if pf and not pf.get('ok', True):
            campaigns = sum(len(c.get('failures') or [])
                            for c in (pf.get('campaigns') or {}).values())
            leads = len(((pf.get('leads') or {}).get('failures')) or [])
            return f'pre-flight: {campaigns} campaign problem(s), {leads} lead failure(s)'
    for line in reversed((child.stdout or '').splitlines()):
        if line.strip():
            return line.strip()[:200]
    return 'no output'


# ------------------------------------------------------------------ printing

def _batch_line(row: dict, lanes: dict, apply: bool) -> str:
    """One compact line per batch — the only thing a long run prints per
    batch, so it has to carry the whole story."""
    refill = row['refill']
    if refill['ran']:
        refill_text = (f"refill {len(refill['accounts'])}acct ${refill['cost_usd']:.2f} "
                       f"found {refill['people_rows']}→staged"
                       f"{refill['ingested'] if refill['ingested'] is not None else '?'} "
                       f"· bench {refill['benched_before_sum']}→{refill['benched_after_sum']} "
                       f"(4/4:{refill['reached_4']}/{refill['targeted_accounts']})")
    else:
        refill_text = 'refill –'
    d = row['dispatch']
    kpi = ' '.join(f"{s.lane[:4]} {s.executed(apply)}/{s.planned}" for s in lanes.values())
    line = (f"batch {row['batch']:>2} · picked {row['accounts_picked']:>2} "
            f"· filled {row['filled']:>3} · routed {row['routed']:>3} "
            f"(+{row['routed_new_people']} new) · {refill_text} "
            f"· push {d['pushed']}/held {d['held_preflight'] + d['held_missing_variables']}"
            f"/fail {d['failed']} · {kpi}")
    if row['stop']:
        line += f"  ⟵ STOPPED {row['stop']}"
    elif row.get('warnings'):
        names = ', '.join(w.get('name') or w.get('campaign_id') for w in row['warnings'])
        line += f"  ⚠ {len(row['warnings'])} campaign problem(s) routed around: {names}"
    return line


def _kpi_table(lanes: dict, apply: bool) -> str:
    head = f"{'lane':<12}{'P':>6}{'E':>6}  {'source':<12}state"
    out = [head, '-' * len(head)]
    for s in lanes.values():
        out.append(f"{s.label:<12}{s.planned:>6}{s.executed(apply):>6}  "
                   f"{s.source(apply):<12}{'met' if s.met(apply) else 'short'}")
    if len(out) == 2:
        out.append('(no lane has demand today)')
    return '\n'.join(out)
