"""
tools/planner/fill.py — node 4, `context/process/04-decision-layer.md`
(C6, `context/process/15-process-upgrade-build.md`).

Turns the picked accounts' people bank into one batch of picks. The order is
the point:

  1. **Persona groups people.** Every banked person gets a persona (on
     record, else `tools.finder.persona.persona_for_title(job_title)`, else
     `target_level` + `role_type`); no persona, no group, no campaign row.
  2. **Screening** (`screen_person`, first match wins): suppressed, no
     persona, replied, in a live sequence, contacted inside 90 days, the
     presence read found them at another company, a lookup that failed
     inside 30 days (email only, step 7). Cheap per-person facts first, so a
     bad record never takes a level slot.
  3. **One person per level per account** (the Rules tab value), best first:
     the `personas.json` title priority, then an email already on file
     (cheaper), then record id. The catch-all and account caps apply here.
  4. **Share % splits them** (`allocate.allocate`): each persona's chosen
     people go over its Live + Planning rows by share; a Planning share is
     held, the batch is trimmed to the channel's remaining daily total.
  5. **Contact data only for picks.** A pick with no fresh sendable email on
     file carries `needs_contact`; the contact step finds the address.
  6. **The chain walk** (16-research-driven-allocation.md R3). With a facts
     file, each allotment walks its head's `Fallback` chain to the first
     row whose listing facts exist for the account (`allocate.walk`);
     `l3_first_name` is computed here from the account's bank. No row fits
     -> `fill:no_row_fits`; landing past the head flags `fill:fell_back`.
     Without a facts file nobody walks (`fill:facts_pending` where the
     chain needs facts); with one, an account it has no `listing_category`
     for was not researched, so its picks keep their heads the same way.
     Either way `facts_needed` names the accounts whose chains need
     listing research.
  7. **Email and LinkedIn in parallel, on different people** (Luka,
     2026-10-08). Inside each account and level, LinkedIn goes first: the
     best LinkedIn-capable person takes the slot on LinkedIn while the
     day's `LinkedIn total` has room; the others go to email. One person
     per level per account holds across both channels, and each channel's
     Share % splits only its own rows. LinkedIn-capable = L4/L3, a
     LinkedIn URL, a LinkedIn row that fits, and an unexpired `strong`
     presence verdict (`--facts`, person fact `linkedin_presence`). A
     failed email lookup (`fill:lookup_failed`) closes email only. A
     LinkedIn-capable person with no verdict yet goes to email (when they
     can) and is listed in `presence_needed` for `tools.finder presence`.

Old lane tags (`slice`, `outreach_track`) are never read to choose a
campaign; the slice on a pick is written from the row it got.

Every person ARRIVES at `stage` once and lands in exactly one bucket with a
reason from `reasons.FILL_PRECEDENCE` — the ledger law, same as tools/ingest.
"""
from __future__ import annotations

import importlib
import re
from dataclasses import dataclass, field, replace
from datetime import date
from typing import Callable

from tools.ingest import account_state
from tools.ingest.attio import Attio
from tools.ingest.dispatch import use_case_token
from tools.ingest.enrich import FUNCTION as ROLE_FUNCTION
from tools.ingest.normalize import greeting_first_name

from . import allocate, reasons
from .models import (
    BENCH_MAX_AGE_DAYS, CATCH_ALL_PER_ACCOUNT, L3_FALLBACK_NAME, L3_FIRST_NAME, LINKEDIN,
    LINKEDIN_ACCOUNT_CAP, LINKEDIN_LEVELS, LOOKUP_RETRY_DAYS, PERSONA_LEVEL, PERSONAS, PRESENCE_FACT,
    PRESENCE_LEFT, PRESENCE_NEEDED_FACTOR, PRESENCE_STRONG, PRESENCE_VERDICTS, RECONTACT_DAYS,
    SENDABLE_VERIFICATION, Fact, PersonPick, active_from, persona_from_level_role,
)

# Sales hook x magnet canaries (CONTEXT.md §3.14, F22.8): "the pool and fill
# drop the canary company and every is_e2e email." The canary company name
# is `tools.ingest.canary`'s own literal (not merged on this branch yet, so
# it is never imported — the same "copy, never import" pattern as
# `MAGNET_USE_CASE` in models.py); `is_e2e` is `tools.ingest.sales_send`'s,
# imported lazily with this module's own regex as the fallback so fill never
# depends on either module existing.
CANARY_COMPANY_NAME = 'Nairon E2E Canary'
_E2E_RE = re.compile(r'^[a-z.]+\+e2e-[a-z0-9-]{1,48}@(naironapp|naironteam|naironworks|getnairon)\.com$')


def _is_e2e_email(email: str | None) -> bool:
    try:
        from tools.ingest.sales_send import is_e2e
    except Exception:  # noqa: BLE001 - sales_send.py is W4's, built in parallel
        return bool(_E2E_RE.match((email or '').strip().lower()))
    return is_e2e(email or '')


def _is_canary_account(account) -> bool:
    return Attio.value(account.company or {}, 'name') == CANARY_COMPANY_NAME


