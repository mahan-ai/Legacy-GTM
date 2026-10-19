"""
The aggregator the wave gate runs for this package:

    python3 -m tools.research.test_research

Owns nothing about intake, discover, identify, tier, write or judge itself —
those are `test_spine.py` (Unit A) and `test_judgment.py` (Unit B), each
exposing `main() -> int`; the listing researcher and facts file are
`test_listings.py`, same contract. This module runs both, adds its own fixtures for
the write tail (`stamp.py`, cases STA-1..7) and the acceptance comparison
(`acceptance.py`, cases ACC-1..4), and is the one command that decides
whether the whole package is green.

A sibling test module that doesn't exist yet — or a module it imports that
doesn't exist yet, `state.py`/`judge.py`/`angles.py` landing in parallel — is
a LOUD failure printed as `MISSING tools/research/<name>.py`, never a
silent skip: the gate has to know the package isn't finished, not report a
green run that quietly checked less than it claims to.

No network. No writes outside `tempfile.TemporaryDirectory()`.
"""
from __future__ import annotations

import importlib
import json
import os
import sys
import tempfile

from ..ingest.attio import Attio
from ..ingest.ledger import LedgerError
from . import acceptance as acceptance_mod
from . import stamp as stamp_mod
from .reasons import ledger as new_ledger


class _FakeRunDir:
    """Stand-in for `state.RunDir` carrying only what this package's own
    fixtures touch (`run_id`, `label`, `root`) — keeps these tests decoupled
    from the real `state.py`'s shape."""

    def __init__(self, root: str, run_id: str = '2026-09-14-test-fixture'):
        self.run_id = run_id
        self.label = run_id
        self.root = root


class _FailingAttio:
    """Raises on merge(), never touches the network. Not `Attio(dry_run=)`
    — a fake so STA-4 doesn't need a real API key or a live failure."""

    def __init__(self):
        self.writes_skipped = 0

    def merge(self, obj, record_id, values):
        raise RuntimeError('simulated Attio failure')


class _FakeFinding:
    """Mirrors the shape of `judge.Finding` (`.code`, `.detail`) without
    importing it, so these fixtures don't assume anything about Unit B's
    real regex rules — only about this module's OWN aggregation logic."""

    def __init__(self, code: str, detail: str = ''):
        self.code = code
        self.detail = detail


class _FakeJudge:
    """Deterministic stand-in for the real `judge` module. ACC-1/ACC-2 test
    this package's OWN aggregation logic in `acceptance.compare` — matching,
    the no-company-named check, the distinct-openers check — not the real
    `regex_judge`'s exact rules, which Unit B controls."""

    @staticmethod
    def regex_judge(hook: str, *, company: str = '', domain: str = ''):
        findings = []
        if company and company.lower() in (hook or '').lower():
            findings.append(_FakeFinding('judge:company_named'))
        return findings

    @staticmethod
    def opener_key(hook: str) -> str:
        return (hook or '').strip().split(' ', 1)[0].lower()


def _judged_entry(**overrides) -> dict:
    base = {
        'status': 'judged',
        'record_id': 'rec_1',
        'email': 'p1@example.com',
        'tier': 'podcast',
        'hook': 'was reading a piece about you and would love you on my podcast.',
        'evidence': 'some evidence · example.com/some-piece',
        'name': 'Test Person',
        'title': 'CEO',
        'angle': 'reading up on a topic',
        'topic': 'some topic',
        'target_level': 'L4',
    }
    base.update(overrides)
    return base


# --------------------------------------------------------------- STA fixtures

