"""Offline tests for batch.py: pure helpers plus simulated stages (fake planner
and finder, a temp repo root, temp git repos, nothing paid, nothing pushed to
GitHub).

    python3 context/process/workflows/batch-cursor/test_batch.py
"""
from __future__ import annotations

import contextlib
import fcntl
import importlib.util
import io
import json
import multiprocessing
import os
import re
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location('batch', os.path.join(HERE, 'batch.py'))
batch = importlib.util.module_from_spec(spec)
spec.loader.exec_module(batch)
REAL_SH_CODE = batch.sh_code
REAL_SYNC_POINT = batch.sync_point     # main() stubs it: a stage test never runs git or batch_log.py

FAILURES: list[str] = []


def check(label, got, want):
    if got != want:
        FAILURES.append(f'{label}: got {got!r}, want {want!r}')


@contextlib.contextmanager
def patched(**attrs):
    """Set batch.<name> for the block, then put the originals back."""
    old = {k: getattr(batch, k) for k in attrs}
    for k, v in attrs.items():
        setattr(batch, k, v)
    try:
        yield
    finally:
        for k, v in old.items():
            setattr(batch, k, v)


@contextlib.contextmanager
def environ(**kv):
    """os.environ overrides for the block; None removes the key."""
    old = {k: os.environ.get(k) for k in kv}
    for k, v in kv.items():
        if v is None:
            os.environ.pop(k, None)
        else:
            os.environ[k] = v
    try:
        yield
    finally:
        for k, v in old.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


def write(root, rel, text='{}'):
    full = os.path.join(root, rel)
    os.makedirs(os.path.dirname(full), exist_ok=True)
    with open(full, 'w') as f:
        f.write(text)


def lock_is_held(path):
    """A second open file description: flock refuses it while anyone, this
    process included, holds the lock."""
    fd = os.open(path, os.O_RDWR | os.O_CREAT)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        fcntl.flock(fd, fcntl.LOCK_UN)
        return False
    except BlockingIOError:
        return True
    finally:
        os.close(fd)


def labels_of(calls, needle):
    return [re.search(r'--label (\S+)', x).group(1) for x in calls if needle in x and '--label' in x]


# ------------------------------------------------------------------ pure

def test_pure():
    check('cap 0.10/pick rounded up', batch.round_cap(7, 0, 2.0), 0.7)
    check('cap 69 picks is held to the $2.00 budget', batch.round_cap(69, 0, 2.0), 2.0)
    check('cap bounded by what is left', batch.round_cap(30, 1.5, 2.0), 0.5)
    check('cap nothing left', batch.round_cap(5, 2.0, 2.0), 0.0)
    check('untried drops tried and blank ids',
          [p['record_id'] for p in batch.untried([{'record_id': 'a'}, {'record_id': 'b'}, {}], {'a'})], ['b'])
    need = [{'account_id': 'x'}, {'account_id': 'y'}]
    rows = [{'account_id': 'x', 'name': 'listing_category'}, {'account_id': 'y', 'name': 'listing_name'}]
    check('uncovered = needed with no listing_category', batch.uncovered(need, rows), [{'account_id': 'y'}])
    out = 'run 2026-10-13-exp-b1-listings\ntools/research/runs/2026-10-13-exp-b1-listings/prompts/listings-01.md\n'
    paths = batch.prompt_paths(out)
    check('prompt paths absolute', all(os.path.isabs(p) for p in paths) and len(paths) == 1, True)
    check('run id from "run <id>"', batch.run_id(out, paths), '2026-10-13-exp-b1-listings')
    check('run id from the path', batch.run_id('', paths), '2026-10-13-exp-b1-listings')
    check('facts path', batch.facts_path('facts tools/research/runs/r/f.json  (3 facts)'), 'tools/research/runs/r/f.json')


# ------------------------------------------------------------------ simulated contact stage

class Sim:
    """A fake planner + finder. People at two accounts; each contact round finds
    every other person it is given; a re-plan's contact file holds the current
    picks still without an email plus one fresh colleague (the refill)."""

    def __init__(self, root, s, crash_after_round=None, crash_before_report=None, presence_needed=None,
                 presence_sync=False, on_plan=None, queue_fail_once=False):
        self.root, self.s, self.crash_after_round = root, s, crash_after_round
        self.crash_before_report = crash_before_report
        self.presence_needed, self.presence_sync, self.on_plan = presence_needed, presence_sync, on_plan
        self.queue_fail_once = queue_fail_once
        self.emails: set[str] = set()
        self.picks = [f'p{i}' for i in range(10)]
        self.next_fresh = 10
        self.calls: list[str] = []

    def path(self, rel):
        return os.path.join(self.root, rel)

    def __call__(self, s, cmd):
        D, B = s['plan_date'], s['B']
        joined = ' '.join(cmd)
        self.calls.append(joined)
        if ' tools.finder presence ' in f' {joined} ':
            label = cmd[cmd.index('--label') + 1]
            if not self.presence_sync:
                return 1, 'presence: actor failed\n'
            write(self.root, f'tools/finder/runs/2026-10-13-{label}-presence-facts.json', '{"facts": []}')
            return 0, f'facts: tools/finder/runs/2026-10-13-{label}-presence-facts.json\n'
        if 'linkedin_approve_queue.py' in joined:
            if self.queue_fail_once:
                self.queue_fail_once = False
                return 1, 'Attio 502\n'
            return 0, f'{B}: 2 of 3 LinkedIn picks approved and queued\n'
        if ' tools.planner plan ' in f' {joined} ':
            label = cmd[cmd.index('--label') + 1]
            if self.on_plan:
                self.on_plan(label)
            if self.presence_needed is not None:
                json.dump(self.presence_needed, open(self.path(f'tools/planner/runs/{D}-{label}-presence-needed.json'), 'w'))
            if label != f'{B}-f1' and not label.endswith(('-final', '-final2')):
                self.picks.append(f'p{self.next_fresh}')      # the refill colleague
                self.next_fresh += 1
            no_email = [{'record_id': r} for r in self.picks if r not in self.emails]
            json.dump(no_email, open(self.path(f'tools/planner/runs/{D}-{label}-contact.json'), 'w'))
            json.dump([{'account_id': 'acc1'}, {'account_id': 'acc2'}],
                      open(self.path(f'tools/planner/runs/{D}-{label}-facts-needed.json'), 'w'))
            plan_doc = {'cohort_path': s['cohort'],
                        'picks': [{'record_id': r, 'email': (r + '@x.com') if r in self.emails else None}
                                  for r in self.picks]}
            for name in ('plan', 'routing', 'research'):
                json.dump(plan_doc, open(self.path(f'tools/planner/runs/{D}-{name}.json'), 'w'))
            return 0, f'plan {label}\n'
        if ' tools.finder contact ' in f' {joined} ':
            label = cmd[cmd.index('--label') + 1]
            k = int(re.search(r'-c(\d+)$', label).group(1))
            given = [r['record_id'] for r in json.load(open(self.path(cmd[cmd.index('--picks') + 1])))]
            found = given[::2]
            self.emails.update(found)
            rep = {'cost': {'total_usd': 0.05 * len(given)},
                   'report': {'outcome_counts': {'found_verified': len(found), 'not_found': len(given) - len(found)}}}
            if self.crash_before_report == k:
                self.crash_before_report = None
                raise SystemExit('simulated VM loss mid-round, no report written')
            json.dump(rep, open(self.path(f'tools/finder/runs/2026-10-13-{label}-contact.json'), 'w'))
            if self.crash_after_round == k:
                self.crash_after_round = None
                raise SystemExit('simulated VM loss right after the round')
            return 0, f'contact {label}\n'
        if ' listings prepare ' in f' {joined} ':
            return 1, 'prepare listings: 0 prompts written\n'
        if ' openers prepare ' in f' {joined} ' or ' prepare identify ' in f' {joined} ':
            return 1, 'prepare: 0 prompts written\n'
        if ' prepare write ' in f' {joined} ' or ' prepare judge ' in f' {joined} ' or \
                ' email1 verify-prepare ' in f' {joined} ':
            # A real .md path, so prompt_paths/run_id see a genuine prompt (ORC-CUR
            # email1/write/judge branch tests need a non-empty task to come back).
            kind = 'write' if 'prepare write' in joined else 'judge' if 'prepare judge' in joined else 'verify1'
            rid = cmd[cmd.index('--run') + 1]
            p = self.path(f'tools/research/runs/{rid}/prompts/{kind}-01.md')
            os.makedirs(os.path.dirname(p), exist_ok=True)
            open(p, 'w').close()
            return 0, f'run {rid}\n{os.path.relpath(p, self.root)}\n'
        if ' tools.planner hookable ' in f' {joined} ':
            json.dump([], open(self.path(cmd[cmd.index('--out') + 1]), 'w'))
            return 0, ''
        return 0, ''


def init_args(**over):
    d = dict(label='exp', batch='b1', today='2026-10-13', plan_today=None, plan_date='2026-10-06', max_rounds=6,
             budget=2.0, skip_sweep=True, sheet_snapshot=None, no_push=True, no_push_main=True, force=True)
    d.update(over)
    return type('A', (), d)


def fresh_state(root, **over):
    for d in ('tools/planner/runs', 'tools/finder/runs', 'tools/research/runs', 'tools/ingest/runs',
              'context/history'):
        os.makedirs(os.path.join(root, d), exist_ok=True)
    batch.ROOT = root
    batch.POINTER = os.path.join(root, 'tools/planner/runs/cursor-batch-current.json')
    batch.cmd_init(init_args(**over))
    s = batch.load()
    s['listings'] = [{'run_id': None, 'prompts': []}]
    batch.save(s)
    return s


def run_contact(sim):
    batch.sh_code = sim
    s = batch.load()
    batch.stage_contact(s)
    return batch.load()


def test_contact_rounds_freeze_last_round():
    with tempfile.TemporaryDirectory() as root:
        s = fresh_state(root)
        sim = Sim(root, s)
        s = run_contact(sim)
        c = s['contact']
        labels = [re.search(r'--label (\S+)', x).group(1) for x in sim.calls if '--label' in x]
        check('first plan is f1', labels[0], 'exp-b1-f1')
        check('round 1 reads f1 contact file directly',
              any('exp-b1-f1-contact.json' in x and 'finder contact' in x for x in sim.calls), True)
        check('re-plan after each round', [l for l in labels if re.fullmatch(r'exp-b1-r\d+', l)][:2],
              ['exp-b1-r1', 'exp-b1-r2'])
        check('rounds stop at the cap (6) at most', c['rounds_attempted'] <= 6, True)
        check('frozen plan copied and checked', os.path.exists(os.path.join(root, s['final']['plan'])), True)
        check('final picks recorded', c['final_picks'] > 0, True)
        check('spend never past the budget', c['spend'] <= 2.0 + 1e-9, True)
        check('both accounts uncovered (no facts researched)', s['uncovered'], 2)
        check('next stage after contact with zero listing prompts', s['next'], 'finish')


def test_budget_stops_rounds():
    with tempfile.TemporaryDirectory() as root:
        s = fresh_state(root, budget=0.6)
        sim = Sim(root, s)
        s = run_contact(sim)
        check('budget 0.60 respected', s['contact']['spend'] <= 0.6 + 1e-9, True)
        check('stopped early on budget', s['contact']['rounds_attempted'] < 6, True)


def test_resume_after_vm_loss_between_round_and_replan():
    with tempfile.TemporaryDirectory() as root:
        s = fresh_state(root)
        sim = Sim(root, s, crash_after_round=2)
        batch.sh_code = sim
        try:
            batch.stage_contact(batch.load())
        except SystemExit:
            pass
        # contact_round saved spend before the crash, but rounds_attempted is still 1
        s = batch.load()
        check('state survived the crash', s['contact']['rounds_attempted'], 1)
        s = run_contact(sim)
        check('round 2 adopted from the report the lost run wrote', [r['round'] for r in s['contact']['by_round']][:2], [1, 2])
        check('finished after the resume', s['contact'].get('rounds_closed'), True)


