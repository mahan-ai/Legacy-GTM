"""Offline tests for round_dispatch.py's ORC-CUR wave-2 additions: the
per-lead gate classes (LISTED_LUKA_HOLDS, EXPECTED_PER_LEAD_HOLDS, cross vs
same-batch stale), the push count as approved minus the listed holds, the
'review report complete' check, earlier runs' pushes counted once by id
(prior_runs, --rerun), the archive refusal and dispatch[b].runs, and one
end-to-end straggler rerun through dispatch() -> dispatch_one() on a fake
batch whose dry and applied reports behave like dispatch.py's (a push drops
the person's queue entry, so a rerun reads them as dispatch:not_in_queue).
General dispatch/writeback/gate coverage (approval parsing, resume after a
lost run, writeback) lives in test_round_report.py; the two together are
"the required suite".

    python3 context/process/workflows/batch-cursor/test_round_dispatch.py
"""
from __future__ import annotations

import importlib.util
import json
import os
import sys
import tempfile
import types

HERE = os.path.dirname(os.path.abspath(__file__))


def load(name):
    spec = importlib.util.spec_from_file_location(name, os.path.join(HERE, f'{name}.py'))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


rd = load('round_dispatch')

FAILURES: list[str] = []
PUSH_COUNT = 'push count = approved + content picks'


def check(label, got, want):
    if got != want:
        FAILURES.append(f'{label}: got {got!r}, want {want!r}')


def has(label, text, needle):
    if needle not in (text or ''):
        FAILURES.append(f'{label}: {needle!r} not in {str(text)[:300]!r}')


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

def run_gate(holds=(), *, approved=1, prior=None, review_problem=None, resumed=False, before_approval=False,
             fresh=('p1',)):
    """A minimal dry-run report: the `fresh` people pass the push stage,
    plus whatever `holds` adds (each (id, reason) or (id, reason, detail)).
    A dispatch:not_in_queue hold goes to report.picks_not_in_queue, the way
    dispatch.py writes it. One company per person (no 4-per-company limit)."""
    people = list(fresh) + [h[0] for h in holds]
    plan = {'picks': [{'record_id': p, 'name': p, 'account_id': f'a-{p}', 'campaign_ids': ['c1'],
                       'channel': 'Email'} for p in people]}
    routing = {'people': people, 'person_campaign': {p: 'c1' for p in people}}
    review = {'stages': [], 'report': {'review': {'renders': [{'record_id': p} for p in people]}}}
    stopped = [{'id': h[0], 'reason': h[1], 'detail': h[2] if len(h) > 2 else ''}
               for h in holds if h[1] != 'dispatch:not_in_queue']
    rep = {'applied': False, 'balanced': True,
           'report': {'provider': 'smartlead', 'preflight': {'campaigns': {'c1': {'status': 'active'}}},
                      'picks_not_in_queue': [h[0] for h in holds if h[1] == 'dispatch:not_in_queue']},
           'stages': [{'name': 'push', 'passed': len(fresh), 'stopped': stopped}]}
    return rd.gate(rep, plan=plan, routing=routing, review=review, approved=approved, before_approval=before_approval,
                   provider_env='smartlead', resumed=resumed, review_problem=review_problem, prior=prior)


def failed(g):
    return [c['check'] for c in g['checks'] if not c['ok']]


def detail(g, name):
    return next((c['detail'] for c in g['checks'] if c['check'] == name), '')


def test_clean_case_passes():
    g = run_gate((), approved=1)
    check('one clean person, nothing held: gate passes', (g['ok'], failed(g)), (True, []))


