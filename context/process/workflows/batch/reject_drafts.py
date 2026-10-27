"""Archived batches only (F24): clear a batch's drafts, or take its picks off
the Campaign queue. The twin of approve_drafts.py, for a retired, stage-1 or
scrapped round ("scrap round <L>" = archive + reject_drafts --apply +
reject_drafts --unqueue --apply, in the same turn; nothing else).

    PYTHONPATH=. python3 context/process/workflows/batch/reject_drafts.py <plan_date> <B>... [--apply]
    PYTHONPATH=. python3 context/process/workflows/batch/reject_drafts.py --unqueue <plan_date> <B>... [--apply]

Dry by default. Every batch named must be a key of archived-batches.json, or
the whole call is refused before anything is read (exit 2).

Clear (no --unqueue): sets hook_status to `none` (never `rejected`, which
stays Luka's own per-person verdict and the planner reads as permanent) for
the batch's picks: Email hook-only picks (podcast, mentorship), per-lead
magnet picks, other Email picks with a render of their own, and LinkedIn
picks, drafts and approved ones alike. The people were never sent, so a
re-pick re-researches them. Ownership guard (frozen): a person is touched
only when they are in B's final-routing `people` (or are one of B's LinkedIn
picks), have no enrollment created after B's candidates file started, AND the
pick is hook-only or LinkedIn, OR their send_vars `_campaign` is the plan row
name of the pick's `campaign_row` (plus `_batch` == B for a per-lead pick).
Line: `<B> cleared now <n> (hook_status -> none) | read-back {...}` (the
read-back counts hook_status over the batch's Email and LinkedIn picks).

--unqueue: the candidates are every Email and LinkedIn pick of B's final plan.
Prints `<B> picks on Campaign queue: Email k of n · LinkedIn k of n`; with
--apply it removes their Campaign queue entries the way
`dispatch._remove_entry` does (every entry of the person), skips any person
who is also a pick of an open batch (one not archived and with no applied
dispatch report), reads the queue back and prints the line again.
"""
from __future__ import annotations

import collections
import glob
import json
import os
import re
import sys
from datetime import datetime, timezone

from tools.ingest import dispatch
from tools.ingest import report as report_mod
from tools.ingest import sales_send as ss
from tools.ingest.attio import Attio
from tools.ingest.queue import LIST_SLUG

RUNS = 'tools/planner/runs'
HOOK_LANES = ('podcast', 'mentorship')
CLEARABLE = (dispatch.DRAFT, dispatch.APPROVED)
NONE = ss.NONE
_PLAN = re.compile(r'^(\d{4}-\d{2}-\d{2})-(?P<b>.+)-final-plan\.json$')


def load(path: str):
    with open(path) as f:
        return json.load(f)


def row_names(plan: dict) -> dict:
    """{campaign_row: row name} from the final plan's allocation rows (routing
    `person_campaign` holds ids, never names)."""
    out = {}
    for g in (plan.get('allocation') or {}).get('groups') or []:
        for row in g.get('rows') or []:
            if row.get('row') is not None:
                out[row['row']] = row.get('name')
    return out


def _epoch(ts) -> float | None:
    """Seconds since the epoch for an ISO time (Attio's nanosecond form too)."""
    if not isinstance(ts, str) or len(ts) < 19:
        return None
    try:
        return datetime.strptime(ts[:19], '%Y-%m-%dT%H:%M:%S').replace(tzinfo=timezone.utc).timestamp()
    except ValueError:
        return None


def batch_started(plan_date: str, b: str, plan: dict) -> float:
    """When B's candidates file started (`<PD>-<B>-candidates.json`, else the
    round's `<PD>-<L>-candidates.json`). No file (an `e2e-` label): the start
    of the plan's date, earlier than any real start, so the guard skips more,
    never less."""
    L = b.rsplit('-', 1)[0] if '-' in b else b
    for name in (f'{RUNS}/{plan_date}-{b}-candidates.json', f'{RUNS}/{plan_date}-{L}-candidates.json'):
        if os.path.exists(name):
            t = _epoch((load(name) or {}).get('started'))
            if t is not None:
                return t
    return _epoch(f"{plan.get('date') or plan_date}T00:00:00") or 0.0


def owned(b: str, pick: dict, rec: dict, *, names: dict, routing_people: set, li_ids: set,
          enrollments: list, started: float) -> tuple[bool, str]:
    """(touch?, why not). The frozen ownership guard (F24.2)."""
    rid = pick['record_id']
    if rid not in routing_people and rid not in li_ids:
        return False, 'not in the routing'
    for e in enrollments:
        t = _epoch(e.get('created_at'))
        if t is None or t > started:
            return False, 'enrolled since the batch started'
    if pick.get('channel') == 'LinkedIn':
        return True, ''
    sv = dispatch.read_send_vars(rec)
    per_lead = ss.uses_per_lead_copy(sv)
    if pick.get('lane') in HOOK_LANES and not per_lead:
        return True, ''
    name = names.get(pick.get('campaign_row'))
    if not name or sv.get(ss.SV_CAMPAIGN) != name:
        return False, 'send_vars written for another campaign'
    if per_lead and sv.get(ss.SV_BATCH) != b:
        return False, 'a per-lead draft of another batch'
    return True, ''


def refuse_unarchived(batches: list) -> str | None:
    try:
        arch = ss.archived_batches()
    except Exception as e:  # noqa: BLE001 - unreadable archive: refuse
        return f'REFUSED: archived-batches.json unreadable ({e}); nothing read or changed'
    bad = [b for b in batches if b not in arch]
    if not batches or bad:
        return (f"REFUSED: {', '.join(bad) or 'no batch named'} not archived: reject_drafts works on "
                f"archived batches only; nothing read or changed")
    return None


