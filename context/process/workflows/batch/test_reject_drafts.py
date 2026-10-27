"""Offline tests for reject_drafts.py (F24.2 clear, F24.3 --unqueue): a fake
Attio (people, enrollments, the Campaign queue list), a throwaway runs
directory and archive file. No network.

    PYTHONPATH=. python3 context/process/workflows/batch/test_reject_drafts.py
"""
from __future__ import annotations

import contextlib
import copy
import importlib.util
import io
import json
import os
import sys
import tempfile

from tools.ingest import report as report_mod
from tools.ingest import sales_send as ss
from tools.ingest.attio import Attio as RealAttio

HERE = os.path.dirname(os.path.abspath(__file__))
FAILURES: list[str] = []
PD, B = '2026-10-06', 'cursor-oct23a-b1'
OPEN_B, DONE_B = 'loop-oct27-b1', 'loop-oct20-b1'
MAG = 'sales/Leasing/L4/C-suite/11-250/magnet'
LEGACY = 'sales/Leasing/L4/C-suite/11-250/slow-listing'
POD = 'podcast/Leasing/L4/C-suite/11-250/guest-invite'
CON = 'content/Leasing/L4/C-suite/11-250/advice'
STARTED = '2026-10-23T09:00:00Z'


def check(label, got, want):
    if got != want:
        FAILURES.append(f'{label}\n     got  {got!r}\n     want {want!r}')


def load():
    spec = importlib.util.spec_from_file_location('reject_drafts_under_test', os.path.join(HERE, 'reject_drafts.py'))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class Store:
    def __init__(self, people, enrollments=(), queue=()):
        self.people = {p['id']['record_id']: p for p in people}
        self.enrollments = list(enrollments)
        self.queue = [{'id': {'entry_id': f'q-{pid}-{i}'}, 'parent_record_id': pid} for i, pid in enumerate(queue)]
        self.merges, self.deletes, self.reads = [], [], 0


def fake_attio(store):
    class FakeAttio:
        value = staticmethod(RealAttio.value)
        record_id = staticmethod(RealAttio.record_id)

        def __init__(self, dry_run=True, **kw):
            self.dry_run = dry_run

        def by_ids(self, obj, ids):
            store.reads += 1
            return {i: copy.deepcopy(store.people[i]) for i in ids if i in store.people}

        def merge(self, obj, rid, values):
            store.merges.append((rid, values, self.dry_run))
            if not self.dry_run:
                store.people[rid]['values']['hook_status'] = [{'option': {'title': values['hook_status']}}]

        def referencing(self, obj, attr, ids):
            store.reads += 1
            return [e for e in store.enrollments if e['values']['person'][0]['target_record_id'] in set(ids)]

        def _request(self, method, path, body=None):
            store.reads += 1
            if (method, path) == ('GET', '/lists'):
                return {'data': [{'api_slug': 'campaign_queue', 'id': {'list_id': 'L1'}}]}
            if method == 'POST' and path == '/lists/L1/entries/query':
                return {'data': store.queue[body['offset']:body['offset'] + body['limit']]}
            if method == 'DELETE':
                assert not self.dry_run, 'a DELETE from a dry client'
                eid = path.rsplit('/', 1)[1]
                store.deletes.append(eid)
                store.queue = [e for e in store.queue if e['id']['entry_id'] != eid]
                return {}
            raise AssertionError((method, path))
    return FakeAttio


def person(rid, status='draft', sv=None):
    values = {'hook_status': [{'option': {'title': status}}]} if status else {}
    if sv is not None:
        values['send_vars'] = [{'value': json.dumps(sv)}]
    return {'id': {'record_id': rid}, 'values': values}


def enrollment(pid, created_at):
    return {'id': {'record_id': f'enr-{pid}'}, 'created_at': created_at,
            'values': {'person': [{'target_record_id': pid}]}}


ROWS = {1: LEGACY, 2: POD, 3: CON, 4: MAG, 5: 'li/podcast/L4/luka/note'}
LANE = {1: 'sales', 2: 'podcast', 3: 'content', 4: 'sales', 5: 'podcast'}


def plan(picks):
    return {'date': PD, 'allocation': {'groups': [{'rows': [{'row': k, 'name': v} for k, v in ROWS.items()]}]},
            'picks': [{'record_id': rid, 'channel': 'LinkedIn' if row == 5 else 'Email', 'campaign_row': row,
                       'lane': LANE[row]} for rid, row in picks]}


