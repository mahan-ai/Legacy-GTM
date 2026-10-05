"""
Pure computation over two already-loaded JSON documents — a dispatch report
(`tools/ingest/dispatch.py execute`'s persisted shape, via
`tools.ingest.report.build_report`) and a planner plan
(`<date>-plan.json`, serialised from `PersonPick.to_dict()` /
`AccountPick.to_dict()` in `models.py`). No network, no filesystem, no
Attio calls except the one explicit `attio.merge()` in `apply_sweep_state`.

**Who went is the dispatch report's own positive truth, never a bare
subtraction.** (Fixed 2026-09-16, after the incident below.) The dispatch
report comes in two shapes, and `went_ids` has to read both:

  1. The RAW dict `Dispatcher.execute()`'s `rep` local returns — this is
     what `tools.ingest.dispatch.planner_writeback` actually hands
     `tools.planner.writeback` on the LIVE `--apply --planner-run` hot
     path, and it is handed over BEFORE `_finish` ever sets `rep['ledger']`
     (`dispatch.py`'s own `_finish`: `planner_writeback(...)` is called,
     THEN `write_report`/`led.to_dict()` runs, THEN `rep['ledger'] =
     led.to_dict()`). So on this shape there is no per-stage id detail at
     all — no `stages` key, nothing to subtract against — only the
     top-level counters (`pushed`, `routed`, `by_campaign`,
     `picks_not_in_queue`, ...).
  2. The PERSISTED run-report file (`tools.ingest.report.build_report`'s
     shape, e.g. `tools/ingest/runs/<date>-<label>.json`, what the
     `tools.planner writeback <path> --apply` CLI loads off disk) — this
     DOES carry `stages` (one dict per ledger stage, `Stage.to_dict()`'s
     shape: `arrived`/`passed` as COUNTS, `stopped` as a list of ids with
     reasons), plus the same counters nested under `report`.

  Neither shape ever gives a positive list of the record ids the `push`
  stage PASSED — `Stage.to_dict()` only ever serialises `stopped` as ids.
  So `went_ids` reconstructs a candidate the only way either shape allows
  (`plan_doc['picks']` minus every id a stage explicitly stopped, minus
  every id dispatch's own `picks_not_in_queue` says never even reached the
  ledger) and then treats that candidate as PROVISIONAL, gated hard against
  the report's own positive counts: `pushed`, and — when shape 2's
  `stages` are available — the `push` stage's own `passed` count. Zero on
  either gate forces `went` empty outright, and a nonzero gate CAPS the
  candidate rather than trusting it — this is what "never a bare
  subtraction" means in practice: subtraction only ever narrows a set that
  a real positive count from dispatch has already bounded from above.

  **The incident this closes** (2026-09-16, `tools/ingest/runs/
  2026-09-15-cohort-go.json`): a live `--apply` push where every one of 55
  leads that reached `push` got a `push:failed` (Instantly 403,
  `pushed: 0`). Because that call went over shape 1 (no `stages` at all —
  see above), the OLD subtraction had *nothing* to subtract and quietly
  returned `went = plan_doc['picks']` in full (8 people that day) — E got
  written to the sheet and 7 companies flipped to "In sequence" for a push
  that sent nothing. The `pushed <= 0` gate below returns `went = set()`
  for this exact report, regardless of shape.

  Two more holes neither `hold` nor `queued` (both plan-side, already
  excluded from the candidate universe) plugs, both closed here:

    - `queued: False` / `hold: True` misses a pick that WAS queued and
      unheld at plan time but that dispatch's own sweep never found in the
      Instantly queue when it actually ran (a stale plan, a deleted
      record) — dispatch reports these by id, positively, as
      `picks_not_in_queue`; such a pick never ARRIVES at the `dispatch`
      stage and so can never appear in any stage's `stopped` list either,
      surviving a bare subtraction untouched. Subtracted here explicitly.
    - A candidate count that disagrees with dispatch's own `pushed` (or,
      on shape 2, the `push` stage's own `passed`) is capped to the
      smaller number, deterministically (sorted, truncated) — the same
      "never the optimistic number" rule `tools/planner/loop.py` used to
      apply on its own; `went_ids` is now the one place that decides this,
      and `loop.py` just trusts it (`tools/planner/CLAUDE.md`).
"""
from __future__ import annotations

