"""
Tests for station 3 (convention) and station 5 (verify). No network, stdlib
only:

    python3 -m tools.finder.test_convention_verify

`FakeApify` replays the recorded vulnv fixture
(`fixtures/apify_verify_vulnv.json`), filtering each call down to the rows
the request actually asked about — the same way the real Apify dataset only
ever answers the batch it was given. Since 2026-09-15 the catch-all control
is a vulnv call too (three random garbage locals per domain), so `FakeApify`
also answers any address it has no fixture row for out of
`garbage_verdicts`, keyed by domain — that is what lets a test say "this
domain rejects garbage" or "this domain accepts everything" without a
recorded row per random local.
`Stage` and `REASONS`/`FLAGS` are the real ones from `tools/ingest/ledger.py`
and `tools/finder/reasons.py` (both tool-agnostic / data-only, so importing
them isn't a network or ingest dependency), and `Budget` is the real one
from `tools/finder/budget.py` — a cap of `0.0` is what stands in for "the
run's soft cap is already spent" in the budget-exceeded cases.
"""
from __future__ import annotations

import json
import os
import sys

from ..ingest.ledger import Ledger, LedgerError
from .budget import Budget
from .config import load as load_config
from .convention import (CONTROL_LOCALS, PATTERNS, apply_convention, build,
                          garbage_locals, learn, mail_domain, probe_catch_all)
from .models import Account, ApifyRun, Person
from .reasons import FLAGS, REASONS
from .verify import verify

FAILURES: list[str] = []
_FIXTURES_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'fixtures')


def check(label: str, got, want) -> None:
    if got != want:
        FAILURES.append(f"{label}\n     got  {got!r}\n     want {want!r}")


def balanced(stage) -> bool:
    try:
        stage.balance()
        return True
    except LedgerError:
        return False


# --------------------------------------------------------------- fixtures

def _load(name: str) -> list[dict]:
    with open(os.path.join(_FIXTURES_DIR, name)) as f:
        return json.load(f)


class FakeApify:
    """Injected in place of the real Apify client (`.apify`, never imported
    here). Each call is recorded in `self.calls` so a test can assert a
    rung was, or wasn't, actually spent."""

    def __init__(self, usd_per_email: float = 0.002, *, fail_actor_substring: str | None = None,
                 fail_status: str = 'FAILED',
                 garbage_verdicts: dict[str, str] | None = None) -> None:
        self.calls: list[tuple[str, dict]] = []
        self._verify_rows = _load('apify_verify_vulnv.json')
        # domain -> 'valid' | 'invalid' | 'missing' | 'error', the answer
        # this fake gives for any address with no recorded fixture row —
        # i.e. the catch-all control's random garbage locals. 'missing'
        # returns no row at all (the join comes up empty); 'error' returns a
        # row carrying an `error`, which `_vulnv_verdict` reads as unknown.
        self.garbage_verdicts = dict(garbage_verdicts or {})
        self.usd_per_email = usd_per_email
        # a real run's `usageTotalUsd`/`items` are exactly this shape on a
        # FAILED/TIMED-OUT/ABORTED/ERROR run too — spent money, no rows —
        # so a test can force either actor to fail without a new fixture.
        self._fail_actor_substring = fail_actor_substring
        self._fail_status = fail_status

    def run_actor(self, actor: str, input: dict) -> ApifyRun:
        self.calls.append((actor, dict(input)))
        emails = {(e or '').strip().lower() for e in input.get('emails', [])}
        if self._fail_actor_substring and self._fail_actor_substring in actor:
            return ApifyRun(actor=actor, status=self._fail_status, items=[],
                             usd=round(self.usd_per_email * len(emails), 4),
                             error='synthetic failure for a test')
        if 'vulnv' in actor:
            recorded = {(r.get('input_email') or '').strip().lower(): r
                        for r in self._verify_rows}
            items = []
            for address in sorted(emails):
                row = recorded.get(address)
                if row is not None:
                    items.append(row)
                    continue
                verdict = self.garbage_verdicts.get(address.rsplit('@', 1)[-1])
                if verdict in (None, 'missing'):
                    continue  # no row at all — the join comes up empty
                if verdict == 'error':
                    items.append({'input_email': address, 'checked': True,
                                  'status': None, 'error': 'synthetic probe error'})
                else:
                    items.append({'input_email': address, 'checked': True,
                                  'status': verdict, 'is_valid': verdict == 'valid',
                                  'provider': 'fake', 'error': None})
        else:
            items = []
        return ApifyRun(actor=actor, status='SUCCEEDED', items=items,
                         usd=round(self.usd_per_email * len(emails), 4))


def _config() -> dict:
    return load_config()


def _budget(cap_usd: float = 30.0) -> Budget:
    cfg = _config()
    return Budget(cap_usd, cfg['unit_cost_usd'])


def _ledger() -> Ledger:
    return Ledger('finder', vocabulary=REASONS, flag_vocabulary=FLAGS)


def _account(domain: str, *, email_convention: str | None = None,
             known_emails: list[tuple[str, str, str]] | None = None,
             catch_all: str | None = None) -> Account:
    return Account(
        record_id=f'acct-{domain}', name=domain, domain=domain,
        linkedin=f'https://www.linkedin.com/company/{domain}',
        employee_range='11-50', sub_niche=['Third-party PM'], sweep_state=None,
        catch_all=catch_all, email_convention=email_convention,
        known_emails=list(known_emails or []),
    )


def _person(account: Account, first: str, last: str, *, email: str | None = None) -> Person:
    return Person(account=account, first_name=first, last_name=last, email=email)


# ------------------------------------------------------------------ build