@contextlib.contextmanager
def world(store, picks, *, archived=(B,), routing_people=None, others=()):
    mod = load()
    old = os.getcwd()
    with tempfile.TemporaryDirectory() as tmp:
        runs = os.path.join(tmp, 'tools/planner/runs')
        os.makedirs(runs)
        os.makedirs(os.path.join(tmp, 'ingest-runs/ingest'))
        with open(os.path.join(runs, f'{PD}-{B}-final-plan.json'), 'w') as f:
            json.dump(plan(picks), f)
        people = routing_people if routing_people is not None else [r for r, row in picks if row != 5]
        with open(os.path.join(runs, f'{PD}-{B}-final-routing.json'), 'w') as f:
            # Routing holds campaign ids, never names: row 1 is the legacy 4086413.
            json.dump({'people': people, 'person_campaign': {r: '4086413' for r, row in picks if row == 1}}, f)
        with open(os.path.join(runs, f'{PD}-cursor-oct23a-candidates.json'), 'w') as f:
            json.dump({'started': STARTED, 'batches': {}}, f)
        for b, ids, dispatched in others:
            with open(os.path.join(runs, f'2026-10-27-{b}-final-plan.json'), 'w') as f:
                json.dump(plan([(i, 2) for i in ids]), f)
            if dispatched:
                with open(os.path.join(tmp, f'ingest-runs/ingest/2026-10-27-{b}-dispatch.json'), 'w') as f:
                    json.dump({'applied': True, 'started': '2026-10-27T10:00:00Z', 'report': {}}, f)
        arch = os.path.join(tmp, 'archived-batches.json')
        with open(arch, 'w') as f:
            json.dump({b: 'retired' for b in archived}, f)
        saved = (report_mod.RUNS_DIR, ss.ARCHIVE_PATH)
        report_mod.RUNS_DIR, ss.ARCHIVE_PATH = os.path.join(tmp, 'ingest-runs'), arch
        mod.Attio = fake_attio(store)
        os.chdir(tmp)
        try:
            yield mod
        finally:
            os.chdir(old)
            report_mod.RUNS_DIR, ss.ARCHIVE_PATH = saved


def run(mod, argv):
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        code = mod.main(argv)
    return code, out.getvalue()


def status(store, rid):
    return RealAttio.value(store.people[rid], 'hook_status')


def sv(campaign, batch=B, per_lead=False):
    d = {'_campaign': campaign}
    if per_lead:
        d.update({'_batch': batch, '_hook_id': 'H90', '_magnet_id': '90', 'subject_1': 's', 'email_1': 'b'})
    else:
        d['listing_name'] = '44 North Road'
    return d