def test_resume_after_vm_loss_mid_round():
    with tempfile.TemporaryDirectory() as root:
        s = fresh_state(root)
        sim = Sim(root, s, crash_before_report=2)
        batch.sh_code = sim
        try:
            batch.stage_contact(batch.load())
        except SystemExit:
            pass
        before = len([x for x in sim.calls if 'finder contact' in x])
        s = run_contact(sim)
        after = [x for x in sim.calls if 'finder contact' in x][before:]
        check('round 2 re-ran under the same label with the same input',
              'exp-b1-c2' in after[0] and 'exp-b1-c2-input.json' in after[0], True)
        check('round 2 recorded once', [r['round'] for r in s['contact']['by_round']].count(2), 1)


def test_batch_files_never_touch_other_files():
    with tempfile.TemporaryDirectory() as root:
        s = fresh_state(root)
        for rel in ('tools/planner/runs/2026-10-06-exp-b1-final-plan.json', 'tools/planner/runs/2026-10-06-plan.json',
                    'tools/finder/runs/2026-10-13-other-b9-find-x.json', 'tools/research/runs/2026-10-13-exp-b1-hooks/x/y.json'):
            os.makedirs(os.path.dirname(os.path.join(root, rel)), exist_ok=True)
            open(os.path.join(root, rel), 'w').write('{}')
        files = batch.batch_files(s)
        check('batch file included', 'tools/planner/runs/2026-10-06-exp-b1-final-plan.json' in files, True)
        check('nested research run file included', 'tools/research/runs/2026-10-13-exp-b1-hooks/x/y.json' in files, True)
        check('shared plan file excluded', 'tools/planner/runs/2026-10-06-plan.json' in files, False)
        check('another batch excluded', 'tools/finder/runs/2026-10-13-other-b9-find-x.json' in files, False)
        # what the Batches tab reads (stages spec 2026-10-15) rides every checkpoint
        read = ('tools/ingest/runs/2026-10-15-exp-b1-approved.json', 'tools/ingest/runs/2026-10-15-exp-b1-linkedin-queued.json',
                'tools/planner/runs/2026-10-06-exp-candidates.json', 'tools/planner/runs/2026-10-06-exp-round-state.json',
                'tools/planner/runs/2026-10-06-exp-round-prepare.json', 'tools/planner/runs/2026-10-06-exp-b1-cursor-state.json',
                'tools/finder/runs/2026-10-15-exp-b1-c2-contact-finds.jsonl')
        for rel in read:
            write(root, rel)
        files = batch.batch_files(s)
        check('markers, candidates, round + batch states and contact finds committed',
              [r for r in read if r not in files], [])


def test_prepare_exit_rules():
    with tempfile.TemporaryDirectory() as root:
        s = fresh_state(root)
        batch.sh_code = lambda s, cmd: (1, 'prepare write: 0 prompts written (nobody tiered)\n')
        check('exit 1 + "0 prompts" is a clean empty', batch.sh_prepare(s, ['py', '-u', '-m', 'x']), 'prepare write: 0 prompts written (nobody tiered)\n')
        batch.sh_code = lambda s, cmd: (1, 'Traceback: boom\n')
        try:
            batch.sh_prepare(s, ['py', '-u', '-m', 'x'])
            check('a real failure raises', 'no raise', 'StageError')
        except batch.StageError:
            pass


# ------------------------------------------------------------------ round mode and v1 prepare

def round_outputs(root, B='exp-b1', L='exp'):
    write(root, f'tools/planner/runs/2026-10-06-{B}-cohort.txt', 'a.com\n')
    write(root, f'tools/finder/runs/2026-10-13-{B}-find-a-com.json')
    write(root, f'tools/ingest/runs/2026-10-13-{L}-bank.json')


def spy_subprocess_git():
    """Every git command anything runs, without running it."""
    seen = []
    real = subprocess.run

    def run(cmd, *a, **k):
        if cmd and cmd[0] == 'git':
            seen.append(cmd)
            return subprocess.CompletedProcess(cmd, 0, '', '')
        return real(cmd, *a, **k)
    return seen, real, run


def test_round_prepare_uses_the_rounds_outputs():
    with tempfile.TemporaryDirectory() as root:
        s = fresh_state(root, round=True)
        check('round mode recorded', (s['round'], s['skip_sweep'], s['linkedin']), (True, True, False))
        sim = Sim(root, s)
        batch.sh_code = sim
        seen, real_run, spy = spy_subprocess_git()
        subprocess.run = spy
        try:
            try:
                batch.stage_prepare(batch.load())
                check('round prepare without the round outputs raises', 'no raise', 'StageError')
            except batch.StageError as e:
                msg = str(e)
                check('error says the round prepare is unfinished', msg.startswith('round prepare has not finished'), True)
                check('error names all three missing outputs',
                      all(w in msg for w in ('cohort', 'find', 'bank')), True)
            check('nothing ran before the refusal', sim.calls, [])
            round_outputs(root)
            s = batch.load()
            batch.stage_prepare(s)
        finally:
            subprocess.run = real_run
        joined = ' | '.join(sim.calls)
        for what in ('pick.py', 'find.sh', 'bank.py', 'sweep_completed'):
            check(f'round prepare never runs {what}', what in joined, False)
        check('round prepare runs no git (no pull)', seen, [])
        check('round prepare plans p2', labels_of(sim.calls, 'tools.planner plan'), ['exp-b1-p2'])
        check('round prepare prepares listings', any('listings prepare' in x for x in sim.calls), True)
        check('next is contact', s['next'], 'contact')
        # the round owns its label: a sibling cohort does not block init in round mode
        batch.POINTER = os.path.join(root, '.cursor-round/exp-b3.json')
        check('v1 init refuses a label with sibling cohorts', batch.cmd_init(init_args(batch='b3', force=False)), 1)
        check('round init accepts it', batch.cmd_init(init_args(batch='b3', force=False, round=True)), 0)
        check('round pointer dir created', os.path.exists(batch.POINTER), True)


def test_round_outputs_missing_skips_finder_when_every_firm_is_a_repick():
    """ORC-CUR, F1.8b: find.txt is the round's shared never-searched-firms
    list. A batch whose cohort is entirely re-picked firms gets no line in
    it, so round_outputs_missing must not wait on a finder report that was
    never going to be written. A sibling batch that DOES have a line still
    needs its report, and the bank report rule is unchanged."""
    with tempfile.TemporaryDirectory() as root:
        s = fresh_state(root, round=True)
        D, L = s['plan_date'], s['label']
        write(root, s['cohort'], 'a.com\n')
        write(root, f'tools/ingest/runs/{D}-{L}-bank.json')
        # No find.txt at all yet: unknown, so the finder report is still required (back-compat).
        check('no find.txt: finder report still required', batch.round_outputs_missing(s),
              [f'finder reports tools/finder/runs/*-{s["B"]}-find-*.json'])
        # find.txt exists but has no line for this batch (every firm a re-pick): nothing missing.
        write(root, f'tools/planner/runs/{D}-{L}-find.txt', f'{L}-b9 other.com\n')
        check('a line for a sibling batch only: this batch needs nothing', batch.round_outputs_missing(s), [])
        # A line for THIS batch, but no finder report yet: still missing.
        write(root, f'tools/planner/runs/{D}-{L}-find.txt', f'{s["B"]} a.com\n')
        check('a line for this batch: the finder report is required', batch.round_outputs_missing(s),
              [f'finder reports tools/finder/runs/*-{s["B"]}-find-*.json'])
        write(root, f'tools/finder/runs/{D}-{s["B"]}-find-a-com.json')
        check('finder report present: nothing missing', batch.round_outputs_missing(s), [])


def test_round_outputs_missing_skips_bank_when_find_list_is_empty():
    """LIVE BLOCKER, cursor-oct29a: when every account in the round was a
    re-pick (bank reused, not searched again), find.txt exists but has no
    lines at all, bank.py now exits 0 as a no-op and writes no report
    (W2e), and round_outputs_missing must not wait on a bank report that
    was never going to exist. A find.txt with any line still requires one,
    and a find.txt that was never written still defaults to required."""
    with tempfile.TemporaryDirectory() as root:
        s = fresh_state(root, round=True)
        D, L = s['plan_date'], s['label']
        write(root, s['cohort'], 'a.com\n')
        # find.txt missing entirely: unknown, bank report still required (back-compat).
        check('no find.txt: bank report still required', batch.round_outputs_missing(s),
              [f'finder reports tools/finder/runs/*-{s["B"]}-find-*.json',
               f'the bank report tools/ingest/runs/*-{L}-bank*.json'])
        # find.txt exists but is empty (every firm a re-pick, round-wide): bank not required.
        write(root, f'tools/planner/runs/{D}-{L}-find.txt', '')
        miss = batch.round_outputs_missing(s)
        check('empty find.txt: no bank-report entry', any('bank report' in m for m in miss), False)
        check('empty find.txt: no finder-report entry either (no line for this batch)',
              any('finder reports' in m for m in miss), False)
        check('empty find.txt: nothing missing at all', miss, [])
        # stage_prepare must not raise for this round once the cohort exists and find.txt is empty.
        sim = Sim(root, s)
        batch.sh_code = sim
        seen, real_run, spy = spy_subprocess_git()
        subprocess.run = spy
        try:
            batch.stage_prepare(batch.load())
        except batch.StageError as e:
            check('stage_prepare must not raise when find.txt is empty', str(e), None)
        finally:
            subprocess.run = real_run
        # find.txt has a line (something was searched): bank report is required again.
        write(root, f'tools/planner/runs/{D}-{L}-find.txt', f'{L}-b9 other.com\n')
        check('non-empty find.txt, no bank report: still required', batch.round_outputs_missing(s),
              [f'the bank report tools/ingest/runs/*-{L}-bank*.json'])
        write(root, f'tools/ingest/runs/{D}-{L}-bank.json')
        check('bank report present: nothing missing', batch.round_outputs_missing(s), [])


def test_v1_prepare_unchanged():
    with tempfile.TemporaryDirectory() as root:
        s = fresh_state(root, skip_sweep=False)
        sim = Sim(root, s)
        batch.sh_code = sim
        gits, cps = [], []
        with patched(git=lambda *a: gits.append(a) or subprocess.CompletedProcess(a, 0, '', ''),
                     checkpoint=lambda s, msg: cps.append(msg) or 'stub'):
            batch.stage_prepare(s)
        order = []
        for x in sim.calls:
            for key in ('sweep_completed', 'pick.py', 'find.sh', 'bank.py', 'tools.planner plan', 'listings prepare'):
                if key in x:
                    order.append(key)
        check('v1 prepare order', order,
              ['sweep_completed', 'pick.py', 'find.sh', 'bank.py', 'tools.planner plan', 'listings prepare'])
        check('v1 fetches before picking, never a pull/stash/rebase', ([g[0] for g in gits][:1],
              [g for g in gits if g[0] in ('pull', 'stash', 'rebase')]), (['fetch'], []))
        check('v1 publishes the account list at once', cps, ['accounts picked'])
        check('no presence read without --linkedin', s.get('presence'), {})


# ------------------------------------------------------------------ locks

def _hold_plan_lock(lock_path, out_path, hold, ready_path=None):
    os.environ['PLAN_LOCK_PATH'] = lock_path
    with batch.plan_lock():
        t0 = time.time()
        if ready_path:
            open(ready_path, 'w').close()
        time.sleep(hold)
        t1 = time.time()
    with open(out_path, 'w') as f:
        json.dump([t0, t1], f)


def wait_for(path, seconds=30):
    deadline = time.time() + seconds
    while not os.path.exists(path) and time.time() < deadline:
        time.sleep(0.05)
    return os.path.exists(path)