def test_listed_luka_holds_pass_and_reconcile_against_approved_minus_listed():
    """F23.3: push:per_lead_invalid and push:readback_paused are LISTED Luka
    holds. The gate passes and lists them, and the push count reconciles
    against approve_drafts.py's read-back, which counts them as approved:
    approved minus the listed holds."""
    for reason in rd.LISTED_LUKA_HOLDS:
        g = run_gate((('p2', reason),), approved=2)
        check(f'{reason}: the gate passes (approved 2 minus 1 listed = 1 pushed)', (g['ok'], failed(g)), (True, []))
        check(f'{reason}: listed for Luka, by name and code', g['listed_luka'], [f'p2 {reason}'])
        has(f'{reason}: the count names the listed hold', detail(g, PUSH_COUNT), 'vs approved 2 - 1 listed holds')
        has(f'{reason}: the hold list says who Luka fixes', detail(g, 'no unexpected holds'),
            f'1 listed for Luka: p2 {reason}')
        has(f'{reason}: the agent is told the straggler path', ' '.join(g['manual']), 'round.py dispatch --rerun')
        has(f'{reason}: and the read-back pause path', ' '.join(g['manual']), 'unpush --fix --resume')
        bad = run_gate((('p2', reason),), approved=1)
        check(f'{reason}: read-back says 1 approved, so 1 pushed + 1 listed is a real mismatch', failed(bad),
              [PUSH_COUNT])
    # One broken Subject never stops the batch: several listed holds and a push.
    g = run_gate((('p2', 'push:per_lead_invalid'), ('p3', 'push:per_lead_invalid'),
                  ('p4', 'push:readback_paused')), approved=4)
    check('three listed holds, one push: the gate passes', (g['ok'], failed(g)), (True, []))
    check('all three listed', len(g['listed_luka']), 3)
    check('a review rejection is still Luka\'s, never counted as approved',
          (lambda x: (x['ok'], failed(x)))(run_gate((('p2', 'push:review_rejected'),), approved=1)), (True, []))


def test_magnet_repeat_is_approved_retired_and_cross_stale_may_be():
    g = run_gate((('p2', 'push:magnet_already_sent'),), approved=2)
    check('magnet repeat: listed, passes with approved minus it', (g['ok'], failed(g)), (True, []))
    has('magnet repeat: named in the listed count', detail(g, 'no unexpected holds'), 'expected per-lead holds')
    check('magnet repeat is always approved (per_lead_hold order): approved 1 is a mismatch',
          failed(run_gate((('p2', 'push:magnet_already_sent'),), approved=1)), [PUSH_COUNT])
    for reason, why in (('push:campaign_retired', ''),
                        ('push:per_lead_stale', "send_vars _batch is 'old-batch', this dispatch is 'B'")):
        for approved in (1, 2):
            g = run_gate((('p2', reason, why),), approved=approved)
            check(f'{reason}: approved or not (read-back {approved}): passes', (g['ok'], failed(g)), (True, []))
        has(f'{reason}: the count says it may or may not be approved',
            detail(run_gate((('p2', reason, why),), approved=2), PUSH_COUNT), 'up to 1 more, approved or not')
        check(f'{reason}: read-back 3 is still a mismatch', failed(run_gate((('p2', reason, why),), approved=3)),
              [PUSH_COUNT])


def test_same_batch_stale_is_a_surprise():
    same = run_gate((('p2', 'push:per_lead_stale', "p2 is not in B's newest review report"),), approved=1)
    check('same-batch stale: a surprise, the gate fails on holds only', failed(same), ['no unexpected holds'])


def test_review_report_problem_fails_the_gate_on_its_own():
    g = run_gate((), approved=1, review_problem='missing')
    check('a missing review report fails the gate by itself', (g['ok'], failed(g)), (False, ['review report complete']))
    has('names the problem', detail(g, 'review report complete'), 'missing')
    check('a partial review report fails it too', failed(run_gate((), approved=1, review_problem='partial')),
          ['review report complete'])


EARLIER = (('e1', 'dispatch:not_in_queue'), ('e2', 'dispatch:not_in_queue'), ('e3', 'push:already_enrolled'))


def test_rerun_counts_earlier_pushes_once():
    """F23.3/F23.9 in dispatch.py's own shape: three people an earlier
    applied run pushed come back as dispatch:not_in_queue (_remove_entry
    dropped their entries) or push:already_enrolled (an entry still queued);
    p1 is the fixed straggler, the one push now."""
    prior = {'pushed': {'e1', 'e2', 'e3'}, 'paused': set()}
    g = run_gate(EARLIER, approved=4, prior=prior)
    check('3 earlier + 1 fixed straggler: gate PASS', (g['ok'], failed(g)), (True, []))
    check('would push 4: each earlier push counted once, never 7', g['would_push'], 4)
    has('the earlier pushes are named', detail(g, 'no unexpected holds'), '3 pushed by an earlier run of this batch')
    check('without the earlier runs they are surprises', failed(run_gate(EARLIER, approved=4)),
          ['no unexpected holds', PUSH_COUNT])
    check('a lost run (resumed) never counts an earlier push twice either',
          (lambda x: (x['ok'], x['would_push']))(run_gate(EARLIER, approved=4, prior=prior, resumed=True)), (True, 4))
    stray = run_gate(EARLIER + (('x9', 'dispatch:not_in_queue'),), approved=4, prior=prior)
    check('someone no earlier run pushed, missing from the queue: still a surprise', failed(stray),
          ['no unexpected holds'])


