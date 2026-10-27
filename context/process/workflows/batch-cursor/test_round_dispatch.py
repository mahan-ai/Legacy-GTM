"""Offline tests for round_dispatch.py's ORC-CUR wave-2 additions: the
per-lead gate classes (LUKA_HOLDS, EXPECTED_PER_LEAD_HOLDS, cross vs
same-batch stale), the 'review report complete' check, --rerun's
prior_pushed fold-in, the archive refusal and dispatch[b].runs. General
dispatch/writeback/gate coverage (the approve -> gate -> dispatch ->
commit pipeline, approval parsing, resume after a lost run, writeback)
lives in test_round_report.py; this file is specific to what changed on
top of it for this wave, so the two together are "the required suite".

    python3 context/process/workflows/batch-cursor/test_round_dispatch.py
"""
from __future__ import annotations

import importlib.util
import json
import os
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))


def load(name):
    spec = importlib.util.spec_from_file_location(name, os.path.join(HERE, f'{name}.py'))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


rd = load('round_dispatch')

FAILURES: list[str] = []


def check(label, got, want):
    if got != want:
        FAILURES.append(f'{label}: got {got!r}, want {want!r}')


def has(label, text, needle):
    if needle not in text:
        FAILURES.append(f'{label}: {needle!r} not in output')


# ------------------------------------------------------------------ pure helpers

def test_cross_batch_stale():
    check('cross-batch (sv _batch is some OTHER batch): the expected kind',
          rd.cross_batch_stale("send_vars _batch is 'b9-old', this dispatch is 'B'"), True)
    check('same-batch (picked into B but missing from its own review report): never excused',
          rd.cross_batch_stale("p1 is not in B's newest review report"), False)
    check('no detail at all: never excused', rd.cross_batch_stale(''), False)
    check('detail is None: never excused', rd.cross_batch_stale(None), False)


def test_holds_detailed_carries_detail_and_drops_not_in_batch():
    rep = {'stages': [{'stopped': [
        {'id': 'p1', 'reason': 'push:per_lead_stale', 'detail': "send_vars _batch is 'other'"},
        {'id': 'p2', 'reason': 'dispatch:not_in_batch', 'detail': 'irrelevant: the queue\'s other batch'},
    ]}], 'report': {'picks_not_in_queue': ['p3']}}
    out = sorted(rd.holds_detailed(rep))
    check('not_in_batch dropped; detail kept; picks_not_in_queue appended with a blank detail', out,
          sorted([('p1', 'push:per_lead_stale', "send_vars _batch is 'other'"), ('p3', 'dispatch:not_in_queue', '')]))
    check("holds() is the 2-tuple projection holds_detailed's old callers still get",
          sorted(rd.holds(rep)), sorted([('p1', 'push:per_lead_stale'), ('p3', 'dispatch:not_in_queue')]))


# ------------------------------------------------------------------ gate(): the per-lead classes

def run_gate(holds=(), *, approved=1, content=0, prior_pushed=0, review_problem=None, resumed=False,
            before_approval=False):
    """A minimal clean dry-run report for 'p1' (always pushed) plus whatever
    `holds` adds (each a (id, reason) or (id, reason, detail) tuple)."""
    people = ['p1'] + [h[0] for h in holds]
    plan = {'picks': [{'record_id': p, 'account_id': 'a1', 'campaign_ids': ['c1']} for p in people]}
    routing = {'people': people, 'person_campaign': {p: 'c1' for p in people}}
    review = {'stages': [], 'report': {'review': {'renders': []}}}
    stopped = [{'id': h[0], 'reason': h[1], 'detail': h[2] if len(h) > 2 else ''} for h in holds]
    passed = len(people) - len(holds)
    rep = {'applied': False, 'balanced': True,
          'report': {'provider': 'smartlead', 'preflight': {'campaigns': {'c1': {'status': 'active'}}}},
          'stages': [{'name': 'push', 'passed': passed, 'stopped': stopped}]}
    return rd.gate(rep, plan=plan, routing=routing, review=review, approved=approved, before_approval=before_approval,
                   provider_env='smartlead', resumed=resumed, review_problem=review_problem,
                   prior_pushed=prior_pushed)


def failed(g):
    return [c['check'] for c in g['checks'] if not c['ok']]


def test_clean_case_passes():
    g = run_gate((), approved=1)
    check('one clean person, nothing held: gate passes', (g['ok'], failed(g)), (True, []))


def test_luka_holds_per_lead_invalid_and_readback_paused_are_not_a_surprise():
    # Both reach their check only after Attio already reads hook_status as
    # approved (sales_send.per_lead_hold), so approve_drafts.py's read-back
    # counts them in `approved` too -- a real push-count mismatch Luka
    # should see, but never folded into "no unexpected holds".
    for reason in ('push:per_lead_invalid', 'push:readback_paused'):
        g = run_gate((('p2', reason),), approved=2)
        check(f'{reason}: never an unexpected hold', 'no unexpected holds' in failed(g), False)
        check(f'{reason}: still shows in the push count (a real flag, not absorbed)',
              'push count = approved + content picks' in failed(g), True)


