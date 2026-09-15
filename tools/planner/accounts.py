"""
tools/planner/accounts.py — nodes 2 (pick accounts) and 3 (refill trigger),
`context/process/04-decision-layer.md`.

Node 2 turns "today's demand" into a concrete list of accounts to work: only
**Available** accounts (`tools/ingest/account_state.py` is the state
machine, shared with `screen.py` — see that module's docstring for why
recency, never `outcome`, decides "in sequence"), oldest last-touch first,
capped at the batch size. Node 3 rides along for free: every picked account
already has its people and enrollments in hand, so checking whether it has
enough of a bench to survive four sends costs nothing extra.

Every candidate account ARRIVES at the caller's `stage` — the ledger law
(`context/process/e2e-tests.md`) applies to accounts here exactly as it
applies to people in `tools/ingest`. `flag_unqueued` is a fourth, read-only
function riding along in this module for the diagnostic, but it checks
PERSON picks (node 4's output, not node 2's) against the Campaign queue —
so the caller must hand it a stage those person ids already arrived at
(`fill` or `route`), never the `accounts` stage this module's own two real
functions use, whose arrived rows are companies. It never arrives or stops
a row, only flags.
"""
from __future__ import annotations

import re
from datetime import date

from tools.ingest.attio import Attio
from tools.ingest import account_state
from tools.ingest.queue import Queue

from .models import AccountPick, SENDABLE_VERIFICATION

COMPANIES = 'companies'
PEOPLE = 'people'
ENROLLMENTS = 'campaign_enrollments'

_SCHEME = re.compile(r'^[a-z][a-z0-9+.\-]*://', re.IGNORECASE)


def load_universe(attio, *, niche: str = 'Property Management',
                  sizes: tuple[str, ...] = ('11-50', '51-250')
                  ) -> tuple[list[dict], dict[str, list[dict]], dict[str, list[dict]]]:
    """(companies, people_by_company_id, enrollments_by_company_id).

    THREE reads, all size-aware (`tools/ingest/CLAUDE.md`, "Size-aware
    reads") — never a per-account query and never a walk of the people
    object. Never filters server-side on `sweep_state`: nothing writes it
    yet, so that filter would return zero rows every time (the same trap
    `tools/finder/accounts.py:pick` already documents).
    """
    companies = attio.query(COMPANIES, {
        '$and': [
            {'niche': niche},
            {'$or': [{'employee_range': size} for size in sizes]},
        ],
    })
    ids = [Attio.record_id(c) for c in companies]
    people = attio.referencing(PEOPLE, 'company', ids, target_object=COMPANIES)
    enrollments = attio.referencing(ENROLLMENTS, 'company', ids, target_object=COMPANIES)
    return companies, _group_by_company(people, ids), _group_by_company(enrollments, ids)


def _group_by_company(records: list[dict], company_ids: list[str]) -> dict[str, list[dict]]:
    """`Attio.referencing` hands back one flat list, not grouped by which id
    it matched (that's the whole point of batching the `$or` — one request
    for every id, not one request per id) — so the caller buckets it. Every
    id we asked for gets an entry, empty when nothing referenced it, so a
    lookup with `.get(rid, [])` downstream is never strictly necessary but
    stays safe either way."""
    wanted = set(company_ids)
    buckets: dict[str, list[dict]] = {cid: [] for cid in company_ids}
    for record in records:
        for entry in (record.get('values') or {}).get('company') or []:
            target = entry.get('target_record_id')
            if target in wanted:
                buckets[target].append(record)
    return buckets


def _bare_domain(value: str | None) -> str | None:
    """Strip scheme/`www.`/path, lowercase. No shared `bare_domain` helper
    exists in `tools/planner` (unlike `tools/finder/models.py`) — this is a
    private, minimal normaliser local to the one check that needs it: does
    at least one of the company's `domains` entries carry something usable.
    """
    if not value:
        return None
    v = value.strip().lower()
    if not v:
        return None
    v = _SCHEME.sub('', v)
    if v.startswith('www.'):
        v = v[4:]
    v = v.split('/', 1)[0].split('?', 1)[0].split('#', 1)[0]
    v = v.rstrip('.')
    if not v or '.' not in v:
        return None
    return v


def _account_domain(company: dict) -> str | None:
    for entry in (company.get('values') or {}).get('domains') or []:
        candidate = _bare_domain(entry.get('domain') if isinstance(entry, dict) else None)
        if candidate:
            return candidate
    return None