PERSONA_SOURCES = ('record', 'title', 'level_role', 'none')
# Whose first name `l3_first_name` is, in order (R3): head of leasing, else
# head of operations.
L3_NAME_PERSONAS = ('Head of leasing', 'Head of operations')
LEVELS_BEST_FIRST = ('L4', 'L3', 'L2', 'L1')
REPLIED_CONTACT_STATUS = frozenset({'Replied - positive', 'Meeting booked'})
REPLIED_OUTCOMES = frozenset({'Replied - positive', 'Replied - negative', 'Meeting booked'})
UNRANKED = 10_000             # title_rank when the rank function raises

PersonaFn = Callable[[str], tuple[str | None, str]]
RankFn = Callable[[str, str], int]          # (persona, job_title) -> rank
EMAIL = allocate.EMAIL


def presence_of(facts, record_id: str) -> tuple[str | None, str | None]:
    """`(verdict, expires_at)` of the person's unexpired `linkedin_presence`
    fact in a `facts.FactsIndex` (an expired fact never reaches it), or
    `(None, None)`: no `--facts`, never checked, or a value that is not one
    of `PRESENCE_VERDICTS` (never guessed)."""
    fact = ((getattr(facts, 'person', None) or {}).get(record_id) or {}).get(PRESENCE_FACT)
    if fact is None:
        return None, None
    verdict = (fact.value or '').strip().lower()
    return (verdict, fact.expires_at) if verdict in PRESENCE_VERDICTS else (None, None)


# ------------------------------------------------------------ persona inputs


def load_persona_fn() -> tuple[PersonaFn | None, str]:
    """The finder's rules-only title labeller (C7), imported lazily because
    WP-A builds it in parallel. Missing or broken never fails a plan: the
    caller falls back to level + role and reports the note."""
    try:
        fn = importlib.import_module('tools.finder.persona').persona_for_title
    except Exception as e:  # noqa: BLE001 — any failure means "not available"
        return None, f'missing: {type(e).__name__}: {str(e)[:120]}'
    return fn, 'tools.finder.persona'


def load_rank_fn() -> tuple[RankFn | None, str]:
    """The finder's best-first title rank (C6), `title_priority(persona,
    job_title)`, imported lazily like `load_persona_fn`. It normalises the
    title and matches the `personas.json` priority REGEXES, which a plain
    substring test would never hit. Missing means no title ranking (email
    on file, then record id decide), with the note in the report."""
    try:
        fn = importlib.import_module('tools.finder.persona').title_priority
    except Exception as e:  # noqa: BLE001 — any failure means "not available"
        return None, f'missing: {type(e).__name__}: {str(e)[:120]}'
    return fn, 'tools.finder.persona.title_priority'


def title_rank(job_title: str | None, persona: str, rank_fn: RankFn | None) -> int:
    """Best-first position inside the persona (smaller is better). No rank
    function ranks everyone 0; a crash ranks last, so a broken title never
    beats a ranked one."""
    if rank_fn is None:
        return 0
    try:
        return int(rank_fn(persona, job_title or ''))
    except Exception:  # noqa: BLE001 — a ranking hint never breaks a plan
        return UNRANKED


def resolve_persona(person: dict, persona_fn) -> tuple[str | None, str, str]:
    """(persona, source, detail). The record wins; then the title rules; a
    blank title, a title the rules cannot place ('unknown') or a crash in
    the title rules falls back to level + role (the rules had nothing
    decisive to read; 'Associate Director, Leasing' at L3 Leasing is a
    Head of leasing), but a title the rules read and reject stays rejected
    (a guess would mis-route)."""
    on_record = Attio.value(person, 'persona')
    if on_record in PERSONAS:
        return on_record, 'record', ''
    if persona_fn is not None:
        try:
            got, why = persona_fn(Attio.value(person, 'job_title') or '')
        except Exception:  # noqa: BLE001 — fall through to level + role
            pass
        else:
            if got in PERSONAS:
                return got, 'title', why
            if got is not None:
                return None, 'none', f'title:unknown_persona:{got}'
            # A blank title gives the rules nothing to read, and an 'unknown'
            # one nothing they can place: both fall to level + role.
            if why not in ('no_title', 'unknown'):
                return None, 'none', f'title:{why}'
    level = Attio.value(person, 'target_level')
    role_type = Attio.value(person, 'role_type')
    derived = persona_from_level_role(level, role_type)
    if derived:
        return derived, 'level_role', ''
    return None, 'none', f'level_role:{level}/{role_type}'


# ------------------------------------------------------- contact history


def _own_enrollments(person_id: str, enrollments):
    """This person's enrollments that actually sent something (`Never sent`
    rows are a failed push, account_state's 2026-09-16 rule)."""
    for enr in enrollments or ():
        if Attio.value(enr, 'outcome') == account_state.NEVER_SENT_OUTCOME:
            continue
        targets = [e.get('target_record_id') for e in (enr.get('values') or {}).get('person') or []]
        if person_id in targets:
            yield enr