def test_magnet_already_sent_and_campaign_retired_are_listed_and_balance_clean():
    for reason in ('push:magnet_already_sent', 'push:campaign_retired'):
        g = run_gate((('p2', reason),), approved=2)
        check(f'{reason}: gate passes clean (listed, balances like an already-enrolled push)',
              (g['ok'], failed(g)), (True, []))
        detail = next(c['detail'] for c in g['checks'] if c['check'] == 'no unexpected holds')
        has(f'{reason}: named in the listed count', detail, 'expected per-lead holds')


def test_cross_batch_stale_is_listed_same_batch_stale_is_a_surprise():
    cross = run_gate((('p2', 'push:per_lead_stale', "send_vars _batch is 'old-batch', this dispatch is 'B'"),),
                     approved=2)
    check('cross-batch stale: listed, gate passes clean', (cross['ok'], failed(cross)), (True, []))
    same = run_gate((('p2', 'push:per_lead_stale', "p2 is not in B's newest review report"),), approved=1)
    check('same-batch stale: a surprise, gate fails on holds only', failed(same), ['no unexpected holds'])


def test_review_report_problem_fails_the_gate_on_its_own():
    g = run_gate((), approved=1, review_problem='missing')
    check('a missing review report fails the gate by itself', (g['ok'], failed(g)), (False, ['review report complete']))
    has('names the problem', next(c['detail'] for c in g['checks'] if c['check'] == 'review report complete'),
        'missing')
    g2 = run_gate((), approved=1, review_problem='partial')
    check('a partial review report fails it too', failed(g2), ['review report complete'])


def test_rerun_prior_pushed_folds_into_the_push_count():
    # p1 pushes fresh this run; 3 more were pushed by an EARLIER applied
    # dispatch of the same batch (a straggler --rerun). Without prior_pushed
    # the count looks wrong even though nothing is actually missing.
    without = run_gate((), approved=4, prior_pushed=0)
    check('no prior_pushed: looks like a mismatch (1 pushed vs 4 approved)',
          failed(without), ['push count = approved + content picks'])
    g = run_gate((), approved=4, prior_pushed=3, resumed=True)
    check('prior_pushed=3 added back in: balances clean', (g['ok'], failed(g)), (True, []))


# ------------------------------------------------------------------ dispatch(): archive refusal, --rerun

class FakeSS:
    def __init__(self, archived=()):
        self.archived = set(archived)
        self.calls = []

    def archive_refusal(self, batches):
        self.calls.append(list(batches))
        hit = [b for b in batches if b in self.archived]
        return (f"REFUSED: {hit[0]} is archived (test fixture); nothing read or sent" if hit else None)


def ok_line(L, *batches, words='yes send them'):
    return f'Luka approved round {L}, batches {",".join(batches)}: "{words}"'


def make_rs(label='tdr1', batches=('b1', 'b2')):
    return {'label': label, 'plan_date': '2026-10-06', 'today': '2026-10-13', 'batches': list(batches),
           'dispatch': {}}


def test_archive_refusal_runs_before_any_attio_touch():
    real_ss, real_reject = rd.sales_send_mod, rd.reject_rule_breakers
    fake = FakeSS(archived=('tdr1-b1',))
    rd.sales_send_mod = lambda: fake

    def boom(*a, **k):
        raise AssertionError('reject_rule_breakers (an Attio write) must never run for an archived batch')
    rd.reject_rule_breakers = boom
    try:
        rs = make_rs()
        rc, out = quiet(rd.dispatch, rs, lambda *a: None, ['b1', 'b2'], True, ok_line('tdr1', 'b1', 'b2'), '/tmp')
        check('archived batch refuses the whole call', rc, 2)
        has('names the archived batch', out, 'tdr1-b1 is archived')
        has('nothing read or sent', out, 'nothing read or sent')
        check('archive_refusal saw the full-name batches (round label prefixed)', fake.calls, [['tdr1-b1', 'tdr1-b2']])
        check('nothing was recorded for either batch', rs['dispatch'], {})
    finally:
        rd.sales_send_mod, rd.reject_rule_breakers = real_ss, real_reject


def test_archive_refusal_passthrough_when_clean():
    """Not archived: archive_refusal runs (it is checked), but dispatch moves
    on to the next refusal (approval) rather than stopping at 2."""
    real_ss = rd.sales_send_mod
    fake = FakeSS(archived=())
    rd.sales_send_mod = lambda: fake
    try:
        rs = make_rs()
        rc, out = quiet(rd.dispatch, rs, lambda *a: None, ['b1', 'b2'], True, 'not a real approval', '/tmp')
        check('clean archive check, still refused later (bad approval text)', rc, 1)
        has('the later refusal is about approval, not archiving', out, 'REFUSED:')
        check('no "is archived" text leaks through', 'is archived' in out, False)
        check('archive_refusal was actually called', fake.calls, [['tdr1-b1', 'tdr1-b2']])
    finally:
        rd.sales_send_mod = real_ss


