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

from . import models
from . import route as route_mod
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


def read_cohort(path: str) -> list[str]:
    """Parse a cohort file into company record ids, IN FILE ORDER — the
    exact tab-separated shape `tools/planner/runs/*-cohort.txt` is written
    in: `record_id\tdomain\tname` per line. Only the first column matters
    here; `domain`/`name` are for a human reading the file, not for this
    function. Blank lines are skipped; a line's id is never deduped against
    an earlier one — a cohort file naming the same id twice is the caller's
    mistake, and `pick_cohort`'s `stage.arrive` will raise on the repeat
    exactly like `pick_accounts` would raise on a company arriving twice.
    """
    ids: list[str] = []
    with open(path) as f:
        for line in f:
            line = line.rstrip('\n')
            if not line.strip():
                continue
            rid = line.split('\t', 1)[0].strip()
            if rid:
                ids.append(rid)
    return ids


def load_cohort(attio, cohort_ids: list[str]
                ) -> tuple[list[dict], dict[str, list[dict]], dict[str, list[dict]]]:
    """(companies, people_by_company_id, enrollments_by_company_id) — the
    cohort variant of `load_universe`. Same THREE size-aware reads, in the
    same order: companies (by id, not by niche/size query — the cohort file
    already names exactly which companies), then people and enrollments
    `referencing` those companies. A cohort id Attio has no record for
    simply does not appear in the returned `companies` list; `pick_cohort`
    is what turns that absence into an `accounts:cohort_unavailable` stop.
    """
    companies = list(attio.by_ids(COMPANIES, cohort_ids).values())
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


def _fillable_bench(view, company: dict) -> int:
    """The account's FILLABLE bench — the ranking key `pick_accounts` sorts
    on (2026-09-15, cohort dry 3), replacing raw `benched_emailable` count.

    `min(4, view.verified_people)` — a benched Verified person is a real,
    standing send slot, one per person, up to `account_state.ACCOUNT_CAP`
    (4) — plus ONE more slot when, and only when, the account has at least
    one benched Catch-all person (`view.catch_all_people > 0`) AND the
    company's own `catch_all` attribute reads 'Yes': `decisions.md` caps a
    catch-all domain at ONE send per cycle (`CATCH_ALL_PER_ACCOUNT`), so ten
    catch-all-only people on the bench are worth exactly the same one
    fillable slot as having just one. The whole thing is capped at 4 —
    a catch-all account already at 4 Verified gets no 5th slot from the
    bonus.

    The finding this fixes: cohort dry 3 (2026-09-15) ranked 5 of 25 picked
    accounts by raw bench count even though each could only ever fill ONE
    person that cycle (a catch-all domain with a pile of catch-all-only
    people) — they still occupied 5 of the batch's 25 slots, capping the
    batch at 85 instead of closer to 100.

    Reuses `view.verified_people` / `view.catch_all_people`
    (`tools.ingest.account_state.account_view`) rather than re-walking
    `people` a third time: those two counts already apply the exact
    eligibility this needs (not active at this account, has an email,
    Verified/Catch-all verification, not do_not_contact, not an
    UNREACHABLE_CONTACT_STATUS — see that module's `account_view`
    docstring). A company Attio has never probed for catch-all
    (`catch_all` is 'Unknown' or unset, not 'Yes') never earns the bonus
    even when a person's own `email_verification` happens to read
    'Catch-all' — the bonus prices in the COMPANY's known catch-all state,
    never a stray per-person value.
    """
    bonus = 1 if (view.catch_all_people > 0
                  and Attio.value(company, 'catch_all') == 'Yes') else 0
    return min(4, min(4, view.verified_people) + bonus)


def _has_routable_row(sub_niches: tuple[str, ...],
                      rows: list[models.CampaignRow] | None) -> bool:
    """True when at least one Campaigns-tab row with Status Live (`row.live`;
    Planning and Archived rows never count) has a sub-niche cell that can
    match this account, by the exact two-taxonomy rule node 5 routes with
    (`route._sub_niche_applies`). An account whose sub-niche values route to
    no live row at all can only ever reach `route:sub_niche_excluded`
    downstream — and only after it has already spent one of this batch's
    slots for zero output — so node 2 refuses it before that happens
    (`accounts:no_routable_row`, 2026-09-15).

    `rows` is the SAME list `run.plan` already read once via
    `sheet.read_campaigns` before node 2 runs — never a second sheet read
    from here. `None`/empty means the caller hasn't wired the tab through
    (a fixture, or a caller other than `run.plan`) and reads as "not
    checked": this gate is additive, never the reason an unwired caller
    starts picking nothing at all.
    """
    if not rows:
        return True
    return any(route_mod._sub_niche_applies(row, sub_niches)[0]
              for row in rows if row.live)