def last_contacted(person: dict, person_id: str, enrollments) -> date | None:
    """The latest sign of contact, from the person record or any of their
    enrollments, so the 90-day rule holds even when one side lags."""
    dates = [account_state.as_date(Attio.value(person, 'last_contacted'))]
    for enr in _own_enrollments(person_id, enrollments):
        for slug in ('last_contacted', 'first_sent', 'replied_date', 'enrolled_date'):
            dates.append(account_state.as_date(Attio.value(enr, slug)))
    present = [d for d in dates if d is not None]
    return max(present) if present else None


def has_replied(person: dict, person_id: str, enrollments) -> bool:
    """Any reply ever: a person who answered is a conversation, not bank."""
    if Attio.value(person, 'contact_status') in REPLIED_CONTACT_STATUS:
        return True
    if Attio.value(person, 'last_replied'):
        return True
    for enr in _own_enrollments(person_id, enrollments):
        if Attio.value(enr, 'replied_date') or Attio.value(enr, 'outcome') in REPLIED_OUTCOMES:
            return True
    return False


def _sendable_on_file(person: dict) -> bool:
    return bool((person.get('values') or {}).get('email_addresses')) and \
        Attio.value(person, 'email_verification') in SENDABLE_VERIFICATION


def needs_contact(person: dict, today: date) -> bool:
    """True unless a sendable email verified inside BENCH_MAX_AGE_DAYS is on
    file. The contact step finds (or re-checks) the address for picks only."""
    if not _sendable_on_file(person):
        return True
    verified_on = active_from(person, 'email_verification')
    return verified_on is None or (today - verified_on).days > BENCH_MAX_AGE_DAYS


def _on_file_catch_all(person: dict, today: date) -> bool:
    return Attio.value(person, 'email_verification') == 'Catch-all' and not needs_contact(person, today)


# ------------------------------------------------------------- screening


@dataclass(frozen=True)
class Screened:
    record_id: str
    persona: str | None
    persona_source: str
    level: str | None
    stop: str | None
    detail: str


def _screen_stop(person: dict, rid: str, enrollments, active_ids: set[str], today: date,
                 persona: str | None, persona_detail: str,
                 presence: str | None = None) -> tuple[str | None, str]:
    """The first seven `FILL_PRECEDENCE` codes, in order. `presence` is the
    person's presence verdict: `left` (the profile read found their current
    job at another company) stops them on both channels."""
    status = Attio.value(person, 'contact_status')
    if Attio.value(person, 'do_not_contact') is True:
        return 'fill:person_suppressed', 'do_not_contact'
    if status in account_state.UNREACHABLE_CONTACT_STATUS:
        return 'fill:person_suppressed', f'contact_status={status}'
    if persona is None:
        return 'fill:no_persona', persona_detail
    if has_replied(person, rid, enrollments):
        return 'fill:replied', ''
    if rid in active_ids:
        return 'fill:in_sequence', ''
    contacted = last_contacted(person, rid, enrollments)
    if contacted is not None and (today - contacted).days < RECONTACT_DAYS:
        return 'fill:contacted_recently', contacted.isoformat()
    if presence == PRESENCE_LEFT:
        return 'fill:left_company', 'linkedin_presence=left: current job is at another company'
    checked = account_state.as_date(Attio.value(person, 'contact_checked_at'))
    if (checked is not None and (today - checked).days < LOOKUP_RETRY_DAYS
            and not _sendable_on_file(person)):
        return 'fill:lookup_failed', checked.isoformat()
    return None, ''


def screen_person(person: dict, enrollments, active_ids: set[str], *, today: date,
                  persona_fn, presence: str | None = None) -> Screened:
    """Who in the bank may be picked at all. The persona is resolved for
    everyone (so the report can count how each was derived); the level is
    the persona's, never the record's `target_level`. `fill:lookup_failed`
    closes email only: `fill` may still send such a person to LinkedIn."""
    rid = Attio.record_id(person)
    persona, source, persona_detail = resolve_persona(person, persona_fn)
    stop, detail = _screen_stop(person, rid, enrollments, active_ids, today,
                                persona, persona_detail, presence)
    level = PERSONA_LEVEL.get(persona) if persona else None
    return Screened(rid, persona, source, level, stop, detail)


def bank_candidates(people, enrollments, view, *, today: date, persona_fn,
                    linkedin: bool = False) -> list[Screened]:
    """The account's pickable bank (screening only, no rows), which is what
    account picking ranks on. With `linkedin` (the caller's "LinkedIn is
    on": a Live or Planning LinkedIn row on the tab and the day's LinkedIn
    total remaining above 0) an L4/L3 with a LinkedIn URL whose only stop
    is a failed email lookup is in the bank too: a failed lookup closes
    email only, and LinkedIn can take them (2026-10-08). Without it, the
    email-only bank exactly as before."""
    active_ids = set(view.active_person_ids)
    out = []
    for p in people:
        s = screen_person(p, enrollments, active_ids, today=today, persona_fn=persona_fn)
        if s.stop is None or (linkedin and linkedin_supply(p, s)):
            out.append(s)
    return out