def test_rerun_earlier_paused_lead_stays_a_listed_luka_hold():
    prior = {'pushed': {'e1'}, 'paused': {'z1'}}
    g = run_gate((('e1', 'dispatch:not_in_queue'), ('z1', 'dispatch:not_in_queue')), approved=3, prior=prior)
    check('an earlier read-back pause on a rerun: listed for Luka, gate PASS', (g['ok'], failed(g)), (True, []))
    check('named as an earlier pause', g['listed_luka'], ['z1 push:readback_paused (an earlier run)'])
    check('it is never counted as pushed', g['would_push'], 2)


def test_prior_runs_reads_every_applied_report_by_id():
    with tempfile.TemporaryDirectory() as root:
        runs = os.path.join(root, 'tools/ingest/runs')
        os.makedirs(runs)
        now = rd.now()

        def rep(name, applied, stopped=(), niq=()):
            json.dump({'applied': applied, 'started': now, 'ended': now, 'stages': [{'name': 'push', 'stopped': [
                {'id': i, 'reason': r, 'detail': ''} for i, r in stopped]}],
                'report': {'picks_not_in_queue': list(niq)}}, open(os.path.join(runs, name), 'w'))
        rep('2026-10-13-tdr1-b1-dispatch.json', True,
            stopped=(('p4', 'push:per_lead_invalid'), ('p5', 'push:readback_paused')))
        rep('2026-10-14-tdr1-b1-dispatch-2.json', True, stopped=(('p3', 'push:already_enrolled'),),
            niq=('p1', 'p2', 'p5'))
        rep('2026-10-14-tdr1-b1-dispatch-dry-check.json', True, stopped=(('p1', 'push:review_pending'),))
        got = rd.prior_runs(root, 'tdr1-b1', ['p1', 'p2', 'p3', 'p4', 'p5'])
        check('pushed by id: run 1 pushed p1-p3, the rerun p4; a later already_enrolled stays pushed',
              sorted(got['pushed']), ['p1', 'p2', 'p3', 'p4'])
        check('a read-back pause is listed, never a push', sorted(got['paused']), ['p5'])
        check('only the two applied runs, never the dry check', [os.path.basename(p) for p in got['reports']],
              ['2026-10-13-tdr1-b1-dispatch.json', '2026-10-14-tdr1-b1-dispatch-2.json'])
        check('no applied run yet: nothing pushed before',
              rd.prior_runs(root, 'tdr1-b9', ['p1']), {'pushed': set(), 'paused': set(), 'reports': []})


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


def test_dispatched_before_includes_a_stopped_rerun():
    rs = make_rs(batches=('b1', 'b2'))
    rs['dispatch'] = {'b1': {'status': 'stopped', 'runs': [{'at': 'x', 'report': 'r'}]}, 'b2': {'status': 'stopped'}}
    check('a rerun that stopped after an applied run: --rerun may name it again',
          rd.dispatched_before(rs, '/tmp', 'b1'), True)
    check('stopped with no applied run: not dispatched before', rd.dispatched_before(rs, '/tmp', 'b2'), False)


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
            check('pushed reflects the latest run only', rs['dispatch']['b1']['pushed'], 1)
    finally:
        rd.spawn = real_spawn


def quiet(fn, *a, **kw):
    import contextlib
    import io
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        rc = fn(*a, **kw)
    return rc, buf.getvalue()


# ------------------------------------------------------------------ end to end: a straggler rerun

E2E_D, E2E_T, E2E_L = '2026-10-06', '2026-10-13', 'tdr2'
RUNS = 'tools/planner/runs'