def test_plan_lock_serialises_processes():
    ctx = multiprocessing.get_context('spawn')
    with tempfile.TemporaryDirectory() as tmp:
        lock = os.path.join(tmp, 'plan.flock')
        ps = [ctx.Process(target=_hold_plan_lock, args=(lock, os.path.join(tmp, f'{i}.json'), 0.6)) for i in range(2)]
        for p in ps:
            p.start()
        for p in ps:
            p.join(60)
        spans = sorted(json.load(open(os.path.join(tmp, f'{i}.json'))) for i in range(2))
        check('two processes never hold the plan lock at once', spans[0][1] <= spans[1][0], True)
        # a waiter writes its wait to the batch log
        s = fresh_state(os.path.join(tmp, 'root'))
        p = ctx.Process(target=_hold_plan_lock, args=(lock, os.path.join(tmp, 'h.json'), 1.6, os.path.join(tmp, 'ready')))
        p.start()
        check('holder started', wait_for(os.path.join(tmp, 'ready')), True)
        with environ(PLAN_LOCK_PATH=lock):
            with batch.plan_lock(s):
                pass
        p.join(60)
        check('a wait over 1 s is logged', 'plan lock: waited' in open(batch.log_path(s)).read(), True)
        # a killed holder releases it (flock, not a lock dir)
        os.remove(os.path.join(tmp, 'ready'))
        p = ctx.Process(target=_hold_plan_lock, args=(lock, os.path.join(tmp, 'k.json'), 60, os.path.join(tmp, 'ready')))
        p.start()
        wait_for(os.path.join(tmp, 'ready'))
        check('held while the holder lives', lock_is_held(lock), True)
        p.kill()
        p.join(30)
        check('released when the holder dies', lock_is_held(lock), False)


def test_freeze_holds_the_plan_lock_once():
    with tempfile.TemporaryDirectory() as root:
        s = fresh_state(root)
        lock = os.environ['PLAN_LOCK_PATH']
        held = {}
        sim = Sim(root, s, on_plan=lambda label: held.__setitem__(label, lock_is_held(lock)))
        batch.sh_code = sim
        taken = []
        real = batch.plan_lock

        @contextlib.contextmanager
        def counting(s=None):
            taken.append(1)
            with real(s):
                yield
        copies = []
        real_copy = batch.shutil.copyfile

        def copy(src, dst):
            copies.append(lock_is_held(lock))
            return real_copy(src, dst)
        batch.shutil.copyfile = copy
        try:
            with patched(plan_lock=counting):
                batch.plan(s, 'exp-b1-f1', [])
                n_plan = len(taken)
                out = batch.freeze(s, 'exp-b1-final', [])
        finally:
            batch.shutil.copyfile = real_copy
        check('plan() takes the lock once', n_plan, 1)
        check('freeze takes it once (plan + copies + check inside, no deadlock)', len(taken) - n_plan, 1)
        check('f1 plan ran under the lock', held.get('exp-b1-f1'), True)
        check('final plan ran under the lock', held.get('exp-b1-final'), True)
        check('all three copies ran under that same lock', copies, [True, True, True])
        check('freeze still copies and counts', out['final_picks'] > 0, True)
        check('lock free afterwards', lock_is_held(lock), False)


def test_commit_and_push_paths():
    with tempfile.TemporaryDirectory() as tmp, environ(
            GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM='1', GIT_AUTHOR_NAME='t', GIT_AUTHOR_EMAIL='t@x',
            GIT_COMMITTER_NAME='t', GIT_COMMITTER_EMAIL='t@x'):
        def g(cwd, *a):
            return subprocess.run(['git', *a], cwd=cwd, capture_output=True, text=True, check=True).stdout
        bare, work, other = (os.path.join(tmp, x) for x in ('origin.git', 'work', 'other'))
        g(tmp, 'init', '-q', '--bare', '-b', 'main', bare)
        g(tmp, 'init', '-q', '-b', 'main', work)
        g(work, 'remote', 'add', 'origin', bare)
        write(work, 'seed.txt', 'seed')
        g(work, 'add', 'seed.txt')
        g(work, 'commit', '-q', '-m', 'seed')
        g(work, 'push', '-q', 'origin', 'main')
        g(tmp, 'clone', '-q', bare, other)
        calls = []
        real_git = batch.git

        def spy(*a):
            calls.append(a)
            return real_git(*a)
        with patched(ROOT=work, git=spy):
            check('no files', batch.commit_and_push([], 'x'), 'nothing to commit')
            write(work, 'a.txt', '1')
            write(work, 'z.txt', 'another batch, staged')
            g(work, 'add', 'z.txt')
            check('fast-forward push', batch.commit_and_push(['a.txt'], 'one', 'body'), 'committed and pushed to main')
            check('fast-forward path never rebases', any(c[0] == 'pull' for c in calls), False)
            check('only the given files committed', g(work, 'show', '--name-only', '--format=', 'HEAD').split(), ['a.txt'])
            check('the other staged file left staged', g(work, 'diff', '--cached', '--name-only').split(), ['z.txt'])
            check('body kept', g(work, 'log', '-1', '--format=%b').strip(), 'body')
            g(work, 'rm', '-q', '--cached', 'z.txt')
            check('unchanged file', batch.commit_and_push(['a.txt'], 'again'), 'nothing new to commit')
            g(other, 'pull', '-q', 'origin', 'main')      # another machine, up to date, pushes in between
            write(other, 'b.txt', '2')
            g(other, 'add', 'b.txt')
            g(other, 'commit', '-q', '-m', 'upstream')
            g(other, 'push', '-q', 'origin', 'main')
            calls.clear()
            write(work, 'c.txt', '3')
            check('push after upstream moved', batch.commit_and_push(['c.txt'], 'two'), 'committed and pushed to main')
            check('upstream moved -> merge path, never a stash or rebase',
                  ([c[0] for c in calls if c[0] in ('merge', 'pull', 'stash', 'rebase')]), ['merge'])
            check('origin has every commit, ours on top', g(bare, 'log', '--no-merges', '--format=%s', 'main').split(),
                  ['two', 'upstream', 'one', 'seed'])
            write(work, 'd.txt', '4')
            check('push=False', batch.commit_and_push(['d.txt'], 'three', push=False), 'committed (no push)')
            # checkpoint is a thin wrapper: this batch's files, the same title and body
            write(work, 'tools/planner/runs/2026-10-06-exp-b1-cursor-state.json')
            s = {'plan_date': '2026-10-06', 'label': 'exp', 'B': 'exp-b1', 'no_push': True}
            check('checkpoint commits', batch.checkpoint(s, 'prepare done'), 'committed (no push)')
            check('checkpoint title', g(work, 'log', '-1', '--format=%s').strip(), 'exp-b1 (cursor experiment): prepare done')
            check('checkpoint body', g(work, 'log', '-1', '--format=%b').strip(), batch.CHECKPOINT_BODY)


def test_commit_never_reverts_sibling_files():
    """Upstream moved while sibling processes have tracked files half-written
    (dirty): the merge keeps them byte for byte and leaves no stash; when
    upstream changed one of those dirty files the merge is refused, nothing
    on disk changes, and the commit stays local for the next push."""
    with tempfile.TemporaryDirectory() as tmp, environ(
            GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM='1', GIT_AUTHOR_NAME='t', GIT_AUTHOR_EMAIL='t@x',
            GIT_COMMITTER_NAME='t', GIT_COMMITTER_EMAIL='t@x'):
        def g(cwd, *a):
            return subprocess.run(['git', *a], cwd=cwd, capture_output=True, text=True, check=True).stdout
        bare, work, other = (os.path.join(tmp, x) for x in ('origin.git', 'work', 'other'))
        g(tmp, 'init', '-q', '--bare', '-b', 'main', bare)
        g(tmp, 'init', '-q', '-b', 'main', work)
        g(work, 'remote', 'add', 'origin', bare)
        for f in ('state1.json', 'round.json', 'shared.json'):
            write(work, f, f'{f}-v1')
        g(work, 'add', '.')
        g(work, 'commit', '-q', '-m', 'seed')
        g(work, 'push', '-q', 'origin', 'main')
        g(tmp, 'clone', '-q', bare, other)

        def upstream(name, text, msg):
            write(other, name, text)
            g(other, 'add', name)
            g(other, 'commit', '-q', '-m', msg)
            g(other, 'push', '-q', 'origin', 'main')
        with patched(ROOT=work, PUSH_RETRY_S=0):
            upstream('elsewhere.txt', 'x', 'another machine')
            write(work, 'state1.json', 'sibling-dirty')        # a sibling batch's save(), not committed yet
            write(work, 'round.json', 'round-dirty')            # round.py's save_round()
            write(work, 'stray.txt', 'staged by a failed commit')
            g(work, 'add', 'stray.txt')
            write(work, 'mine.txt', 'mine')
            check('push after upstream moved', batch.commit_and_push(['mine.txt'], 'mine'), 'committed and pushed to main')
            check('dirty sibling files kept exactly', [open(os.path.join(work, f)).read() for f in ('state1.json', 'round.json')],
                  ['sibling-dirty', 'round-dirty'])
            check('no stash left behind', g(work, 'stash', 'list'), '')
            check('upstream file merged in', os.path.exists(os.path.join(work, 'elsewhere.txt')), True)
            check('a stray staged file is not committed, still on disk', (
                'stray.txt' in g(bare, 'show', '--name-only', '--format=', 'main~1'),
                open(os.path.join(work, 'stray.txt')).read()), (False, 'staged by a failed commit'))
            # upstream changes a file that is dirty here: refused, nothing on disk touched
            g(other, 'pull', '-q', 'origin', 'main')
            upstream('shared.json', 'upstream-v2', 'shared changed upstream')
            write(work, 'shared.json', 'local-dirty')
            write(work, 'mine2.txt', 'mine2')
            r = batch.commit_and_push(['mine2.txt'], 'mine2')
            check('overlap: push reported failed, commit kept local', (r.startswith('committed, push to main failed'),
                  g(work, 'log', '-1', '--format=%s').strip()), (True, 'mine2'))
            check('overlap: dirty files untouched', [open(os.path.join(work, f)).read()
                                                     for f in ('shared.json', 'state1.json', 'round.json')],
                  ['local-dirty', 'sibling-dirty', 'round-dirty'])
            check('overlap: not left mid-merge, no stash',
                  (os.path.exists(os.path.join(work, '.git', 'MERGE_HEAD')), g(work, 'stash', 'list')), (False, ''))


# ------------------------------------------------------------------ LinkedIn presence

def presence_state(root, needed):
    s = fresh_state(root, round=True, linkedin=True)
    round_outputs(root)
    return s, needed


def fake_bg_presence(delay, write_facts):
    """presence_cmd stand-in: a real detached process that writes the facts file
    after `delay` seconds (or never)."""
    def cmd(s, label):
        body = (f"import json,time; time.sleep({delay}); "
                + (f"json.dump({{'facts': []}}, open('tools/finder/runs/2026-10-13-{label}-presence-facts.json', 'w'))"
                   if write_facts else "raise SystemExit(1)"))
        return [sys.executable, '-c', body]
    return cmd


def prepare_then_contact(root, s, sim, listing_facts=True):
    batch.sh_code = sim
    batch.stage_prepare(s)
    batch.save(s)
    s = batch.load()
    if listing_facts:
        write(root, 'tools/research/runs/r1/facts.json', json.dumps({'facts': [{'account_id': 'acc1', 'name': 'listing_category'}]}))
        s['facts'] = ['tools/research/runs/r1/facts.json']
        batch.save(s)
    batch.stage_contact(s)
    return batch.load()


PRESENCE_FACTS = 'tools/finder/runs/2026-10-13-exp-b1-presence-presence-facts.json'


def test_presence_background_read_feeds_f1_and_final_not_p2():
    with tempfile.TemporaryDirectory() as root:
        s, _ = presence_state(root, None)
        sim = Sim(root, s, presence_needed=[{'record_id': 'p1', 'linkedin': 'https://www.linkedin.com/in/p1'}])
        with patched(presence_cmd=fake_bg_presence(1.0, True), PRESENCE_POLL_S=0.05):
            t0 = time.time()
            s = prepare_then_contact(root, s, sim)
        pr = s['presence']
        check('presence read started in the background', bool(pr.get('pid')) and pr.get('label') == 'exp-b1-presence', True)
        check('contact waited for it (no foreground retry)', any('presence2' in x for x in sim.calls), False)
        check('presence ok', (pr.get('ok'), pr.get('exit')), (True, 0))
        check('facts path stored', s.get('presence_facts'), PRESENCE_FACTS)
        plans = {re.search(r'--label (\S+)', x).group(1): x for x in sim.calls if 'tools.planner plan' in x}
        check('p2 plan has no presence facts', PRESENCE_FACTS in plans['exp-b1-p2'], False)
        for label in ('exp-b1-f1', 'exp-b1-r1', 'exp-b1-final'):
            check(f'{label} plan has the presence facts', f'--facts {PRESENCE_FACTS}' in plans.get(label, ''), True)
        check('listing facts still passed too', 'tools/research/runs/r1/facts.json' in plans['exp-b1-f1'], True)
        email1 = [x for x in sim.calls if 'email1 prepare' in x]
        check('email1 reads listing facts only, never presence', bool(email1) and 'presence' not in email1[0], True)
        check('it took about the read time, not the 25-min cap', time.time() - t0 < 20, True)