def benched_emailable(people: list[dict], view) -> tuple[int, int, list[str]]:
    """(count, distinct_slice_count, slices).

    A person counts when they have an email address, `email_verification`
    is sendable, they are not `do_not_contact`, their `contact_status` is
    not one of `account_state.UNREACHABLE_CONTACT_STATUS`, and their record
    id is not already active at this account (`view.active_person_ids`) — a
    live person still holds their slice, they are not free bench inventory.

    Distinct slices are counted with `account_state.slices_collide` so two
    colliding slices (same function/level/approach as far as they overlap)
    count once; a person with no slice still counts toward `count` (they are
    emailable) but adds nothing to `distinct_slice_count` — there's nothing
    to compare a blank slice against.
    """
    count = 0
    slices: list[str] = []
    active_ids = set(view.active_person_ids)
    for person in people:
        if Attio.record_id(person) in active_ids:
            continue
        if not (person.get('values') or {}).get('email_addresses'):
            continue
        if Attio.value(person, 'email_verification') not in SENDABLE_VERIFICATION:
            continue
        if Attio.value(person, 'do_not_contact') is True:
            continue
        if Attio.value(person, 'contact_status') in account_state.UNREACHABLE_CONTACT_STATUS:
            continue
        count += 1
        slice_value = Attio.value(person, 'slice')
        if slice_value and not any(account_state.slices_collide(slice_value, s)
                                   for s in slices):
            slices.append(slice_value)
    return count, len(slices), slices


def pick_accounts(attio, n: int, *, today: date, stage, universe=None
                  ) -> tuple[list[AccountPick], list[dict]]:
    """(picked, refill_candidates). Node 2 + node 3.

    Every candidate company ARRIVES at `stage` — its record id is the
    ledger row. Precedence is first-match-wins, so a company lands in
    exactly one bucket:

      1. `view.state != 'Available'` -> `accounts:not_available`, with the
         state name as the detail (In sequence / Engaged / Cooling /
         Exhausted / Blocked all read the same account-state machine
         `screen.py` uses, so a person suppressed there and an account
         skipped here always agree).
      2. no bare domain on `domains`  -> `accounts:no_domain`.

    Survivors are ordered to fill people, not to visit accounts (fixed
    2026-09-15, the dry-day defect): the daily KPI is met by pushing PEOPLE
    into campaigns, and a 25-account batch spent on accounts with almost no
    bench wastes the entire batch on refill instead. So the order is:

        key = (count == 0, -count,
               view.last_send is not None, view.last_send or date.min, rid)

    i.e. accounts with at least one benched emailable person (`count`, from
    `benched_emailable`) sort before accounts with none, ranked by MORE
    benched people first; oldest last-touch is only the TIE-BREAKER within
    each of those two bands (a never-touched account, having nothing to
    compare, still sorts before any touched one at the same count). The
    2026-09-15 dry run picked 25 untouched, almost-empty imports (38 benched
    total) ahead of 150 accounts the finder had just filled with 4+ benched
    people each, purely because "untouched" beat "touched today" under the
    old oldest-last-touch-first rule — this key fixes that by making bench
    depth the primary sort, recency the tie-break.

    A `count == 0` survivor cannot actually occur through this function
    today: `account_state.account_view` forces zero-emailable accounts to
    Exhausted before they ever read Available, so they stop at step 1
    above and never reach this ordering at all. The `count == 0` band in
    the key is kept anyway — cheap, and it is exactly the accounts that
    would be pure refill candidates (see below) if that invariant ever
    changed; `test_pick_accounts_new_order_ranks_bench_over_recency`
    exercises the ranking directly rather than assuming the invariant holds
    forever.

    There is no `last_touched` field on companies in this workspace
    (verified 2026-09-15) — `AccountView.last_send`, derived from the
    enrollment rows, IS the last touch; nothing here invents a field
    account_state doesn't already expose.

    The first `n` survivors pass; every remaining survivor stops
    `accounts:over_batch`. For each PICKED account, `benched_emailable` runs
    for free (its people and enrollments are already in hand, and its count
    is exactly what the ordering above already needed): fewer than 4
    distinct slices flags `accounts:refill_needed` and the account is
    appended to `refill_candidates`, the hand-off list `tools/finder`
    consumes — unaffected by the new order, which only changes WHICH
    accounts land in the first `n`, never how a picked account's own bench
    is judged. An account with ZERO emailable people never reaches this
    function at all — `account_state.account_view` already reads that as
    Exhausted, and it stops at step 1.
    """
    if universe is None:
        universe = load_universe(attio)
    companies, people_by_company, enrollments_by_company = universe

    stage.arrive(companies)

    survivors: list[tuple[dict, list[dict], list[dict], object, int, int, list[str]]] = []
    for company in companies:
        rid = Attio.record_id(company)
        people = people_by_company.get(rid, [])
        enrollments = enrollments_by_company.get(rid, [])
        view = account_state.account_view(company, people, enrollments, today=today)
        if view.state != 'Available':
            stage.stop(rid, 'accounts:not_available', view.state)
            continue
        if _account_domain(company) is None:
            stage.stop(rid, 'accounts:no_domain')
            continue
        count, distinct, slices = benched_emailable(people, view)
        survivors.append((company, people, enrollments, view, count, distinct, slices))

    survivors.sort(key=lambda row: (
        row[4] == 0, -row[4],
        row[3].last_send is not None, row[3].last_send or date.min, Attio.record_id(row[0]),
    ))

    picked: list[AccountPick] = []
    refill_candidates: list[dict] = []
    for index, (company, people, enrollments, view, count, distinct, slices) in enumerate(survivors):
        rid = Attio.record_id(company)
        if index >= n:
            stage.stop(rid, 'accounts:over_batch')
            continue

        stage.pass_on(rid)
        pick = AccountPick(
            record_id=rid,
            name=Attio.value(company, 'name'),
            domain=_account_domain(company),
            employee_range=Attio.value(company, 'employee_range'),
            sub_niches=tuple(Attio.options(company, 'sub_niche')),
            view=view,
            last_touch=view.last_send,
            benched_emailable=count,
            distinct_slices=distinct,
            company=company,
            people=tuple(people),
            enrollments=tuple(enrollments),
        )
        picked.append(pick)

        if distinct < 4:
            stage.flag(rid, 'accounts:refill_needed', f'{count} emailable in {distinct} slices')
            refill_candidates.append({
                'record_id': rid,
                'name': pick.name,
                'domain': pick.domain,
                'employee_range': pick.employee_range,
                'benched_emailable': count,
                'distinct_slices': distinct,
                'slices': slices,
            })

    return picked, refill_candidates