def test_build_all_patterns() -> None:
    want = {
        'first.last': 'jane.doe@acme.com', 'flast': 'jdoe@acme.com',
        'first': 'jane@acme.com', 'firstlast': 'janedoe@acme.com',
        'first_last': 'jane_doe@acme.com', 'first-last': 'jane-doe@acme.com',
        'firstl': 'janed@acme.com', 'first.l': 'jane.d@acme.com',
        'f.last': 'j.doe@acme.com', 'f_last': 'j_doe@acme.com',
        'f-last': 'j-doe@acme.com', 'last': 'doe@acme.com',
        'lastfirst': 'doejane@acme.com', 'last.first': 'doe.jane@acme.com',
        'lastf': 'doej@acme.com', 'last.f': 'doe.j@acme.com',
    }
    check('all 16 patterns covered', set(PATTERNS), set(want))
    for pattern in PATTERNS:
        check(f'build {pattern}', build(pattern, 'Jane', 'Doe', 'acme.com'), want[pattern])

    # missing last name: every pattern needing `last`/`l` renders nothing;
    # only 'first' (which reads no last-derived token) still builds.
    for pattern in PATTERNS:
        got = build(pattern, 'Jane', '', 'acme.com')
        if pattern == 'first':
            check(f'{pattern} builds with no last name', got, 'jane@acme.com')
        else:
            check(f'{pattern} unbuildable with no last name', got, None)

    check('non-ascii folded + apostrophe stripped',
          build('flast', "Tim", "O'Reilly", 'acme.com'), 'toreilly@acme.com')
    check('unknown pattern name is None', build('bogus', 'Jane', 'Doe', 'acme.com'), None)


# ------------------------------------------------------------------- learn

def test_learn() -> None:
    known = [
        ('John', 'Smith', 'jsmith@acme.com'),
        ('Alice', 'Brown', 'abrown@acme.com'),
        ('Tim', "O'Reilly", 'toreilly@acme.com'),
    ]
    check('learns flast from three matches', learn('acme.com', known), 'flast')
    check('zero known is None', learn('acme.com', []), None)
    check('zero matches is None', learn('acme.com', [('X', 'Y', 'nomatch@acme.com')]), None)


def test_learn_counts_only_addresses_at_its_domain() -> None:
    # bug sweep 2026-10-09 #26: chicagoapartmentfinders.com learned `first`
    # from brandon@cbrealty.com, another company's address.
    check("#26: another domain's address teaches nothing",
          learn('chicagoapartmentfinders.com', [('Brandon', 'Lee', 'brandon@cbrealty.com')]), None)
    check('#26: one example at the domain itself is still enough',
          learn('acme.com', [('Brandon', 'Lee', 'brandon@acme.com')]), 'first')
    mixed = [('John', 'Smith', 'jsmith@acme.com'),
             ('Alice', 'Brown', 'alice.brown@other.com'),
             ('Tim', 'Ford', 'tim.ford@other.com')]
    check("#26: off-domain majority never outvotes the domain's own address",
          learn('acme.com', mixed), 'flast')


# ------------------------------------------------------- apply_convention

_ACME_KNOWN = [
    ('John', 'Smith', 'jsmith@acme.com'),
    ('Alice', 'Brown', 'abrown@acme.com'),
    ('Tim', "O'Reilly", 'toreilly@acme.com'),
]


def test_convention_no_pattern() -> None:
    stage = _ledger().stage('convention')
    account = _account('noknown.com')  # no email_convention, no known_emails
    person = _person(account, 'Grace', 'Hopper')
    passed, stopped = apply_convention([person], stage, apify=FakeApify(),
                                        config=_config(), budget=_budget(), catch_all={})
    check('no_pattern: nobody passes', passed, [])
    check('no_pattern: person stopped', stopped, [person])
    check('no_pattern: stop reason', stage._stopped[0].reason, 'convention:no_pattern')
    check('no_pattern: balances', balanced(stage), True)


def test_convention_unbuildable() -> None:
    stage = _ledger().stage('convention')
    account = _account('soloname.com', email_convention='flast')
    person = _person(account, 'Prince', '')  # no last name; flast needs one
    passed, stopped = apply_convention([person], stage, apify=FakeApify(),
                                        config=_config(), budget=_budget(), catch_all={})
    check('unbuildable: nobody passes', passed, [])
    check('unbuildable: person stopped', stopped, [person])
    check('unbuildable: stop reason', stage._stopped[0].reason, 'convention:unbuildable')
    check('unbuildable: balances', balanced(stage), True)


def test_convention_not_verified() -> None:
    stage = _ledger().stage('convention')
    account = _account('acme.com', known_emails=list(_ACME_KNOWN))
    person = _person(account, 'Jane', 'Doe')  # builds jdoe@acme.com, fixture says invalid
    apify = FakeApify()
    passed, stopped = apply_convention([person], stage, apify=apify,
                                        config=_config(), budget=_budget(), catch_all={})
    check('not_verified: nobody passes', passed, [])
    check('not_verified: person stopped', stopped, [person])
    check('not_verified: stop reason', stage._stopped[0].reason, 'convention:not_verified')
    check('not_verified: email cleared', person.email, None)
    check('not_verified: one verify call made', len(apify.calls), 1)
    check('not_verified: balances', balanced(stage), True)