def test_email1_prepare_gets_batch_flag_and_hiring_and_merged_listing_facts():
    """HIGH-1/HIGH-2 fix: `email1 prepare` always carries the required
    `--batch B` (F11.10), and reads the merged listing facts file plus this
    round's hiring facts (F8.8) -- the same files the final plan's
    facts_paths holds, never the LinkedIn presence file."""
    with tempfile.TemporaryDirectory() as root:
        s, _ = presence_state(root, None)
        write(root, 'tools/research/runs/2026-10-13-exp-hiring-facts.json', json.dumps({'facts': []}))
        sim = Sim(root, s, presence_needed=[{'record_id': 'p1', 'linkedin': 'https://www.linkedin.com/in/p1'}])
        with patched(presence_cmd=fake_bg_presence(0.05, True), PRESENCE_POLL_S=0.02):
            write(root, 'tools/research/runs/r1/facts.json',
                  json.dumps({'facts': [{'account_id': 'acc1', 'name': 'listing_category'}]}))
            write(root, 'tools/research/runs/r2/facts.json',
                  json.dumps({'facts': [{'account_id': 'acc2', 'name': 'listing_name'}]}))
            batch.sh_code = sim
            batch.stage_prepare(s)
            batch.save(s)
            s = batch.load()
            s['facts'] = ['tools/research/runs/r1/facts.json', 'tools/research/runs/r2/facts.json']
            batch.save(s)
            batch.stage_contact(s)
            s = batch.load()
        email1 = [x for x in sim.calls if 'email1 prepare' in x]
        check('one email1 prepare call', len(email1), 1)
        cmd = email1[0]
        check('--batch exp-b1 present', '--batch exp-b1' in cmd, True)
        merged = 'tools/research/runs/2026-10-13-exp-b1-listings-all-facts.json'
        check('merged listing facts passed, not the two originals',
              (f'--facts {merged}' in cmd, 'r1/facts.json' in cmd, 'r2/facts.json' in cmd), (True, False, False))
        check('merged file actually written with both facts',
              len(batch.readj(merged, {}).get('facts') or []), 2)
        check('hiring facts passed', '--facts tools/research/runs/2026-10-13-exp-hiring-facts.json' in cmd, True)
        check('presence never passed to email1', 'presence' in cmd, False)
        plans = {re.search(r'--label (\S+)', x).group(1): x for x in sim.calls if 'tools.planner plan' in x}
        check('the final plan gets the merged listing facts too', f'--facts {merged}' in plans.get('exp-b1-final', ''), True)
        check('the final plan gets this round\'s hiring facts too',
              '--facts tools/research/runs/2026-10-13-exp-hiring-facts.json' in plans.get('exp-b1-final', ''), True)


def test_presence_fallbacks():
    needed = [{'record_id': 'p1', 'linkedin': 'https://www.linkedin.com/in/p1'}]
    # 1. the background read wrote nothing, the foreground retry neither: carry on without LinkedIn
    with tempfile.TemporaryDirectory() as root:
        s, _ = presence_state(root, None)
        sim = Sim(root, s, presence_needed=needed, presence_sync=False)
        # the background read is a real detached process that exits 1; the retry
        # goes through sh_code (the Sim), built by the real presence_cmd
        with patched(spawn_detached=lambda cmd, log: real_spawn(fake_bg_presence(0, False)(None, 'x'), log),
                     PRESENCE_POLL_S=0.05):
            s = prepare_then_contact(root, s, sim)
        pr = s['presence']
        check('one foreground retry, under a new label', labels_of(sim.calls, 'tools.finder presence'), ['exp-b1-presence2'])
        check('the background exit code recorded', pr.get('exit'), 1)
        check('presence not ok, with a note', (pr.get('ok'), 'next batch' in pr.get('note', '')), (False, True))
        check('no presence facts in any plan', any('presence-facts' in x for x in sim.calls if 'tools.planner plan' in x), False)
        check('contact still finished', s['next'] in ('finish', 'hooks-write'), True)
    # 2. the foreground retry works: its facts feed the plans
    with tempfile.TemporaryDirectory() as root:
        s, _ = presence_state(root, None)
        sim = Sim(root, s, presence_needed=needed, presence_sync=True)
        with patched(spawn_detached=lambda cmd, log: real_spawn(fake_bg_presence(0, False)(None, 'x'), log),
                     PRESENCE_POLL_S=0.05):
            s = prepare_then_contact(root, s, sim)
        retry = 'tools/finder/runs/2026-10-13-exp-b1-presence2-presence-facts.json'
        check('retry facts used', (s['presence'].get('ok'), s.get('presence_facts')), (True, retry))
        check('f1 plan has the retry facts', any(f'--facts {retry}' in x for x in sim.calls if '--label exp-b1-f1' in x), True)
    # 3. a pid recorded on a lost VM is never waited on, even when that pid is alive here
    with tempfile.TemporaryDirectory() as root:
        s = fresh_state(root, linkedin=True)
        s['presence'] = {'pid': os.getpid(), 'host': 'lost-vm:boot', 'label': 'exp-b1-presence',
                         'started': batch.now(), 'log': 'tools/planner/runs/2026-10-06-exp-b1-presence.log'}
        batch.save(s)
        sim = Sim(root, s, presence_sync=False)
        with patched(PRESENCE_WAIT_S=30, PRESENCE_POLL_S=0.05):
            t0 = time.time()
            s = run_contact(sim)
        check('no wait on another host\'s pid', time.time() - t0 < 10, True)
        check('lost VM noted', 'another machine' in s['presence'].get('note', ''), True)
    # 4. nobody to read: skipped, no process, no retry
    for needed_list, why in ((None, 'no presence-needed'), ([], 'needs no presence read')):
        with tempfile.TemporaryDirectory() as root:
            s, _ = presence_state(root, None)
            sim = Sim(root, s, presence_needed=needed_list)
            spawned = []
            with patched(spawn_detached=lambda cmd, log: spawned.append(cmd) or 0):
                s = prepare_then_contact(root, s, sim, listing_facts=False)
            check(f'skipped ({why})', why in s['presence'].get('skipped', ''), True)
            check(f'no read started ({why})', (spawned, labels_of(sim.calls, 'tools.finder presence')), ([], []))


real_spawn = batch.spawn_detached


def test_presence_wait_ends_on_exit_line_and_zombies_are_dead():
    """An orphaned presence read that nobody reaps stays a zombie and still
    answers kill(pid, 0): proc_alive must call it dead, and the wait must end
    on the wrapper's '[exit N]' line, not stall the full 25 minutes."""
    mid = subprocess.Popen([sys.executable, '-c', 'import subprocess, time; p = subprocess.Popen(["true"]); '
                            'print(p.pid, flush=True); time.sleep(20)'], stdout=subprocess.PIPE, text=True)
    try:
        zpid = int(mid.stdout.readline())
        time.sleep(0.5)                       # 'true' has exited; its parent never waits on it
        check('zombie answers kill 0', batch.alive(zpid), True)
        check('proc_alive calls a zombie dead', batch.proc_alive(zpid), False)
    finally:
        mid.kill()
        mid.wait()
    with tempfile.TemporaryDirectory() as root:
        s = fresh_state(root, linkedin=True)
        sleeper = subprocess.Popen(['sleep', '30'], start_new_session=True)
        log = 'tools/planner/runs/2026-10-06-exp-b1-presence.log'
        write(root, log, '$ presence\n[exit 0]\n')
        write(root, PRESENCE_FACTS, '{"facts": []}')
        s['presence'] = {'pid': sleeper.pid, 'host': batch.host_id(), 'label': 'exp-b1-presence', 'log': log}
        try:
            with patched(proc_alive=lambda pid: True, PRESENCE_WAIT_S=30, PRESENCE_POLL_S=0.05):
                t0 = time.time()
                batch.presence_collect(s)
            check('the wait ended on the exit line', time.time() - t0 < 5, True)
            check('a finished read is not stopped', sleeper.poll(), None)
            check('presence ok from its facts', (s['presence'].get('ok'), s.get('presence_facts')), (True, PRESENCE_FACTS))
        finally:
            sleeper.kill()
            sleeper.wait()


# ------------------------------------------------------------------ one stage process per batch

def test_stage_lock_refuses_a_second_run():
    with tempfile.TemporaryDirectory() as root:
        fresh_state(root)
        held = batch.try_stage_lock('exp-b1')        # a live `run contact` of this batch
        check('first lock taken', held is not None, True)
        try:
            buf = __import__('io').StringIO()
            with contextlib.redirect_stdout(buf):
                rc = batch.run_stage('prepare')
            check('a second run of the batch exits 2', rc, 2)
            check('it says why', 'stage already running' in buf.getvalue(), True)
            check('it never marked the stage', batch.load()['stages'], {})
        finally:
            os.close(held)
        s = batch.load()
        batch.mark(s, 'prepare', 'running', pid=os.getpid())
        check('a running stage records its host', batch.load()['stages']['prepare'].get('host'), batch.host_id())
        fd = batch.try_stage_lock('exp-b1')
        check('the lock is free again once released', fd is not None, True)
        os.close(fd)


# ------------------------------------------------------------------ given-up prompts

def test_given_up_tasks_run_with_what_exists():
    """round.py gave up on prompts (BATCH_GAVE_UP): a kind with every prompt
    given up is skipped, a broken response file is left out of the ingest,
    and anything not given up still fails the stage when its response is missing."""
    with tempfile.TemporaryDirectory() as root:
        s = fresh_state(root)
        hk_dir = 'tools/research/runs/h1'
        pr = lambda kind, n: os.path.join(root, hk_dir, 'prompts', f'{kind}-{n:02d}.md')
        rs_ = lambda kind, n: f'{hk_dir}/responses/{kind}-{n:02d}.json'
        rel_of = lambda p: os.path.relpath(p, root)
        s['writes'] = {'hooks': {'run_id': 'h1', 'identify': [pr('identify', 1), pr('identify', 2)]},
                       'email1': {'run_id': None, 'prompts': []}}
        batch.save(s)
        sim = Sim(root, s)
        batch.sh_code = sim
        with environ(BATCH_GAVE_UP=None):
            try:
                batch.stage_hooks_write(batch.load())
                check('missing identify responses fail without a give-up', 'no raise', 'StageError')
            except batch.StageError:
                pass
        # one given up (it left a broken file), one answered
        write(root, rs_('identify', 1), '{"truncated": ')
        write(root, rs_('identify', 2), '{"batch": 2, "people": []}')
        with environ(BATCH_GAVE_UP=json.dumps([rel_of(pr('identify', 1))])):
            s = batch.load()
            batch.stage_hooks_write(s)
        ing = [x for x in sim.calls if 'ingest identify' in x]
        check('the broken response is left out of the ingest', (len(ing), 'identify-01.json' in ing[0],
                                                               'identify-02.json' in ing[0]), (1, False, True))
        # every identify prompt given up, no files at all: straight to finish
        for n in (1, 2):
            os.remove(os.path.join(root, rs_('identify', n)))
        sim.calls.clear()
        with environ(BATCH_GAVE_UP=json.dumps([rel_of(pr('identify', 1)), rel_of(pr('identify', 2))])):
            s = batch.load()
            batch.stage_hooks_write(s)
            batch.save(s)
        check('all identify given up -> finish, no ingest', (s['next'], s['tasks'], sim.calls), ('finish', [], []))
        check('noted', any('identify' in n for n in s.get('gave_up_notes', [])), True)
        # finish: judge all given up -> skipped, render still runs, the summary says so
        s['writes']['hooks'].pop('skipped')
        s['writes']['hooks']['judge'] = [pr('judge', 1)]
        batch.save(s)
        gave = [rel_of(pr('judge', 1))]
        with environ(BATCH_GAVE_UP=json.dumps(gave)):
            s = batch.load()
            batch.stage_finish(s)
        joined = ' | '.join(sim.calls)
        check('no judge ingest', 'ingest judge' in joined, False)
        check('render still ran', 'review render' in joined, True)
        check('summary names the skips', len(s['summary'].get('gave_up') or []), 2)
        with environ(BATCH_GAVE_UP=None):
            try:
                batch.stage_finish(batch.load())
                check('without the give-up a missing judge response still fails', 'no raise', 'StageError')
            except batch.StageError:
                pass
        # listings: every prompt given up -> no facts, no failure
        with environ(BATCH_GAVE_UP=json.dumps(['tools/research/runs/l1/prompts/listings-01.md'])):
            check('listings all given up -> None', batch.listings_ingest(
                s, 'l1', [os.path.join(root, 'tools/research/runs/l1/prompts/listings-01.md')]), None)