import json
import os

from .models import CampaignRow, lane_key

DISPATCH_STAGE_NAMES = ('dispatch', 'route', 'preflight', 'push')


def _report_int(dispatch_report: dict, key: str) -> int:
    """One counter off dispatch's own report, in whichever of the two
    shapes this module's own docstring describes: the raw `rep` dict
    (`Dispatcher.execute()`'s own return, the counter at the top level) or
    the persisted run report (the same counter nested one level down,
    under `report` — `tools.ingest.report.build_report`'s `extra`).
    `tools.planner.loop._dispatch_counts` reads the identical two shapes
    for its own KPI line; this is the same split, kept local so this
    module never has to import `loop`."""
    if key in dispatch_report:
        value = dispatch_report[key]
    else:
        inner = dispatch_report.get('report')
        value = inner.get(key) if isinstance(inner, dict) else None
    try:
        return int(value or 0)
    except (TypeError, ValueError):
        return 0


def _report_ids(dispatch_report: dict, key: str) -> set[str]:
    """Same two-shape split as `_report_int`, for a counter that is a list
    of ids (only `picks_not_in_queue` today) rather than a number — read
    from BOTH places when both happen to be present, since the two shapes
    are never mixed in practice but nothing stops a caller from handing
    over an already-merged dict."""
    ids = set(dispatch_report.get(key) or [])
    inner = dispatch_report.get('report')
    if isinstance(inner, dict):
        ids |= set(inner.get(key) or [])
    return ids


def _push_stage_passed(dispatch_report: dict):
    """The `push` stage's own PASSED count off `dispatch_report['stages']`
    — `None` when this report carries no stage-level detail at all (shape
    1, the live hot path — see the module docstring), which is NOT the
    same thing as zero: shape 1 has no way to say the push stage passed
    anything, but `_report_int(..., 'pushed')` still does."""
    for stage in dispatch_report.get('stages') or []:
        if stage.get('name') == 'push':
            return int(stage.get('passed') or 0)
    return None


