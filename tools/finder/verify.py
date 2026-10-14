"""
tools/finder/verify.py — station 5: the one true verify pass every address
gets before it can be marked Verified, batched through Apify's
`vulnv~email-validator` at $0.002 each (`decisions.md`: "Apify
`vulnv/email-validator` only, no new account").

`vulnv`'s row for ONE address carries no catch-all signal of its own — it is
`{input_email, email, checked, is_valid, status, provider, error}`, nothing
about whether the domain accepts anything. The domain-level answer comes
from `convention.probe_catch_all`, which asks the SAME actor about three
random 12-character locals nobody owns: reject any one of them and the
domain discriminates, so a 'valid' here means a real mailbox; accept all
three and 'valid' means nothing. This function reads that control's verdict
in as `catch_all`.

**A person's own grade follows vulnv's verdict on their own address**
(2026-09-15, `decisions.md` 23:15) — `valid` -> Verified, `invalid` ->
Invalid — and `Catch-all` is reached ONLY when the control proved the domain
accept-all. Until that day the decider was `sumitr_mardy~email-verifier`'s
accept-all flag, which claimed Yes on five cohort domains the control
rejects outright; every person at them was graded Catch-all off a domain
flag that was simply wrong.

A `verify:catch_all` stop is NOT a discard. The person keeps the address,
`bench=True`, and still reaches the hand-off CSV — with
`email_verification='Catch-all'` (`decisions.md`: catch-all domains are
sent, one per account per cycle, tracked as their own state). Only the
ledger *pass* is withheld here, because a binary "verified" on a domain
that accepts anything would be a lie about what SMTP actually confirmed.

Imports nothing from `.apify`, `.convention`, `.finders` or `.roster` by
design — this station only ever sees a `Person` and an injected Apify
client with one method, `run_actor`.
"""
from __future__ import annotations

from .models import ApifyRun, Person, bare_domain

# Where an address comes from when no vendor found it: our own pattern
# guess, or the address already on the Attio record. Anything else is a
# finder vendor's name.
_OWN_SOURCES = (None, 'convention', 'on_file')


def _domain_of(email: str | None) -> str | None:
    """The bare host after the `@`, or `None` — unlike `bare_domain`, which
    only strips a scheme/`www.`/path off an already-host-shaped string and
    has no notion of an email's local part, so the split happens here
    before handing the remainder to it."""
    if not email or '@' not in email:
        return None
    return bare_domain(email.rsplit('@', 1)[1])


def _ceiling(apify, budget) -> dict:
    """`run_actor`'s hard ceiling, what is left of the budget, for a client
    that takes one (`ApifyClient`); the fixture and treg stand-ins bill
    nothing and get none. `apify.charge_ceiling`'s rule, copied here so
    this station imports nothing from `.apify` (module docstring)."""
    if not getattr(apify, 'takes_max_charge', False):
        return {}
    return {'max_charge_usd': budget.cap_usd - budget.spent_usd}


def _vulnv_verdict(item: dict | None) -> str:
    """`vulnv~email-validator`'s row -> `'valid'` / `'invalid'` /
    `'unknown'`. `checked is False`, an `error`, or no row at all (the join
    on `input_email` came up empty) all read as `'unknown'` — nothing
    definite to say, never guessed either way. Kept as its own copy in both
    `verify.py` and `convention.py` rather than a cross-import, so neither
    station depends on the other (module docstring)."""
    if item is None:
        return 'unknown'
    if item.get('checked') is False or item.get('error'):
        return 'unknown'
    status = item.get('status')
    return status if status in ('valid', 'invalid') else 'unknown'