def test_rerun_refuses_when_nothing_was_dispatched_yet():
    real_ss = rd.sales_send_mod
    rd.sales_send_mod = lambda: FakeSS()
    try:
        rs = make_rs(batches=('b1',))
        rc, out = quiet(rd.dispatch, rs, lambda *a: None, ['b1'], True, ok_line('tdr1', 'b1'), '/tmp', rerun=True)
        check('rerun with nothing already dispatched is refused', rc, 1)
        has('says why', out, '--rerun names no batch that was already dispatched')
    finally:
        rd.sales_send_mod = real_ss


# ------------------------------------------------------------------ dispatch[b].runs

def test_record_done_appends_runs_first_is_runs_zero():
    real_spawn = rd.spawn
    rd.spawn = lambda cmd, root, log: 0        # never a real detached subprocess under test
    try:
        with tempfile.TemporaryDirectory() as root:
            rs = make_rs(batches=('b1',))
            saves = []
            path1 = 'tools/ingest/runs/2026-10-13-tdr1-b1-dispatch.json'
            full1 = os.path.join(root, path1)
            os.makedirs(os.path.dirname(full1), exist_ok=True)
            json.dump({'applied': True, 'started': rd.now(), 'ended': rd.now(), 'balanced': True,
                      'report': {'pushed': 2}, 'stages': []}, open(full1, 'w'))
            quiet(rd.record_done, rs, lambda obj=None: saves.append(obj), root, 'b1', path1, day='2026-10-13')
            check('first dispatch is runs[0]', rs['dispatch']['b1']['runs'], [{'at': rs['dispatch']['b1']['at'],
                                                                                 'report': path1}])
            path2 = 'tools/ingest/runs/2026-10-20-tdr1-b1-dispatch.json'
            full2 = os.path.join(root, path2)
            json.dump({'applied': True, 'started': rd.now(), 'ended': rd.now(), 'balanced': True,
                      'report': {'pushed': 1}, 'stages': []}, open(full2, 'w'))
            quiet(rd.record_done, rs, lambda obj=None: saves.append(obj), root, 'b1', path2, day='2026-10-20')
            runs = rs['dispatch']['b1']['runs']
            check('a rerun appends, never overwrites', [r['report'] for r in runs], [path1, path2])
            check('status is done after the rerun too', rs['dispatch']['b1']['status'], 'done')
            check('pushed reflects the latest run only (report.all is for prior_pushed_count, not this)',
                  rs['dispatch']['b1']['pushed'], 1)
    finally:
        rd.spawn = real_spawn


def test_prior_pushed_count_sums_every_earlier_applied_report():
    with tempfile.TemporaryDirectory() as root:
        runs_dir = os.path.join(root, 'tools/ingest/runs')
        os.makedirs(runs_dir, exist_ok=True)
        now = rd.now()
        for name, pushed, applied in (('2026-10-13-tdr1-b1-dispatch.json', 2, True),
                                      ('2026-10-20-tdr1-b1-dispatch.json', 3, True),
                                      ('2026-10-21-tdr1-b1-dispatch-dry-check.json', 99, True)):
            json.dump({'applied': applied, 'started': now, 'ended': now, 'report': {'pushed': pushed}, 'stages': []},
                      open(os.path.join(runs_dir, name), 'w'))
        check('sums only the real (non dry-check) applied reports', rd.prior_pushed_count(root, 'tdr1-b1'), 5)


def quiet(fn, *a, **kw):
    import contextlib
    import io
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        rc = fn(*a, **kw)
    return rc, buf.getvalue()


TESTS = [test_cross_batch_stale, test_holds_detailed_carries_detail_and_drops_not_in_batch,
        test_clean_case_passes, test_luka_holds_per_lead_invalid_and_readback_paused_are_not_a_surprise,
        test_magnet_already_sent_and_campaign_retired_are_listed_and_balance_clean,
        test_cross_batch_stale_is_listed_same_batch_stale_is_a_surprise,
        test_review_report_problem_fails_the_gate_on_its_own, test_rerun_prior_pushed_folds_into_the_push_count,
        test_archive_refusal_runs_before_any_attio_touch, test_archive_refusal_passthrough_when_clean,
        test_rerun_refuses_when_nothing_was_dispatched_yet, test_record_done_appends_runs_first_is_runs_zero,
        test_prior_pushed_count_sums_every_earlier_applied_report]


def main() -> int:
    real_lock = os.environ.get('DISPATCH_LOCK_PATH')
    with tempfile.TemporaryDirectory() as tmp:
        os.environ['DISPATCH_LOCK_PATH'] = os.path.join(tmp, 'dispatch.flock')
        try:
            for t in TESTS:
                t()
        finally:
            if real_lock is None:
                os.environ.pop('DISPATCH_LOCK_PATH', None)
            else:
                os.environ['DISPATCH_LOCK_PATH'] = real_lock
    if FAILURES:
        print(f'{len(FAILURES)} FAILED')
        for f in FAILURES:
            print('  -', f)
        return 1
    print(f'all {len(TESTS)} round_dispatch tests passed')
    return 0


if __name__ == '__main__':
    sys.exit(main())