class FakeBatch:
    """One batch as dispatch.py and approve_drafts.py see it: the Campaign
    queue, enrollments, Attio hook_status for the Email picks with a review
    email, and the approved per-lead emails Luka's edit broke. A DRY_ONLY
    dispatch.sh writes a dry check from it; an apply enrolls each pushable
    person and then drops their queue entry (dispatch._remove_entry), unless
    `stay_queued` keeps it (a rerun then reads push:already_enrolled)."""

    # pid: (name, channel, review stop or None, per-lead sales email?)
    PEOPLE = {'p1': ('Ann One', 'Email', None, True), 'p2': ('Bo Two', 'Email', None, True),
              'p3': ('Cy Three', 'Email', None, True), 'p4': ('Di Four', 'Email', None, True),
              'p5': ('Ed Five', 'Email', 'review:not_personalized', False),
              'p6': ('Flo Six', 'LinkedIn', 'review:not_email', False)}

    def __init__(self, root, b):
        self.root, self.b, self.B = root, b, f'{E2E_L}-{b}'
        self.queue = set(self.PEOPLE)
        self.enrolled: set = set()
        self.invalid: set = set()
        self.stay_queued: set = set()
        self.status = {p: 'draft' for p, (_, _, _, sales) in self.PEOPLE.items() if sales}
        self.applied = 0
        D, B = E2E_D, self.B
        camp = {'Email': 'c1', 'LinkedIn': 'li1'}
        picks = [{'record_id': p, 'name': n, 'account_id': f'{b}-a{i % 2}', 'channel': ch,
                  'campaign_ids': ['c2' if stop == 'review:not_personalized' else camp[ch]]}
                 for i, (p, (n, ch, stop, _)) in enumerate(self.PEOPLE.items())]
        w(root, f'{RUNS}/{D}-{B}-final-plan.json', {'picks': picks})
        w(root, f'{RUNS}/{D}-{B}-final-routing.json', {
            'people': list(self.PEOPLE), 'person_campaign': {p['record_id']: p['campaign_ids'][0] for p in picks},
            'person_channel': {p['record_id']: p['channel'] for p in picks}})
        w(root, f'{RUNS}/{D}-{B}-cursor-state.json', {
            'B': B, 'plan_date': D, 'push_main': True, 'no_push': False, 'next': None,
            'final': {'plan': f'{RUNS}/{D}-{B}-final-plan.json', 'routing': f'{RUNS}/{D}-{B}-final-routing.json'},
            'stages': {'finish': {'status': 'done'}}})
        w(root, f'tools/ingest/runs/{E2E_T}-{B}-review.json', {
            'applied': True, 'started': rd.now(), 'label': f'{B}-review',
            'stages': [{'name': 'review', 'stopped': [{'id': p, 'reason': stop, 'detail': ''}
                                                      for p, (_, _, stop, _) in self.PEOPLE.items() if stop]}],
            'report': {'review': {'rendered': 4, 'renders': [
                {'record_id': p, 'outcome': 'rendered'} for p, (*_, sales) in self.PEOPLE.items() if sales]}}})

    def approve(self, apply: bool) -> str:
        n = sum(1 for s in self.status.values() if s == 'draft')
        if apply:
            self.status = {p: 'approved' if s == 'draft' else s for p, s in self.status.items()}
        back = {}
        for s in self.status.values():
            back[s] = back.get(s, 0) + 1
        return f"{self.B} {'approved now' if apply else 'would approve'} {n} | read-back {back}\nTOTAL {back}\n"

    def dispatch(self, dry: bool) -> None:
        niq = sorted(p for p in self.PEOPLE if p not in self.queue)
        stopped, passed = [], []
        for p in self.PEOPLE:
            if p not in self.queue:
                continue
            if p in self.enrolled:
                stopped.append({'id': p, 'reason': 'push:already_enrolled', 'detail': ''})
            elif p in self.invalid:
                stopped.append({'id': p, 'reason': 'push:per_lead_invalid',
                                'detail': 'review_email has no Subject line, an empty subject or an empty body'})
            elif self.status.get(p, 'approved') != 'approved':
                stopped.append({'id': p, 'reason': 'push:review_pending', 'detail': ''})
            else:
                passed.append(p)
        if dry:
            name = f'{E2E_T}-{self.B}-dispatch-dry-check-{len(os.listdir(os.path.join(self.root, "tools/ingest/runs")))}'
        else:
            self.applied += 1
            name = f'{E2E_T}-{self.B}-dispatch' + (f'-{self.applied}' if self.applied > 1 else '')
            for p in passed:
                self.enrolled.add(p)
                if p not in self.stay_queued:
                    self.queue.discard(p)
        w(self.root, f'tools/ingest/runs/{name}.json', {
            'applied': not dry, 'balanced': True, 'started': rd.now(), 'ended': rd.now(),
            'label': name[11:], 'stages': [{'name': 'push', 'passed': len(passed), 'stopped': stopped}],
            'report': {'provider': 'smartlead', 'pushed': 0 if dry else len(passed), 'routed': len(passed),
                       'picks_not_in_queue': niq,
                       'preflight': {'campaigns': {c: {'name': c, 'status': 'active'} for c in ('c1', 'c2', 'li1')}}}})