def linkedin_supply(person: dict, s: Screened) -> bool:
    """A person whose email lookup failed is still supply for LinkedIn: an
    L4/L3 persona (`LINKEDIN_LEVELS`) with a LinkedIn URL on record and no
    other stop. Presence is not asked here: the plan lists them in
    presence-needed, and fill takes them only with a `strong` verdict."""
    return (s.stop == 'fill:lookup_failed' and s.level in LINKEDIN_LEVELS
            and bool(Attio.value(person, 'linkedin')))


def tried_magnets(person_id: str, enrollments: list[dict]) -> frozenset[str]:
    """Every lead-magnet id this person has already been sent (sales hook x
    magnet, CONTEXT.md §3.7): `str(Attio.value(enr, 'magnet_id')).strip()`
    off that person's own enrollment rows. `Never sent` is skipped exactly
    like `tried_use_cases` — dispatch wrote the row before its provider
    push failed, so no magnet was ever actually offered. Returns empty
    until the enrollment's `magnet_id` field exists (DS-2, not merged on
    this branch yet): a blank/missing value is never counted as a magnet
    id."""
    tried: set[str] = set()
    for enrollment in enrollments:
        if Attio.value(enrollment, 'outcome') == account_state.NEVER_SENT_OUTCOME:
            continue
        targets = [entry.get('target_record_id')
                   for entry in (enrollment.get('values') or {}).get('person') or []]
        if person_id not in targets:
            continue
        magnet_id = str(Attio.value(enrollment, 'magnet_id') or '').strip()
        if magnet_id:
            tried.add(magnet_id)
    return frozenset(tried)


def tried_use_cases(person_id: str, enrollments: list[dict]) -> frozenset[str]:
    """Every `use_case_token` this person has already been through, read
    off enrollment rows whose `person` reference targets them. Lowercased,
    Nones dropped — a Close-era enrollment with no slash in its campaign
    name can't block anything (`dispatch.use_case_token`'s own docstring).

    An enrollment at `account_state.NEVER_SENT_OUTCOME` ('Never sent') is
    skipped entirely — dispatch wrote the row before its provider push
    failed, so no email for that use case ever went out
    (`tools.ingest.account_state`'s module docstring, 2026-09-16 addition).
    Counting it as tried would permanently exhaust a use case nobody was
    ever actually sent; the same fact `account_state.account_view` already
    applies when deriving a company's state, so `pick.tried_use_cases`
    stays consistent with it end to end (`route.route_picks` is the only
    reader)."""
    tokens: set[str] = set()
    for enrollment in enrollments:
        if Attio.value(enrollment, 'outcome') == account_state.NEVER_SENT_OUTCOME:
            continue
        targets = [entry.get('target_record_id')
                   for entry in (enrollment.get('values') or {}).get('person') or []]
        if person_id not in targets:
            continue
        token = use_case_token(Attio.value(enrollment, 'campaign_name'))
        if token:
            tokens.add(token.lower())
    return frozenset(tokens)


# ------------------------------------------------------------------ fill


def first_name(person: dict) -> str:
    """The name the email greets this person by: dispatch's own rule,
    `tools.ingest.normalize.greeting_first_name` ("C David Barton" ->
    "David", "Jim Miller" in first_name -> "Jim"); '' when no usable name
    is left."""
    entries = (person.get('values') or {}).get('name') or []
    return greeting_first_name(entries[0] if entries else None)


def l3_first_name(heads: list[tuple[dict, str]], rank_fn: RankFn | None) -> str:
    """R3: the first name of the account's best banked head of leasing, else
    head of operations (`title_rank`, then record id), else the literal
    `models.L3_FALLBACK_NAME`. `heads` is `[(person, persona)]` for every
    banked person whose persona is one of `L3_NAME_PERSONAS`, screened or
    not: the email names them to their C-suite, it never contacts them. A
    head marked do-not-contact, or whose email came back Invalid (most often
    someone who left), is never named."""
    ranked = sorted(
        (L3_NAME_PERSONAS.index(persona), title_rank(Attio.value(p, 'job_title'), persona, rank_fn),
         Attio.record_id(p), first_name(p))
        for p, persona in heads
        if first_name(p) and Attio.value(p, 'do_not_contact') is not True
        and Attio.value(p, 'email_verification') != 'Invalid')
    return ranked[0][3] if ranked else L3_FALLBACK_NAME


@dataclass
class FillResult:
    picks: list[PersonPick]
    reverify: list[dict]
    allocation: dict            # {'groups', 'channels', 'walk'} from the allocator
    persona_counts: dict[str, int]
    # [{account_id, domain, names}]: accounts whose head allotments' chains
    # need listing facts (R3), in batch order — the facts-needed file.
    facts_needed: list[dict] = field(default_factory=list)
    # LinkedIn-capable people with no unexpired presence verdict, in the
    # order LinkedIn would take them, capped (2026-10-08): the input of
    # `python3 -m tools.finder presence`.
    presence_needed: list[dict] = field(default_factory=list)


@dataclass
class _Entry:
    """Everything fill needs to turn an allocated candidate into a pick.
    `email_rows` / `linkedin_rows` are the rows each channel may give the
    person (LinkedIn only with a `strong` verdict while the channel is
    open); `lookup_failed` is the screen's detail when the email lookup
    failed (email is closed to them, LinkedIn is not)."""
    person: dict
    account: object
    screened: Screened
    cand: allocate.Candidate
    email_rows: tuple = ()
    linkedin_rows: tuple = ()
    presence: str | None = None
    presence_expires: str | None = None
    lookup_failed: str | None = None


