"""
tools/finder/convention.py — station 3: learn each account's email
convention, build a candidate for every ranked name, and batch-verify the
candidates that need it.

Two ways a domain's pattern gets used, and only two: `Account
.email_convention` (Attio already holds a pattern for this domain — used
directly, `learn()` never runs) or `learn()` over `Account.known_emails`
(VERIFIED addresses Attio already holds for the domain, loaded by
`accounts.load_known_emails`). Bake-off, 2026-09-10: a learned pattern
verified 46% of the time, three blind guesses only 11% — not worth a
verify credit, so there is no fallback here to "try common patterns" when
neither source has an answer; that person's row moves on to `finders`
instead, via `convention:no_pattern`.

Catch-all domains are the one place a candidate is never verified: SMTP
can't confirm a mailbox on a domain that accepts anything, so spending a
credit there would only ever say "valid" and mean nothing. The candidate
is still built and still passed on, with `email_source='convention'` —
station 5 (`verify.py`) is what actually grades it `Catch-all`.
`probe_catch_all`'s map holds a third state, `'Error'`, for a domain whose
probe run itself failed — that is NOT the same as "not catch-all" and
`verify.py` is what withholds the Verified stamp for it, never this
module (this module only skips a KNOWN 'Yes' when deciding whether to
spend a verify credit at all).

Imports nothing from `.apify`, `.finders`, `.roster` or `.rank` by design —
this station only ever sees a `Person`/`Account` and an injected Apify
client with one method, `run_actor`.
"""
from __future__ import annotations

import unicodedata

from .models import Account, ApifyRun, Person, bare_domain

PATTERNS: tuple[str, ...] = (
    'first.last', 'flast', 'first', 'firstlast', 'first_last', 'first-last',
    'firstl', 'first.l', 'f.last', 'f_last', 'f-last', 'last', 'lastfirst',
    'last.first', 'lastf', 'last.f',
)

# pattern -> (template, needs_first, needs_last). `needs_first`/`needs_last`
# say whether the template reads a token DERIVED from that name part
# ('first' or its initial 'f'; 'last' or its initial 'l') — an initial still
# needs the full name part to exist, there's no such thing as the initial
# of nothing.
_TEMPLATES: dict[str, tuple[str, bool, bool]] = {
    'first.last':  ('{first}.{last}', True, True),
    'flast':       ('{f}{last}', True, True),
    'first':       ('{first}', True, False),
    'firstlast':   ('{first}{last}', True, True),
    'first_last':  ('{first}_{last}', True, True),
    'first-last':  ('{first}-{last}', True, True),
    'firstl':      ('{first}{l}', True, True),
    'first.l':     ('{first}.{l}', True, True),
    'f.last':      ('{f}.{last}', True, True),
    'f_last':      ('{f}_{last}', True, True),
    'f-last':      ('{f}-{last}', True, True),
    'last':        ('{last}', False, True),
    'lastfirst':   ('{last}{first}', True, True),
    'last.first':  ('{last}.{first}', True, True),
    'lastf':       ('{last}{f}', True, True),
    'last.f':      ('{last}.{f}', True, True),
}


def _fold(value: str) -> str:
    """Lowercased, non-ASCII folded to its closest ASCII letters (NFKD
    decompose, then drop what doesn't survive an ascii encode), apostrophes
    and spaces removed: `"O'Brien"` -> `"obrien"`, `"José María"` ->
    `"josemaria"`."""
    if not value:
        return ''
    folded = unicodedata.normalize('NFKD', value).encode('ascii', 'ignore').decode('ascii')
    return folded.replace("'", '').replace(' ', '').lower()