def w(root, rel, obj):
    full = os.path.join(root, rel)
    os.makedirs(os.path.dirname(full), exist_ok=True)
    with open(full, 'w') as f:
        json.dump(obj, f)
    return rel


class E2E:
    """Swaps round_dispatch's run/spawn/batch.py for the fake batches."""

    def __init__(self, root, batches):
        self.root, self.batches = root, {f'{E2E_L}-{b}': FakeBatch(root, b) for b in batches}
        self.calls: list[tuple[str, str]] = []
        self.saved = (rd.run, rd.spawn, rd._BATCH)
        env = types.SimpleNamespace(
            env=lambda: {'SENDING_PROVIDER': 'smartlead'},
            batch_files=lambda s: [f"{RUNS}/{s.get('plan_date')}-{s.get('B')}-cursor-state.json"],
            commit_and_push=lambda files, title, body='', push=True, target='main': 'committed (test)')
        rd.run, rd.spawn, rd._BATCH = self.run, (lambda cmd, root, log: 0), env

    def restore(self):
        rd.run, rd.spawn, rd._BATCH = self.saved

    def run(self, cmd, root, extra_env=None, timeout=None):
        joined = ' '.join(cmd)
        if 'approve_drafts.py' in joined:
            B = cmd[cmd.index(E2E_D) + 1]
            self.calls.append(('approve-apply' if '--apply' in cmd else 'approve', B))
            return 0, self.batches[B].approve('--apply' in cmd)
        if 'dispatch.sh' in joined:
            dry = (extra_env or {}).get('DRY_ONLY') == '1'
            self.calls.append(('dispatch-dry' if dry else 'dispatch', cmd[-1]))
            self.batches[cmd[-1]].dispatch(dry)
            return 0, f'== {cmd[-1]}: exit 0'
        raise AssertionError(f'unexpected command {joined}')

    def rs(self):
        return {'label': E2E_L, 'plan_date': E2E_D, 'today': E2E_T,
                'batches': [B.rsplit('-', 1)[1] for B in self.batches],
                'state_paths': {B.rsplit('-', 1)[1]: f'{RUNS}/{E2E_D}-{B}-cursor-state.json' for B in self.batches},
                'dispatch': {}, 'rule_rejects': {'status': 'done'}}


def test_e2e_straggler_rerun_through_dispatch():
    """F23.3/F23.9: one Luka edit breaks p4's Subject split. The first
    dispatch passes the gate with p4 listed for him and pushes the other
    five, every lane. He fixes p4; a plain dispatch skips the done batch;
    `--rerun` passes the gate (5 earlier pushes, now not_in_queue or
    already_enrolled, counted once), pushes only p4, and appends runs[1]
    with runs[0].at unchanged."""
    with tempfile.TemporaryDirectory() as root:
        e = E2E(root, ('b1',))
        try:
            fb = e.batches[f'{E2E_L}-b1']
            fb.invalid.add('p4')
            rs, saves = e.rs(), []
            rc, out = quiet(rd.dispatch, rs, saves.append, ['b1'], True, ok_line(E2E_L, 'b1'), root)
            d = rs['dispatch']['b1']
            check('first dispatch: one broken Subject never stops the batch', (rc, d['status']), (0, 'done'))
            has('the gate passed', out, f'{E2E_L}-b1 gate: PASS')
            has('p4 listed for Luka', out, '1 listed for Luka: Di Four push:per_lead_invalid')
            has('the count reconciles: approved 4 minus 1 listed plus 1 content', out,
                'would push 5: email 4 vs approved 4 - 1 listed holds + content 1, LinkedIn 1')
            check('every lane pushed but p4', sorted(fb.enrolled), ['p1', 'p2', 'p3', 'p5', 'p6'])
            check('runs[0] only', (len(d['runs']), d['pushed'], d['held_by_reason']),
                  (1, 5, {'push:per_lead_invalid': 1}))
            first_at = d['runs'][0]['at']

            fb.invalid.discard('p4')                 # Luka fixed the Subject in Attio
            fb.queue.add('p3')
            fb.stay_queued.add('p3')                 # one entry still queued: reads push:already_enrolled
            n = len(e.calls)
            rc, out = quiet(rd.dispatch, rs, saves.append, ['b1'], True, ok_line(E2E_L, 'b1', words='fixed, send'),
                            root)
            check('without --rerun a dispatched batch is skipped', (rc, e.calls[n:]), (0, []))
            has('skipped', out, 'already dispatched, skipped')

            rc, out = quiet(rd.dispatch, rs, saves.append, ['b1'], True,
                            ok_line(E2E_L, 'b1', words='fixed p4, send it'), root, rerun=True)
            d = rs['dispatch']['b1']
            check('--rerun: approve, gate, dispatch', (rc, [k for k, _ in e.calls[n:]]),
                  (0, ['approve-apply', 'dispatch-dry', 'dispatch']))
            has('rerun gate PASS', out, f'{E2E_L}-b1 gate: PASS')
            has('the 5 earlier pushes counted once', out, '5 pushed by an earlier run of this batch')
            has('the rerun count: 1 new + 5 earlier, never 10', out,
                'would push 6: email 5 (5 of them pushed before this run) vs approved 4 + content 1, LinkedIn 1')
            check('only the fixed straggler is pushed', (sorted(fb.enrolled), d['pushed']),
                  (['p1', 'p2', 'p3', 'p4', 'p5', 'p6'], 1))
            check('runs of length 2, runs[0].at unchanged, the rerun report is -dispatch-2',
                  (len(d['runs']), d['runs'][0]['at'], os.path.basename(d['runs'][1]['report'])),
                  (2, first_at, f'{E2E_T}-{E2E_L}-b1-dispatch-2.json'))
            check('done again', d['status'], 'done')
        finally:
            e.restore()