def went_ids(dispatch_report: dict, plan_doc: dict) -> tuple[set[str], list[str]]:
    """(person record ids that actually went, notes) — see this module's
    own docstring for the full reasoning; this is the mechanics.

    `notes` collects, in order: any stopped id from the dispatch report
    that never appeared in `plan_doc['picks']` at all (the two documents
    disagreeing about who was even routed); why `went` was forced empty,
    when it was; which plan picks `picks_not_in_queue` ruled out; and
    whether the candidate had to be capped against dispatch's own counts.

    The candidate universe starts as `plan_doc['picks']` MINUS two things
    dispatch itself can never see, because both stop the pick INSIDE the
    planner's own ledger, before dispatch's `dispatch` stage ever arrives
    it:

      - `hold: True` (node 6, `research:hook_pending` — a podcast/mentorship
        pick still waiting on hook approval).
      - `queued: False` (node 3's `flag_unqueued` diagnostic — the pick was
        never on the Campaign queue at plan time at all; `CLAUDE.md`'s own
        gotcha: "the planner writes routing.json but does NOT put anyone in
        the Campaign queue").

    `queued` defaults to `True` (an older plan doc predating this field is
    treated as fully queued, the historical assumption) and `hold` defaults
    to `False`. A pick whose `campaign_ids` is present and empty stopped at
    route and is off the batch allowlist (`route.with_people`), so it never
    went either.
    """
    pick_ids = {
        p.get('record_id') for p in plan_doc.get('picks', [])
        if p.get('record_id') and not p.get('hold') and p.get('queued', True)
        and p.get('campaign_ids', True)   # [] = stopped at route, never on the allowlist
    }

    stopped_ids: set[str] = set()
    for stage in dispatch_report.get('stages') or []:
        if stage.get('name') not in DISPATCH_STAGE_NAMES:
            continue
        for entry in stage.get('stopped', []):
            sid = entry.get('id')
            if sid:
                stopped_ids.add(sid)

    notes = sorted(sid for sid in stopped_ids if sid not in pick_ids)

    pushed_total = _report_int(dispatch_report, 'pushed')
    push_passed = _push_stage_passed(dispatch_report)

    # The hard gate. `push_passed` is only ever a signal when this report's
    # shape actually carries stage detail (`push_passed is not None`) —
    # shape 1 (the live hot path) simply cannot say the push stage passed
    # zero, so it must never be treated as if it had.
    if pushed_total <= 0 or (push_passed is not None and push_passed <= 0):
        stranded = pick_ids - stopped_ids
        if stranded:
            detail = f"report pushed={pushed_total}"
            if push_passed is not None:
                detail += f", push stage passed={push_passed}"
            notes.append(f"dispatch pushed nobody ({detail}); went forced empty for "
                        f"{len(stranded)} plan pick(s) not counted as executed")
        return set(), notes

    never_in_queue = _report_ids(dispatch_report, 'picks_not_in_queue')
    stranded_in_queue = sorted(pick_ids & never_in_queue)
    if stranded_in_queue:
        notes.append(f"{len(stranded_in_queue)} plan pick(s) never reached the Instantly "
                     f"queue at all (picks_not_in_queue); not credited as went")

    candidate = pick_ids - stopped_ids - never_in_queue

    # The final cap: whichever of the two positive counts dispatch actually
    # gave us, never the optimistic (uncapped) subtraction result.
    cap = pushed_total if push_passed is None else min(pushed_total, push_passed)
    if len(candidate) > cap:
        notes.append(f"{len(candidate)} plan pick(s) survived elimination but dispatch's "
                     f"own count says only {cap} were actually pushed; took the smaller, "
                     f"deterministic subset")
        candidate = set(sorted(candidate)[:cap])

    return candidate, notes




def executed_by_lane(plan_doc: dict, went: set[str]) -> dict[str, int]:
    """`models.lane_key(channel, lane) -> count`, never a bare lane —
    keyed this way from now on so a LinkedIn podcast send and an Email
    podcast send count into two different sheet cells (`sheet.
    write_executed` looks this dict up by the identical key). Lane and
    channel both come from the plan's own pick records, never from the
    campaign id — one campaign id serves all four podcast rows and a
    different one all four mentorship rows, and a blank-id row (the
    Maintenance L2 invoice-intake fixture, say) would be unmappable by id
    alone. `channel` defaults `'Email'` for an older plan doc predating
    this field."""
    counts: dict[str, int] = {}
    for pick in plan_doc.get('picks', []):
        record_id = pick.get('record_id')
        lane = pick.get('lane')
        channel = pick.get('channel') or 'Email'
        if record_id in went and lane:
            key = lane_key(channel, lane)
            counts[key] = counts.get(key, 0) + 1
    return counts


def lane_by_campaign_id(rows: list[CampaignRow]) -> tuple[dict[str, str], list[str]]:
    """`cid -> models.lane_key(row.channel, row.approach)`, plus the ids
    whose rows disagree on that lane_key.

    Used only as a cross-check in the report — `executed_by_lane` above is
    the source of truth for the E counts, because a blank campaign id
    (several rows share one, or the Maintenance L2 fixture row has none at
    all) can't be a dict key.
    """
    mapping: dict[str, str] = {}
    disagreeing: list[str] = []
    for row in rows:
        if not row.campaign_id:
            continue
        key = lane_key(row.channel, row.approach)
        seen = mapping.get(row.campaign_id)
        if seen is None:
            mapping[row.campaign_id] = key
        elif seen != key and row.campaign_id not in disagreeing:
            disagreeing.append(row.campaign_id)
    return mapping, sorted(disagreeing)