def test_convention_budget_exceeded() -> None:
    stage = _ledger().stage('convention')
    account = _account('brightpm.com', email_convention='first.last')
    person = _person(account, 'Carlos', 'Diaz')
    exhausted = _budget(cap_usd=0.0)  # already over cap before a cent is spent
    apify = FakeApify()
    passed, stopped = apply_convention([person], stage, apify=apify,
                                        config=_config(), budget=exhausted, catch_all={})
    check('budget_exceeded: nobody passes', passed, [])
    check('budget_exceeded: person stopped', stopped, [person])
    check('budget_exceeded: stop reason', stage._stopped[0].reason, 'convention:budget_exceeded')
    check('budget_exceeded: no verify call made', apify.calls, [])
    check('budget_exceeded: balances', balanced(stage), True)


def test_convention_pattern_learned_flag() -> None:
    stage = _ledger().stage('convention')
    account = _account('acme.com', known_emails=list(_ACME_KNOWN))
    first = _person(account, 'John', 'Smith')   # jsmith@acme.com — fixture: valid
    second = _person(account, 'Alice', 'Brown')  # abrown@acme.com — no fixture row -> unknown
    passed, stopped = apply_convention([first, second], stage, apify=FakeApify(),
                                        config=_config(), budget=_budget(), catch_all={})
    flags_by_id = {f.id: f for f in stage._flags}
    check('pattern_learned flag on the first person only', len(stage._flags), 1)
    check('flag lands on first arrival', first.ledger_id in flags_by_id, True)
    check('flag detail is the learned pattern',
          flags_by_id[first.ledger_id].reason, 'convention:pattern_learned')
    check('flag carries the pattern as detail',
          flags_by_id[first.ledger_id].detail, 'flast')
    check('john smith passes (verified valid)', passed, [first])
    check('alice brown stops (no fixture row -> not_verified)', stopped, [second])
    check('pattern_learned: balances', balanced(stage), True)


def test_convention_skips_learning_when_attio_already_has_a_pattern() -> None:
    stage = _ledger().stage('convention')
    # email_convention already set: learn() must never run, so no flag either
    # even though `known_emails` is empty (nothing to learn from anyway).
    account = _account('brightpm.com', email_convention='first.last')
    person = _person(account, 'Carlos', 'Diaz')
    passed, _ = apply_convention([person], stage, apify=FakeApify(),
                                  config=_config(), budget=_budget(), catch_all={})
    check('no pattern_learned flag when convention is already known', stage._flags, [])
    check('still builds and verifies correctly', passed, [person])
    check('skips-learning: balances', balanced(stage), True)


def test_convention_catch_all_flag_and_no_verify_spend() -> None:
    stage = _ledger().stage('convention')
    account = _account('catchall-realty.com', email_convention='first.last')
    person = _person(account, 'Amy', 'Chen')
    budget = _budget()
    apify = FakeApify()
    passed, stopped = apply_convention([person], stage, apify=apify, config=_config(),
                                        budget=budget, catch_all={'catchall-realty.com': 'Yes'})
    check('catch-all: candidate built', person.email, 'amy.chen@catchall-realty.com')
    check('catch-all: email_source set', person.email_source, 'convention')
    check('catch-all: passes without verifying', passed, [person])
    check('catch-all: nobody stopped', stopped, [])
    check('catch-all: flag recorded', [f.reason for f in stage._flags], ['convention:catch_all_domain'])
    check('catch-all: NO verify call made', apify.calls, [])
    check('catch-all: NO verify credit charged', budget.by_kind.get('verify', 0.0), 0.0)
    check('catch-all flag: balances', balanced(stage), True)


# ------------------------------------------------------------------- verify

_HREH_KNOWN = [  # humphreymanagement.com's people, mail on hrehllc.com (reach leak 2026-10-09)
    ('Mark', 'Devastey', 'mdevastey@hrehllc.com'),
    ('Sean', 'McGowan', 'smcgowan@hrehllc.com'),
]


def test_mail_domain_needs_two_shared_addresses() -> None:
    check('two at another domain move the guess there',
          mail_domain(_account('humphreymanagement.com', known_emails=list(_HREH_KNOWN))), 'hrehllc.com')
    check('one off-domain address never redirects',
          mail_domain(_account('acme.com', known_emails=[('Brandon', 'Lee', 'brandon@cbrealty.com')])),
          'acme.com')
    check('a tie goes to the website domain',
          mail_domain(_account('acme.com', known_emails=list(_ACME_KNOWN[:2]) + list(_HREH_KNOWN))),
          'acme.com')
    check('no known emails is the website domain', mail_domain(_account('acme.com')), 'acme.com')
    check('staff on personal gmail never move the guess to gmail.com',
          mail_domain(_account('acme.com', known_emails=[('Ann', 'Lee', 'annlee@gmail.com'),
                                                         ('Bo', 'Ray', 'boray@Gmail.com')])),
          'acme.com')