def pick_accounts(attio, n: int, *, today: date, stage, universe=None,
                  rows: list[models.CampaignRow] | None = None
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
      3. its sub-niche values route to no LIVE Campaigns-tab row at all
         (`_has_routable_row`, against `rows`) -> `accounts:no_routable_row`
         (2026-09-15) — refused here, before it can spend a batch slot for
         zero output at `route`. `rows` is the same list `run.plan` already
         read via `sheet.read_campaigns`; this function never reads the
         sheet itself.

    Survivors are ordered to fill people, not to visit accounts (fixed
    2026-09-15, the dry-day defect, then refined the same day — cohort dry
    3): the daily KPI is met by pushing PEOPLE into campaigns, and a
    25-account batch spent on accounts with almost no bench, or with bench
    that can only ever fill ONE slot, wastes the batch. So the order is:

        key = (fillable == 0, -fillable,
               view.last_send is not None, view.last_send or date.min, rid)

    `fillable` (`_fillable_bench`) is the account's bench capped at what it
    could actually fill this cycle — `min(4, Verified count)` plus one more
    slot only when the account has a benched Catch-all person AND the
    company itself is a known catch-all domain, capped at 4 overall — NOT
    the raw `benched_emailable` count used before. Accounts with at least
    one fillable slot sort before accounts with none, ranked by MORE
    fillable slots first; oldest last-touch is only the TIE-BREAKER within
    each of those bands (a never-touched account, having nothing to
    compare, still sorts before any touched one at the same fillable
    count).

    Why raw bench count was wrong (cohort dry 3, 2026-09-15): a catch-all
    domain can only ever spend ONE catch-all address per cycle
    (`CATCH_ALL_PER_ACCOUNT`, decisions.md) no matter how many catch-all
    people sit on its bench. Ranking by raw `benched_emailable` let 5 of 25
    picked accounts be catch-all domains with a pile of catch-all-only
    people — each worth one send, not four — that still occupied 5 of the
    batch's 25 slots, capping the batch at 85 instead of closer to 100.
    Ranking by `fillable` instead means an account's rank reflects how many
    people it can actually send to this cycle, not how many happen to sit
    on its bench.

    Before that, the 2026-09-15 dry run picked 25 untouched, almost-empty
    imports (38 benched total) ahead of 150 accounts the finder had just
    filled with 4+ benched people each, purely because "untouched" beat
    "touched today" under the old oldest-last-touch-first rule — bench
    depth (now fillable depth) as the primary sort, recency as the
    tie-break, fixes both defects with the same key shape.

    A `fillable == 0` survivor cannot actually occur through this function
    today: `account_state.account_view` forces zero-emailable accounts to
    Exhausted before they ever read Available, so they stop at step 1
    above and never reach this ordering at all. The `fillable == 0` band in
    the key is kept anyway — cheap, and it is exactly the accounts that
    would be pure refill candidates (see below) if that invariant ever
    changed; `test_pick_accounts_new_order_ranks_bench_over_recency` and
    `test_pick_accounts_ranks_by_fillable_bench` exercise the ranking
    directly rather than assuming the invariant holds forever.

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

    survivors: list[tuple[dict, list[dict], list[dict], object, int, int, list[str], int]] = []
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
        sub_niches = tuple(Attio.options(company, 'sub_niche'))
        if not _has_routable_row(sub_niches, rows):
            stage.stop(rid, 'accounts:no_routable_row')
            continue
        count, distinct, slices = benched_emailable(people, view)
        fillable = _fillable_bench(view, company)
        survivors.append((company, people, enrollments, view, count, distinct, slices, fillable))

    survivors.sort(key=lambda row: (
        row[7] == 0, -row[7],
        row[3].last_send is not None, row[3].last_send or date.min, Attio.record_id(row[0]),
    ))

    picked: list[AccountPick] = []
    refill_candidates: list[dict] = []
    for index, (company, people, enrollments, view, count, distinct, slices, fillable) in enumerate(survivors):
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
            fillable=fillable,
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


def pick_cohort(attio, cohort_ids: list[str], *, today: date, stage, universe=None,
                rows: list[models.CampaignRow] | None = None
                ) -> tuple[list[AccountPick], list[dict]]:
    """(picked, refill_candidates) — the `--cohort PATH` variant of node 2
    (Luka, 2026-09-15: "I only care about the 25 accounts, I don't want
    other test data in there"). The accounts stage does not PICK here: it
    takes exactly `cohort_ids`, in the order the cohort file gave them, and
    arrives ONLY those ids — every other Available account in the universe
    is never even arrived, because the cohort IS the batch, not a pool to
    rank and truncate.

    Precedence, first-match-wins, same idea as `pick_accounts`:

      1. the id has no company record in `universe` at all ->
         `accounts:cohort_unavailable` (`load_cohort`'s `by_ids` read
         simply omits an id Attio doesn't have; this is the only place that
         absence is turned into a ledger row).
      2. `view.state != 'Available'` -> `accounts:not_available`, same
         detail (the state name) `pick_accounts` uses — a found-but-unusable
         cohort account reads exactly like a found-but-unusable universe
         account, same account-state machine.
      3. no bare domain on `domains` -> `accounts:no_domain`.
      4. its sub-niche values route to no LIVE Campaigns-tab row at all
         (`_has_routable_row`, against `rows`) -> `accounts:no_routable_row`
         (2026-09-15), same check `pick_accounts` runs — a cohort id that
         cannot route is reported here, not silently filled. `rows` is the
         same list `run.plan` already read; this function never reads the
         sheet itself.

    Survivors are picked in COHORT FILE ORDER, never re-ranked by bench
    depth or recency — there is nothing to rank when the batch is a fixed,
    human-picked list, and the whole point of a cohort is that it names the
    batch instead of the bench-depth sort choosing it. There is no
    `accounts:over_batch` here: the CLI already refuses a cohort longer
    than `BATCH_CAP` before this function ever runs (`__main__.py`), so
    every survivor is picked.

    Node 3 (refill trigger) is UNCHANGED from `pick_accounts`: the same
    `benched_emailable` call, the same `< 4` flag, the same
    `refill_candidates` shape — `loop.py`'s refill step reads this list
    exactly as it would after a normal batch, so "the refill list is the
    cohort's under-4 accounts" needs no special case downstream at all.
    `AccountPick.fillable` is still computed and set here, the same
    `_fillable_bench` call `pick_accounts` makes, purely so the plan doc's
    `to_dict()` snapshot carries a real number for a cohort pick too — it
    plays no role in ordering, since a cohort is never re-ranked.
    """
    if universe is None:
        universe = load_cohort(attio, cohort_ids)
    companies, people_by_company, enrollments_by_company = universe
    by_id = {Attio.record_id(c): c for c in companies}

    stage.arrive(cohort_ids)

    picked: list[AccountPick] = []
    refill_candidates: list[dict] = []
    for rid in cohort_ids:
        company = by_id.get(rid)
        if company is None:
            stage.stop(rid, 'accounts:cohort_unavailable', 'no company record for this id')
            continue

        people = people_by_company.get(rid, [])
        enrollments = enrollments_by_company.get(rid, [])
        view = account_state.account_view(company, people, enrollments, today=today)
        if view.state != 'Available':
            stage.stop(rid, 'accounts:not_available', view.state)
            continue
        if _account_domain(company) is None:
            stage.stop(rid, 'accounts:no_domain')
            continue
        sub_niches = tuple(Attio.options(company, 'sub_niche'))
        if not _has_routable_row(sub_niches, rows):
            stage.stop(rid, 'accounts:no_routable_row')
            continue

        count, distinct, slices = benched_emailable(people, view)
        fillable = _fillable_bench(view, company)
        stage.pass_on(rid)
        pick = AccountPick(
            record_id=rid,
            name=Attio.value(company, 'name'),
            domain=_account_domain(company),
            employee_range=Attio.value(company, 'employee_range'),
            sub_niches=sub_niches,
            view=view,
            last_touch=view.last_send,
            benched_emailable=count,
            distinct_slices=distinct,
            fillable=fillable,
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