def sweep_updates(plan_doc: dict, went: set[str]) -> list[dict]:
    """One entry per account in `plan_doc['accounts']`:
    `{'record_id', 'name', 'went': int, 'stop': code | None}`.

    `stop = 'sweep:not_dispatched'` when no pick at the account is in
    `went`; `'sweep:no_company'` when the account has no `record_id`. Each
    entry also carries the account's current `sweep_state` snapshot
    (from `AccountPick.to_dict()`) through unchanged, so
    `apply_sweep_state` can decide `sweep:already_in_sequence` without a
    second Attio read.
    """
    by_account: dict[str, list[str]] = {}
    for pick in plan_doc.get('picks', []):
        account_id = pick.get('account_id')
        record_id = pick.get('record_id')
        if account_id and record_id:
            by_account.setdefault(account_id, []).append(record_id)

    out = []
    for account in plan_doc.get('accounts', []):
        record_id = account.get('record_id')
        name = account.get('name')
        sweep_state = account.get('sweep_state')
        if not record_id:
            out.append({'record_id': record_id, 'name': name, 'went': 0,
                        'stop': 'sweep:no_company', 'sweep_state': sweep_state})
            continue
        pick_ids = by_account.get(record_id, [])
        went_count = sum(1 for pid in pick_ids if pid in went)
        stop = None if went_count > 0 else 'sweep:not_dispatched'
        out.append({'record_id': record_id, 'name': name, 'went': went_count,
                    'stop': stop, 'sweep_state': sweep_state})
    return out


def apply_sweep_state(attio, updates: list[dict], *, apply: bool) -> list[dict]:
    """`attio.merge('companies', rid, {'sweep_state': 'In sequence'})` under
    `--apply` only. Reads the current value off each update's own
    `sweep_state` (the plan's stored company snapshot — see
    `sweep_updates`) to stop `sweep:already_in_sequence` rather than
    re-writing an unchanged field. `RuntimeError` -> `sweep:failed` with
    `str(e)[:160]`; never raises."""
    results = []
    for update in updates:
        entry = dict(update)
        if entry.get('stop'):
            results.append(entry)
            continue
        if entry.get('sweep_state') == 'In sequence':
            entry['stop'] = 'sweep:already_in_sequence'
            results.append(entry)
            continue
        if not apply:
            results.append(entry)
            continue
        try:
            attio.merge('companies', entry['record_id'], {'sweep_state': 'In sequence'})
        except RuntimeError as e:
            entry['stop'] = 'sweep:failed'
            entry['detail'] = str(e)[:160]
            results.append(entry)
            continue
        entry['written'] = True
        results.append(entry)
    return results


# ---------------------------------------------------------------- node-9 hook


