"""Offline tests for approve_drafts.py (sales hook x magnet, F23.1, F23.11,
F24.1): one run flips every fresh draft of the batch, per-lead magnet drafts
included; a stale per-lead draft is never flipped; an archived batch and a
batch with per-lead drafts but no complete review report are refused with
nothing written. A fake Attio, a throwaway runs directory, no network.

    PYTHONPATH=. python3 context/process/workflows/batch/test_approve_drafts.py
"""
from __future__ import annotations

import contextlib
import copy
import importlib.util
import io
import json
import os
import re
import sys
import tempfile

from tools.ingest import report as report_mod
from tools.ingest import sales_send as ss
from tools.ingest.attio import Attio as RealAttio

HERE = os.path.dirname(os.path.abspath(__file__))
FAILURES: list[str] = []
PD, B = '2026-10-27', 'loop-oct27-b1'
MAG = 'sales/Leasing/L4/C-suite/11-250/magnet'
POD = 'podcast/Leasing/L4/C-suite/11-250/guest-invite'
# round_dispatch.parse_approved's regex: the first line's shape is frozen.
LINE = re.compile(rf'^{re.escape(B)} (approved now|would approve) (\d+) \| read-back (\{{.*\}})\s*$', re.M)


def check(label, got, want):
    if got != want:
        FAILURES.append(f'{label}\n     got  {got!r}\n     want {want!r}')


def load():
    spec = importlib.util.spec_from_file_location('approve_drafts_under_test',
                                                  os.path.join(HERE, 'approve_drafts.py'))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class Store:
    def __init__(self, people, enrollments=()):
        self.people = {p['id']['record_id']: p for p in people}
        self.enrollments = list(enrollments)
        self.merges: list[tuple] = []
        self.reads = 0


def fake_attio(store: Store):
    class FakeAttio:
        value = staticmethod(RealAttio.value)
        record_id = staticmethod(RealAttio.record_id)
        options = staticmethod(RealAttio.options)

        def __init__(self, dry_run=True, **kw):
            self.dry_run = dry_run

        def by_ids(self, obj, ids):
            store.reads += 1
            return {i: copy.deepcopy(store.people[i]) for i in ids if i in store.people}

        def merge(self, obj, rid, values):
            store.merges.append((obj, rid, values, self.dry_run))
            if not self.dry_run:
                store.people[rid]['values']['hook_status'] = [{'option': {'title': values['hook_status']}}]

        def referencing(self, obj, attr, ids):
            store.reads += 1
            want = set(ids)
            return [e for e in store.enrollments
                    if any(x.get('target_record_id') in want for x in e['values'].get(attr) or [])]
    return FakeAttio


def person(rid, status='draft', *, sv=None, email=True):
    values = {'name': [{'first_name': rid.title(), 'last_name': 'X', 'full_name': f'{rid.title()} X'}]}
    if email:
        values['review_email'] = [{'value': f'Campaign: c\nPair: p\nVerifier: v\n\nSubject: s\n\nHi {rid},\n\nbody'}]
    if status:
        values['hook_status'] = [{'option': {'title': status}}]
    if sv is not None:
        values['send_vars'] = [{'value': json.dumps(sv)}]
    return {'id': {'record_id': rid}, 'values': values}


def sv(batch=B, campaign=MAG):
    return {'_campaign': campaign, '_hook_id': 'H90', '_magnet_id': '90', '_config_version': 'oc-1',
            '_batch': batch, 'subject_1': 's', 'email_1': 'b', 'email_2': 'two.', 'email_3': 'three.'}


def enrollment(pid, campaign=MAG, outcome='Active'):
    return {'id': {'record_id': f'enr-{pid}'}, 'values': {
        'person': [{'target_record_id': pid}], 'campaign_name': [{'value': campaign}],
        'outcome': [{'option': {'title': outcome}}]}}


def plan(picks):
    rows = [{'row': 5, 'name': MAG}, {'row': 7, 'name': POD}, {'row': 9, 'name': 'li/podcast/L4/luka/note'}]
    return {'allocation': {'groups': [{'rows': rows}]},
            'picks': [{'record_id': rid, 'channel': ch, 'campaign_row': row,
                       'use_case': {5: 'magnet', 7: 'podcast', 9: 'podcast'}[row]} for rid, ch, row in picks]}