def build(pattern: str, first: str, last: str, domain: str) -> str | None:
    """Renders one candidate local part from the pattern's tokens and joins
    it to `domain`. `None` (the `convention:unbuildable` case) when
    `pattern` reads a name part — `first`/`f` or `last`/`l` — this person
    doesn't have, or when `pattern` isn't one of `PATTERNS` at all; never a
    crash on either."""
    entry = _TEMPLATES.get(pattern)
    if entry is None:
        return None
    template, needs_first, needs_last = entry
    nf, nl = _fold(first), _fold(last)
    if needs_first and not nf:
        return None
    if needs_last and not nl:
        return None
    local = template.format(first=nf, last=nl, f=nf[:1], l=nl[:1])
    host = bare_domain(domain) or domain
    return f'{local}@{host}'


def learn(domain: str, known: list[tuple[str, str, str]]) -> str | None:
    """The pattern matching the MOST `(first, last, email)` triples Attio
    already holds for `domain`, ties broken by `PATTERNS` order. `None` on
    zero matches (including an empty `known`) — never guessed from one weak
    signal, and never a fall back to "try three common patterns" (bake-off,
    2026-09-10: 46% verified with a learned pattern, 11% blind; blind
    guessing isn't worth the verifier spend and is out of scope)."""
    if not known:
        return None
    counts: dict[str, int] = {}
    for pattern in PATTERNS:
        hits = 0
        for first, last, email in known:
            candidate = build(pattern, first, last, domain)
            if candidate is None:
                continue
            want = (email or '').strip().lower().split('@', 1)[0]
            if candidate.split('@', 1)[0] == want:
                hits += 1
        if hits:
            counts[pattern] = hits
    if not counts:
        return None
    best = max(counts.values())
    for pattern in PATTERNS:
        if counts.get(pattern) == best:
            return pattern
    return None  # unreachable: counts is non-empty and drawn only from PATTERNS


def _vulnv_verdict(item: dict | None) -> str:
    """`vulnv~email-validator`'s row -> `'valid'` / `'invalid'` /
    `'unknown'`. `checked is False`, an `error`, or no row at all (the join
    on `input_email` came up empty) all read as `'unknown'` — nothing
    definite to say, never guessed either way. Kept as its own copy in both
    `convention.py` and `verify.py` rather than a cross-import, so neither
    station depends on the other (module docstring)."""
    if item is None:
        return 'unknown'
    if item.get('checked') is False or item.get('error'):
        return 'unknown'
    status = item.get('status')
    return status if status in ('valid', 'invalid') else 'unknown'


def probe_catch_all(domains: list[str], *, apify, config: dict, budget) -> dict[str, str]:
    """One batched probe of `sumitr_mardy~email-verifier` across every
    domain in `domains` — the caller decides which ones need it at all
    (`Account.catch_all is None or 'Unknown'`; a domain Attio already
    marked 'Yes' or 'No' doesn't need re-probing).

    Response mapping (`context/research/data/finder-bakeoff-2026-09-10/
    e7_catchall_scan.json`): `sub_status == 'catch_all'` or
    `checks.catch_all is True` -> `'Yes'`; `status == 'invalid'` or
    `sub_status == 'mailbox_not_found'` -> `'No'`; anything else
    (`smtp_timeout`, greylisted, no MX) -> `'Unknown'` — a retry candidate,
    never a verdict (148 of the TAM's 1,090 domains read exactly this way).

    Returns `{}` outright when the batch would exceed the run's soft cap —
    every domain then reads as absent, which every caller treats the same
    as `'Unknown'`. That is fine for "we chose not to probe"; it would NOT
    be fine for "we tried and the run itself blew up", which is why a
    failed run (below) never returns `{}` for the domains it was actually
    asked about.
    """
    seen: list[str] = []
    for d in domains:
        host = bare_domain(d) or d
        if host and host not in seen:
            seen.append(host)
    if not seen:
        return {}
    if budget.would_exceed('catch_all_probe', len(seen)):
        return {}

    probe_local = config['apify']['catch_all_probe_local']
    emails = [f'{probe_local}@{d}' for d in seen]
    run: ApifyRun = apify.run_actor(config['apify']['catch_all_actor'], {'emails': emails})
    budget.charge('catch_all_probe', n=len(seen), usd=run.usd)

    if run.status != 'SUCCEEDED':
        # The run failed outright (FAILED/TIMED-OUT/ABORTED/ERROR), so
        # `run.items` is `[]` — the exact same shape a SUCCEEDED run
        # returns when nothing in the batch is catch-all. Returning `{}`
        # here would be silently indistinguishable from that, and every
        # domain would default straight to a binary Verified stamp
        # downstream (process rule 6). `'Error'` is a state of its own —
        # `verify.py` reads it in and withholds the Verified stamp instead
        # of guessing either way.
        return {d: 'Error' for d in seen}

    result: dict[str, str] = {}
    for item in run.items:
        domain = bare_domain(item.get('domain')) or bare_domain(item.get('email'))
        if not domain:
            continue
        sub_status = item.get('sub_status')
        checks = item.get('checks') or {}
        if sub_status == 'catch_all' or checks.get('catch_all') is True:
            result[domain] = 'Yes'
        elif item.get('status') == 'invalid' or sub_status == 'mailbox_not_found':
            result[domain] = 'No'
        else:
            result[domain] = 'Unknown'
    return result


