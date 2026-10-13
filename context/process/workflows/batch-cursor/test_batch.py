"""Offline tests for batch.py: pure helpers plus a simulated contact stage
(fake planner and finder, a temp repo root, nothing paid, nothing pushed).

    python3 context/process/workflows/batch-cursor/test_batch.py
"""
from __future__ import annotations

import importlib.util
import json
import os
import re
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location('batch', os.path.join(HERE, 'batch.py'))
batch = importlib.util.module_from_spec(spec)
spec.loader.exec_module(batch)

FAILURES: list[str] = []


def check(label, got, want):
    if got != want:
        FAILURES.append(f'{label}: got {got!r}, want {want!r}')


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

    def __init__(self, root, s, crash_after_round=None, crash_before_report=None):
        self.root, self.s, self.crash_after_round = root, s, crash_after_round
        self.crash_before_report = crash_before_report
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
        if ' tools.planner plan ' in f' {joined} ':
            label = cmd[cmd.index('--label') + 1]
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
        if ' tools.planner hookable ' in f' {joined} ':
            json.dump([], open(self.path(cmd[cmd.index('--out') + 1]), 'w'))
            return 0, ''
        return 0, ''


def fresh_state(root, **over):
    for d in ('tools/planner/runs', 'tools/finder/runs', 'tools/research/runs', 'tools/ingest/runs',
              'context/history'):
        os.makedirs(os.path.join(root, d), exist_ok=True)
    batch.ROOT = root
    batch.POINTER = os.path.join(root, 'tools/planner/runs/cursor-batch-current.json')
    a = type('A', (), dict(label='exp', batch='b1', today='2026-10-13', plan_today=None, plan_date='2026-10-06',
                           max_rounds=over.get('max_rounds', 6), budget=over.get('budget', 2.0), skip_sweep=True,
                           sheet_snapshot=None, no_push=True, no_push_main=True, force=True))
    batch.cmd_init(a)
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


TESTS = (test_pure, test_contact_rounds_freeze_last_round, test_budget_stops_rounds,
         test_resume_after_vm_loss_between_round_and_replan, test_resume_after_vm_loss_mid_round,
         test_batch_files_never_touch_other_files,
         test_prepare_exit_rules)


def main() -> int:
    real_root, real_ptr, real_sh = batch.ROOT, batch.POINTER, batch.sh_code
    try:
        for t in TESTS:
            t()
    finally:
        batch.ROOT, batch.POINTER, batch.sh_code = real_root, real_ptr, real_sh
    if FAILURES:
        print(f'{len(FAILURES)} FAILED')
        for f in FAILURES:
            print('  -', f)
        return 1
    print(f'all {len(TESTS)} batch-cursor tests passed')
    return 0


if __name__ == '__main__':
    sys.exit(main())
