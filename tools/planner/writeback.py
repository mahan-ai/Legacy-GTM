"""
Pure computation over two already-loaded JSON documents — a dispatch report
(`tools/ingest/dispatch.py execute`'s persisted shape, via
`tools.ingest.report.build_report`) and a planner plan
(`<date>-plan.json`, serialised from `PersonPick.to_dict()` /
`AccountPick.to_dict()` in `models.py`). No network, no filesystem, no
Attio calls except the one explicit `attio.merge()` in `apply_sweep_state`.

**Who went is computed by subtraction, never by a positive "sent" list.**
The persisted dispatch report cannot tell you who passed:
`tools.ingest.ledger.Stage.to_dict()` serialises `arrived`/`passed` as
COUNTS and only `stopped` as ids, and `Dispatcher.execute` keeps
`by_campaign` in its returned dict only — it never reaches
`report['report']` (which carries just the `extra` counters passed to
`build_report`). So `went_ids` is every pick id in `plan_doc['picks']` that
was actually `queued` and not `hold`ed at plan time (see this function's
own docstring — dispatch's report has no id for a pick it never arrived at
all) MINUS every id stopped at `dispatch`, `route`, `preflight` or `push`.
"""
from __future__ import annotations

import json
import os

from .models import CampaignRow

DISPATCH_STAGE_NAMES = ('dispatch', 'route', 'preflight', 'push')


def went_ids(dispatch_report: dict, plan_doc: dict) -> tuple[set[str], list[str]]:
    """(person record ids that actually went, notes).

    `notes` lists any stopped id from the dispatch report that never
    appeared in `plan_doc['picks']` at all — evidence the two documents
    disagree about who was even routed, worth surfacing rather than
    silently dropping.

    The candidate universe is `plan_doc['picks']` MINUS two things dispatch
    itself can never see, because both stop the pick INSIDE the planner's
    own ledger, before dispatch's `dispatch` stage ever arrives it:

      - `hold: True` (node 6, `research:hook_pending` — a podcast/mentorship
        pick still waiting on hook approval).
      - `queued: False` (node 3's `flag_unqueued` diagnostic — the pick was
        never on the Campaign queue at plan time at all; `CLAUDE.md`'s own
        gotcha: "the planner writes routing.json but does NOT put anyone in
        the Campaign queue").

    Without this, a pick dispatch never touched is absent from every
    stage's `stopped` list (dispatch only records ids it ARRIVED and then
    dropped) and so survives the subtraction below untouched — credited as
    "went" for a send that never happened. `queued` defaults to `True` (an
    older plan doc predating this field is treated as fully queued, the
    historical assumption) and `hold` defaults to `False`.
    """
    pick_ids = {
        p.get('record_id') for p in plan_doc.get('picks', [])
        if p.get('record_id') and not p.get('hold') and p.get('queued', True)
    }

    stopped_ids: set[str] = set()
    for stage in dispatch_report.get('stages', []):
        if stage.get('name') not in DISPATCH_STAGE_NAMES:
            continue
        for entry in stage.get('stopped', []):
            sid = entry.get('id')
            if sid:
                stopped_ids.add(sid)

    went = pick_ids - stopped_ids
    notes = sorted(sid for sid in stopped_ids if sid not in pick_ids)
    return went, notes


def executed_by_lane(plan_doc: dict, went: set[str]) -> dict[str, int]:
    """Lane comes from the plan's own pick records, never from the campaign
    id — one Instantly id serves all four podcast rows and a different one
    all four mentorship rows, and a blank-id row (the Maintenance L2
    invoice-intake fixture, say) would be unmappable by id alone."""
    counts: dict[str, int] = {}
    for pick in plan_doc.get('picks', []):
        record_id = pick.get('record_id')
        lane = pick.get('lane')
        if record_id in went and lane:
            counts[lane] = counts.get(lane, 0) + 1
    return counts


def lane_by_campaign_id(rows: list[CampaignRow]) -> tuple[dict[str, str], list[str]]:
    """`cid -> approach`, plus the ids whose rows disagree on approach.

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
        seen = mapping.get(row.campaign_id)
        if seen is None:
            mapping[row.campaign_id] = row.approach
        elif seen != row.approach and row.campaign_id not in disagreeing:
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
        )
    except Exception as e:  # noqa: BLE001 — never break the dispatch hot path
        return {"error": str(e)}