def _run_stamp_fixtures() -> list[str]:
    failures: list[str] = []

    with tempfile.TemporaryDirectory() as td:
        # STA-1: dry run happy path -> passes, flagged stamp:dry_run, status
        # becomes 'stamped', and snapshot() writes the review artifact in
        # the exact data-hook-drafts shape, keyed by email.
        state = {'people': {'p1': _judged_entry()}}
        led = new_ledger()
        stage = led.stage(stamp_mod.STAGE)
        attio = Attio(api_key='test-key', dry_run=True)
        stamp_mod.stamp(_FakeRunDir(td), state, attio, stage, apply=False)
        try:
            stage.balance()
        except LedgerError as e:
            failures.append(f'STA-1: stage did not balance: {e}')
        if state['people']['p1'].get('status') != 'stamped':
            failures.append('STA-1: status did not become stamped on dry run')
        flags = {f['reason'] for f in stage.to_dict()['flags']}
        if 'stamp:dry_run' not in flags:
            failures.append(f'STA-1: expected stamp:dry_run flag, got {flags}')

        snap_path = os.path.join(td, 'data-hook-drafts-sta1.json')
        payload = stamp_mod.snapshot(state, snap_path)
        expected_keys = {'name', 'title', 'angle', 'topic', 'hook', 'evidence', 'target_level'}
        entry = payload.get('p1@example.com')
        if entry is None or set(entry.keys()) != expected_keys:
            failures.append(f'STA-1: snapshot shape wrong: {entry}')
        with open(snap_path) as f:
            raw = f.read()
        if not raw.endswith('\n'):
            failures.append('STA-1: snapshot missing trailing newline')

        # STA-2: no record_id -> stamp:no_person_record
        state2 = {'people': {'p2': _judged_entry(record_id=None, email='p2@example.com')}}
        stage2 = new_ledger().stage(stamp_mod.STAGE)
        stamp_mod.stamp(_FakeRunDir(td), state2, Attio(api_key='k', dry_run=True), stage2, apply=False)
        reasons2 = {s['reason'] for s in stage2.to_dict()['stopped']}
        if 'stamp:no_person_record' not in reasons2:
            failures.append(f'STA-2: expected stamp:no_person_record, got {reasons2}')

        # STA-3: blank hook -> stamp:hook_missing
        state3 = {'people': {'p3': _judged_entry(hook='   ', email='p3@example.com')}}
        stage3 = new_ledger().stage(stamp_mod.STAGE)
        stamp_mod.stamp(_FakeRunDir(td), state3, Attio(api_key='k', dry_run=True), stage3, apply=False)
        reasons3 = {s['reason'] for s in stage3.to_dict()['stopped']}
        if 'stamp:hook_missing' not in reasons3:
            failures.append(f'STA-3: expected stamp:hook_missing, got {reasons3}')

        # STA-4: apply=True and the Attio call raises -> stamp:write_failed
        state4 = {'people': {'p4': _judged_entry(email='p4@example.com')}}
        stage4 = new_ledger().stage(stamp_mod.STAGE)
        stamp_mod.stamp(_FakeRunDir(td), state4, _FailingAttio(), stage4, apply=True)
        reasons4 = {s['reason'] for s in stage4.to_dict()['stopped']}
        if 'stamp:write_failed' not in reasons4:
            failures.append(f'STA-4: expected stamp:write_failed, got {reasons4}')

        # STA-5: snapshot refuses to overwrite an existing file — including,
        # specifically, the one name it must never touch.
        guarded = os.path.join(td, 'data-hook-drafts-batch-4.json')
        with open(guarded, 'w') as f:
            f.write('{}\n')
        try:
            stamp_mod.snapshot({'people': {'p5': _judged_entry(email='p5@example.com')}}, guarded)
            failures.append('STA-5: snapshot overwrote an existing file')
        except stamp_mod.SnapshotError:
            pass

        # STA-7 (2026-10-09): a sales-tier person (LinkedIn sales pick) is
        # stamped like the other tiers, except the hook keeps a capital
        # first letter (it starts its own paragraph after "Name,\n\n";
        # bug hunt 2026-10-19 P1): the hook capital-first, the
        # evidence, hook_status draft, and outreach_track 'Direct Sale' (the
        # existing option schema.py maps to the sales approach, never a new
        # one). A fake client records the exact merge payload.
        class _RecordingAttio:
            def __init__(self):
                self.calls = []

            def merge(self, obj, record_id, values):
                self.calls.append((obj, record_id, values))
                return {'data': {}}

        sales_hook = ('i was looking for property management operators in denver '
                      'and found you on linkedin, i liked it.')
        state7 = {'people': {'p7': _judged_entry(
            email='p7@example.com', record_id='rec_7', tier='sales', hook=sales_hook,
            evidence='linkedin profile · linkedin.com/in/p7')}}
        rec = _RecordingAttio()
        stage7 = new_ledger().stage(stamp_mod.STAGE)
        stamp_mod.stamp(_FakeRunDir(td), state7, rec, stage7, apply=True)
        want7 = ('people', 'rec_7', {
            'outreach_track': 'Direct Sale',
            'outreach_hook': 'I was looking for property management operators in denver '
                             'and found you on linkedin, i liked it.',
            'outreach_evidence': 'linkedin profile · linkedin.com/in/p7',
            'hook_status': 'draft',
        })
        if rec.calls != [want7]:
            failures.append(f'STA-7: sales stamp wrote {rec.calls}, want {[want7]}')
        if state7['people']['p7'].get('status') != 'stamped':
            failures.append('STA-7: sales person did not become stamped')
        try:
            stage7.balance()
        except LedgerError as e:
            failures.append(f'STA-7: stage did not balance: {e}')

    # STA-8 (bug hunt 2026-10-19 P1): only the sales tier is capital-first;
    # podcast and mentorship hooks continue "Name, " and stay lowercase-first.
    # Only the first character moves; proper nouns and a mid-sentence "i"
    # keep their intended looseness.
    for tier8, hook8, want8 in (
        ('sales', 'was digging into the boise market, i noticed hud', 'Was digging into the boise market, i noticed hud'),
        ('sales', 'Already capital', 'Already capital'),
        ('podcast', 'I was googling boise operators', 'i was googling boise operators'),
        ('mentorship', 'Was reading about boise', 'was reading about boise'),
    ):
        got8 = stamp_mod.stamp_values({'tier': tier8, 'hook': hook8})['outreach_hook']
        if got8 != want8:
            failures.append(f'STA-8: {tier8} {hook8!r} stamped {got8!r}, want {want8!r}')

    # STA-6: the CLI's dry run is a preview and never persists 'stamped'
    # (2026-10-06: a dry stamp before --apply left the apply run nobody to
    # write). Runs cmd_stamp against a temp run root and temp report dir.
    import argparse
    from . import __main__ as cli
    from . import state as state_mod
    from ..ingest import report as report_mod
    with tempfile.TemporaryDirectory() as td6:
        orig_root, orig_runs = state_mod._default_root, report_mod.RUNS_DIR
        orig_key = os.environ.get('ATTIO_API_KEY')
        state_mod._default_root = lambda: td6
        report_mod.RUNS_DIR = td6
        os.environ['ATTIO_API_KEY'] = 'test-key'
        try:
            run = state_mod.open_run('sta6', root=td6)
            st = run.load()
            st['people'] = {'p6': _judged_entry(email='p6@example.com')}
            run.save(st)
            cli.cmd_stamp(argparse.Namespace(run=run.run_id, apply=False, snapshot=None))
            after = state_mod.find_run(run.run_id).load()['people']['p6'].get('status')
            if after != 'judged':
                failures.append(f'STA-6: dry-run stamp persisted status {after!r}, want judged')
        finally:
            state_mod._default_root, report_mod.RUNS_DIR = orig_root, orig_runs
            if orig_key is None:
                os.environ.pop('ATTIO_API_KEY', None)
            else:
                os.environ['ATTIO_API_KEY'] = orig_key

    return failures