# ------------------------------------------------------------------ email1 / verify1 stage branches
#
# MEDIUM (verifier): every email1/verify1 branch needs its own test so the
# verifier is never skipped (CONTEXT SS8). Spec cases: {email1, identify} ->
# {write, verify1} -> {judge}; email1-only (no identify at all); email1
# given up; verify1 given up; finish's order (judge, stamp, render --vars).

def e1_state(root, prompts=1):
    pr = os.path.join(root, 'tools/research/runs/e1/prompts/email1-01.md')
    os.makedirs(os.path.dirname(pr), exist_ok=True)
    open(pr, 'w').close()
    return {'run_id': 'e1', 'prompts': [pr] if prompts else [], 'verify': [], 'ingested': False,
           'verified': False, 'skipped': None}


def test_email1_given_up_is_a_note_not_a_failure():
    with tempfile.TemporaryDirectory() as root:
        s = fresh_state(root)
        pr = os.path.join(root, 'tools/research/runs/e1/prompts/email1-01.md')
        s['writes'] = {'hooks': {'run_id': None, 'identify': []}, 'email1': e1_state(root)}
        batch.save(s)
        sim = Sim(root, s)
        batch.sh_code = sim
        with environ(BATCH_GAVE_UP=None):
            try:
                batch.stage_hooks_write(batch.load())
                check('missing email1 response fails without a give-up', 'no raise', 'StageError')
            except batch.StageError:
                pass
        with environ(BATCH_GAVE_UP=json.dumps([os.path.relpath(pr, root)])):
            s = batch.load()
            batch.stage_hooks_write(s)
            batch.save(s)
        check('no identify and email1 given up -> finish, nothing to verify',
              (s['next'], s['tasks']), ('finish', []))
        check('email1 marked skipped, never ingested', (s['writes']['email1']['skipped'], s['writes']['email1']['ingested']),
              ('every email1 prompt given up', False))
        check('noted for the summary', any('email1' in n for n in s.get('gave_up_notes', [])), True)
        check('email1 ingest never ran', any('email1 ingest' in x for x in sim.calls), False)


def test_verify1_given_up_is_a_note_not_a_failure():
    with tempfile.TemporaryDirectory() as root:
        s = fresh_state(root)
        e1 = e1_state(root)
        pv = os.path.join(root, 'tools/research/runs/e1/prompts/verify1-01.md')
        os.makedirs(os.path.dirname(pv), exist_ok=True)
        open(pv, 'w').close()
        e1['verify'] = [pv]
        s['writes'] = {'hooks': {'run_id': None, 'identify': [], 'write': []}, 'email1': e1}
        batch.save(s)
        sim = Sim(root, s)
        batch.sh_code = sim
        with environ(BATCH_GAVE_UP=None):
            try:
                batch.stage_hooks_judge(batch.load())
                check('missing verify1 response fails without a give-up', 'no raise', 'StageError')
            except batch.StageError:
                pass
        with environ(BATCH_GAVE_UP=json.dumps([os.path.relpath(pv, root)])):
            s = batch.load()
            batch.stage_hooks_judge(s)
            batch.save(s)
        check('next is always finish after hooks-judge', s['next'], 'finish')
        check('verified stays False, never ingested', s['writes']['email1']['verified'], False)
        check('noted for the summary', any('verify1' in n for n in s.get('gave_up_notes', [])), True)
        check('verify-ingest never ran', any('verify-ingest' in x for x in sim.calls), False)


def test_email1_only_no_identify_still_reaches_hooks_judge():
    """Spec case: email1 alone can reach hooks-judge (no identify prompts at
    all this batch); only the verify1 task comes back, never a write task."""
    with tempfile.TemporaryDirectory() as root:
        s = fresh_state(root)
        s['writes'] = {'hooks': {'run_id': None, 'identify': []}, 'email1': e1_state(root)}
        batch.save(s)
        sim = Sim(root, s)
        batch.sh_code = sim
        pr = s['writes']['email1']['prompts'][0]
        write(root, 'tools/research/runs/e1/responses/email1-01.json', '{"prompt_n": 1, "people": []}')
        s = batch.load()
        batch.stage_hooks_write(s)
        batch.save(s)
        check('email1-only: one verify1 task, no write task', [t['kind'] for t in s['tasks']], ['verify1'])
        check('next is hooks-judge, not finish', s['next'], 'hooks-judge')
        check('email1 ingest ran, write/identify never did',
              (any('email1 ingest' in x for x in sim.calls), any('ingest identify' in x for x in sim.calls)),
              (True, False))


def test_email1_and_identify_together_then_judge_and_verify_ingest():
    """Spec case: {email1, identify} -> {write, verify1} -> {judge}. Both
    kinds run side by side in stage_hooks_write, then stage_hooks_judge
    ingests write's judge responses AND email1's verify1 responses."""
    with tempfile.TemporaryDirectory() as root:
        s = fresh_state(root)
        pid_ = os.path.join(root, 'tools/research/runs/h1/prompts/identify-01.md')
        os.makedirs(os.path.dirname(pid_), exist_ok=True)
        open(pid_, 'w').close()
        s['writes'] = {'hooks': {'run_id': 'h1', 'identify': [pid_]}, 'email1': e1_state(root)}
        batch.save(s)
        sim = Sim(root, s)
        batch.sh_code = sim
        write(root, 'tools/research/runs/h1/responses/identify-01.json', '{}')
        write(root, 'tools/research/runs/e1/responses/email1-01.json', '{"prompt_n": 1, "people": []}')
        s = batch.load()
        batch.stage_hooks_write(s)
        batch.save(s)
        check('both tasks come back', sorted(t['kind'] for t in s['tasks']), ['verify1', 'write'])
        check('next is hooks-judge', s['next'], 'hooks-judge')
        write_prompt = s['writes']['hooks']['write'][0]
        verify_prompt = s['writes']['email1']['verify'][0]
        write(root, 'tools/research/runs/h1/responses/write-01.json', '{}')
        write(root, 'tools/research/runs/e1/responses/verify1-01.json', '{"stage": "verify1", "people": []}')
        s = batch.load()
        batch.stage_hooks_judge(s)
        batch.save(s)
        check('judge task comes back (write -> judge)', [t['kind'] for t in s['tasks']], ['judge'])
        check('next is finish', s['next'], 'finish')
        check('verify1 ingested, no further task', s['writes']['email1']['verified'], True)
        check('both ingests ran', (any('ingest write' in x for x in sim.calls),
                                   any('verify-ingest' in x for x in sim.calls)), (True, True))


def test_finish_order_judge_then_stamp_then_render_with_vars_when_verified_exists():
    with tempfile.TemporaryDirectory() as root:
        s = fresh_state(root)
        pj = os.path.join(root, 'tools/research/runs/h1/prompts/judge-01.md')
        os.makedirs(os.path.dirname(pj), exist_ok=True)
        open(pj, 'w').close()
        e1 = e1_state(root)
        e1['ingested'] = True
        s['writes'] = {'hooks': {'run_id': 'h1', 'identify': [pj], 'write': [pj], 'judge': [pj]}, 'email1': e1}
        batch.save(s)
        sim = Sim(root, s)
        batch.sh_code = sim
        write(root, 'tools/research/runs/h1/responses/judge-01.json', '{}')
        # no verified file on disk yet: render must carry no --vars
        s = batch.load()
        batch.stage_finish(s)
        render_cmd = next(x for x in sim.calls if 'review render' in x)
        check('no verified file yet: render has no --vars', '--vars' in render_cmd, False)
        j, st, rv = (next(i for i, x in enumerate(sim.calls) if n in x)
                    for n in ('ingest judge', 'tools.research stamp', 'review render'))
        check('order is judge, then stamp, then render', j < st < rv, True)
        # now with a verified file on disk: a fresh finish carries --vars
        verified = f"tools/research/runs/{e1['run_id']}-email1-verified.json"
        write(root, verified, '{"run_id": "e1", "people": {}}')
        s2 = fresh_state(root, batch='b2')
        s2['writes'] = {'hooks': {'run_id': None, 'identify': []}, 'email1': dict(e1)}
        batch.save(s2)
        sim2 = Sim(root, s2)
        batch.sh_code = sim2
        batch.stage_finish(batch.load())
        render_cmd2 = next(x for x in sim2.calls if 'review render' in x)
        has_ = lambda needle: needle in render_cmd2
        check('a verified file on disk: render carries --vars pointing at it',
              (has_('--vars'), has_(verified)), (True, True))


# ------------------------------------------------------------------ LinkedIn queue

def test_linkedin_queue_runs_once():
    with tempfile.TemporaryDirectory() as root:
        s = fresh_state(root, linkedin=True)
        s['writes'] = {'hooks': {'run_id': '2026-10-13-exp-b1-hooks', 'identify': [], 'judge': []},
                       'openers': {'run_id': None, 'prompts': []}}
        write(root, 'tools/research/runs/2026-10-13-exp-b1-hooks/state.json')
        batch.save(s)
        sim = Sim(root, s, queue_fail_once=True)
        batch.sh_code = sim
        try:
            batch.stage_finish(batch.load())
            check('a failed queue fails finish', 'no raise', 'StageError')
        except batch.StageError:
            pass
        check('not marked queued after a failure', batch.load().get('linkedin_queued'), None)
        for _ in range(2):
            s = batch.load()
            batch.stage_finish(s)
            batch.save(s)
        runs = [x for x in sim.calls if 'linkedin_approve_queue.py' in x]
        check('queue ran twice in all (the failure + one success), never after', len(runs), 2)
        check('queue command', runs[-1].endswith('linkedin_approve_queue.py 2026-10-06 exp-b1 --apply'), True)
        first = lambda needle: next(i for i, x in enumerate(sim.calls) if needle in x)
        check('render ran before the queue', first('review render') < first('linkedin_approve_queue'), True)
        check('queue tail in the summary', 'approved and queued' in (s['summary'].get('linkedin_queue') or ''), True)
    with tempfile.TemporaryDirectory() as root:
        s = fresh_state(root)                  # no --linkedin: never queued
        s['writes'] = {'hooks': {'run_id': 'h', 'identify': [], 'judge': []}, 'openers': {}}
        write(root, 'tools/research/runs/2026-10-13-exp-b1-hooks/state.json')
        sim = Sim(root, s)
        batch.sh_code = sim
        batch.stage_finish(s)
        check('no queue without --linkedin', any('linkedin_approve_queue' in x for x in sim.calls), False)


# ------------------------------------------------------------------ Batches tab sync points

def recorder(ev):
    """checkpoint + log_sync stand-ins: each commit notes what the state file
    on disk says at that moment (what a laptop that pulls would see)."""
    def cp(s, msg):
        disk = batch.load()
        st = disk['stages'].get(disk.get('current') or '', {})
        ev.append(('commit', msg, disk.get('current'), st.get('status'), disk['contact'].get('round_started')))
        return 'committed (stub)'
    return dict(checkpoint=cp, log_sync=lambda s, min_s=batch.LOG_SYNC_MIN_S: ev.append(
        ('sync',) if min_s == batch.LOG_SYNC_MIN_S else ('sync', min_s)))