def verify(people: list[Person], stage, *, apify, config: dict, budget,
           catch_all: dict[str, str]) -> list[Person]:
    """`stage.arrive(people)`, one batched verify call joined back on
    `input_email` (never on list order), then per person:

    - `status == 'valid'` and the domain is not catch-all -> `Verified`,
      `bench=True`, `pass_on`.
    - `status == 'valid'` and `catch_all[domain] == 'Yes'` -> `'Catch-all'`,
      `bench=True`, `stop(..., 'verify:catch_all')` — still sent, see the
      module docstring.
    - `status == 'valid'` and `catch_all[domain] == 'Error'` (the control
      run itself failed, `convention.probe_catch_all`) -> `'Unknown'`,
      `bench=False`, `stop(..., 'verify:catch_all_probe_failed')` — a
      binary "valid" is never enough on its own when we don't actually know
      whether the domain is catch-all; distinct from the plain
      `verify:unknown` below so a report can tell "vulnv had nothing to
      say" apart from "the catch-all control crashed".
    - `status == 'invalid'` -> `'Invalid'`, `bench=False`,
      `verify:invalid`, except on an address a finder VENDOR found at a
      domain whose control said `'Yes'` or `'Unknown'`: there it is
      `'Unknown'`, `verify:invalid_on_catch_all` (2026-10-09: vulnv called
      28 of 28 garbage addresses at accept-all domains invalid, so its
      'invalid' there is a guess and never overrules the vendor). Our own
      pattern guess and an address on file stay `Invalid`.
    - `checked is False`, an `error`, or a missing result row -> `'Unknown'`,
      `bench=False`, `verify:unknown`.

    `catch_all[domain] == 'Unknown'` (the control ran, rejected none of the
    three garbage locals, but didn't get a definite `valid` on all of them
    either) is NOT a stop and never downgrades anyone: the person keeps
    vulnv's own verdict on their own address and carries the flag
    `verify:catch_all_unknown` so the report can say which grades rest on a
    domain we couldn't settle. A control failing says nothing about whether
    this person's mailbox exists.

    `budget.would_exceed('verify', n)` is checked once, before the call —
    over cap stops everyone `verify:budget_exceeded` and spends nothing.

    If the verify run itself fails (`run.status != 'SUCCEEDED'` —
    FAILED/TIMED-OUT/ABORTED/ERROR), `run.items` comes back `[]`, which
    reads identically to "every address checked out unknown". That is a
    lie — the run never actually checked anything — so this stops
    everyone `verify:error` instead of silently grading every address
    `Unknown` (mirrors `roster.harvest`'s `roster:actor_failed` check on the
    same kind of `ApifyRun`).
    """
    stage.arrive(people)
    if not people:
        return []

    if budget.would_exceed('verify', len(people)):
        for person in people:
            stage.stop(person, 'verify:budget_exceeded')
        return []

    run: ApifyRun = apify.run_actor(
        config['apify']['verifier_actor'], {'emails': [p.email for p in people]},
        **_ceiling(apify, budget))
    # What Apify billed; only when it reported nothing, the floor at vulnv's
    # prices: $0.002 a result plus $0.00005 a run (2026-10-14 audit).
    floor = budget.estimate('verify', len(run.items)) + budget.estimate('verify_run')
    budget.charge('verify', n=len(people), usd=run.billed_or(floor))

    if run.status != 'SUCCEEDED':
        detail = (run.error or '')[:200]
        for person in people:
            stage.stop(person, 'verify:error',
                       detail=f'{run.status}: {detail}' if detail else run.status)
        return []

    by_email: dict[str, dict] = {}
    for item in run.items:
        key = (item.get('input_email') or '').strip().lower()
        if key:
            by_email[key] = item

    passed: list[Person] = []
    for person in people:
        item = by_email.get((person.email or '').strip().lower())
        verdict = _vulnv_verdict(item)
        domain = _domain_of(person.email) or person.account.domain
        catch_all_state = catch_all.get(domain)
        is_catch_all = catch_all_state == 'Yes'

        if verdict == 'invalid' and catch_all_state in ('Yes', 'Unknown') \
                and person.email_source not in _OWN_SOURCES:
            # a vendor found it; on a server that accepts anything (or one
            # whose control could not settle) vulnv's 'invalid' is a guess
            # (bug sweep 2026-10-09 #10): Unknown, never Invalid
            person.email_verification = 'Unknown'
            person.bench = False
            stage.stop(person, 'verify:invalid_on_catch_all',
                       detail=f'{person.email_source} found it; catch_all {catch_all_state}')
        elif verdict == 'invalid':
            person.email_verification = 'Invalid'
            person.bench = False
            stage.stop(person, 'verify:invalid')
        elif verdict == 'unknown':
            person.email_verification = 'Unknown'
            person.bench = False
            stage.stop(person, 'verify:unknown')
        elif catch_all_state == 'Error':
            # verdict == 'valid' here, but the domain's catch-all state is
            # unknown for a reason worse than "inconclusive control" — the
            # control run itself never finished, so NO domain in that batch
            # got an answer. Never treat this the same as a genuinely-run
            # `'Unknown'`, which IS graded Verified (and flagged) below.
            person.email_verification = 'Unknown'
            person.bench = False
            stage.stop(person, 'verify:catch_all_probe_failed')
        elif is_catch_all:
            person.email_verification = 'Catch-all'
            person.bench = True
            stage.stop(person, 'verify:catch_all')
        else:
            person.email_verification = 'Verified'
            person.bench = True
            stage.pass_on(person)
            passed.append(person)

        if catch_all_state == 'Unknown':
            # Informational only — the grade above already stands on
            # vulnv's own verdict for this address. Flagged so a run report
            # can separate "Verified on a domain we proved discriminates"
            # from "Verified on a domain whose control was inconclusive".
            stage.flag(person, 'verify:catch_all_unknown')

    return passed