# --------------------------------------------------------------- ACC fixtures

def _run_acceptance_fixtures() -> list[str]:
    failures: list[str] = []
    original_judge = acceptance_mod.judge
    acceptance_mod.judge = _FakeJudge
    try:
        # ACC-1: one match via URL overlap, one via topic-token overlap;
        # clean hooks, distinct openers -> matched 2, both batch checks true.
        # Internal state keys deliberately differ from the email, to prove
        # matching goes by email and not by `state['people']`'s own keys.
        approved = {
            'a1@example.com': {
                'name': 'A One',
                'angle': 'reading up on a topic',
                'topic': 'operating in the missing middle',
                'evidence': 'Bisnow feature · bisnow.com/stories/missing-middle-piece',
            },
            'a2@example.com': {
                'name': 'A Two',
                'angle': 'chatgpt',
                'topic': 'condo fees keep rising fast',
                'evidence': 'Boston piece · boston.com/real-estate/hoa-condo-fees',
            },
        }
        state = {'people': {
            'rec_a1': {
                'email': 'a1@example.com',
                'angle': 'reading up on a topic',
                'artifact': {'url': 'https://bisnow.com/stories/missing-middle-piece',
                             'title': 'Missing middle piece'},
                'hook': 'was reading a bisnow piece on the missing middle. '
                        'would love you on my podcast.',
                'company': 'Acme Co',
            },
            'rec_a2': {
                'email': 'a2@example.com',
                'angle': 'chatgpt',
                # deliberately a different URL than the approved evidence, so
                # this row can only match on shared topic tokens.
                'artifact': {'url': 'https://example.com/unrelated',
                             'title': 'why condo fees keep climbing every year'},
                'hook': 'i was on chatgpt reading about condo fees. '
                        'would love you on my podcast.',
                'company': 'Acme Two',
            },
        }}
        summary = acceptance_mod.compare(state, approved)
        if summary['matched'] != 2:
            failures.append(f"ACC-1: expected 2 matched, got {summary['matched']}; "
                             f"rows={summary['rows']}")
        if not summary['no_company_named']:
            failures.append('ACC-1: expected no_company_named True')
        if not summary['distinct_openers']:
            failures.append('ACC-1: expected distinct_openers True')

        # ACC-2: wrong angle on both, a company named in one hook, and a
        # repeated opener on the other -> matched 0, both batch checks false.
        approved2 = {
            'b1@example.com': {
                'name': 'B One', 'angle': 'chatgpt',
                'topic': 'a completely unrelated topic about nothing shared',
                'evidence': 'Some piece · nowhere.com/zzz',
            },
            'b2@example.com': {
                'name': 'B Two', 'angle': 'chatgpt',
                'topic': 'another unrelated topic entirely',
                'evidence': 'Some piece · nowhere.com/yyy',
            },
        }
        state2 = {'people': {
            'rec_b1': {
                'email': 'b1@example.com',
                'angle': 'reading up on a topic',  # wrong vs approved 'chatgpt'
                'artifact': {'url': 'https://other.com/nothing', 'title': 'nothing in common here'},
                'hook': 'was reading about Acme Corp and would love you on my podcast.',
                'company': 'Acme Corp',
            },
            'rec_b2': {
                'email': 'b2@example.com',
                'angle': 'reading up on a topic',
                'artifact': {'url': 'https://other.com/nothing2', 'title': 'still nothing shared'},
                'hook': 'was reading about your latest project too, on my podcast.',
                'company': 'Other Inc',
            },
        }}
        summary2 = acceptance_mod.compare(state2, approved2)
        if summary2['matched'] != 0:
            failures.append(f"ACC-2: expected 0 matched, got {summary2['matched']}")
        if summary2['no_company_named']:
            failures.append('ACC-2: expected no_company_named False (Acme Corp named in hook)')
        if summary2['distinct_openers']:
            failures.append("ACC-2: expected distinct_openers False (both hooks open 'was')")

        # ACC-3 / ACC-4: the new verdict rule (decisions.md 2026-09-15
        # 16:00) — PASS is every persisted stage report balancing, every
        # person who reached judge ending judged/stamped, distinct
        # openers, no company named. Artifact/angle overlap against the
        # approved file is reported only and never gates the verdict, so
        # both fixtures below deliberately score 0/1 on both to prove that
        # alone can't fail the run.
        with tempfile.TemporaryDirectory() as td:
            def _write_fake_report(run_id: str, cmd: str, *, balanced: bool, stages: list) -> None:
                path = os.path.join(td, f'{run_id}-{cmd}.json')
                with open(path, 'w') as f:
                    json.dump(
                        {'run_id': f'{run_id}-{cmd}', 'balanced': balanced, 'stages': stages}, f,
                    )

            # ACC-3: every persisted report balances, the one person ended
            # 'judged' -> PASS even with 0/1 artifact and angle overlap.
            run_id3 = '2026-09-15-acc-gate-pass'
            run_root3 = os.path.join(td, run_id3)
            os.makedirs(run_root3, exist_ok=True)
            _write_fake_report(run_id3, 'prepare', balanced=True, stages=[
                {'name': 'discover', 'arrived': 1, 'passed': 1, 'stopped': []},
            ])
            _write_fake_report(run_id3, 'ingest', balanced=True, stages=[
                {'name': 'judge', 'arrived': 1, 'passed': 1, 'stopped': []},
            ])
            fake_run3 = _FakeRunDir(run_root3, run_id=run_id3)
            state3 = {'people': {'rec_p1': {
                'email': 'p1@example.com', 'company': 'Acme Co', 'domain': 'acme.com',
                'angle': 'chatgpt',
                'hook': 'was on chatgpt reading about your work. would love you on my podcast.',
                'artifact': {'url': 'https://nowhere.example/x', 'title': 'nothing shared'},
                'status': 'judged',
            }}}
            approved3 = {'p1@example.com': {
                'name': 'P One', 'angle': 'reading up on a topic',
                'topic': 'a totally unrelated approved topic string',
                'evidence': 'Some piece · faraway.com/zzz',
            }}
            approved_path3 = os.path.join(td, 'approved-pass.json')
            with open(approved_path3, 'w') as f:
                json.dump(approved3, f)
            result3 = acceptance_mod.run_acceptance(fake_run3, state3, approved_path3)
            if not result3.get('passed'):
                failures.append(f"ACC-3: expected PASS, got {result3}")
            if result3.get('artifact_matches', -1) != 0 or result3.get('angle_matches', -1) != 0:
                failures.append(f"ACC-3 setup: expected 0/1 on both overlaps, got {result3}")

            # ACC-4: same balanced history, but the person is still
            # 'tiered' (a judge:rewrite_failed requeue that never got
            # resolved) -> FAILED even though the batch checks are clean.
            run_id4 = '2026-09-15-acc-gate-fail'
            run_root4 = os.path.join(td, run_id4)
            os.makedirs(run_root4, exist_ok=True)
            _write_fake_report(run_id4, 'ingest', balanced=True, stages=[
                {'name': 'judge', 'arrived': 1, 'passed': 0, 'stopped': [
                    {'id': 'rec_q1', 'reason': 'judge:rewrite_failed', 'detail': ''},
                ]},
            ])
            fake_run4 = _FakeRunDir(run_root4, run_id=run_id4)
            state4 = {'people': {'rec_q1': {
                'email': 'q1@example.com', 'company': 'Acme Co', 'domain': 'acme.com',
                'angle': '',
                'hook': 'was on chatgpt reading about your work. would love you on my podcast.',
                'artifact': {'url': 'https://nowhere.example/y', 'title': 'nothing shared'},
                'status': 'tiered',
            }}}
            approved4 = {'q1@example.com': {
                'name': 'Q One', 'angle': 'chatgpt',
                'topic': 'unrelated', 'evidence': 'piece · far.com/aaa',
            }}
            approved_path4 = os.path.join(td, 'approved-fail.json')
            with open(approved_path4, 'w') as f:
                json.dump(approved4, f)
            result4 = acceptance_mod.run_acceptance(fake_run4, state4, approved_path4)
            if result4.get('passed'):
                failures.append(f"ACC-4: expected FAILED, got {result4}")
            if result4.get('gates', {}).get('judge_pass'):
                failures.append("ACC-4: expected judge_pass gate False")
            if 'rec_q1' not in result4.get('gates', {}).get('judge_failures', []):
                failures.append(f"ACC-4: expected rec_q1 in judge_failures, got {result4.get('gates')}")
    finally:
        acceptance_mod.judge = original_judge

    return failures