def test_sync_points_commit_then_sync():
    """Every stage start and end, every email round start and the freeze:
    the state is committed first, then the Batches tab is synced."""
    with tempfile.TemporaryDirectory() as root:
        fresh_state(root)
        ev = []

        def ok(s):
            s['next'] = 'contact'

        def boom(s):
            raise batch.StageError('scripted')
        with patched(sync_point=REAL_SYNC_POINT, **recorder(ev)):
            for runner, rc_want in ((boom, 1), (ok, 0)):
                old = batch.RUNNERS['prepare']
                batch.RUNNERS['prepare'] = runner
                try:
                    with contextlib.redirect_stdout(__import__('io').StringIO()):
                        rc = batch.run_stage('prepare')
                finally:
                    batch.RUNNERS['prepare'] = old
                check(f'{runner.__name__}: exit', rc, rc_want)
        check('start, failure, start again, done: each committed (state already saying so), then synced', ev,
              [('commit', 'prepare started', 'prepare', 'running', None), ('sync',),
               ('commit', 'prepare FAILED', 'prepare', 'failed', None), ('sync',),
               ('commit', 'prepare started', 'prepare', 'running', None), ('sync',),
               ('commit', 'prepare done', 'prepare', 'done', None), ('sync',)])
    with tempfile.TemporaryDirectory() as root:
        s = fresh_state(root)
        sim = Sim(root, s)
        ev = []
        with patched(sync_point=REAL_SYNC_POINT, **recorder(ev)):
            s = run_contact(sim)
        commits = [e for e in ev if e[0] == 'commit']
        rounds = [e for e in commits if e[1].startswith('email round')]
        check('one commit per email round, at its start', [e[1] for e in rounds],
              [f'email round {k} started' for k in range(1, len(rounds) + 1)])
        check('the committed state names the round that starts', [e[4] for e in rounds],
              list(range(1, len(rounds) + 1)))
        check('every round recorded', len(rounds), len(s['contact']['by_round']))
        check('the freeze committed too', [e[1] for e in commits if 'frozen' in e[1]], ['final plan frozen'])
        check('each commit followed by its sync', all(ev[i + 1] == ('sync',) for i, e in enumerate(ev)
                                                       if e[0] == 'commit'), True)
        before = [i for i, x in enumerate(sim.calls) if ' tools.finder contact ' in f' {x} ']
        check('rounds ran after their sync points', len(before), len(rounds))
        check('round_started_at stamped', bool(s['contact'].get('round_started_at')), True)


def test_wait_dead_process_commits_then_syncs():
    """batch.py wait finds the stage process gone: the stage is marked failed,
    committed (the state already saying failed), then synced at once (min 0),
    so the sheet shows Failed, never Stalled 3 h later."""
    with tempfile.TemporaryDirectory() as root:
        s = fresh_state(root)
        s['stages']['contact'] = {'status': 'running', 'pid': 2 ** 22 + 12345, 'started': batch.now()}
        s['current'] = 'contact'
        batch.save(s)
        ev = []
        args = type('A', (), {'max_seconds': 5})
        with patched(sync_point=REAL_SYNC_POINT, alive=lambda pid: False, **recorder(ev)):
            with contextlib.redirect_stdout(__import__('io').StringIO()) as out:
                rc = batch.cmd_wait(args)
        check('dead pid: wait exits 1', rc, 1)
        check('dead pid: committed as failed, then synced unthrottled', ev,
              [('commit', 'contact FAILED (process gone)', 'contact', 'failed', None), ('sync', 0)])
        check('the error is on disk', 'process is gone' in (batch.load()['stages']['contact'].get('error') or ''),
              True)
        check('status printed after the sync point', 'stage contact: failed' in out.getvalue(), True)
        ev.clear()
        with patched(sync_point=REAL_SYNC_POINT, **recorder(ev)):
            with contextlib.redirect_stdout(__import__('io').StringIO()):
                rc = batch.cmd_wait(args)
        check('already failed: exit 1, no second commit or sync', (rc, ev), (1, []))


def test_log_sync_runs_in_the_background():
    with tempfile.TemporaryDirectory() as root:
        s = fresh_state(root)
        batch.log_sync(s)
        log = open(batch.log_path(s)).read()
        check('no batch_log.py: one line, no failure', 'batch_log.py not found' in log, True)
        out = os.path.join(root, 'synced.txt')
        write(root, f'{batch.W}/batch_log.py',
              f'import sys, time\ntime.sleep(0.3)\nopen({out!r}, "w").write(" ".join(sys.argv[1:]))\n'
              'print("batch_log: Batches 9 rows written")\nsys.exit(1)\n')
        t0 = time.time()
        batch.log_sync(s)
        check('never waits for the sync', time.time() - t0 < 0.3, True)
        check('the sync started', wait_for(out, 15), True)
        time.sleep(0.3)
        check('one call, throttled 120 s', open(out).read(), 'sync --apply --quiet --min-interval-s 120')
        lines = [x for x in open(batch.log_path(s)).read().splitlines() if x.strip()]
        check('its output in the batch log', lines[-1], 'batch_log: Batches 9 rows written')
        check('no [exit N] line: a failed sync never reads as a failed stage',
              any(x.startswith('[exit') for x in lines), False)
        os.remove(out)
        batch.log_sync(s, 0)
        check('min 0: the unthrottled call', (wait_for(out, 15), time.sleep(0.3), open(out).read())[2],
              'sync --apply --quiet --min-interval-s 0')


# ------------------------------------------------------------------ sheet source

def test_sheet_source():
    with tempfile.TemporaryDirectory() as root, environ(HOME=root, GSHEETS_BIN=None, GSHEETS_REFRESH_TOKEN='fake'):
        s = fresh_state(root)
        oauth = os.path.join(root, batch.X, 'gsheets_oauth.py')
        check('env picks the oauth helper', batch.env().get('GSHEETS_BIN'), oauth)
        s['sheet_snapshot'] = 'tools/planner/runs/snap.json'
        write(root, s['sheet_snapshot'])
        probe = [sys.executable, '-c', 'import os; print(os.environ["GSHEETS_BIN"])']
        check('no oauth file yet -> the snapshot', REAL_SH_CODE(s, probe)[1].strip().endswith('gsheets_replay.py'), True)
        check('status says snapshot', batch.sheet_status(batch.env(), s['sheet_snapshot']),
              (f"snapshot {s['sheet_snapshot']}", True))
        write(root, os.path.relpath(oauth, root), '#!/bin/sh\n[ "$1" = get ] && echo "[]"\n')
        os.chmod(oauth, 0o755)
        check('the real sheet beats the snapshot', REAL_SH_CODE(s, probe)[1].strip(), oauth)
        check('oauth probe ok', batch.sheet_status(batch.env(), s['sheet_snapshot']), ('oauth helper (read probe ok)', True))
        token = 'ya29.' + 'x' * 40
        write(root, os.path.relpath(oauth, root), f'#!/bin/sh\necho "invalid_grant {token}" >&2\nexit 3\n')
        where, ok = batch.sheet_status(batch.env(), None)
        check('oauth probe failure is not ok', ok, False)
        check('failure names the exit, never the token', ('exit 3' in where, token in where), (True, False))
        with environ(GSHEETS_REFRESH_TOKEN=None):
            os.remove(oauth)
            check('no source at all', batch.sheet_status(batch.env(), None)[1], False)
        with environ(GSHEETS_BIN=os.path.join(root, 'mine')):
            write(root, 'mine')
            check('an explicit GSHEETS_BIN wins', batch.env().get('GSHEETS_BIN'), os.path.join(root, 'mine'))


# ------------------------------------------------------------------ check (preflight)

def test_apify_concurrency_field():
    """10-15 parity audit: the check read maxConcurrentActorRuns, a field the
    limits answer never has, and passed every token (cursor-oct14a log:
    'concurrent runs limit none', then 'check: OK')."""
    check('the real field', batch.apify_concurrency({'maxConcurrentActorJobs': 128}), 128)
    check('the old name still read', batch.apify_concurrency({'maxConcurrentActorRuns': 50}), 50)
    check('the real field wins', batch.apify_concurrency({'maxConcurrentActorJobs': 5, 'maxConcurrentActorRuns': 99}), 5)
    check('neither field: None', batch.apify_concurrency({'maxMonthlyUsageUsd': 100}), None)
    check('not a number: None', batch.apify_concurrency({'maxConcurrentActorJobs': '128'}), None)
    check('128 is ready', batch.apify_check({'maxConcurrentActorJobs': 128}), ('apify: concurrent runs limit 128', True))
    check('the floor is 40', (batch.apify_check({'maxConcurrentActorJobs': 40})[1],
                              batch.apify_check({'maxConcurrentActorJobs': 39})[1]), (True, False))
    check('a limit-5 token (10-13) is not ready', batch.apify_check({'maxConcurrentActorRuns': 5})[1], False)
    line, ok = batch.apify_check({})
    check('no limit in the answer is NOT ready', (ok, 'maxConcurrentActorJobs' in line), (False, True))
    check('None limits is NOT ready', batch.apify_check(None)[1], False)


DEMAND_TAB = [['', 'Oct 14', '', 'Oct 15', '', 'Oct 16', ''], ['', 'P', 'E', 'P', 'E', 'P', 'E'],
              ['Podcast', '5', '0', '', '', '3', ''], ['Mentorship', '5', '0', '', '', '0', ''],
              ['Sales', '10', '7', '', '', '12', ''], ['Content advice', '10', '0', '', '', '', ''],
              ['Total', '30', '7'], [], ['LinkedIn'], ['Podcast LinkedIn', '4', '0', '', '', '', ''],
              ['Sales LinkedIn', '6', '0', '', '', '0', '']]


def demand_sheet():
    sheet_mod = batch.code_import('tools.planner.sheet')
    return sheet_mod.FixtureSheet({sheet_mod.DEMAND_RANGE_FMT.format(tab='Oct 2026'): DEMAND_TAB})


def test_demand_check():
    """Runbook 'Before the round' 3: the plan day needs P for email, and for
    LinkedIn when the round has a LinkedIn batch; a blank or 0 P is
    demand:no_demand (no P)."""
    lines, miss, rec = batch.demand_check(demand_sheet(), '2026-10-14', True)
    check('a day with both: nothing missing', miss, [])
    check('P read by lane', rec['planned'], {'Email': {'Podcast': 5, 'Mentorship': 5, 'Sales': 10, 'Content advice': 10},
                                              'LinkedIn': {'Podcast LinkedIn': 4, 'Sales LinkedIn': 6}})
    check('lines name both channels', [ln.split(':')[0] for ln in lines],
          ['plan day 2026-10-14, Email', 'plan day 2026-10-14, LinkedIn'])
    lines, miss, rec = batch.demand_check(demand_sheet(), '2026-10-15', True)
    check('an empty column: both missing', miss, ['Email', 'LinkedIn'])
    check('the refusal says ask Luka, never guess', any('ask Luka which date' in ln and 'never guess' in ln
                                                       for ln in lines), True)
    lines, miss, rec = batch.demand_check(demand_sheet(), '2026-10-16', True)
    check('email P but LinkedIn only 0 or blank: LinkedIn missing', miss, ['LinkedIn'])
    check('a 0 P is no P', rec['planned']['Email'], {'Podcast': 3, 'Sales': 12})
    check('no LinkedIn batch: LinkedIn not required', batch.demand_check(demand_sheet(), '2026-10-16', False)[1], [])
    lines, miss, rec = batch.demand_check(demand_sheet(), '2026-10-20', False)
    check('no column for the day at all', (miss, rec['no_day_column']), (['Email'], True))


