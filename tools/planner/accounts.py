"""
tools/planner/accounts.py — nodes 2 (pick accounts) and 3 (refill trigger),
`context/process/04-decision-layer.md`.

Node 2 turns "today's demand" into a concrete list of accounts to work: only
**Available** accounts (`tools/ingest/account_state.py` is the state
machine, shared with `screen.py` — see that module's docstring for why
recency, never `outcome`, decides "in sequence"), accounts with banked,
not-yet-contacted target people first, capped at the batch size and split
half 51-250, half 11-50 (Luka, 2026-10-08; `size_targets`). Banked
people carry no email by design, so the bank counts as incoming emailable
when the state is read (`_assess`). Node 3 rides along: a picked account
nobody has searched yet (`companies.people_found_at` empty) is listed for
the finder.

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

from . import fill, models
from . import route as route_mod
from .models import AccountPick, SENDABLE_VERIFICATION

COMPANIES = 'companies'
PEOPLE = 'people'
ENROLLMENTS = 'campaign_enrollments'

_SCHEME = re.compile(r'^[a-z][a-z0-9+.\-]*://', re.IGNORECASE)


# Which accounts are size-eligible, and which batch band each fills (Luka,
# 2026-10-21, after the account pool audit). `employee_range` is vendor
# headcount, ~3x wrong for PM firms (`context/research/account-mapping.md`
# Rule 10: never size-gate on one headcount source), and the September
# mapping size-checked every account it stamped In ICP (undersize/oversize
# verdicts). So an `icp_status` In ICP account is in size whatever its
# vendor range says, except a vendor range of 251-1K or above (oversize).
# An account nobody verified (blank status) still needs 11-50 or 51-250.
# Band: 51-250 is the big side; 11-50, 1-10 and blank the small side
# ("unknown size = small side").
IN_ICP = 'In ICP'
_SMALL_SIDE_IN_ICP = ('', '1-10')


def size_band(company: dict) -> str | None:
    """The batch band (`models.BAND_51_250` / `models.BAND_11_50`) this
    account fills, or None when it is not size-eligible. Out/Unreachable/
    Borderline are `_gate`'s stops, not this function's."""
    size = Attio.value(company, 'employee_range') or ''
    if size == models.BAND_51_250:
        return models.BAND_51_250
    if size == models.BAND_11_50:
        return models.BAND_11_50
    if (Attio.value(company, 'icp_status') or '') == IN_ICP and size in _SMALL_SIDE_IN_ICP:
        return models.BAND_11_50
    return None


def load_universe(attio, *, niche: str = 'Property Management'
                  ) -> tuple[list[dict], dict[str, list[dict]], dict[str, list[dict]]]:
    """(companies, people_by_company_id, enrollments_by_company_id).

    THREE reads, all size-aware (`tools/ingest/CLAUDE.md`, "Size-aware
    reads") — never a per-account query and never a walk of the people
    object. Never filters server-side on `sweep_state`: nothing writes it
    yet, so that filter would return zero rows every time (the same trap
    `tools/finder/accounts.py:pick` already documents).

    The companies read is niche AND (11-50 or 51-250 or icp_status In ICP),
    then `size_band` drops the In ICP accounts a vendor range calls 251-1K+
    (before the people reads, so those stay small).
    """
    companies = attio.query(COMPANIES, {
        '$and': [
            {'niche': niche},
            {'$or': [{'employee_range': models.BAND_11_50}, {'employee_range': models.BAND_51_250},
                     {'icp_status': IN_ICP}]},
        ],
    })
    companies = [c for c in companies if size_band(c)]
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


def _has_routable_row(sub_niches: tuple[str, ...],
                      rows: list[models.CampaignRow] | None) -> bool:
    """True when at least one Live or Planning Campaigns-tab row has a
    sub-niche cell that can match this account, by the exact two-taxonomy
    rule routing uses (`route._sub_niche_applies`). Planning counts because
    fill holds a Planning share visibly (`fill:held_planning`) instead of
    hiding the account here; only Archived rows never count. An account no
    row can take would spend a batch slot for zero output, so node 2 refuses
    it (`accounts:no_routable_row`).

    `rows` is the SAME list `run.plan` already read via
    `sheet.read_campaigns`; `None`/empty means "not checked" (a fixture, or a
    caller that did not wire the tab through), never "nothing routes".
    """
    if not rows:
        return True
    return any(route_mod._sub_niche_applies(row, sub_niches)[0]
               for row in rows if row.status != models.STATUS_ARCHIVED)


def linkedin_on(rows: list[models.CampaignRow] | None, remaining: dict | None) -> bool:
    """LinkedIn can take people today: a Live or Planning LinkedIn row on
    the tab and the day's `LinkedIn total` remaining above 0 (the number
    fill gives LinkedIn). Off, account picking counts the email-only bank,
    byte for byte as before 2026-10-08."""
    if int((remaining or {}).get(models.LINKEDIN, 0) or 0) <= 0:
        return False
    return any(r.channel == models.LINKEDIN
               and r.status in (models.STATUS_LIVE, models.STATUS_PLANNING)
               for r in rows or ())


def _assess(company: dict, people: list[dict], enrollments: list[dict], *, today: date,
            persona_fn, linkedin: bool = False) -> tuple[object, list, bool]:
    """(view, bank candidates, never_searched). Banked people carry no email
    by design, so the account state machine alone would read every bank-only
    account Exhausted; the bank (or a search that has not run yet) counts as
    incoming emailable, the hook `account_view` already has for refills.
    With `linkedin` (`linkedin_on`) the bank also holds the L4/L3 people
    with a LinkedIn URL whose email lookup failed (`fill.linkedin_supply`),
    so an account whose people only LinkedIn can take is not Exhausted."""
    view = account_state.account_view(company, people, enrollments, today=today)
    never_searched = not Attio.value(company, 'people_found_at')
    cands: list = []
    if view.state in ('Available', 'Exhausted'):
        cands = fill.bank_candidates(people, enrollments, view, today=today,
                                     persona_fn=persona_fn, linkedin=linkedin)
        if view.state == 'Exhausted' and (cands or never_searched):
            incoming = len(cands) + (1 if never_searched else 0)
            view = account_state.account_view(company, people, enrollments, today=today,
                                              incoming_emailable=incoming)
    return view, cands, never_searched


def _people_found(company: dict) -> float | None:
    """The stored `people_found` count. Read raw: `Attio.value` chains its
    shapes with `or`, so a stored 0 (the one value that matters here) would
    read as None."""
    entries = (company.get('values') or {}).get('people_found') or []
    return entries[0].get('value') if entries else None


def _gate(company: dict, view, rows) -> tuple[str | None, str]:
    """The first-match-wins account stops, shared by both pickers. An account
    the people search came back empty on is marked in Attio (`people_found`
    0, Luka 2026-10-05) and stops first, whatever its state; so does one
    binned because its identity could not be confirmed (`icp_status`
    Unreachable, the ingest stamp: "just bin them")."""
    icp = Attio.value(company, 'icp_status') or ''
    if icp == 'Unreachable':
        return 'accounts:unreachable', 'icp_status Unreachable'
    # An account the TAM classifier or a research pass ruled out of the ICP
    # ("Out - Commercial", "Out - HOA", ...) is never picked (2026-10-06,
    # under Luka's e2e go: listing research found commercial, retail,
    # mobile-home and HOA firms in a batch).
    if icp.startswith('Out'):
        return 'accounts:out_of_icp', f'icp_status {icp}'
    # Size is `size_band` (Luka, 2026-10-21, Rule 10): icp_status In ICP is
    # in size at any vendor range below 251-1K; an unverified account needs
    # 11-50 or 51-250. `load_universe` reads only those; `pick_accounts`
    # stops the rest `accounts:out_of_size`. Otherwise icp_status only
    # EXCLUDES: Out - ... and Unreachable above, and Borderline (research
    # found the firm only partly fits). Blank and Unclassified are eligible
    # (requiring "In ICP", 2026-10-06, starved the batches).
    if icp == 'Borderline':
        return 'accounts:not_in_icp', 'icp_status Borderline'
    if _people_found(company) == 0:
        return 'accounts:nobody_found', f"people_found_at {Attio.value(company, 'people_found_at')}"
    if view.state != 'Available':
        return 'accounts:not_available', view.state
    if _account_domain(company) is None:
        return 'accounts:no_domain', ''
    if not _has_routable_row(tuple(Attio.options(company, 'sub_niche')), rows):
        return 'accounts:no_routable_row', ''
    return None, ''


def _levels(cands: list) -> list[str]:
    return sorted({s.level for s in cands})


def _account_pick(company: dict, people: list[dict], enrollments: list[dict], view,
                  cands: list) -> tuple[AccountPick, list[str]]:
    count, distinct, slices = benched_emailable(people, view)
    levels = _levels(cands)
    pick = AccountPick(
        record_id=Attio.record_id(company),
        name=Attio.value(company, 'name'),
        domain=_account_domain(company),
        # the batch band, so routing sees 11-50 for an In ICP account a vendor
        # sized 1-10 or left blank (a row's '11-250' never matches '1-10')
        employee_range=size_band(company) or Attio.value(company, 'employee_range'),
        sub_niches=tuple(Attio.options(company, 'sub_niche')),
        view=view,
        last_touch=view.last_send,
        benched_emailable=count,
        distinct_slices=distinct,
        fillable=len(levels),
        bank_candidates=len(cands),
        levels_with_candidates=tuple(levels),
        people_found_at=Attio.value(company, 'people_found_at'),
        company=company,
        people=tuple(people),
        enrollments=tuple(enrollments),
    )
    return pick, slices


def _refill(pick: AccountPick, slices: list[str], stage, refill: list[dict]) -> None:
    """Node 3: a picked account nobody has searched yet goes to the finder.
    An account already searched is never re-searched from here; its bank is
    what it is until a human decides otherwise."""
    stage.flag(pick.record_id, 'accounts:refill_needed', 'never searched (people_found_at empty)')
    refill.append({
        'record_id': pick.record_id,
        'name': pick.name,
        'domain': pick.domain,
        'employee_range': pick.employee_range,
        'people_found_at': None,
        'bank_candidates': pick.bank_candidates,
        'benched_emailable': pick.benched_emailable,
        'distinct_slices': pick.distinct_slices,
        'slices': slices,
    })


def size_targets(n: int, share_51_250: int = models.DEFAULT_SHARE_51_250) -> dict[str, int]:
    """`{band: target}` for an `n`-account batch (Luka, 2026-10-08: half
    51-250, half 11-50). 51-250 gets `floor(n * share / 100)`, 11-50 the
    rest, so the odd account of an odd batch always goes to 11-50: 25 is 12
    + 13. One fixed rule, no state carried between batches; 11-50 takes it
    because it is the band Luka is spending to test copy, 51-250 the one he
    is conserving."""
    big = n * share_51_250 // 100
    return {models.BAND_51_250: big, models.BAND_11_50: n - big}


def _split_by_size(survivors: list[tuple], n: int, share_51_250: int) -> dict[str, str]:
    """`{record_id: flag detail}` of the accounts the batch takes. Survivors
    come in rank order; each band takes its best-ranked accounts up to its
    target, so size never outranks the bank (never size-first). A band
    short of eligible accounts leaves slots, which go to the best-ranked
    accounts left over, whatever their size; those carry a detail naming the
    short band, the rest `''`."""
    targets = size_targets(n, share_51_250)
    taken = dict.fromkeys(targets, 0)
    chosen: dict[str, str] = {}
    left: list[tuple[str, str]] = []
    for s in survivors:
        rid, band = Attio.record_id(s[1]), size_band(s[1]) or ''
        if band in targets and taken[band] < targets[band]:
            taken[band] += 1
            chosen[rid] = ''
        else:
            left.append((rid, band))
    short = '; '.join(f'{b} short ({taken[b]} of {t})' for b, t in targets.items()
                      if taken[b] < t)
    for rid, band in left[:n - len(chosen)]:
        chosen[rid] = f"{short}; filled from {band or 'no size band'}"
    return chosen


def size_split(picked: list[AccountPick], targets: dict[str, int] | None) -> dict:
    """The report's `size_split`: accounts picked per `employee_range`, each
    band's target (`None` for a `--cohort` run, which keeps its own list),
    and the bands that came up short. A band only picks fewer than its
    target when it had fewer eligible accounts; the other band's spare
    accounts took its slots (`accounts:size_band_short` on each)."""
    counts: dict[str, int] = {}
    for p in picked:
        band = p.employee_range or 'blank'
        counts[band] = counts.get(band, 0) + 1
    short = [b for b, t in (targets or {}).items() if counts.get(b, 0) < t]
    return {'targets': targets, 'picked': counts, 'short': short}


def pick_accounts(attio, n: int, *, today: date, stage, universe=None,
                  rows: list[models.CampaignRow] | None = None, persona_fn=None,
                  share_51_250: int = models.DEFAULT_SHARE_51_250, linkedin: bool = False
                  ) -> tuple[list[AccountPick], list[dict]]:
    """(picked, refill_candidates). Node 2 + node 3.

    Every candidate company ARRIVES at `stage`. Per company, first the bank
    (`_assess`: banked, persona-labelled, not-yet-contacted people via
    `fill.bank_candidates`, with `persona_fn=None` meaning the level + role
    fallback, exactly as in fill), then the stops, first match wins:

      1. state not Available -> `accounts:not_available`, the state as detail
         (a searched account with an empty bank stays Exhausted here);
      2. no bare domain -> `accounts:no_domain`;
      3. no Live or Planning row can take its sub-niche ->
         `accounts:no_routable_row`.

    Survivors are ranked to fill people, not to visit accounts:

        key = (0 if bank else (1 if never searched else 2), -levels with a candidate,
               view.last_send is not None, view.last_send or date.min, rid)

    An account with banked people comes first, the more levels it can fill
    the better (one person per level per account is the unit); then accounts
    never searched, which the finder fills this cycle; then anything else.
    Oldest last-touch only breaks ties.

    An account `size_band` gives no band stops `accounts:out_of_size`
    (after the gate). The batch is split by size (Luka, 2026-10-08):
    `share_51_250` percent of `n` from 51-250, the rest from 11-50
    (`size_targets`: 25 = 12 + 13), each band its best-ranked accounts; the
    band is `size_band`'s, so an In ICP account sized 1-10 or blank fills
    11-50 (Luka, 2026-10-21). A band with too few eligible
    accounts is filled from the other and those accounts flag
    `accounts:size_band_short` (`_split_by_size`). The rest stop
    `accounts:over_batch` (detail: the account's size), and the picked keep
    rank order. Picked accounts never searched flag
    `accounts:refill_needed` and are listed in `refill_candidates`.
    `linkedin` (`linkedin_on`) lets the bank count people only LinkedIn can
    take (`_assess`).
    """
    if universe is None:
        universe = load_universe(attio)
    companies, people_by_company, enrollments_by_company = universe

    stage.arrive(companies)

    survivors: list[tuple] = []
    for company in companies:
        rid = Attio.record_id(company)
        people = people_by_company.get(rid, [])
        enrollments = enrollments_by_company.get(rid, [])
        view, cands, never_searched = _assess(company, people, enrollments, today=today,
                                              persona_fn=persona_fn, linkedin=linkedin)
        stop, detail = _gate(company, view, rows)
        if not stop and size_band(company) is None:
            stop, detail = 'accounts:out_of_size', (
                f"employee_range {Attio.value(company, 'employee_range') or 'blank'}, "
                f"icp_status {Attio.value(company, 'icp_status') or 'blank'}")
        if stop:
            stage.stop(rid, stop, detail)
            continue
        key = (0 if cands else (1 if never_searched else 2), -len(_levels(cands)),
               view.last_send is not None, view.last_send or date.min, rid)
        survivors.append((key, company, people, enrollments, view, cands, never_searched))

    survivors.sort(key=lambda s: s[0])
    chosen = _split_by_size(survivors, n, share_51_250)

    picked: list[AccountPick] = []
    refill_candidates: list[dict] = []
    for _key, company, people, enrollments, view, cands, never_searched in survivors:
        rid = Attio.record_id(company)
        if rid not in chosen:
            stage.stop(rid, 'accounts:over_batch',
                       f"employee_range {Attio.value(company, 'employee_range') or 'blank'}")
            continue
        stage.pass_on(rid)
        if chosen[rid]:
            stage.flag(rid, 'accounts:size_band_short', chosen[rid])
        pick, slices = _account_pick(company, people, enrollments, view, cands)
        picked.append(pick)
        if never_searched:
            _refill(pick, slices, stage, refill_candidates)

    return picked, refill_candidates


def pick_cohort(attio, cohort_ids: list[str], *, today: date, stage, universe=None,
                rows: list[models.CampaignRow] | None = None, persona_fn=None,
                linkedin: bool = False) -> tuple[list[AccountPick], list[dict]]:
    """(picked, refill_candidates) — the `--cohort PATH` variant of node 2
    (Luka, 2026-09-15: "I only care about the 25 accounts"). It arrives ONLY
    `cohort_ids`, in file order, because the cohort IS the batch.

    An id with no company record stops `accounts:cohort_unavailable`; every
    other id goes through the same `_assess` + `_gate` as `pick_accounts`.
    Survivors keep cohort file order, never re-ranked, never split by size
    (the cohort is the exact list; the daily loop's cohort is p1's split
    `pick_accounts` output), and there is no
    `accounts:over_batch` (the CLI refuses a cohort over `BATCH_CAP`). Node 3
    is the same: a picked account never searched is flagged and listed.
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
        view, cands, never_searched = _assess(company, people, enrollments, today=today,
                                              persona_fn=persona_fn, linkedin=linkedin)
        stop, detail = _gate(company, view, rows)
        if not stop and size_band(company) is None:
            stop, detail = 'accounts:out_of_size', (
                f"employee_range {Attio.value(company, 'employee_range') or 'blank'}, "
                f"icp_status {Attio.value(company, 'icp_status') or 'blank'}")
        if stop:
            stage.stop(rid, stop, detail)
            continue
        stage.pass_on(rid)
        pick, slices = _account_pick(company, people, enrollments, view, cands)
        picked.append(pick)
        if never_searched:
            _refill(pick, slices, stage, refill_candidates)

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