# --------------------------------------------------------------- siblings

def _load_sibling(name: str):
    """Imports `tools.research.<name>`, turning a missing module — this one
    or anything it imports — into the loud `MISSING tools/research/<x>.py`
    the gate is supposed to see, never a quiet skip."""
    try:
        mod = importlib.import_module(f'.{name}', __package__)
    except ModuleNotFoundError as e:
        missing = (e.name or name).rsplit('.', 1)[-1]
        print(f'MISSING tools/research/{missing}.py', file=sys.stderr)
        raise
    if not hasattr(mod, 'main'):
        raise AttributeError(f'tools/research/{name}.py has no main() -> int')
    return mod


def main() -> int:
    failures: list[str] = []
    exit_code = 0

    for name in ('test_spine', 'test_judgment', 'test_listings', 'test_openers'):
        try:
            mod = _load_sibling(name)
            rc = mod.main()
        except Exception as e:
            failures.append(f'{name}: {e}')
            exit_code = 1
            continue
        if rc != 0:
            failures.append(f'{name}.main() returned {rc}')
            exit_code = 1

    try:
        sta_failures = _run_stamp_fixtures()
    except Exception as e:
        sta_failures = [f'stamp fixtures raised: {e}']
    if sta_failures:
        failures.extend(sta_failures)
        exit_code = 1

    try:
        acc_failures = _run_acceptance_fixtures()
    except Exception as e:
        acc_failures = [f'acceptance fixtures raised: {e}']
    if acc_failures:
        failures.extend(acc_failures)
        exit_code = 1

    if failures:
        print('tools.research.test_research: FAILURES')
        for f in failures:
            print(f'  - {f}')
    else:
        print('tools.research.test_research: all green '
              '(test_spine, test_judgment, test_listings, test_openers, STA-1..8, ACC-1..4)')
    return exit_code


if __name__ == '__main__':
    sys.exit(main())
