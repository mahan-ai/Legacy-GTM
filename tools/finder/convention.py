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
instead, via `convention:no_pattern`. Re-measured 2026-10-08 on the
residual: 50 people whose lookup failed (`convention:no_pattern` /
`finder:not_found` since 10-05, still no sendable email), on domains whose
own MX rejects a garbage address. The 6 most common patterns (first,
first.last, firstlast, flast, f.last, first_last) gave 0 valid of 300
($0.49 of vulnv), and the MXs themselves rejected all 300 at RCPT as "no
such user". Bar to build the step: 8% at under $0.03 a find. Not built.

Catch-all domains are the one place a candidate is never verified: SMTP
can't confirm a mailbox on a domain that accepts anything, so spending a
credit there would only ever say "valid" and mean nothing. The candidate
is still built and still passed on, with `email_source='convention'` —
station 5 (`verify.py`) is what actually grades it `Catch-all`.
`probe_catch_all`'s map holds a third state, `'Error'`, for a domain whose
control run itself failed — that is NOT the same as "not catch-all" and
`verify.py` is what withholds the Verified stamp for it, never this
module (this module only skips a KNOWN 'Yes' when deciding whether to
spend a verify credit at all).

**Catch-all is decided by a garbage-address control on the same verifier
the run grades people with** (2026-09-15, Luka;
`context/process/decisions.md` 23:15), **plus, since 2026-10-08, the
domain's own mail server asked about the same garbage addresses**
(`mxprobe.py`): vulnv resolves accept-all servers itself, so on its own the
control could never say yes (`probe_catch_all`). `sumitr_mardy~email-verifier` used
to be the decider and was wrong: on the pinned cohort it answered
"accept-all: Yes" for all five domains while `vulnv~email-validator`
rejected every one of fifteen random 12-character locals on the same
domains as invalid. A domain that rejects a mailbox nobody owns is not
accept-all, so those five accounts — and every person at them — were
mislabelled `Catch-all` and then capped at one send per cycle by the
planner. The `sumitr_mardy` actor is no longer called anywhere in this
tool; nothing else read its result.

Imports nothing from `.apify`, `.finders`, `.roster` or `.rank` by design —
this station only ever sees a `Person`/`Account` and an injected Apify
client with one method, `run_actor`.
"""
from __future__ import annotations

import random
import string
import unicodedata
from collections import Counter
from concurrent.futures import ThreadPoolExecutor

from ..ingest.normalize import FREE_EMAIL_DOMAINS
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
    guessing isn't worth the verifier spend and is out of scope).
    Only addresses AT `domain` count (bug sweep 2026-10-09 #26: patterns
    were learned from other companies' addresses, e.g. brandon@cbrealty.com
    teaching `first` to chicagoapartmentfinders.com)."""
    at = '@' + (bare_domain(domain) or domain)
    known = [k for k in known or [] if (k[2] or '').strip().lower().endswith(at)]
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


def _ceiling(apify, budget) -> dict:
    """`run_actor`'s hard ceiling, what is left of the budget, for a client
    that takes one (`ApifyClient`); the fixture and treg stand-ins bill
    nothing and get none. `apify.charge_ceiling`'s rule, copied here so
    this station imports nothing from `.apify` (module docstring)."""
    if not getattr(apify, 'takes_max_charge', False):
        return {}
    return {'max_charge_usd': budget.cap_usd - budget.spent_usd}


def _vulnv_cost(run: ApifyRun, budget, kind: str) -> float:
    """What Apify billed for a vulnv run; only when it reported nothing,
    the floor at vulnv's prices: $0.002 a result plus $0.00005 a run
    (2026-10-14 audit); $0 for a run that was never created."""
    return run.billed_or(budget.estimate(kind, len(run.items)) + budget.estimate('verify_run'))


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


CONTROL_LOCALS = 3
_CONTROL_LOCAL_LEN = 12