def test_engine_verdict():
    """The facade's GET /campaigns: live flags and each seat's governor
    verdict. dryRun is on no facade route: reported, never guessed."""
    def camp(cid, seat, live=True, can=True, reason=None):
        return {'campaignId': cid, 'seatId': seat, 'live': live,
                'seatCapacity': {'seatId': seat, 'canPace': can, 'reason': reason}}
    ok = {'campaigns': [camp('li-1', 'luka'), camp('li-2', 'mahan'), camp('li-3', 'filip', live=False, can=False,
                                                                          reason='govern:seat_halted')]}
    lines, problems, rec = batch.engine_verdict(ok)
    check('live campaigns on sending seats: ready', problems, [])
    check('a halted seat with no live campaign is no problem', rec['seats_sending'], ['luka', 'mahan'])
    check('dryRun said to be unreadable here', ('dryRun is not readable' in lines[1], rec['dry_run']),
          (True, 'not readable from the facade'))
    glob_off = {'campaigns': [camp('li-1', 'luka', can=False, reason='govern:kill_switch_global'),
                              camp('li-2', 'mahan', can=False, reason='govern:kill_switch_global')]}
    check('the global kill switch: not ready, said once', batch.engine_verdict(glob_off)[1],
          ['the global kill switch is on: every seat is paused'])
    seat_off = {'campaigns': [camp('li-1', 'luka'), camp('li-2', 'mahan', can=False, reason='govern:kill_switch_seat')]}
    check('a paused seat behind a live campaign: not ready', batch.engine_verdict(seat_off)[1],
          ['seat mahan behind a live campaign cannot send (govern:kill_switch_seat)'])
    check('no live campaign: not ready', batch.engine_verdict({'campaigns': [camp('li-1', 'luka', live=False)]})[1],
          ['no LinkedIn campaign is live'])


def test_vendor_health():
    """The daily review's red flags, run by check: a paid vendor taking calls
    and finding nothing, and a balance under its floor, lead; a vendor whose
    key is no batch secret (InboxKit) is left out, not flagged."""
    with tempfile.TemporaryDirectory() as root:
        batch.ROOT = root
        now_ = batch.datetime(2026, 10, 15, 12, 0, tzinfo=batch.timezone.utc)
        write(root, 'context/history/review-watchlist.json', json.dumps({'balance_floors': {'anymailfinder': 500}}))
        rows = [{'record_id': f'p{i}', 'outcome': 'not_found',
                 'vendor_calls': [{'vendor': 'prospeo', 'http_status': 200, 'verdict': 'not_found'}]} for i in range(5)]
        write(root, 'tools/finder/runs/2026-10-15-x-b1-c1-contact.json', json.dumps(
            {'started': '2026-10-15T10:00:00Z', 'cost': {'total_usd': 0.1, 'by_kind': {'prospeo_find': 0.1}},
             'report': {'rows': rows}}))
        answers = {'credits': (200, {'credits': 900}), 'account-information': (200, {'response': {'remaining_credits': 400}}),
                   'v5.1/account': (200, {'credits_left': 50}), 'account/info': (200, {'credits': 300}),
                   'users/me/limits': (200, {'data': {'limits': {'maxMonthlyUsageUsd': 100},
                                                      'current': {'monthlyUsageUsd': 10}}}),
                   'api/v1/credits': (200, {'data': {'total_credits': 20, 'total_usage': 5}}),
                   'acts/': (200, {'data': {'id': 'vulnv'}}), 'actor-runs': (200, {'data': {'items': []}})}
        seen = []

        def http(method, url, headers, body=None, timeout=20):
            seen.append(url)
            key = next(k for k in answers if k in url)
            status, parsed = answers[key]
            return status, parsed, None
        e = {k: 'x' for k in batch.REQUIRED_ENV}
        vh = batch.vendor_health(e, http=http, now_=now_)
        check('zero finds flagged', any('Prospeo: 5 calls and 0 finds in the last 24h' in f for f in vh['flags']), True)
        check('a balance under its floor flagged', any(f.startswith('Anymailfinder: balance') and 'under the 500 floor' in f
                                                       for f in vh['flags']), True)
        check('InboxKit never read without its key', any('inboxkit' in u for u in seen), False)
        check('InboxKit left out, not flagged', (any('InboxKit' in f for f in vh['flags']),
                                                any('InboxKit' in n for n in vh['notes'])), (False, True))
        check('the vendor table is the daily review\'s', (vh['table'][0], 'Prospeo' in '\n'.join(vh['table'])),
              ('```', True))


def test_check_writes_the_preflight():
    """cmd_check end to end with every network call faked: a day with no P
    is NOT READY and named, the Apify field is the real one, and --out holds
    the vendor health round_report puts at the top."""
    import argparse
    import urllib.request

    class Answer:
        def __init__(self, body):
            self.body = json.dumps(body).encode()

        def read(self):
            return self.body

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False
    calls = []

    def urlopen(req, timeout=30):
        calls.append(req.full_url)
        if 'apify' in req.full_url:
            return Answer({'data': {'limits': {'maxConcurrentActorJobs': 128}}})
        return Answer({'results': []})
    envs = dict({k: 'x' for k in batch.REQUIRED_ENV}, SENDING_PROVIDER='smartlead', ENGINE_URL='u',
                ENGINE_FACADE_KEY='k', GSHEETS_BIN=None, GSHEETS_REFRESH_TOKEN=None)
    with tempfile.TemporaryDirectory() as root, environ(HOME=root, **envs):
        batch.ROOT = root
        reader = demand_sheet()
        vh = {'flags': ['Prospeo: 5 calls and 0 finds in the last 24h'], 'table': ['```', 'x', '```'], 'notes': []}
        real_open = urllib.request.urlopen
        try:
            urllib.request.urlopen = urlopen
            with patched(sheet_status=lambda e, snap: ('fixture', True), sheet_reader=lambda e, snap: reader,
                         vendor_health=lambda e: vh, spend_check=lambda e: dict(GUARD_OK),
                         outreach_copy_check=FRESH_OC,
                         engine_check=lambda e: batch.engine_verdict({'campaigns': [
                             {'seatId': 'luka', 'live': True, 'seatCapacity': {'canPace': True}}]})):
                for day, want in (('2026-10-14', 0), ('2026-10-15', 1)):
                    out = os.path.join(root, f'pre-{day}.json')
                    buf = io.StringIO()
                    with contextlib.redirect_stdout(buf):
                        rc = batch.cmd_check(argparse.Namespace(sheet_snapshot=None, linkedin=True, plan_today=day,
                                                                out=out))
                    text = buf.getvalue()
                    check(f'{day}: exit', rc, want)
                    rec = json.load(open(out))
                    check(f'{day}: preflight vendor health', rec['vendor_health']['flags'], vh['flags'])
                    check(f'{day}: apify read the real field', 'apify: concurrent runs limit 128' in text, True)
                    check(f'{day}: red flag printed', 'RED FLAG Prospeo' in text, True)
                    if want:
                        check('no P: NOT READY names the plan day', ('plan_today' in rec['bad'],
                                                                     'NOT READY (plan_today)' in text), (True, True))
                        check('no P: which channels', rec['demand']['missing'], ['Email', 'LinkedIn'])
                    else:
                        check('a day with P is ready', (rec['ready'], rec['linkedin_engine']['problems']), (True, []))
        finally:
            urllib.request.urlopen = real_open


GUARD_OK = {'ok': True, 'apify_left_usd': 36.36, 'findymail_has_capacity': True, 'refuse': [], 'warn': []}


def FRESH_OC(e, reader):
    """A stand-in `outreach_copy_check` for tests that are about something
    else: FRESH, no Live hiring hook, so it never adds its own 'bad'."""
    return 'outreach copy: FRESH oc-test (exported 2026-10-26T00:00:00Z)', \
        {'status': 'fresh', 'version': 'oc-test', 'live_hooks': []}, 0


def test_check_runs_the_spend_guard():
    """C1 in batch.py check: a refuse (Apify under $10 left) is NOT READY with
    the reason on the NOT READY line and in --out; a warn (Findymail with no
    capacity) is printed in the vendor block, kept as a vendor-health note,
    and the batch stays ready; a guard that cannot run is a warn. The guard
    gets this machine's secrets (batch.env())."""
    import argparse
    import urllib.request

    class Answer:
        def __init__(self, body):
            self.body = json.dumps(body).encode()

        def read(self):
            return self.body

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    def urlopen(req, timeout=30):
        if 'apify' in req.full_url:
            return Answer({'data': {'limits': {'maxConcurrentActorJobs': 128}}})
        return Answer({'results': []})

    def broken(e):
        raise ImportError('no module named tools.finder.spend_guard')
    refuse = ("Apify has $9.00 left of this cycle's cap (under $10, resets 2026-11-05): raise the cap at "
              "console.apify.com or wait for the reset")
    warn = 'Findymail has no capacity (balance -8822, has_capacity false): the waterfall skips it'
    cases = (
        ('refuse', lambda e: dict(GUARD_OK, ok=False, apify_left_usd=9.0, refuse=[refuse]), 1),
        ('warn', lambda e: dict(GUARD_OK, findymail_has_capacity=False, warn=[warn]), 0),
        ('ok', lambda e: dict(GUARD_OK), 0),
    )
    envs = dict({k: 'x' for k in batch.REQUIRED_ENV}, SENDING_PROVIDER='smartlead', GSHEETS_BIN=None,
                GSHEETS_REFRESH_TOKEN=None)
    with tempfile.TemporaryDirectory() as root, environ(HOME=root, **envs):
        batch.ROOT = root
        vh = {'flags': [], 'table': ['```', 'x', '```'], 'notes': ['InboxKit: no key on this machine']}
        real_open, seen = urllib.request.urlopen, []
        try:
            urllib.request.urlopen = urlopen
            for name, guard, want in cases + (('broken', broken, 0),):
                def spend(e, guard=guard):
                    seen.append(e.get('APIFY_TOKEN'))
                    return guard(e)
                with patched(sheet_status=lambda e, snap: ('fixture', True), vendor_health=lambda e: dict(vh),
                             spend_check=spend if name != 'broken' else batch.spend_check,
                             outreach_copy_check=FRESH_OC,
                             code_import=batch.code_import if name != 'broken' else broken):
                    out = os.path.join(root, f'pre-{name}.json')
                    buf = io.StringIO()
                    with contextlib.redirect_stdout(buf):
                        rc = batch.cmd_check(argparse.Namespace(sheet_snapshot=None, linkedin=False, plan_today=None,
                                                                out=out))
                    text, rec = buf.getvalue(), json.load(open(out))
                    last = text.strip().splitlines()[-1]
                    check(f'{name}: exit', rc, want)
                    if name == 'refuse':
                        check('refuse: NOT READY with the reason', last, f'check: NOT READY (spend guard: {refuse})')
                        check('refuse: printed in the vendor block', f'  SPEND GUARD REFUSES: {refuse}' in text, True)
                        check('refuse: --out says why', (rec['ready'], rec['bad'], rec['spend_guard']['apify_left_usd']),
                              (False, [f'spend guard: {refuse}'], 9.0))
                    elif name == 'warn':
                        check('warn: still ready', (last, rec['ready']), ('check: OK', True))
                        lines = text.splitlines()
                        check('warn: printed in the vendor block, right after its header',
                              lines[[i for i, x in enumerate(lines) if x.startswith('vendor health:')][0] + 1],
                              f'  spend guard warns: {warn}')
                        check('warn: a vendor-health note for the round report',
                              rec['vendor_health']['notes'], ['InboxKit: no key on this machine', f'Spend guard: {warn}'])
                    elif name == 'ok':
                        check('ok: one line with what Apify has left', '  spend guard: ok (Apify $36.36 left this cycle)'
                              in text, True)
                        check('ok: no notes added', rec['vendor_health']['notes'], vh['notes'])
                    else:
                        check('a guard that cannot run: a warn, never NOT READY',
                              (last, rec['spend_guard']['ok'], rec['spend_guard']['warn'][0].startswith(
                                  'spend guard not run (ImportError')), ('check: OK', True, True))
            check("the guard read this machine's secrets", seen, ['x', 'x', 'x'])
        finally:
            urllib.request.urlopen = real_open