@dataclass
class _LinkedIn:
    """The batch's LinkedIn state while fill walks the accounts: the day's
    `LinkedIn total` remaining, what is still open of it, and the split
    report's counts."""
    remaining: int
    left: int
    counts: dict = field(default_factory=lambda: {
        'linkedin_rows_fit': 0, 'capable': 0, 'lookup_failed_capable': 0,
        'presence': {'strong': 0, 'weak': 0, 'left': 0, 'none': 0}})
    # [(record id, presence-needed entry, verdict or None)] for everyone a
    # LinkedIn row fits, in the order LinkedIn walks them: the
    # presence-needed file is cut from it after the last account.
    seen: list = field(default_factory=list)

    @property
    def open(self) -> bool:
        return self.remaining > 0


def _first_email(person: dict) -> str:
    entries = (person.get('values') or {}).get('email_addresses') or []
    return (entries[0].get('email_address') or '') if entries else ''


def _candidate(person: dict, account, s: Screened, today: date,
               rank_fn: RankFn | None) -> allocate.Candidate:
    rid = s.record_id
    rank_key = (title_rank(Attio.value(person, 'job_title'), s.persona, rank_fn),
                1 if needs_contact(person, today) else 0, PERSONAS.index(s.persona), rid)
    return allocate.Candidate(
        record_id=rid, account_id=account.record_id, persona=s.persona, level=s.level,
        role_type=Attio.value(person, 'role_type'), rank_key=rank_key,
        tried_use_cases=tried_use_cases(rid, account.enrollments),
        tried_magnets=tried_magnets(rid, account.enrollments),
        has_linkedin=bool(Attio.value(person, 'linkedin')),
        employee_range=account.employee_range, sub_niches=account.sub_niches,
    )


def _linkedin_rank(cand: allocate.Candidate) -> tuple:
    """Best first on LinkedIn: the title priority, persona order, record
    id. `rank_key`'s email-on-file tie-break is an email cost and plays no
    part on LinkedIn."""
    return (cand.rank_key[0], cand.rank_key[2], cand.record_id)


def _no_channel_stop(cand: allocate.Candidate, rows, e_stop: str | None, e_detail: str,
                     lookup_failed: str | None, li_fit: tuple, linkedin: _LinkedIn,
                     presence: str | None) -> tuple[str, str]:
    """Why a screened person can go to neither channel. A failed lookup
    stays `fill:lookup_failed`; a person with only LinkedIn rows stops on
    the LinkedIn total or their presence; an L2/L1 whom only the L4/L3
    guard keeps off a LinkedIn row stops `fill:linkedin_level`; anyone else
    keeps the email rows' own reason."""
    if lookup_failed is not None:
        return 'fill:lookup_failed', lookup_failed
    if li_fit:
        if not linkedin.open:
            return 'fill:over_daily_total', f'{LINKEDIN}: remaining 0 (no email row fits)'
        return 'fill:linkedin_presence', (
            f'linkedin_presence={presence or "none"} (needs {PRESENCE_STRONG}); no email row fits')
    blocked = allocate.linkedin_level_rows(cand, rows)
    if e_stop == 'fill:no_row' and blocked:
        return 'fill:linkedin_level', (f'{cand.level}: LinkedIn row(s) '
                                       f'{",".join(map(str, blocked))} take L4/L3 only')
    return e_stop, e_detail