def test_convention_guess_goes_to_the_shared_mail_domain() -> None:
    # stored pattern (Attio already holds flast), mail on hrehllc.com; the
    # website domain is catch-all, which must not skip verifying a guess
    # that now goes to a different, unprobed domain
    stage = _ledger().stage('convention')
    account = _account('humphreymanagement.com', email_convention='flast',
                       known_emails=list(_HREH_KNOWN))
    person = _person(account, 'LaRetia', 'Thompson')
    apify = FakeApify(garbage_verdicts={'hrehllc.com': 'valid'})
    passed, stopped = apply_convention([person], stage, apify=apify, config=_config(),
                                        budget=_budget(), catch_all={'humphreymanagement.com': 'Yes'})
    check('mail domain: guess built on hrehllc.com', person.email, 'lthompson@hrehllc.com')
    check('mail domain: verified, passes', passed, [person])
    check('mail domain: nobody stopped', stopped, [])
    check('mail domain: verify asked about the mail-domain address',
          [c[1].get('emails') for c in apify.calls], [['lthompson@hrehllc.com']])
    check('mail domain: website catch-all does not apply', stage._flags, [])
    check('mail domain: balances', balanced(stage), True)

    # learned pattern: texasbmg.com's mail is on baymgmtgroup.com
    stage = _ledger().stage('convention')
    account = _account('texasbmg.com', known_emails=[
        ('Anna', 'Dicamillo', 'adicamillo@baymgmtgroup.com'),
        ('Ann', 'Fussell', 'afussell@baymgmtgroup.com'),
        ('Sue', 'Rigney', 'srigney@baymgmtgroup.com')])
    person = _person(account, 'Walt', 'Sieg')
    apify = FakeApify(garbage_verdicts={'baymgmtgroup.com': 'valid'})
    passed, _ = apply_convention([person], stage, apify=apify, config=_config(),
                                  budget=_budget(), catch_all={})
    check('learned on the mail domain: guess', person.email, 'wsieg@baymgmtgroup.com')
    check('learned on the mail domain: flag detail',
          [(f.reason, f.detail) for f in stage._flags], [('convention:pattern_learned', 'flast')])
    check('learned on the mail domain: passes', passed, [person])
    check('learned on the mail domain: balances', balanced(stage), True)


def test_verify_verified() -> None:
    stage = _ledger().stage('verify')
    account = _account('brightpm.com')
    person = _person(account, 'Carlos', 'Diaz', email='carlos.diaz@brightpm.com')
    passed = verify([person], stage, apify=FakeApify(), config=_config(),
                     budget=_budget(), catch_all={'brightpm.com': 'Unknown'})
    check('verified: passes', passed, [person])
    check('verified: email_verification', person.email_verification, 'Verified')
    check('verified: bench', person.bench, True)
    check('verified: balances', balanced(stage), True)


def test_verify_invalid() -> None:
    stage = _ledger().stage('verify')
    account = _account('acme.com')
    person = _person(account, 'Jane', 'Doe', email='jdoe@acme.com')
    passed = verify([person], stage, apify=FakeApify(), config=_config(),
                     budget=_budget(), catch_all={})
    check('invalid: nobody passes', passed, [])
    check('invalid: email_verification', person.email_verification, 'Invalid')
    check('invalid: bench', person.bench, False)
    check('invalid: stop reason', stage._stopped[0].reason, 'verify:invalid')
    check('invalid: balances', balanced(stage), True)


def test_verify_unknown() -> None:
    stage = _ledger().stage('verify')
    account = _account('acme.com')
    person = _person(account, 'Tim', "O'Reilly", email='tim.oreilly@acme.com')
    passed = verify([person], stage, apify=FakeApify(), config=_config(),
                     budget=_budget(), catch_all={})
    check('unknown: nobody passes', passed, [])
    check('unknown: email_verification', person.email_verification, 'Unknown')
    check('unknown: bench', person.bench, False)
    check('unknown: stop reason', stage._stopped[0].reason, 'verify:unknown')
    check('unknown: balances', balanced(stage), True)

    # a missing result row (no fixture entry at all) reads the same way.
    stage2 = _ledger().stage('verify')
    ghost = _person(account, 'Nobody', 'Home', email='nobody.home@acme.com')
    verify([ghost], stage2, apify=FakeApify(), config=_config(),
           budget=_budget(), catch_all={})
    check('unknown (missing row): stop reason', stage2._stopped[0].reason, 'verify:unknown')
    check('unknown (missing row): balances', balanced(stage2), True)


def test_verify_catch_all() -> None:
    stage = _ledger().stage('verify')
    account = _account('catchall-realty.com')
    person = _person(account, 'Amy', 'Chen', email='amy.chen@catchall-realty.com')
    passed = verify([person], stage, apify=FakeApify(), config=_config(),
                     budget=_budget(), catch_all={'catchall-realty.com': 'Yes'})
    check('catch_all: nobody passes the ledger', passed, [])
    check('catch_all: email_verification', person.email_verification, 'Catch-all')
    check('catch_all: still benched (sent, not discarded)', person.bench, True)
    check('catch_all: email kept', person.email, 'amy.chen@catchall-realty.com')
    check('catch_all: stop reason', stage._stopped[0].reason, 'verify:catch_all')
    check('catch_all: balances', balanced(stage), True)


def test_verify_budget_exceeded() -> None:
    stage = _ledger().stage('verify')
    account = _account('brightpm.com')
    person = _person(account, 'Carlos', 'Diaz', email='carlos.diaz@brightpm.com')
    apify = FakeApify()
    passed = verify([person], stage, apify=apify, config=_config(),
                     budget=_budget(cap_usd=0.0), catch_all={})
    check('budget_exceeded: nobody passes', passed, [])
    check('budget_exceeded: stop reason', stage._stopped[0].reason, 'verify:budget_exceeded')
    check('budget_exceeded: no run made', apify.calls, [])
    check('budget_exceeded: balances', balanced(stage), True)


def test_verify_run_failure_stops_everyone_verify_error() -> None:
    # A FAILED/TIMED-OUT/ABORTED/ERROR vulnv run returns `items=[]` — the
    # exact same shape as a SUCCEEDED run that found nothing to say. Must
    # never be silently graded 'Unknown' for every address; it's a real
    # failure of the run itself.
    stage = _ledger().stage('verify')
    account = _account('acme.com')
    person = _person(account, 'John', 'Smith', email='jsmith@acme.com')
    apify = FakeApify(fail_actor_substring='vulnv')
    passed = verify([person], stage, apify=apify, config=_config(),
                     budget=_budget(), catch_all={})
    check('run failure: nobody passes', passed, [])
    check('run failure: never silently Unknown', person.email_verification, None)
    check('run failure: bench stays False', person.bench, False)
    check('run failure: stop reason is verify:error, not verify:unknown',
          stage._stopped[0].reason, 'verify:error')
    check('run failure: detail carries the status', 'FAILED' in stage._stopped[0].detail, True)
    check('run failure balances', balanced(stage), True)