def flag_unqueued(attio, picks: list, stage) -> tuple[list[str], set[str]]:
    """(notes, missing ids). Read-only check that every PERSON pick is
    actually visible to dispatch.

    Calls `tools.ingest.queue.Queue(attio)._already_queued()` — a private
    read, safe to reach into because `queue.py` is not being edited by any
    parallel package this wave — and flags `fill:not_in_queue` on every
    pick whose record id is absent from that set. NEVER adds anyone to the
    queue; this measures the gap in open issue 1 (see this unit's hand-off
    notes) rather than assuming it away.

    `stage` MUST be one `picks` already arrived at — `fill` (or `route`),
    never `accounts`: `picks` are `PersonPick`s (`fill.fill`'s output, the
    exact list `run.plan` hands in), and the `accounts` stage only ever
    arrives COMPANY ids (`pick_accounts`'s `stage.arrive(companies)`).
    Flagging a person id there raises `LedgerError` for every single pick,
    which is why the reason lives under `reasons.FLAGS['fill']`, not
    `['accounts']`, even though this function is defined in accounts.py.

    Any exception from the read (a fake or partial Attio stand-in with no
    `_request`, a network hiccup) is swallowed and comes back as a note
    instead of flagging anyone, with an EMPTY missing-id set — with no
    reliable read there is nothing trustworthy to flag, and this check is
    diagnostics: it may never break a run that would otherwise be fine.
    """
    notes: list[str] = []
    try:
        queued_ids = Queue(attio)._already_queued()
    except Exception as exc:  # noqa: BLE001 — deliberately broad, see docstring
        notes.append(f'queue read failed, not_in_queue skipped: {exc}')
        return notes, set()

    missing: set[str] = set()
    for pick in picks:
        rid = pick.record_id
        if rid not in queued_ids:
            stage.flag(rid, 'fill:not_in_queue')
            missing.add(rid)
    return notes, missing