def writeback(report: dict, *, planner_run: str, attio=None, apply: bool = False,
              report_dir: str | None = None) -> dict:
    """The adapter `tools.ingest.dispatch.planner_writeback` goes looking
    for — its own docstring's CONTRACT, verbatim:

        tools.planner.writeback(report: dict, *, planner_run: str,
                                attio=None, apply: bool = False) -> dict

    `report_dir` is not part of that contract (`dispatch.planner_writeback`
    only ever offers `planner_run`/`attio`/`apply` — an unlisted kwarg is
    simply never passed) — it exists so a test can point this run's OWN
    persisted report at a tmp directory instead of the committed
    `tools/planner/runs/`, the same seam `run.plan`/`run.writeback` already
    give every other caller.

    Before this existed, `tools/planner/__init__.py` was empty, so
    `getattr(tools.planner, 'writeback')` missed and every `--apply
    dispatch execute --planner-run <id>` left E out of the sheet until
    someone remembered to run `python3 -m tools.planner writeback
    <dispatch-report> --apply` by hand (`CLAUDE.md`'s "planner-run is
    passed, but..." gotcha — this closes it).

    `report` is dispatch's own persisted report dict, passed straight
    through as `run.writeback`'s `dispatch_report` — this module has no
    opinion on its shape beyond what `went_ids`/`executed_by_lane` already
    read. `planner_run` is a plan run's `run_id` (`<date>-<slug>`,
    `tools.ingest.report.build_report`'s own format — `loop.py` reads it
    straight off `plan_report['run_id']` before handing it to `dispatch
    execute --planner-run`); only its leading `YYYY-MM-DD` matters here,
    because `run.plan` always writes the plan DOC (as opposed to the run
    REPORT) to `<runs_dir>/<date>-plan.json`, never under the label — the
    exact reason `CLAUDE.md` gives for the two files having different
    names at all. This is the identical date-from-`run_id` resolution
    `__main__.cmd_writeback` already does when no explicit `--plan PATH` is
    given; reused here rather than reinvented.

    The CONTRACT above has no sheet slot, so this builds its own
    `sheet.GsheetsCLI` (dry unless `apply`) exactly like `__main__.
    _build_sheet` does for the CLI. `attio` is used as given when the
    caller already has a client (`dispatch.execute` always passes
    `self.attio`); a bare direct call gets its own dry-unless-`apply`
    `Attio()`.

    Never raises — every failure (`planner_run` too short to hold a date,
    no plan doc on disk yet, `run.writeback` itself blowing up) comes back
    as `{"error": str}` instead of an exception, because this runs on
    dispatch's hot path: a reconciliation step going wrong must never take
    the push down with it (`dispatch.planner_writeback`'s own docstring
    already wraps every OTHER way this call can fail — a missing package.
    a non-callable attribute — the same posture continues on the inside).
    Imports `run`/`sheet`/`Attio` lazily, at call time, not at module load:
    `run.py` imports this module (`writeback_mod`, via `importlib` — see
    its own docstring for why not `from . import writeback`) at ITS top
    level, so importing `run` back at THIS module's top level would be a
    real circular import, not just an unnecessary one.
    """
    try:
        from datetime import date as _date

        from ..ingest.attio import Attio
        from . import run as run_mod
        from . import sheet as sheet_mod

        report_date = (planner_run or '')[:10]
        try:
            today = _date.fromisoformat(report_date)
        except ValueError:
            return {"error": f"writeback: planner_run {planner_run!r} has no "
                             f"leading YYYY-MM-DD to resolve a plan doc from"}

        plan_path = os.path.join(run_mod.runs_dir(), f'{report_date}-plan.json')
        if not os.path.exists(plan_path):
            return {"error": f"writeback: no plan doc at {plan_path} "
                             f"for planner_run {planner_run!r}"}
        with open(plan_path) as f:
            plan_doc = json.load(f)

        attio_client = attio if attio is not None else Attio(dry_run=not apply)
        sheet_client = sheet_mod.GsheetsCLI(dry_run=not apply)

        return run_mod.writeback(
            attio=attio_client, sheet=sheet_client, dispatch_report=report,
            plan_doc=plan_doc, today=today, apply=apply, report_dir=report_dir,
            # Fixed 2026-09-16: this run's own label/run_id must name the
            # planner run it is reconciling, never whatever `run.writeback`
            # defaults to — the incident report shows this adapter labelled
            # its run "Partnerships" / run_id "2026-09-15-partnerships-3",
            # a leftover lane label from a `for label, reason in
            # demand_stops` loop inside `run.writeback` that SHADOWED its
            # own `label` parameter (fixed there too). Passing an explicit
            # label here makes the run self-describing even if that bug
            # ever came back.
            label=f'{planner_run}-writeback',
        )
    except Exception as e:  # noqa: BLE001 — never break the dispatch hot path
        return {"error": str(e)}