def _arrive_and_screen(account, stage, *, today, rows, rank_fn, persona_fn,
                       persona_counts, entries, l3_names, facts,
                       linkedin: _LinkedIn) -> dict[str, list[allocate.Candidate]]:
    """Arrive the account's people, stop the unpickable, and return the rest
    grouped by level, each entry carrying the rows each channel may give
    them. Also records the account's `l3_first_name` in `l3_names` (every
    banked head, screened or not), and everyone a LinkedIn row fits, with
    their verdict, in `linkedin.seen` (the presence-needed file's source)."""
    # F22.8: every is_e2e email is dropped before it ever arrives (never a
    # real pick, whatever account it somehow ended up banked under).
    people = sorted((p for p in account.people if not _is_e2e_email(_first_email(p))), key=Attio.record_id)
    stage.arrive(people)
    active_ids = set(account.view.active_person_ids)
    by_level: dict[str, list[allocate.Candidate]] = {}
    heads: list[tuple[dict, str]] = []
    seen: list[tuple] = []
    for person in people:
        rid = Attio.record_id(person)
        presence, presence_expires = presence_of(facts, rid)
        s = screen_person(person, account.enrollments, active_ids, today=today,
                          persona_fn=persona_fn, presence=presence)
        if s.persona in L3_NAME_PERSONAS:
            heads.append((person, s.persona))
        persona_counts[s.persona_source] += 1
        if s.persona_source == 'title':
            stage.flag(s.record_id, 'fill:persona_from_title', s.persona)
        elif s.persona_source == 'level_role':
            stage.flag(s.record_id, 'fill:persona_from_level', s.persona)
        if s.stop == 'fill:left_company':
            linkedin.counts['presence']['left'] += 1
        # A failed email lookup closes email only (Luka, 2026-10-08).
        lookup_failed = s.detail if s.stop == 'fill:lookup_failed' and linkedin.open else None
        if s.stop and lookup_failed is None:
            stage.stop(s.record_id, s.stop, s.detail)
            continue
        cand = _candidate(person, account, s, today, rank_fn)
        li_fit = allocate.eligible_rows(cand, rows, channel=LINKEDIN)[0]
        if lookup_failed is None:
            email_rows, e_stop, e_detail = allocate.eligible_rows(cand, rows, channel=EMAIL)
        else:
            email_rows, e_stop, e_detail = (), None, ''
        strong = presence == PRESENCE_STRONG
        linkedin_rows = li_fit if (li_fit and strong and linkedin.open) else ()
        if li_fit and linkedin.open:
            linkedin.counts['linkedin_rows_fit'] += 1
            linkedin.counts['presence'][presence or 'none'] += 1
            seen.append((cand, person, presence))
        if not email_rows and not linkedin_rows:
            stop, detail = _no_channel_stop(cand, rows, e_stop, e_detail, lookup_failed,
                                            li_fit, linkedin, presence)
            stage.stop(s.record_id, stop, detail)
            continue
        if linkedin_rows:
            linkedin.counts['capable'] += 1
            linkedin.counts['lookup_failed_capable'] += 1 if lookup_failed is not None else 0
        entries[s.record_id] = _Entry(person, account, s, cand, tuple(email_rows),
                                      tuple(linkedin_rows), presence, presence_expires,
                                      lookup_failed)
        by_level.setdefault(s.level, []).append(cand)
    l3_names[account.record_id] = l3_first_name(heads, rank_fn)
    # The order LinkedIn walks this account: L4 then L3, best title first.
    seen.sort(key=lambda t: (LEVELS_BEST_FIRST.index(t[0].level), _linkedin_rank(t[0])))
    linkedin.seen += [(cand.record_id, _presence_entry(cand, person, account), presence)
                      for cand, person, presence in seen]
    return by_level


def _presence_entry(cand: allocate.Candidate, person: dict, account) -> dict:
    """One row of the presence-needed file: who to read, and the account
    the read must find them still working at."""
    company = account.company or {}
    return {'record_id': cand.record_id, 'account_id': account.record_id,
            'name': Attio.value(person, 'name'), 'linkedin': Attio.value(person, 'linkedin'),
            'level': cand.level, 'persona': cand.persona,
            'job_title': Attio.value(person, 'job_title'),
            'company_name': Attio.value(company, 'name') or account.name,
            'company_domain': account.domain,
            'company_linkedin': Attio.value(company, 'linkedin')}


def _choose_per_level(account, by_level, stage, *, today, max_per_level, entries,
                      linkedin: _LinkedIn) -> list[tuple[allocate.Candidate, str]]:
    """At most `max_per_level` per level across both channels, under the
    account's catch-all and total caps; `(candidate, channel)` for each
    chosen. In each level LinkedIn goes first (2026-10-08): the best
    LinkedIn-capable people take the level's slots on LinkedIn while the
    day's LinkedIn total has room (at most `LINKEDIN_ACCOUNT_CAP` an
    account), then the rest are taken best first for email exactly as
    before. The next-best takes a slot a capped person could not; a person
    only LinkedIn could take, and did not, stops with the reason why."""
    account_total = len(account.view.active_person_ids)
    catch_all_used = 0
    linkedin_here = 0
    selected: list[tuple[allocate.Candidate, str]] = []
    for level in LEVELS_BEST_FIRST:
        taken = 0
        on_linkedin: set[str] = set()
        cands = by_level.get(level, [])
        for cand in sorted((c for c in cands if entries[c.record_id].linkedin_rows),
                           key=_linkedin_rank):
            if (taken >= max_per_level or linkedin.left <= 0
                    or linkedin_here >= LINKEDIN_ACCOUNT_CAP
                    or account_total >= account_state.ACCOUNT_CAP):
                break
            taken += 1
            account_total += 1
            linkedin_here += 1
            linkedin.left -= 1
            on_linkedin.add(cand.record_id)
            selected.append((cand, LINKEDIN))
        for cand in sorted(cands, key=lambda c: c.rank_key):
            rid = cand.record_id
            if rid in on_linkedin:
                continue
            entry = entries[rid]
            if not entry.email_rows:
                # Only LinkedIn could take them, and it did not.
                if entry.lookup_failed is not None:
                    stage.stop(rid, 'fill:lookup_failed', entry.lookup_failed)
                elif taken >= max_per_level:
                    stage.stop(rid, 'fill:level_taken', f'{level}: max {max_per_level} per account')
                elif linkedin.left <= 0:
                    stage.stop(rid, 'fill:over_daily_total',
                               f'{LINKEDIN}: remaining {linkedin.remaining}')
                else:
                    stage.stop(rid, 'fill:account_cap',
                               f'{LINKEDIN}: max {LINKEDIN_ACCOUNT_CAP} per account'
                               if linkedin_here >= LINKEDIN_ACCOUNT_CAP else '')
                continue
            catch_all = _on_file_catch_all(entry.person, today)
            if taken >= max_per_level:
                stage.stop(rid, 'fill:level_taken', f'{level}: max {max_per_level} per account')
            elif catch_all and catch_all_used >= CATCH_ALL_PER_ACCOUNT:
                stage.stop(rid, 'fill:catch_all_cap')
            elif account_total >= account_state.ACCOUNT_CAP:
                stage.stop(rid, 'fill:account_cap')
            else:
                taken += 1
                account_total += 1
                catch_all_used += 1 if catch_all else 0
                selected.append((cand, EMAIL))
    return selected