def apply_convention(people: list[Person], stage, *, apify, config: dict, budget,
                      catch_all: dict[str, str]) -> tuple[list[Person], list[Person]]:
    """`stage.arrive(people)`, then per person, in this order: the run's
    soft cap, whether a pattern is known or learnable, whether `build()`
    can render one — and everyone left, one batched verify call.

    A catch-all domain short-circuits the verify step: the candidate is
    built and passed on with `email_source='convention'` and no verify
    spend (module docstring) — station 5 grades it, not this one.

    Returns `(passed, stopped)`. `stopped` is exactly the input the finders
    station receives next — a stop here means "no email from this rung",
    not "discarded" (`context/process/e2e-tests.md` §5: convention arrived
    250, passed 58, finders arrived 192).
    """
    stage.arrive(people)

    passed: list[Person] = []
    stopped: list[Person] = []
    pattern_by_domain: dict[str, str | None] = {}
    learned_this_run: set[str] = set()
    to_verify: list[Person] = []

    for person in people:
        account: Account = person.account
        domain = account.domain

        if budget.would_exceed('verify', 1):
            stage.stop(person, 'convention:budget_exceeded')
            stopped.append(person)
            continue

        if domain not in pattern_by_domain:
            if account.email_convention:
                pattern_by_domain[domain] = account.email_convention
            else:
                learned = learn(domain, account.known_emails)
                pattern_by_domain[domain] = learned
                if learned:
                    learned_this_run.add(domain)

        pattern = pattern_by_domain[domain]
        if not pattern:
            stage.stop(person, 'convention:no_pattern')
            stopped.append(person)
            continue

        candidate = build(pattern, person.first_name, person.last_name, domain)
        if candidate is None:
            stage.stop(person, 'convention:unbuildable')
            stopped.append(person)
            continue

        if domain in learned_this_run:
            stage.flag(person, 'convention:pattern_learned', detail=pattern)
            learned_this_run.discard(domain)  # only the first person of this domain

        person.email = candidate
        person.email_source = 'convention'

        if catch_all.get(domain) == 'Yes':
            stage.flag(person, 'convention:catch_all_domain')
            stage.pass_on(person)
            passed.append(person)
        else:
            to_verify.append(person)

    if to_verify:
        run: ApifyRun = apify.run_actor(
            config['apify']['verifier_actor'], {'emails': [p.email for p in to_verify]})
        budget.charge('verify', n=len(to_verify), usd=run.usd)

        by_email: dict[str, dict] = {}
        for item in run.items:
            key = (item.get('input_email') or '').strip().lower()
            if key:
                by_email[key] = item

        for person in to_verify:
            verdict = _vulnv_verdict(by_email.get((person.email or '').strip().lower()))
            if verdict == 'valid':
                stage.pass_on(person)
                passed.append(person)
            else:
                person.email = None
                person.email_source = None
                stage.stop(person, 'convention:not_verified')
                stopped.append(person)

    return passed, stopped