def test_check_outreach_copy_and_treg():
    """ORC-CUR's own addition to `check`: `outreach_copy_check` runs, its
    first line prints, a non-fresh result fails closed ('outreach copy' in
    bad, NOT READY), and TREG_TOKEN is required only once a Live hook has
    signal hiring (H2), never when H2 isn't Live, and never a stop by
    itself when the token is present."""
    import argparse
    import urllib.request

    class Answer:
        def read(self):
            return b'{"results": []}'

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False
    vh = {'flags': [], 'table': ['```', 'x', '```'], 'notes': []}
    envs = dict({k: 'x' for k in batch.REQUIRED_ENV}, SENDING_PROVIDER='smartlead', GSHEETS_BIN=None,
                GSHEETS_REFRESH_TOKEN=None, TREG_TOKEN=None)
    cases = (
        ('stale, H2 not Live', lambda e, r: ('outreach copy: STALE oc-1 (sheet fingerprint differs)',
                                             {'status': 'stale', 'live_hooks': []}, 2),
         None, True, 'treg: not needed (H2 not Live)'),
        ('fresh, H2 Live, no token', FRESH_OC_HIRING, None, True, 'treg: TREG_TOKEN MISSING (H2 is Live)'),
        ('fresh, H2 Live, token set', FRESH_OC_HIRING, 'tok', False, 'treg: ok (H2 is Live)'),
        ('fresh, H2 not Live', FRESH_OC, None, False, 'treg: not needed (H2 not Live)'),
        ('crash, no live_hooks at all: H2 unknown, never "not Live"',
         lambda e, r: (_ for _ in ()).throw(RuntimeError('boom')),
         None, True, 'treg: not checked (outreach copy unreadable, H2 status unknown)'),
    )
    with tempfile.TemporaryDirectory() as root, environ(HOME=root, **envs):
        batch.ROOT = root
        real_open = urllib.request.urlopen
        try:
            urllib.request.urlopen = lambda req, timeout=30: Answer()
            for name, oc_fn, treg_tok, want_bad, want_line in cases:
                with environ(TREG_TOKEN=treg_tok), patched(
                        sheet_status=lambda e, snap: ('fixture', True), vendor_health=lambda e: dict(vh),
                        spend_check=lambda e: dict(GUARD_OK), outreach_copy_check=oc_fn):
                    out = os.path.join(root, 'pre-oc.json')
                    buf = io.StringIO()
                    with contextlib.redirect_stdout(buf):
                        rc = batch.cmd_check(argparse.Namespace(sheet_snapshot=None, linkedin=False,
                                                                plan_today=None, out=out))
                    text, rec = buf.getvalue(), json.load(open(out))
                    check(f'{name}: treg line', want_line in text, True)
                    check(f'{name}: bad has outreach copy or TREG only as expected',
                          'outreach copy' in rec['bad'] or 'TREG_TOKEN' in rec['bad'], want_bad)
                    if want_bad:
                        check(f'{name}: rc non-zero', rc != 0, True)
        finally:
            urllib.request.urlopen = real_open


def test_sheet_reader_sheet_id_and_check_uses_outreach_copy_sheet():
    """HIGH-3 fix: `SheetReader` reads whatever sheet_id it was given, never
    always the planner's, and `cmd_check` hands `outreach_copy_check` a
    reader pointed at `outreach_copy.SHEET_ID`, not the planner sheet
    `demand_check` reads."""
    seen = []

    def fake_run(cmd, **kw):
        seen.append(cmd)
        class P:
            returncode, stdout, stderr = 0, '[]', ''
        return P()
    with patched(subprocess=type('M', (), {'run': staticmethod(fake_run)})):
        r1 = batch.SheetReader('gsheets', {})
        r1.get('A1')
        r2 = batch.SheetReader('gsheets', {}, sheet_id='oc-sheet-123')
        r2.get('A1')
    check('default reader uses the planner sheet id', seen[0][2], batch.sheet_ids()[0])
    check('reader with sheet_id uses that id instead', seen[1][2], 'oc-sheet-123')

    import argparse
    import urllib.request
    captured = {}
    real_sheet_reader = batch.sheet_reader

    def spy_sheet_reader(e, snap, sheet_id=None):
        r = real_sheet_reader(e, snap, sheet_id=sheet_id)
        captured[sheet_id or 'planner'] = r
        return r
    vh = {'flags': [], 'table': ['```', 'x', '```'], 'notes': []}
    envs = dict({k: 'x' for k in batch.REQUIRED_ENV}, SENDING_PROVIDER='smartlead',
                GSHEETS_BIN=os.path.abspath(__file__), GSHEETS_REFRESH_TOKEN='x', TREG_TOKEN=None)
    with tempfile.TemporaryDirectory() as root, environ(HOME=root, **envs):
        batch.ROOT = root

        class Answer:
            def read(self):
                return b'{"results": []}'

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False
        real_open, real_urlopen = urllib.request.urlopen, None
        try:
            urllib.request.urlopen = lambda req, timeout=30: Answer()
            with patched(sheet_status=lambda e, snap: ('fixture', True), vendor_health=lambda e: dict(vh),
                         spend_check=lambda e: dict(GUARD_OK), outreach_copy_check=FRESH_OC,
                         sheet_reader=spy_sheet_reader):
                buf = io.StringIO()
                with contextlib.redirect_stdout(buf):
                    batch.cmd_check(argparse.Namespace(sheet_snapshot=None, linkedin=False, plan_today=None,
                                                        out=os.path.join(root, 'pre-oc.json')))
        finally:
            urllib.request.urlopen = real_open
    check('cmd_check built a reader for the Outreach Copy sheet', captured.get(oc_sheet_id()) is not None, True)
    check('and a separate default reader for the planner', 'planner' in captured, True)


def oc_sheet_id() -> str:
    return batch.code_import('tools.ingest.outreach_copy').SHEET_ID


def FRESH_OC_HIRING(e, reader):
    """A Live hook with signal hiring (H2), fresh otherwise."""
    return 'outreach copy: FRESH oc-test (exported 2026-10-26T00:00:00Z)', \
        {'status': 'fresh', 'version': 'oc-test', 'live_hooks': [{'id': 'H2', 'signal': 'hiring'}]}, 0


def test_first_listings_cover_the_contact_list():
    """F3 (cost research 2026-10-24): every round had a second listings wave of
    1-4 firms per batch, each an account p2 did not plan facts for but whose
    person (podcast/mentorship/content at p2) moved to sales once a lookup found
    an email. The first listings task now also covers the p2 contact list."""
    with tempfile.TemporaryDirectory() as root:
        s = fresh_state(root, round=True)
        round_outputs(root)
        D, B = s['plan_date'], s['B']
        need = [{'account_id': 'acc1', 'domain': 'a.com', 'names': ['listing_name']}]
        contact = [{'record_id': 'p1', 'account_id': 'acc1', 'company_domain': 'a.com', 'lane': 'sales'},
                   {'record_id': 'p2', 'account_id': 'acc9', 'company_domain': 'late.com', 'lane': 'mentorship'},
                   {'record_id': 'p3', 'account_id': 'acc9', 'company_domain': 'late.com', 'lane': 'content'},
                   {'record_id': 'p4'}]

        class LateSim(Sim):
            def __call__(self, s, cmd):
                out = super().__call__(s, cmd)
                if ' tools.planner plan ' in f" {' '.join(cmd)} ":
                    write(root, f'tools/planner/runs/{D}-{B}-p2-facts-needed.json', json.dumps(need))
                    write(root, f'tools/planner/runs/{D}-{B}-p2-contact.json', json.dumps(contact))
                return out
        sim = LateSim(root, s)
        batch.sh_code = sim
        batch.stage_prepare(s)
        lp = [x for x in sim.calls if 'listings prepare' in x]
        acc_file = f'tools/planner/runs/{D}-{B}-p2-listings-accounts.json'
        check('F3 listings prepare reads the widened accounts file', bool(lp) and f'--accounts {acc_file}' in lp[0], True)
        rows = json.load(open(os.path.join(root, acc_file)))
        check('F3 p2 rows kept, each contact-list account once, no names (every fact wanted)', rows,
              need + [{'account_id': 'acc9', 'domain': 'late.com'}])
        check('F3 the count is recorded', s.get('listings_cover_contact'), 1)
        # nothing to add -> the p2 file itself; the switch off -> the p2 file itself
        write(root, f'tools/planner/runs/{D}-{B}-p2-contact.json', json.dumps(contact[:1]))
        check('F3 nothing extra: p2 facts-needed as before', batch.first_listings_accounts(s),
              f'tools/planner/runs/{D}-{B}-p2-facts-needed.json')
        write(root, f'tools/planner/runs/{D}-{B}-p2-contact.json', json.dumps(contact))
        with patched(LISTINGS_COVER_CONTACT=False):
            check('F3 off switch (LISTINGS_COVER_CONTACT=0): p2 facts-needed only', batch.first_listings_accounts(s),
                  f'tools/planner/runs/{D}-{B}-p2-facts-needed.json')
        # the safety net stays: an account still uncovered at the final plan gets listings2
        check('F3 the final coverage check is unchanged', batch.uncovered(
            [{'account_id': 'acc9'}, {'account_id': 'accX'}], [{'account_id': 'acc9', 'name': 'listing_category'}]),
            [{'account_id': 'accX'}])


TESTS = (test_pure, test_first_listings_cover_the_contact_list, test_contact_rounds_freeze_last_round, test_budget_stops_rounds,
         test_resume_after_vm_loss_between_round_and_replan, test_resume_after_vm_loss_mid_round,
         test_batch_files_never_touch_other_files,
         test_prepare_exit_rules,
         test_round_prepare_uses_the_rounds_outputs, test_round_outputs_missing_skips_finder_when_every_firm_is_a_repick,
         test_round_outputs_missing_skips_bank_when_find_list_is_empty,
         test_v1_prepare_unchanged,
         test_plan_lock_serialises_processes, test_freeze_holds_the_plan_lock_once, test_commit_and_push_paths,
         test_commit_never_reverts_sibling_files,
         test_presence_background_read_feeds_f1_and_final_not_p2,
         test_email1_prepare_gets_batch_flag_and_hiring_and_merged_listing_facts, test_presence_fallbacks,
         test_linkedin_queue_runs_once, test_sheet_source, test_presence_wait_ends_on_exit_line_and_zombies_are_dead,
         test_stage_lock_refuses_a_second_run, test_given_up_tasks_run_with_what_exists,
         test_email1_given_up_is_a_note_not_a_failure, test_verify1_given_up_is_a_note_not_a_failure,
         test_email1_only_no_identify_still_reaches_hooks_judge,
         test_email1_and_identify_together_then_judge_and_verify_ingest,
         test_finish_order_judge_then_stamp_then_render_with_vars_when_verified_exists,
         test_sync_points_commit_then_sync, test_wait_dead_process_commits_then_syncs,
         test_log_sync_runs_in_the_background, test_apify_concurrency_field, test_demand_check, test_engine_verdict,
         test_vendor_health, test_check_writes_the_preflight, test_check_runs_the_spend_guard,
         test_check_outreach_copy_and_treg, test_sheet_reader_sheet_id_and_check_uses_outreach_copy_sheet)


def main() -> int:
    real_root, real_ptr, real_sh = batch.ROOT, batch.POINTER, batch.sh_code
    locks = tempfile.mkdtemp()
    batch.sync_point = lambda s, msg: 'sync_point stub'
    try:
        # Never the real /tmp locks: a live batch on this machine would block the tests.
        with environ(PLAN_LOCK_PATH=os.path.join(locks, 'plan.flock'), GIT_LOCK_PATH=os.path.join(locks, 'git.flock'),
                     STAGE_LOCK_DIR=locks):
            for t in TESTS:
                t()
    finally:
        batch.ROOT, batch.POINTER, batch.sh_code, batch.sync_point = real_root, real_ptr, real_sh, REAL_SYNC_POINT
    if FAILURES:
        print(f'{len(FAILURES)} FAILED')
        for f in FAILURES:
            print('  -', f)
        return 1
    print(f'all {len(TESTS)} batch-cursor tests passed')
    return 0


if __name__ == '__main__':
    sys.exit(main())