def _pick(entry: _Entry, a: allocate.Assignment, stage, today: date) -> PersonPick:
    person, account, s = entry.person, entry.account, entry.screened
    row = a.row
    rid, level = s.record_id, s.level
    role_type = Attio.value(person, 'role_type')
    function = ROLE_FUNCTION.get(role_type) or ('Ops' if level == 'L4' else (role_type or ''))
    slice_value = f'{function}/{level}/{row.approach}'
    slice_derived = Attio.value(person, 'slice') != slice_value
    contact = False if row.channel == LINKEDIN else needs_contact(person, today)
    if slice_derived:
        stage.flag(rid, 'fill:slice_derived', slice_value)
    if contact:
        stage.flag(rid, 'fill:needs_contact')
    if _on_file_catch_all(person, today):
        stage.flag(rid, 'fill:catch_all_used')
    return PersonPick(
        record_id=rid, account_id=account.record_id, name=Attio.value(person, 'name'),
        email=_first_email(person), verification=Attio.value(person, 'email_verification'),
        verified_on=active_from(person, 'email_verification'),
        slice=slice_value, function=function, level=level, persona=s.persona,
        employee_range=account.employee_range, sub_niches=account.sub_niches,
        lane=row.approach, tried_use_cases=entry.cand.tried_use_cases,
        tried_magnets=entry.cand.tried_magnets, person=person,
        company=account.company, slice_derived=slice_derived, channel=row.channel,
        linkedin=Attio.value(person, 'linkedin'), campaign_row=row.row,
        campaign_id=row.campaign_id, use_case=row.use_case, needs_contact=contact,
        persona_source=s.persona_source, company_domain=account.domain,
        job_title=Attio.value(person, 'job_title'),
        head_row=(a.head or row).row, vars=dict(a.vars), vars_expire=a.vars_expire,
        presence=entry.presence if row.channel == LINKEDIN else None,
        presence_expires=entry.presence_expires if row.channel == LINKEDIN else None,
    )


def _reverify(picks: list[PersonPick], today: date) -> list[dict]:
    """Picks with a sendable email on file whose verification is too old to
    trust: the contact step re-checks them (old reverify shape)."""
    out = []
    for p in picks:
        if p.channel == LINKEDIN:   # no email is sent to a LinkedIn pick
            continue
        if not p.email or p.verification not in SENDABLE_VERIFICATION:
            continue
        if p.verified_on is not None and (today - p.verified_on).days <= BENCH_MAX_AGE_DAYS:
            continue
        out.append({'record_id': p.record_id, 'name': p.name, 'email': p.email,
                    'account_id': p.account_id, 'verification': p.verification,
                    'verified_on': p.verified_on.isoformat() if p.verified_on else None})
    return out