def test_clear_touches_only_owned_picks():
    people = [person('d1', 'draft', sv(LEGACY)),            # routing id 4086413, _campaign == row 1's name
              person('a1', 'approved', sv(LEGACY)),         # approved goes to none too
              person('pod', 'draft'),                       # hook-only podcast draft, no send_vars
              person('li', 'approved'),                     # approved LinkedIn pick
              person('mag', 'draft', sv(MAG, per_lead=True)),
              person('magold', 'draft', sv(MAG, batch='loop-oct20-b1', per_lead=True)),
              person('other', 'draft', sv(POD.replace('guest-invite', 'other-row'))),
              person('wrongrow', 'draft', sv(MAG.replace('L4/C-suite', 'L3/Head'), per_lead=True)),
              person('since', 'draft', sv(LEGACY)),         # enrolled after B started
              person('rej', 'rejected', sv(LEGACY)),        # Luka's own rejection stays
              person('norouting', 'draft', sv(LEGACY))]
    picks = [('d1', 1), ('a1', 1), ('pod', 2), ('li', 5), ('mag', 4), ('magold', 4), ('other', 1),
             ('wrongrow', 4), ('since', 1), ('rej', 1), ('norouting', 1)]
    store = Store(people, [enrollment('since', '2026-10-24T11:00:00.123456789Z'),
                           enrollment('d1', '2026-10-01T08:00:00.000000000Z')])
    routing = [r for r, row in picks if row != 5 and r != 'norouting']
    with world(store, picks, routing_people=routing) as mod:
        code, out = run(mod, [PD, B])
        check('dry: exit 0, nothing written', (code, [m for m in store.merges if not m[2]]), (0, []))
        check('dry: cleared now 0, would clear 5', (f'{B} cleared now 0 (hook_status -> none)' in out,
                                                   f'{B} would clear 5' in out), (True, True))
        code, out = run(mod, [PD, B, '--apply'])
        check('apply: exit 0', code, 0)
        check('F24.2: draft and approved both go to none; hook-only podcast and approved LinkedIn too; '
              'a per-lead draft of this batch too',
              [status(store, r) for r in ('d1', 'a1', 'pod', 'li', 'mag')], ['none'] * 5)
        check('F24.2: routing id 4086413 with _campaign == that row name is cleared (no id-vs-name mismatch)',
              status(store, 'd1'), 'none')
        check('F24.2: _campaign naming another row is skipped', status(store, 'other'), 'draft')
        check('F24.2: a per-lead person whose _batch is another batch is skipped', status(store, 'magold'), 'draft')
        check('F24.2: a per-lead person on another magnet row is skipped', status(store, 'wrongrow'), 'draft')
        check('F24.2: a person with an enrollment created after B started is skipped', status(store, 'since'),
              'draft')
        check('rejected stays rejected (Luka\'s own verdict)', status(store, 'rej'), 'rejected')
        check('the ownership guard: not in the routing people, skipped', status(store, 'norouting'), 'draft')
        line = next(l for l in out.splitlines() if l.startswith(f'{B} cleared now'))
        check('F24.2: the line and its read-back', line,
              f"{B} cleared now 5 (hook_status -> none) | read-back {{'none': 5, 'draft': 5, 'rejected': 1}}")
        check('only the five owned picks were written', sorted(r for r, _, d in store.merges if not d),
              ['a1', 'd1', 'li', 'mag', 'pod'])
        code, out = run(mod, [PD, B])
        check('F1.5 re-check shape: a dry run after the apply clears 0',
              f"{B} cleared now 0 (hook_status -> none) | read-back {{'none': 5, 'draft': 5, 'rejected': 1}}" in out,
              True)


def test_non_archived_batch_refused():
    store = Store([person('d1', 'draft', sv(LEGACY))])
    with world(store, [('d1', 1)], archived=()) as mod:
        for argv in ([PD, B, '--apply'], ['--unqueue', PD, B, '--apply']):
            code, out = run(mod, argv)
            check(f'F24.2/F24.3: a non-archived batch is refused ({argv[0]})',
                  (code, out.startswith(f'REFUSED: {B} not archived'), store.reads, store.merges, store.deletes),
                  (2, True, 0, [], []))


def test_unqueue_is_narrow():
    people = [person(r, None) for r in ('e1', 'e2', 'e3', 'l1', 'l2', 'x9', 'shared', 'shared2')]
    picks = [('e1', 1), ('e2', 3), ('e3', 2), ('l1', 5), ('l2', 5), ('shared', 3), ('shared2', 3)]
    store = Store(people, queue=['e1', 'e2', 'l1', 'x9', 'shared', 'shared2', 'e1'])
    others = [(OPEN_B, ['shared'], False), (DONE_B, ['shared2'], True)]
    with world(store, picks, others=others) as mod:
        code, out = run(mod, ['--unqueue', PD, B])
        check('F24.3: dry: the before line, nothing removed',
              (code, out.strip(), store.deletes), (0, f'{B} picks on Campaign queue: Email 4 of 5 · LinkedIn 1 of 2', []))
        code, out = run(mod, ['--unqueue', PD, B, '--apply'])
        check('F24.3: apply removes only the listed Email and LinkedIn ids (every entry of the person)',
              sorted(store.deletes), ['q-e1-0', 'q-e1-6', 'q-e2-1', 'q-l1-2', 'q-shared2-5'])
        check('F24.3: a pick of an open (non-archived, undispatched) batch is skipped; a non-pick stays',
              sorted(e['parent_record_id'] for e in store.queue), ['shared', 'x9'])
        check('F24.3: the removed line and the read-back',
              (f'{B} removed 4 from the Campaign queue (skipped 1: picks of an open batch)' in out,
               f'{B} read-back picks on Campaign queue: Email 1 of 5 · LinkedIn 0 of 2' in out), (True, True))


TESTS = [test_clear_touches_only_owned_picks, test_non_archived_batch_refused, test_unqueue_is_narrow]


def main() -> int:
    for t in TESTS:
        t()
    if FAILURES:
        print(f'{len(FAILURES)} FAILED')
        for f in FAILURES:
            print('  -', f)
        return 1
    print('all reject_drafts tests passed')
    return 0


if __name__ == '__main__':
    sys.exit(main())