def test_verify_catch_all_probe_failed_withholds_verified_stamp() -> None:
    # vulnv itself says 'valid', but the domain's catch-all probe run
    # failed outright — a binary 'valid' must never be stamped Verified
    # when we genuinely don't know if the domain is catch-all.
    stage = _ledger().stage('verify')
    account = _account('acme.com')
    person = _person(account, 'John', 'Smith', email='jsmith@acme.com')
    passed = verify([person], stage, apify=FakeApify(), config=_config(),
                     budget=_budget(), catch_all={'acme.com': 'Error'})
    check('probe failed: nobody passes the ledger', passed, [])
    check('probe failed: email_verification is Unknown, not Verified',
          person.email_verification, 'Unknown')
    check('probe failed: bench stays False (never sent on this basis)', person.bench, False)
    check('probe failed: distinct stop reason from plain verify:unknown',
          stage._stopped[0].reason, 'verify:catch_all_probe_failed')
    check('probe failed: email is kept, not discarded', person.email, 'jsmith@acme.com')
    check('probe failed balances', balanced(stage), True)


# --------------------------------------------------- probe_catch_all + e2e

def test_garbage_locals_are_random_and_the_right_shape() -> None:
    locals_a = garbage_locals()
    locals_b = garbage_locals()
    check('three control locals by default', len(locals_a), CONTROL_LOCALS)
    check('twelve lowercase letters each',
          all(len(l) == 12 and l.isalpha() and l.islower() for l in locals_a), True)
    check('three distinct locals in one draw', len(set(locals_a)), CONTROL_LOCALS)
    check('a second draw is a different set', locals_a == locals_b, False)


def test_probe_catch_all_garbage_rejected_is_not_catch_all() -> None:
    """The 2026-09-15 cohort's exact shape: the domain rejects mailboxes
    nobody owns, so it is NOT accept-all however loudly any other actor
    says otherwise. `sumitr_mardy~email-verifier` is never called."""
    budget = _budget()
    apify = FakeApify(garbage_verdicts={'renewinginc.com': 'invalid'})
    result = probe_catch_all(['renewinginc.com'], apify=apify, config=_config(),
                              budget=budget)
    check('garbage rejected -> No', result, {'renewinginc.com': 'No'})
    check('one batched call, to vulnv and nothing else',
          [actor for actor, _ in apify.calls], ['vulnv~email-validator'])
    check('three garbage addresses sent', len(apify.calls[0][1]['emails']), CONTROL_LOCALS)
    check('every control address is on the probed domain',
          {e.rsplit('@', 1)[1] for e in apify.calls[0][1]['emails']}, {'renewinginc.com'})
    check('charged three checks, not one',
          round(budget.by_kind.get('catch_all_probe', 0.0), 4),
          round(_config()['unit_cost_usd']['catch_all_probe'] * CONTROL_LOCALS, 4))


def test_probe_catch_all_garbage_accepted_is_catch_all() -> None:
    budget = _budget()
    apify = FakeApify(garbage_verdicts={'catchall-realty.com': 'valid'})
    result = probe_catch_all(['catchall-realty.com'], apify=apify, config=_config(),
                              budget=budget)
    check('all three garbage accepted -> Yes', result, {'catchall-realty.com': 'Yes'})


def test_probe_catch_all_mx_can_say_yes() -> None:
    """2026-10-08: vulnv resolves accept-all servers, so it rejected the
    garbage on all 28 domains whose own MX accepted it. The MX's own answer
    on the SAME addresses decides Yes; vulnv's rejection still decides No
    when the MX rejects or cannot be asked."""
    asked: dict[str, list[str]] = {}

    def mx(domain, addresses):
        asked[domain] = list(addresses)
        return {'gw-accepts.com': ['accept'] * 3,
                'one-reject.com': ['accept', 'reject', 'accept'],
                'port25-closed.com': ['unknown'] * 3}[domain]

    apify = FakeApify(garbage_verdicts={'gw-accepts.com': 'invalid', 'one-reject.com': 'invalid',
                                        'port25-closed.com': 'invalid'})
    evidence: dict = {}
    result = probe_catch_all(['gw-accepts.com', 'one-reject.com', 'port25-closed.com'],
                             apify=apify, config=_config(), budget=_budget(), evidence=evidence,
                             mx_probe=mx)
    check('MX accepts all three -> Yes although vulnv rejected them', result,
          {'gw-accepts.com': 'Yes', 'one-reject.com': 'No', 'port25-closed.com': 'No'})
    sent = {e.rsplit('@', 1)[1]: [] for e in apify.calls[0][1]['emails']}
    for e in apify.calls[0][1]['emails']:
        sent[e.rsplit('@', 1)[1]].append(e)
    check('the MX is asked about the same three addresses vulnv checked', asked, sent)
    check('the MX answers ride in the evidence', evidence['gw-accepts.com']['mx'], ['accept'] * 3)

    def broken(domain, addresses):
        raise OSError('port 25 blocked')
    result = probe_catch_all(['catchall-realty.com', 'renewinginc.com'],
                             apify=FakeApify(garbage_verdicts={'catchall-realty.com': 'valid',
                                                               'renewinginc.com': 'invalid'}),
                             config=_config(), budget=_budget(), mx_probe=broken)
    check('a probe that raises leaves vulnv the decider', result,
          {'catchall-realty.com': 'Yes', 'renewinginc.com': 'No'})
    check('a short MX answer is no answer',
          probe_catch_all(['short.com'], apify=FakeApify(garbage_verdicts={'short.com': 'invalid'}),
                          config=_config(), budget=_budget(),
                          mx_probe=lambda d, a: ['accept']), {'short.com': 'No'})