@contextlib.contextmanager
def world(store, picks, *, review='complete', renders=('m1', 'm2', 'm3', 'mr', 'ma', 'me', 'mn'),
          archived=None, batches=(B,)):
    """cwd = a throwaway repo layout; runs, archive and Attio swapped."""
    mod = load()
    old_cwd = os.getcwd()
    with tempfile.TemporaryDirectory() as tmp:
        os.makedirs(os.path.join(tmp, 'tools/planner/runs'))
        os.makedirs(os.path.join(tmp, 'runs/ingest'))
        for b in batches:
            with open(os.path.join(tmp, f'tools/planner/runs/{PD}-{b}-final-plan.json'), 'w') as f:
                json.dump(plan(picks), f)
        if review != 'missing':
            with open(os.path.join(tmp, f'runs/ingest/{PD}-{B}-review.json'), 'w') as f:
                json.dump({'applied': True, 'started': f'{PD}T09:00:00Z', 'partial': review == 'partial',
                           'report': {'review': {'renders': [{'record_id': r} for r in renders]}}}, f)
        arch = os.path.join(tmp, 'archived-batches.json')
        with open(arch, 'w') as f:
            json.dump(archived or {}, f)
        saved = (report_mod.RUNS_DIR, ss.ARCHIVE_PATH)
        report_mod.RUNS_DIR, ss.ARCHIVE_PATH = os.path.join(tmp, 'runs'), arch
        mod.Attio = fake_attio(store)
        mod.log_sync = lambda: None
        os.chdir(tmp)
        try:
            yield mod, tmp
        finally:
            os.chdir(old_cwd)
            report_mod.RUNS_DIR, ss.ARCHIVE_PATH = saved


def run(mod, argv):
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        code = mod.main(argv)
    return code, out.getvalue()


def status(store, rid):
    return RealAttio.value(store.people[rid], 'hook_status')


PICKS = [('pod', 'Email', 7), ('m1', 'Email', 5), ('m2', 'Email', 5), ('mr', 'Email', 5),
         ('ma', 'Email', 5), ('mold', 'Email', 5), ('mgone', 'Email', 5), ('li', 'LinkedIn', 9)]


def people():
    return [person('pod', sv=None),                     # podcast hook-only draft, no send_vars
            person('m1', sv=sv()), person('m2', sv=sv()),              # fresh per-lead drafts
            person('mr', 'rejected', sv=sv()),                         # rejected stays rejected
            person('ma', 'approved', sv=sv()),                         # approved stays approved
            person('mold', sv=sv(batch='loop-oct20-b1')),              # stale: another _batch
            person('mgone', sv=sv()),                                  # stale: not in the review report
            person('li', 'draft')]


def test_flips_every_fresh_draft_and_no_stale_one():
    store = Store(people(), [enrollment('ma')])
    with world(store, PICKS) as (mod, tmp):
        code, out = run(mod, [PD, B, '--apply'])
        check('apply: exit 0', code, 0)
        check('F23.1: the podcast hook-only draft and the fresh per-lead drafts flip',
              [status(store, r) for r in ('pod', 'm1', 'm2')], ['approved'] * 3)
        check('F23.1: rejected stays rejected, approved stays approved',
              (status(store, 'mr'), status(store, 'ma')), ('rejected', 'approved'))
        check('F23.5: a stale per-lead draft (another _batch, or missing from the review report) never flips',
              (status(store, 'mold'), status(store, 'mgone')), ('draft', 'draft'))
        check('only the fresh drafts were written', sorted(r for _, r, _, _ in store.merges), ['m1', 'm2', 'pod'])
        m = LINE.search(out)
        check('the existing line keeps its shape (round_dispatch parses it)',
              (bool(m), m and m.group(1), m and m.group(2)), (True, 'approved now', '3'))
        check('the read-back counts', m and json.loads(m.group(3).replace("'", '"')),
              {'approved': 4, 'rejected': 1, 'draft': 2})
        lines = out.splitlines()
        i = next(k for k, l in enumerate(lines) if LINE.match(l))
        check('F23.1: the per-lead line follows the read-back line',
              lines[i + 1], 'per-lead: approved fresh, not enrolled 2 · rejected 1 · stale 2')
        check('the approved marker is written', os.path.exists(
            os.path.join(tmp, f'tools/ingest/runs/{__import__("datetime").date.today().isoformat()}-{B}-approved.json')),
            True)