def clear(plan_date: str, batches: list, apply: bool) -> int:
    w, r = Attio(dry_run=not apply), Attio(dry_run=True)
    for b in batches:
        plan = load(f'{RUNS}/{plan_date}-{b}-final-plan.json')
        routing = load(f'{RUNS}/{plan_date}-{b}-final-routing.json')
        picks = [p for p in plan['picks'] if p.get('channel') in ('Email', 'LinkedIn')]
        ids = [p['record_id'] for p in picks]
        recs = r.by_ids('people', ids)
        rows = collections.defaultdict(list)
        for e in (r.referencing('campaign_enrollments', 'person', ids) if ids else []):
            ref = (e.get('values') or {}).get('person') or []
            if ref:
                rows[ref[0].get('target_record_id')].append(e)
        names, started = row_names(plan), batch_started(plan_date, b, plan)
        routing_people = set(routing.get('people') or [])
        li_ids = {p['record_id'] for p in picks if p.get('channel') == 'LinkedIn'}
        todo, skipped = [], collections.Counter()
        for p in picks:
            rid = p['record_id']
            rec = recs.get(rid) or {}
            if Attio.value(rec, dispatch.HOOK_STATUS) not in CLEARABLE:
                continue
            ok, why = owned(b, p, rec, names=names, routing_people=routing_people, li_ids=li_ids,
                            enrollments=rows.get(rid, []), started=started)
            if ok:
                todo.append(rid)
            else:
                skipped[why] += 1
        for rid in todo:
            w.merge('people', rid, {dispatch.HOOK_STATUS: NONE})
        after = r.by_ids('people', ids)
        back = collections.Counter(Attio.value(after.get(i) or {}, dispatch.HOOK_STATUS) or NONE for i in ids)
        print(f'{b} cleared now {len(todo) if apply else 0} (hook_status -> none) | read-back {dict(back)}')
        if not apply:
            print(f'{b} would clear {len(todo)} (dry run; --apply clears)')
        if skipped:
            print(f'{b} skipped (ownership guard): {dict(skipped)}')
    return 0


def open_batch_picks(skip: set) -> set:
    """Every pick of an open batch: a final plan in RUNS whose batch is not
    archived, not one of `skip`, and has no applied dispatch report."""
    arch = ss.archived_batches()
    out: set = set()
    for path in glob.glob(f'{RUNS}/*-final-plan.json'):
        m = _PLAN.match(os.path.basename(path))
        if not m or m.group('b') in arch or m.group('b') in skip:
            continue
        if report_mod.newest('dispatch', m.group('b')):
            continue
        try:
            out |= {p.get('record_id') for p in load(path).get('picks') or []}
        except (OSError, ValueError):
            continue
    return out


def queue_entries(attio) -> tuple[str | None, dict]:
    """(list id, {person id: [entry ids]}): dispatch._queue_entries' read."""
    list_id = next((lst['id']['list_id'] for lst in attio._request('GET', '/lists')['data']
                    if lst.get('api_slug') == LIST_SLUG), None)
    by_person: dict = {}
    offset = 0
    while list_id:
        page = attio._request('POST', f'/lists/{list_id}/entries/query', {'limit': 500, 'offset': offset})['data']
        for e in page:
            if e.get('parent_record_id'):
                by_person.setdefault(e['parent_record_id'], []).append(e['id']['entry_id'])
        if len(page) < 500:
            break
        offset += len(page)
    return list_id, by_person


def unqueue(plan_date: str, batches: list, apply: bool) -> int:
    r, w = Attio(dry_run=True), Attio(dry_run=not apply)
    list_id, queued = queue_entries(r)
    protected = open_batch_picks(set(batches)) if apply else set()

    def line(b, picks, q):
        n_e = [p for p in picks if p.get('channel') == 'Email']
        n_l = [p for p in picks if p.get('channel') == 'LinkedIn']
        k_e = sum(1 for p in n_e if p['record_id'] in q)
        k_l = sum(1 for p in n_l if p['record_id'] in q)
        return f'Email {k_e} of {len(n_e)} · LinkedIn {k_l} of {len(n_l)}'

    plans = {b: [p for p in load(f'{RUNS}/{plan_date}-{b}-final-plan.json')['picks']
                 if p.get('channel') in ('Email', 'LinkedIn')] for b in batches}
    for b, picks in plans.items():
        print(f'{b} picks on Campaign queue: {line(b, picks, queued)}')
    if not apply:
        return 0
    for b, picks in plans.items():
        removed, skipped = 0, 0
        for p in picks:
            rid = p['record_id']
            if rid not in queued:
                continue
            if rid in protected:
                skipped += 1
                continue
            for entry_id in queued.pop(rid):
                w._request('DELETE', f'/lists/{list_id}/entries/{entry_id}')
            removed += 1
        print(f'{b} removed {removed} from the Campaign queue (skipped {skipped}: picks of an open batch)')
    _, back = queue_entries(r)
    for b, picks in plans.items():
        print(f'{b} read-back picks on Campaign queue: {line(b, picks, back)}')
    return 0


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else list(argv)
    apply, unq = '--apply' in argv, '--unqueue' in argv
    args = [a for a in argv if not a.startswith('--')]
    if len(args) < 2:
        print(__doc__)
        return 1
    plan_date, batches = args[0], args[1:]
    refusal = refuse_unarchived(batches)
    if refusal:
        print(refusal)
        return 2
    return unqueue(plan_date, batches, apply) if unq else clear(plan_date, batches, apply)


if __name__ == '__main__':
    sys.exit(main())