def test_mxprobe_classify_and_session() -> None:
    """The RCPT reply reading, and one fake SMTP session: no DATA, one RCPT
    per address, QUIT; a connection failure moves to the next MX."""
    from . import mxprobe
    check('reply classes', [mxprobe.classify(c, m) for c, m in (
        (250, '2.1.5 OK'), (550, '5.1.1 The email account that you tried to reach does not exist'),
        (550, '5.7.1 Service unavailable; client host blocked using Spamhaus'),
        (451, '4.7.1 greylisted'), (452, '4.5.3 Recipients belong to multiple regions'),
        (553, 'sorry, no mailbox here by that name'))],
        ['accept', 'reject', 'unknown', 'unknown', 'unknown', 'reject'])

    class FakeSMTP:
        sessions: list = []

        def __init__(self, host, port, timeout=None, local_hostname=None):
            if host == 'down.example.com':
                raise OSError('connection refused')
            self.cmds = []
            FakeSMTP.sessions.append((host, self.cmds))

        def ehlo_or_helo_if_needed(self):
            self.cmds.append('EHLO')

        def docmd(self, cmd):
            self.cmds.append(cmd)
            if cmd.startswith('RCPT') and 'aaa' in cmd:
                return 250, b'2.1.5 OK'
            if cmd.startswith('RCPT'):
                return 550, b'5.1.1 user unknown'
            return 250, b'OK'

        def quit(self):
            self.cmds.append('QUIT')

    got = mxprobe.probe('acme.com', ['aaa@acme.com', 'bbb@acme.com'],
                        hosts=['down.example.com', 'mx2.acme.com'], smtp_factory=FakeSMTP)
    check('verdicts in input order', got, ['accept', 'reject'])
    host, cmds = FakeSMTP.sessions[-1]
    check('second MX used after the first refused', host, 'mx2.acme.com')
    check('never DATA', any('DATA' in c for c in cmds), False)
    check('the session', cmds, ['EHLO', 'MAIL FROM:<>', 'RCPT TO:<aaa@acme.com>',
                                'RCPT TO:<bbb@acme.com>', 'QUIT'])
    check('no MX: all unknown', mxprobe.probe('nomx.com', ['x@nomx.com'], hosts=[]), ['unknown'])


def test_probe_catch_all_vulnv_error_is_unknown_not_a_verdict() -> None:
    budget = _budget()
    apify = FakeApify(garbage_verdicts={'flaky.com': 'error', 'silent.com': 'missing'})
    result = probe_catch_all(['flaky.com', 'silent.com'], apify=apify, config=_config(),
                              budget=budget)
    check('vulnv errored on the control -> Unknown, never Yes or No',
          result, {'flaky.com': 'Unknown', 'silent.com': 'Unknown'})


def test_probe_catch_all_one_rejection_out_of_three_is_enough() -> None:
    """A server that discriminates on even one address of three is not
    accept-all — `No` wins over any number of accepts, and over an
    inconclusive row. This is the mixed case the cohort's per-account notes
    describe (`rkoelbel@` rejected, `bkoelbel@` accepted for one man)."""

    class MixedApify(FakeApify):
        def run_actor(self, actor, input):
            self.calls.append((actor, dict(input)))
            addresses = sorted((e or '').strip().lower() for e in input.get('emails', []))
            verdicts = ['valid', 'invalid', None]  # None -> no row at all
            items = []
            for address, verdict in zip(addresses, verdicts):
                if verdict is None:
                    continue
                items.append({'input_email': address, 'checked': True,
                              'status': verdict, 'is_valid': verdict == 'valid',
                              'provider': 'fake', 'error': None})
            return ApifyRun(actor=actor, status='SUCCEEDED', items=items,
                             usd=round(0.002 * len(addresses), 4))

    result = probe_catch_all(['mixed.com'], apify=MixedApify(), config=_config(),
                              budget=_budget())
    check('one invalid among three -> No', result, {'mixed.com': 'No'})


def test_probe_catch_all_records_its_evidence() -> None:
    evidence: dict = {}
    probe_catch_all(['renewinginc.com'], apify=FakeApify(
        garbage_verdicts={'renewinginc.com': 'invalid'}), config=_config(),
        budget=_budget(), evidence=evidence)
    check('evidence keyed by domain', list(evidence), ['renewinginc.com'])
    check('evidence carries the three addresses actually sent',
          len(evidence['renewinginc.com']['addresses']), CONTROL_LOCALS)
    check('evidence carries the three verdicts',
          evidence['renewinginc.com']['verdicts'], ['invalid'] * CONTROL_LOCALS)


def test_probe_catch_all_budget_gate() -> None:
    over_cap = _budget(cap_usd=0.0)
    apify = FakeApify()
    check('over cap returns {} and spends nothing',
          probe_catch_all(['acme.com'], apify=apify, config=_config(), budget=over_cap), {})
    check('over cap makes no call', apify.calls, [])

    # the gate must price all three checks, not one: a cap with room for a
    # single check is NOT room for a control.
    one_check = _budget(cap_usd=_config()['unit_cost_usd']['catch_all_probe'])
    apify2 = FakeApify()
    check('a cap with room for one check refuses the three-check control',
          probe_catch_all(['acme.com'], apify=apify2, config=_config(), budget=one_check), {})
    check('and makes no call', apify2.calls, [])