def fill(accounts: list, stage, *, today: date, rows: list, max_per_level: int,
         remaining: dict[str, int], rank_fn: RankFn | None = None,
         persona_fn=None, facts=None, magnet_fact_names=(), magnet_fit=None) -> FillResult:
    """Node 4 over the whole batch: screen, one per level per account, then
    one `allocate` call so Share % splits each persona across every account
    at once. `persona_fn=None` means the level + role fallback only;
    `rank_fn=None` means no title ranking. `facts` is a
    `facts.FactsIndex` (`plan --facts`), or None: no walk, every pick keeps
    its chain head, and nobody has a presence verdict (so nobody goes to
    LinkedIn).

    The LinkedIn remaining (`remaining['LinkedIn']`) is taken best first
    over the batch's accounts in order (`_choose_per_level`); each chosen
    person is then allocated over their channel's rows only, so Share %
    splits each channel on its own. With the LinkedIn total at 0 nothing
    here differs from the email-only plan.

    `magnet_fact_names` / `magnet_fit` (sales hook x magnet, CONTEXT.md
    §3.6/§3.7, F8/F9.1) pass straight through to `allocate.allocate` (see
    its docstring); both default to "no magnet awareness at all"."""
    assert reasons.FILL_PRECEDENCE[0] == 'fill:person_suppressed'  # lockstep with reasons.py
    # F22.8: the canary company is dropped first, as if it were never in
    # `accounts` at all — no stage arrival, no stop, exactly like
    # `pick.py`'s pool and candidates drop it.
    accounts = [a for a in accounts if not _is_canary_account(a)]
    persona_counts = {k: 0 for k in PERSONA_SOURCES}
    entries: dict[str, _Entry] = {}
    l3_names: dict[str, str] = {}
    li_remaining = max(0, int(remaining.get(LINKEDIN, 0) or 0))
    linkedin = _LinkedIn(remaining=li_remaining, left=li_remaining)
    chosen: list[tuple[allocate.Candidate, str]] = []
    for account in accounts:
        by_level = _arrive_and_screen(account, stage, today=today, rows=rows, rank_fn=rank_fn,
                                      persona_fn=persona_fn, persona_counts=persona_counts,
                                      entries=entries, l3_names=l3_names, facts=facts,
                                      linkedin=linkedin)
        chosen += _choose_per_level(account, by_level, stage, today=today,
                                    max_per_level=max_per_level, entries=entries,
                                    linkedin=linkedin)
    # Each chosen person is allocated over their channel's rows only.
    selected = [replace(c, row_ids=tuple(r.row for r in (
        entries[c.record_id].linkedin_rows if ch == LINKEDIN else entries[c.record_id].email_rows)))
        for c, ch in chosen]
    presence_needed = _presence_needed(linkedin, stage)

    # The walk sees each account's unexpired facts plus its l3_first_name,
    # which is computed, so never missing.
    walk_facts = None
    if facts is not None:
        walk_facts = {acc: {**facts.account.get(acc, {}), L3_FIRST_NAME: Fact(value=name)}
                      for acc, name in l3_names.items()}
    alloc = allocate.allocate(selected, rows, remaining, walk_facts,
                              magnet_fact_names=magnet_fact_names, magnet_fit=magnet_fit)
    for a, why in alloc.no_row_fits:
        stage.stop(a.candidate.record_id, 'fill:no_row_fits', why)
    for a in alloc.picks + alloc.held + alloc.trimmed:
        if a.fell_back:
            stage.flag(a.candidate.record_id, 'fill:fell_back', f'{a.head.name} -> {a.row.name}')
        if a.facts_pending:
            why = ('no --facts' if facts is None
                   else f'no unexpired listing_category for {a.candidate.account_id}')
            stage.flag(a.candidate.record_id, 'fill:facts_pending',
                       f'row {a.row.row} {a.row.name}: {why}, the chain was not walked')
    for a in alloc.held:
        stage.stop(a.candidate.record_id, 'fill:held_planning', f'row {a.row.row} {a.row.name}')
    for a in alloc.trimmed:
        stage.stop(a.candidate.record_id, 'fill:over_daily_total',
                   f'{a.row.channel}: remaining {remaining.get(a.row.channel, 0)}')
    picks: list[PersonPick] = []
    for a in alloc.picks:
        stage.pass_on(a.candidate.record_id)
        picks.append(_pick(entries[a.candidate.record_id], a, stage, today))

    allocation = {'groups': alloc.groups, 'channels': alloc.channels, 'walk': alloc.walk,
                  'channel_split': _channel_split(linkedin, chosen, picks, presence_needed)}
    if facts is not None:
        allocation['l3_first_name'] = dict(sorted(l3_names.items()))
    facts_needed = [{'account_id': acc.record_id, 'domain': acc.domain,
                     'names': alloc.facts_needed[acc.record_id]}
                    for acc in accounts if acc.record_id in alloc.facts_needed]
    return FillResult(picks=picks, reverify=_reverify(picks, today), allocation=allocation,
                      persona_counts=persona_counts, facts_needed=facts_needed,
                      presence_needed=presence_needed)


def _presence_needed(linkedin: _LinkedIn, stage) -> list[dict]:
    """The people a LinkedIn row fits whose presence is not known yet, in
    the order LinkedIn walks them, capped at `PRESENCE_NEEDED_FACTOR` x the
    LinkedIn remaining less the `strong` verdicts already in hand: enough
    to fill the day after some come back weak or left, never the whole
    bank. Each listed person is flagged `fill:presence_needed`."""
    strong = sum(1 for _rid, _e, verdict in linkedin.seen if verdict == PRESENCE_STRONG)
    cap = max(0, PRESENCE_NEEDED_FACTOR * linkedin.remaining - strong)
    out = [entry for _rid, entry, verdict in linkedin.seen if verdict is None][:cap]
    for entry in out:
        stage.flag(entry['record_id'], 'fill:presence_needed',
                   f"{entry['level']} {entry['persona']}: no unexpired linkedin_presence")
    return out


def _channel_split(linkedin: _LinkedIn, chosen, picks: list[PersonPick],
                   presence_needed: list[dict]) -> dict:
    """The plan report's per-channel line (2026-10-08): what the LinkedIn
    total allowed, who could go, who was chosen and picked per channel."""
    by = {EMAIL: 0, LINKEDIN: 0}
    for p in picks:
        by[p.channel] = by.get(p.channel, 0) + 1
    chose = {EMAIL: 0, LINKEDIN: 0}
    for _c, ch in chosen:
        chose[ch] += 1
    return {'linkedin_remaining': linkedin.remaining, **linkedin.counts,
            'chosen': chose, 'picks': by, 'presence_needed': len(presence_needed)}