def test_dry_run_writes_nothing_and_counts_the_same():
    store = Store(people(), [enrollment('ma', outcome='Never sent')])
    with world(store, PICKS) as (mod, _):
        code, out = run(mod, [PD, B])
        check('dry: exit 0, nothing written', (code, [w for w in store.merges if not w[3]]), (0, []))
        check('dry: would approve 3', bool(re.search(rf'^{B} would approve 3 \| read-back', out, re.M)), True)
        check('dry: a Never sent enrollment is not "enrolled"; the would-flip drafts count as approved fresh',
              'per-lead: approved fresh, not enrolled 3 · rejected 1 · stale 2' in out, True)


def test_archived_batch_refused_before_anything_is_read():
    store = Store(people())
    with world(store, PICKS, archived={B: 'scrapped by Luka'}) as (mod, _):
        code, out = run(mod, [PD, B, '--apply'])
        check('F24.1: archived batch refused, exit 2',
              (code, out.strip()), (2, f'REFUSED: {B} is archived (scrapped by Luka); nothing read or sent'))
        check('F24.1: nothing read, nothing written', (store.reads, store.merges), (0, []))
    other = 'loop-oct27-b2'
    store = Store(people())
    with world(store, PICKS, archived={other: 'scrapped'}, batches=(B, other)) as (mod, _):
        code, out = run(mod, [PD, B, other, '--apply'])
        check('F24.1: a call naming several batches is refused whole',
              (code, store.reads, store.merges, out.count('REFUSED')), (2, 0, [], 1))


def test_missing_or_partial_review_report_refuses():
    for review in ('missing', 'partial'):
        store = Store(people())
        with world(store, PICKS, review=review) as (mod, _):
            code, out = run(mod, [PD, B, '--apply'])
            check(f'F23.11: {review} review report with per-lead drafts of this batch: REFUSED',
                  (code, out.strip()),
                  (2, f'REFUSED: {B} has per-lead drafts but no matching review report: re-run review render --apply'))
            check(f'F23.11: {review}: nothing written, not even the podcast draft', store.merges, [])
    # Per-lead drafts of ANOTHER batch only (all stale): no refusal, the rest flips.
    store = Store([person('pod', sv=None), person('mold', sv=sv(batch='loop-oct20-b1'))])
    with world(store, [('pod', 'Email', 7), ('mold', 'Email', 5)], review='missing') as (mod, _):
        code, out = run(mod, [PD, B, '--apply'])
        check('no same-batch per-lead draft: no refusal; the old draft is stale, the podcast draft flips',
              (code, status(store, 'pod'), status(store, 'mold'), 'stale 1' in out), (0, 'approved', 'draft', True))
    # No per-lead pick at all (a podcast-only batch): the review report is never needed.
    store = Store([person('pod', sv=None)])
    with world(store, [('pod', 'Email', 7)], review='missing') as (mod, _):
        code, out = run(mod, [PD, B, '--apply'])
        check('a podcast-only batch flips as today, per-lead line all zero',
              (code, status(store, 'pod'), 'per-lead: approved fresh, not enrolled 0 · rejected 0 · stale 0' in out),
              (0, 'approved', True))


TESTS = [test_flips_every_fresh_draft_and_no_stale_one, test_dry_run_writes_nothing_and_counts_the_same,
         test_archived_batch_refused_before_anything_is_read, test_missing_or_partial_review_report_refuses]


def main() -> int:
    for t in TESTS:
        t()
    if FAILURES:
        print(f'{len(FAILURES)} FAILED')
        for f in FAILURES:
            print('  -', f)
        return 1
    print('all approve_drafts tests passed')
    return 0


if __name__ == '__main__':
    sys.exit(main())