def garbage_locals(n: int = CONTROL_LOCALS, *, rng: random.Random | None = None) -> list[str]:
    """`n` random lowercase local parts, 12 characters each — addresses no
    human has ever owned. 12 characters of `[a-z]` is ~5.7e16 possibilities,
    so a collision with a real mailbox is not a risk worth engineering
    around; freshly drawn per domain per run so a server that remembers one
    probe can't learn it."""
    r = rng or random
    return [''.join(r.choice(string.ascii_lowercase) for _ in range(_CONTROL_LOCAL_LEN))
            for _ in range(n)]


def mx_accepts_all(verdicts: list[str] | None) -> bool:
    """The domain's own server accepted every garbage address at RCPT."""
    return bool(verdicts) and all(v == 'accept' for v in verdicts)


def probe_catch_all(domains: list[str], *, apify, config: dict, budget,
                     rng: random.Random | None = None,
                     evidence: dict | None = None,
                     mx_probe=None) -> dict[str, str]:
    """Is each domain genuinely accept-all? Decided by ONE control and one
    only: `CONTROL_LOCALS` (3) random 12-character local parts per domain,
    pushed through `vulnv~email-validator` — the same actor `verify.py`
    grades real people with — in one batched call.

    - every control address `valid` -> `'Yes'` (a server that accepts three
      mailboxes nobody owns accepts anything)
    - ANY control address `invalid` -> `'No'` (a server that rejects a
      mailbox nobody owns is discriminating, so its `valid` on a real
      address means something)
    - anything else (vulnv errored, `checked is False`, or no row joined
      back) -> `'Unknown'` — a retry candidate, never a verdict

    `sumitr_mardy~email-verifier`'s own accept-all flag is NOT consulted and
    is no longer called at all: it said `Yes` on all five pinned-cohort
    domains that this control rejects on every one of fifteen garbage
    addresses (module docstring, `tools/finder/runs/2026-09-15-catchall-step0.json`).

    Cost is `CONTROL_LOCALS` verifier checks per domain, metered on the
    run's `catch_all_probe` kind (whose unit cost IS vulnv's $0.002), once
    per account per cycle — the caller decides which domains need it at all
    (`Account.catch_all is None or 'Unknown'`).

    Pass `evidence` to collect `{domain: {'addresses': [...], 'verdicts':
    [...]}}` for the run report; the return value stays the plain verdict
    map every call site already reads.

    **The control could never say yes through vulnv alone (measured
    2026-10-08).** vulnv is a binary validator (`valid` / `invalid` /
    `invalid_format` / `error`, its README) that resolves accept-all
    servers itself: on 28 of our domains whose own MX accepted a garbage
    address at RCPT, vulnv called all 28 garbage addresses `invalid`
    (Icypeas and Enrow agreed on 28 and 27). So `mx_probe` (`mxprobe.probe`,
    free, `(domain, addresses) -> ['accept'|'reject'|'unknown', ...]`) asks
    the domain's own server about the SAME three addresses: it accepting all
    three is `'Yes'` whatever vulnv says (a server that takes three mailboxes
    nobody owns takes anything). Its answers ride in `evidence[d]['mx']`.
    Without `mx_probe` (tests, the run path, a host with port 25 closed:
    every answer `unknown`) the verdict is vulnv's alone, as before.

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
    checks = len(seen) * CONTROL_LOCALS
    if budget.would_exceed('catch_all_probe', checks):
        return {}

    r = rng or random.Random()
    by_domain: dict[str, list[str]] = {
        d: [f'{local}@{d}' for local in garbage_locals(rng=r)] for d in seen
    }
    emails = [address for d in seen for address in by_domain[d]]

    run: ApifyRun = apify.run_actor(config['apify']['verifier_actor'], {'emails': emails},
                                    **_ceiling(apify, budget))
    budget.charge('catch_all_probe', n=checks, usd=_vulnv_cost(run, budget, 'catch_all_probe'))

    if run.status != 'SUCCEEDED':
        # The run failed outright (FAILED/TIMED-OUT/ABORTED/ERROR), so
        # `run.items` is `[]` — the exact same shape a SUCCEEDED run
        # returns when it has nothing to say about any of them. Returning
        # `{}` here would be silently indistinguishable from that, and
        # every domain would default straight to a binary Verified stamp
        # downstream (process rule 6). `'Error'` is a state of its own —
        # `verify.py` reads it in and withholds the Verified stamp instead
        # of guessing either way.
        return {d: 'Error' for d in seen}

    rows: dict[str, dict] = {}
    for item in run.items:
        key = (item.get('input_email') or '').strip().lower()
        if key:
            rows[key] = item

    mx: dict[str, list[str]] = {}
    if mx_probe is not None:
        with ThreadPoolExecutor(max_workers=max(1, min(8, len(seen)))) as pool:
            for d, answer in zip(seen, pool.map(lambda d: _safe_mx(mx_probe, d, by_domain[d]), seen)):
                mx[d] = answer

    result: dict[str, str] = {}
    for d in seen:
        verdicts = [_vulnv_verdict(rows.get(a.strip().lower())) for a in by_domain[d]]
        if evidence is not None:
            evidence[d] = {'addresses': by_domain[d], 'verdicts': verdicts}
            if d in mx:
                evidence[d]['mx'] = mx[d]
        if mx_accepts_all(mx.get(d)):
            result[d] = 'Yes'
        elif any(v == 'invalid' for v in verdicts):
            result[d] = 'No'
        elif all(v == 'valid' for v in verdicts):
            result[d] = 'Yes'
        else:
            result[d] = 'Unknown'
    return result


def _safe_mx(mx_probe, domain: str, addresses: list[str]) -> list[str]:
    """The MX answers, or all `unknown` when the probe itself raises: a
    failed second opinion never fails the control."""
    try:
        answer = list(mx_probe(domain, addresses))
    except Exception:  # noqa: BLE001
        return ['unknown'] * len(addresses)
    return answer if len(answer) == len(addresses) else ['unknown'] * len(addresses)


def mail_domain(account: Account) -> str:
    """Where this account's mail lives: the domain at least 2 of its own
    Verified `known_emails` share (ties go to the website domain), else
    `account.domain`. Reach leak 2026-10-09: humphreymanagement.com's mail
    is on hrehllc.com, texasbmg.com's on baymgmtgroup.com — guesses built on
    the website domain were rejected every time. A free-mail host
    (gmail.com, ...) never counts: staff on personal gmail would otherwise
    send guesses to strangers' mailboxes."""
    hosts = Counter((e or '').strip().lower().rsplit('@', 1)[-1]
                    for _, _, e in account.known_emails if '@' in (e or ''))
    for free in FREE_EMAIL_DOMAINS & set(hosts):
        del hosts[free]
    top, n = (hosts.most_common(1) or [('', 0)])[0]
    return top if n >= 2 and hosts[bare_domain(account.domain) or ''] < n else account.domain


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
        host = mail_domain(account)  # where the guess is built and verified

        if budget.would_exceed('verify', 1):
            stage.stop(person, 'convention:budget_exceeded')
            stopped.append(person)
            continue

        if domain not in pattern_by_domain:
            if account.email_convention:
                pattern_by_domain[domain] = account.email_convention
            else:
                learned = learn(host, account.known_emails)
                pattern_by_domain[domain] = learned
                if learned:
                    learned_this_run.add(domain)

        pattern = pattern_by_domain[domain]
        if not pattern:
            stage.stop(person, 'convention:no_pattern')
            stopped.append(person)
            continue

        candidate = build(pattern, person.first_name, person.last_name, host)
        if candidate is None:
            stage.stop(person, 'convention:unbuildable')
            stopped.append(person)
            continue

        if domain in learned_this_run:
            stage.flag(person, 'convention:pattern_learned', detail=pattern)
            learned_this_run.discard(domain)  # only the first person of this domain

        person.email = candidate
        person.email_source = 'convention'

        if catch_all.get(host) == 'Yes':
            stage.flag(person, 'convention:catch_all_domain')
            stage.pass_on(person)
            passed.append(person)
        else:
            to_verify.append(person)

    if to_verify:
        run: ApifyRun = apify.run_actor(
            config['apify']['verifier_actor'], {'emails': [p.email for p in to_verify]},
            **_ceiling(apify, budget))
        budget.charge('verify', n=len(to_verify), usd=_vulnv_cost(run, budget, 'verify'))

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