def test_probe_catch_all_failed_run_never_reads_as_not_catch_all() -> None:
    # A FAILED/TIMED-OUT/ABORTED/ERROR control run also comes back with
    # `items=[]` — the exact shape a SUCCEEDED run has when nothing joined
    # back. Returning `{}` here would be silently indistinguishable from
    # "none of these domains are catch-all", and every one of them would
    # default straight to a binary Verified stamp downstream.
    budget = _budget()
    apify = FakeApify(fail_actor_substring='vulnv')
    result = probe_catch_all(['acme.com', 'brightpm.com'], apify=apify,
                              config=_config(), budget=budget)
    check('failed control run: every requested domain reads Error, not absent',
          result, {'acme.com': 'Error', 'brightpm.com': 'Error'})
    check('failed control run: still charged (the run really did spend)',
          budget.by_kind.get('catch_all_probe', 0.0) > 0, True)


# -------------------------------------- detection -> a person's own grade

def test_control_rejects_garbage_so_the_person_is_verified() -> None:
    """The regression lock on the 2026-09-15 mislabel: a domain whose
    control rejects garbage is not catch-all, and a person there whose own
    address vulnv calls 'valid' is Verified — NOT Catch-all, and not capped
    at one send a cycle."""
    domain = 'brightpm.com'
    control = probe_catch_all([domain], apify=FakeApify(garbage_verdicts={domain: 'invalid'}),
                               config=_config(), budget=_budget())
    check('control: not catch-all', control[domain], 'No')

    stage = _ledger().stage('verify')
    person = _person(_account(domain), 'Carlos', 'Diaz', email='carlos.diaz@brightpm.com')
    passed = verify([person], stage, apify=FakeApify(), config=_config(),
                     budget=_budget(), catch_all=control)
    check('person passes the ledger', passed, [person])
    check('person is Verified, not Catch-all', person.email_verification, 'Verified')
    check('person is benched', person.bench, True)
    check('no catch-all flag on a settled domain', stage._flags, [])
    check('balances', balanced(stage), True)


def test_control_accepts_garbage_so_the_person_is_catch_all() -> None:
    domain = 'catchall-realty.com'
    control = probe_catch_all([domain], apify=FakeApify(garbage_verdicts={domain: 'valid'}),
                               config=_config(), budget=_budget())
    check('control: accept-all', control[domain], 'Yes')

    stage = _ledger().stage('verify')
    person = _person(_account(domain), 'Amy', 'Chen', email='amy.chen@catchall-realty.com')
    passed = verify([person], stage, apify=FakeApify(), config=_config(),
                     budget=_budget(), catch_all=control)
    check('no ledger pass on a catch-all row', passed, [])
    check('person is Catch-all', person.email_verification, 'Catch-all')
    check('still benched and still sent', person.bench, True)
    check('stop reason', stage._stopped[0].reason, 'verify:catch_all')
    check('balances', balanced(stage), True)


def test_control_unknown_keeps_vulnvs_verdict_with_a_flag() -> None:
    """vulnv errored on the control, so the domain's state is genuinely
    unsettled. That says nothing about whether THIS person's mailbox
    exists, so the person keeps vulnv's own verdict on their own address —
    and carries a flag saying the domain was never settled."""
    domain = 'brightpm.com'
    control = probe_catch_all([domain], apify=FakeApify(garbage_verdicts={domain: 'error'}),
                               config=_config(), budget=_budget())
    check('control: unknown', control[domain], 'Unknown')

    stage = _ledger().stage('verify')
    person = _person(_account(domain), 'Carlos', 'Diaz', email='carlos.diaz@brightpm.com')
    passed = verify([person], stage, apify=FakeApify(), config=_config(),
                     budget=_budget(), catch_all=control)
    check('vulnv said valid, so the person is Verified', person.email_verification, 'Verified')
    check('and passes the ledger — an unsettled domain is not a stop', passed, [person])
    check('flagged, not stopped',
          [f.reason for f in stage._flags], ['verify:catch_all_unknown'])
    check('nothing stopped', stage._stopped, [])
    check('balances', balanced(stage), True)

    # the same unsettled domain never upgrades an invalid address either
    stage2 = _ledger().stage('verify')
    bad = _person(_account('acme.com'), 'Jane', 'Doe', email='jdoe@acme.com')
    verify([bad], stage2, apify=FakeApify(), config=_config(), budget=_budget(),
           catch_all={'acme.com': 'Unknown'})
    check('an invalid address stays Invalid on an unsettled domain',
          bad.email_verification, 'Invalid')
    check('and still carries the flag',
          [f.reason for f in stage2._flags], ['verify:catch_all_unknown'])
    check('balances', balanced(stage2), True)


def test_vendor_find_invalid_on_catch_all_is_unknown() -> None:
    """Bug sweep 2026-10-09 #10: vulnv called 28 of 28 garbage addresses at
    accept-all domains invalid, so on a domain whose control said Yes (or
    could not settle) its 'invalid' on a VENDOR's find is a guess: Unknown,
    never Invalid. Our own pattern guess, and any domain the control
    settled No, stay Invalid."""
    for state, source, want_grade, want_reason in (
            ('Yes', 'prospeo', 'Unknown', 'verify:invalid_on_catch_all'),
            ('Unknown', 'anymailfinder', 'Unknown', 'verify:invalid_on_catch_all'),
            ('No', 'prospeo', 'Invalid', 'verify:invalid'),
            ('Yes', 'convention', 'Invalid', 'verify:invalid')):
        stage = _ledger().stage('verify')
        person = _person(_account('acme.com'), 'Jane', 'Doe', email='jdoe@acme.com')
        person.email_source = source
        passed = verify([person], stage, apify=FakeApify(), config=_config(), budget=_budget(),
                         catch_all={'acme.com': state})
        label = f'invalid, control {state}, found by {source}'
        check(f'{label}: grade', person.email_verification, want_grade)
        check(f'{label}: stop', [s.reason for s in stage._stopped], [want_reason])
        check(f'{label}: never passes, never benched', (passed, person.bench), ([], False))
        check(f'{label}: balances', balanced(stage), True)