def test_rerun_gates_a_never_dispatched_batch_like_a_first_run():
    """--rerun names b1 (dispatched) and b2 (never dispatched). b2 is not
    resumed: a person already enrolled elsewhere is a surprise there, as on
    any first dispatch, so b2 stops (b1's rerun still went first)."""
    with tempfile.TemporaryDirectory() as root:
        e = E2E(root, ('b1', 'b2'))
        try:
            rs, saves = e.rs(), []
            rc, _ = quiet(rd.dispatch, rs, saves.append, ['b1'], True, ok_line(E2E_L, 'b1'), root)
            check('b1 dispatched first', (rc, rs['dispatch']['b1']['status']), (0, 'done'))
            e.batches[f'{E2E_L}-b2'].enrolled.add('p2')
            rc, out = quiet(rd.dispatch, rs, saves.append, ['b1', 'b2'], True, ok_line(E2E_L, 'b1', 'b2'), root,
                            rerun=True)
            check('b2 stops at its gate', (rc, rs['dispatch']['b2']['status']), (1, 'stopped'))
            has('the already-enrolled person is a surprise on a first run', out, 'unexpected: Bo Two push:already_enrolled')
            check('b2 never pushed', e.batches[f'{E2E_L}-b2'].applied, 0)
        finally:
            e.restore()


TESTS = [test_cross_batch_stale, test_holds_detailed_carries_detail_and_drops_not_in_batch,
         test_clean_case_passes, test_listed_luka_holds_pass_and_reconcile_against_approved_minus_listed,
         test_magnet_repeat_is_approved_retired_and_cross_stale_may_be, test_same_batch_stale_is_a_surprise,
         test_review_report_problem_fails_the_gate_on_its_own, test_rerun_counts_earlier_pushes_once,
         test_rerun_earlier_paused_lead_stays_a_listed_luka_hold, test_prior_runs_reads_every_applied_report_by_id,
         test_archive_refusal_runs_before_any_attio_touch, test_archive_refusal_passthrough_when_clean,
         test_rerun_refuses_when_nothing_was_dispatched_yet, test_dispatched_before_includes_a_stopped_rerun,
         test_record_done_appends_runs_first_is_runs_zero, test_e2e_straggler_rerun_through_dispatch,
         test_rerun_gates_a_never_dispatched_batch_like_a_first_run]


def main() -> int:
    real_lock = os.environ.get('DISPATCH_LOCK_PATH')
    with tempfile.TemporaryDirectory() as tmp:
        os.environ['DISPATCH_LOCK_PATH'] = os.path.join(tmp, 'dispatch.flock')
        try:
            for t in TESTS:
                try:
                    t()
                except Exception as e:  # noqa: BLE001 - a crash is a failure, never a silent pass
                    FAILURES.append(f'{t.__name__} raised {type(e).__name__}: {e}')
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