def test_catch_all_then_verify_end_to_end() -> None:
    """The one path the unit instructions call out explicitly: a catch-all
    domain's candidate is built and passed on at station 3 with NO verify
    spend, and only gets its real, non-binary verdict — 'Catch-all', still
    benched and sent — at station 5."""
    account = _account('catchall-realty.com', email_convention='first.last')
    person = _person(account, 'Amy', 'Chen')
    catch_all = {'catchall-realty.com': 'Yes'}
    budget = _budget()

    conv_stage = _ledger().stage('convention')
    conv_apify = FakeApify()
    passed, stopped = apply_convention([person], conv_stage, apify=conv_apify,
                                        config=_config(), budget=budget, catch_all=catch_all)
    check('e2e: convention passes the catch-all row', passed, [person])
    check('e2e: convention spends no verify credit', conv_apify.calls, [])
    check('e2e: convention balances', balanced(conv_stage), True)

    verify_stage = _ledger().stage('verify')
    verify_apify = FakeApify()
    verified = verify([person], verify_stage, apify=verify_apify, config=_config(),
                       budget=budget, catch_all=catch_all)
    check('e2e: verify does not ledger-pass a catch-all row', verified, [])
    check('e2e: final state is Catch-all', person.email_verification, 'Catch-all')
    check('e2e: still benched/sent', person.bench, True)
    check('e2e: verify balances', balanced(verify_stage), True)


def test_waterfall_contract() -> None:
    """`len(arrive) == len(passed) + len(stopped)`, and `stopped` is
    exactly what the finders station would receive next
    (`context/process/e2e-tests.md` §5)."""
    acme = _account('acme.com', known_emails=list(_ACME_KNOWN))
    nopat = _account('noknown.com')
    people = [
        _person(acme, 'John', 'Smith'),      # passes (valid)
        _person(acme, 'Jane', 'Doe'),        # not_verified
        _person(nopat, 'Grace', 'Hopper'),   # no_pattern
    ]
    stage = _ledger().stage('convention')
    passed, stopped = apply_convention(list(people), stage, apify=FakeApify(),
                                        config=_config(), budget=_budget(), catch_all={})
    check('waterfall: arrived == passed + stopped', len(people), len(passed) + len(stopped))
    check('waterfall: passed are exactly the valid ones', passed, [people[0]])
    # order isn't part of the contract (inline stops land before the
    # batched not_verified pass), so compare by identity, not position.
    check('waterfall: stopped are exactly the misses',
          sorted(stopped, key=lambda p: p.ledger_id),
          sorted([people[1], people[2]], key=lambda p: p.ledger_id))
    check('waterfall: every stopped row carries a coded reason',
          all(s.reason.startswith('convention:') for s in stage._stopped), True)
    check('waterfall: balances', balanced(stage), True)


def main() -> int:
    for fn in (
        test_build_all_patterns,
        test_learn,
        test_learn_counts_only_addresses_at_its_domain,
        test_mail_domain_needs_two_shared_addresses,
        test_convention_guess_goes_to_the_shared_mail_domain,
        test_convention_no_pattern,
        test_convention_unbuildable,
        test_convention_not_verified,
        test_convention_budget_exceeded,
        test_convention_pattern_learned_flag,
        test_convention_skips_learning_when_attio_already_has_a_pattern,
        test_convention_catch_all_flag_and_no_verify_spend,
        test_verify_verified,
        test_verify_invalid,
        test_verify_unknown,
        test_verify_catch_all,
        test_verify_budget_exceeded,
        test_verify_run_failure_stops_everyone_verify_error,
        test_verify_catch_all_probe_failed_withholds_verified_stamp,
        test_garbage_locals_are_random_and_the_right_shape,
        test_probe_catch_all_garbage_rejected_is_not_catch_all,
        test_probe_catch_all_garbage_accepted_is_catch_all,
        test_probe_catch_all_vulnv_error_is_unknown_not_a_verdict,
        test_probe_catch_all_mx_can_say_yes,
        test_mxprobe_classify_and_session,
        test_probe_catch_all_one_rejection_out_of_three_is_enough,
        test_probe_catch_all_records_its_evidence,
        test_probe_catch_all_budget_gate,
        test_probe_catch_all_failed_run_never_reads_as_not_catch_all,
        test_control_rejects_garbage_so_the_person_is_verified,
        test_control_accepts_garbage_so_the_person_is_catch_all,
        test_control_unknown_keeps_vulnvs_verdict_with_a_flag,
        test_vendor_find_invalid_on_catch_all_is_unknown,
        test_catch_all_then_verify_end_to_end,
        test_waterfall_contract,
    ):
        fn()
    if FAILURES:
        print(f"{len(FAILURES)} FAILED\n")
        for f in FAILURES:
            print(f"  - {f}\n")
        return 1
    print("all convention/verify tests passed")
    return 0


if __name__ == '__main__':
    sys.exit(main())
