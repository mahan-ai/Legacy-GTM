"""
The allocator (C6 core, 15-process-upgrade-build.md): which campaign row each
chosen person goes to. Pure on purpose: no Attio, no sheet, no network, no
ledger. Fill (`fill.py`) builds the `Candidate`s, calls `allocate`, and turns
the three result lists into ledger passes and stops, so every rule here is
testable with hand-built rows.

Why it works the way it does:

  - `Share %` splits each persona's people across its Live + Planning rows,
    so a strategy change is a sheet edit, not code.
  - Planning shares are held: the people allotted to a Planning row stay
    banked (`fill:held_planning`) instead of leaking onto the Live rows,
    so flipping a row Live later does not change anyone else's split.
  - The best people are spread by smooth weighted round-robin, so every row
    gets a fair slice of the top of the list, not just the biggest row.
  - The batch is trimmed to the channel's remaining daily total
    (`fill:over_daily_total`), proportionally to what each row was given.

Research-driven allocation (16-research-driven-allocation.md R3, 2026-10-05):

  - Share % allots each person to a chain HEAD (a row with a share; a
    fallback-only row has a blank share and is reachable only by the walk),
    so a chain's share applies to the chain as a whole.
  - Then each allotment walks head -> `Fallback` -> ...: the first row the
    person may take (`row_matches`, copy-angle not received) whose walk
    facts (`models.WALK_FACT_NAMES`) are all present wins. Only those facts
    are checked; every other required var stays dispatch's to hold.
  - Hold and trim apply to the row the walk lands on. No row fits ->
    `no_row_fits` (fill stops it `fill:no_row_fits`).
  - Without facts (no `--facts`) nobody walks: every allotment keeps its
    head, and one whose chain needs listing facts is `facts_pending`. The
    same per account: an account with no unexpired `listing_category` was
    not researched, which is not "no listing", so an allotment whose head
    needs listing facts keeps the head (`facts_pending`) instead of
    falling to a row that needs none.
"""
from __future__ import annotations

import dataclasses
from dataclasses import dataclass, field
from typing import Mapping, Sequence

from .models import (
    ACCOUNT_FACT_NAMES, LINKEDIN, LINKEDIN_LEVELS, LISTING_CATEGORY, MAGNET_USE_CASE, PERSONAS,
    STATUS_ARCHIVED, STATUS_LIVE, STATUS_PLANNING, WALK_FACT_NAMES, CampaignRow, Fact,
)
from .route import _size_matches, _sub_niche_applies

EMAIL = 'Email'


@dataclass(frozen=True)
class Candidate:
    """One chosen person, already screened by fill. `rank_key` is fill's
    best-first order (smaller is better); `row_ids` are the sheet rows
    `eligible_rows` allowed, ascending."""
    record_id: str
    account_id: str
    persona: str                      # one of models.PERSONAS
    level: str                        # models.PERSONA_LEVEL[persona]
    role_type: str | None
    rank_key: tuple
    tried_use_cases: frozenset[str] = frozenset()
    # Sales hook x magnet (CONTEXT.md §3.6/§3.7, F8): every magnet id this
    # person has already been sent, so `run.plan`'s `magnet_fit(cand)` can
    # pass it straight to `pairs.fit` as the 90-day-rule-equivalent re-touch
    # memory. Never read anywhere else in allocate.py itself.
    tried_magnets: frozenset[str] = frozenset()
    has_linkedin: bool = False
    employee_range: str | None = None
    sub_niches: tuple[str, ...] = ()
    row_ids: tuple[int, ...] = ()

    @property
    def ledger_id(self) -> str:
        return self.record_id


@dataclass(frozen=True)
class Assignment:
    """`row` is the row the person goes to (the walk's landing row); `head`
    the chain head Share % allotted (None = `row` is the head). `vars` are
    the walk facts `row` needs, `vars_expire` the earliest R1 `expires_at`
    among them."""
    candidate: Candidate
    row: CampaignRow
    head: CampaignRow | None = None
    vars: dict = field(default_factory=dict)
    vars_expire: str | None = None
    facts_pending: bool = False

    @property
    def fell_back(self) -> bool:
        return self.head is not None and self.head.row != self.row.row


@dataclass
class Allocation:
    picks: list[Assignment] = field(default_factory=list)    # Live, inside the daily total, best-first
    held: list[Assignment] = field(default_factory=list)     # Planning rows -> fill:held_planning
    trimmed: list[Assignment] = field(default_factory=list)  # over the channel total -> fill:over_daily_total
    no_row_fits: list[tuple[Assignment, str]] = field(default_factory=list)  # (head allotment, why)
    facts_needed: dict[str, list[str]] = field(default_factory=dict)        # account_id -> fact names
    groups: list[dict] = field(default_factory=list)
    channels: dict[str, dict] = field(default_factory=dict)
    walk: dict = field(default_factory=dict)


def largest_remainder(weights: Sequence[float], total: int) -> list[int]:
    """Whole numbers proportional to `weights` that sum to `total`. Floors
    first, then one leftover unit each to the largest fractions; a lower
    index wins a tie, so the result never depends on dict or set order."""
    n = len(weights)
    weight_sum = sum(weights)
    if total <= 0 or weight_sum <= 0:
        return [0] * n
    exact = [w * total / weight_sum for w in weights]
    out = [int(x) for x in exact]
    leftover = total - sum(out)
    order = sorted(range(n), key=lambda i: (-(exact[i] - out[i]), i))
    for i in order[:leftover]:
        out[i] += 1
    return out


def _department_matches(cand: Candidate, row: CampaignRow) -> bool:
    """An L4 row reaches executives in any department (our data files them
    under Ops); an empty Department list is a wildcard; otherwise the
    person's `role_type` must be one of the listed departments."""
    if cand.level == 'L4' or not row.departments:
        return True
    role = (cand.role_type or '').strip().casefold()
    if not role:
        return False
    return any(role == (d or '').strip().casefold() for d in row.departments)


def _channel_matches(cand: Candidate, row: CampaignRow) -> bool:
    """Email reaches anyone (fill finds the address later); a LinkedIn row
    needs a profile and an L4/L3 person (Luka, 2026-10-08: "no l2 or l1"),
    whatever the row's `target_level` says, so a tab typo can never put an
    L2/L1 on LinkedIn. Any other spelling is a sheet typo and never
    routes."""
    if row.channel == EMAIL:
        return True
    return row.channel == LINKEDIN and cand.has_linkedin and cand.level in LINKEDIN_LEVELS


def row_matches(cand: Candidate, row: CampaignRow, *, level_guard: bool = True) -> bool:
    """Could this row ever take this person? Live and Planning both count,
    because a Planning row's share is held, not handed to the Live rows.
    `level_guard=False` skips only the LinkedIn L4/L3 guard, to tell a
    person the guard blocked (`linkedin_level_rows`) from one no row fits."""
    if row.status == STATUS_ARCHIVED:
        return False
    if cand.level not in (row.target_levels or (row.target_level,)):
        return False
    if not _department_matches(cand, row):
        return False
    if not (cand.employee_range is None or row.employee_range == ''
            or _size_matches(row.employee_range, cand.employee_range)):
        return False
    if not _sub_niche_applies(row, cand.sub_niches)[0]:
        return False
    if not level_guard and row.channel == LINKEDIN:
        return cand.has_linkedin
    return _channel_matches(cand, row)


def linkedin_level_rows(cand: Candidate, rows: Sequence[CampaignRow]) -> list[int]:
    """The LinkedIn rows that would take this person but for the L4/L3
    guard (empty for an L4/L3 person): why an L2/L1 stops
    `fill:linkedin_level` instead of `fill:no_row`."""
    if cand.level in LINKEDIN_LEVELS:
        return []
    return sorted(r.row for r in rows if r.channel == LINKEDIN
                  and row_matches(cand, r, level_guard=False))


def linkedin_rows_below_l3(rows: Sequence[CampaignRow]) -> list[dict]:
    """Every Live/Planning LinkedIn row whose `target_level` names a level
    LinkedIn never takes: the guard means it reaches nobody at that level,
    so the plan report lists it (`campaign_rows_linkedin_level`) even when
    no pick reached it."""
    out = []
    for r in sorted(rows, key=lambda r: r.row):
        bad = [lv for lv in (r.target_levels or (r.target_level,)) if lv not in LINKEDIN_LEVELS]
        if r.channel == LINKEDIN and r.status != STATUS_ARCHIVED and bad:
            out.append({'row': r.row, 'name': r.name, 'status': r.status,
                        'reason': 'fill:linkedin_level',
                        'detail': f'target_level {",".join(bad)}: LinkedIn takes L4/L3 only'})
    return out


def eligible_rows(cand: Candidate, rows: Sequence[CampaignRow],
                  channel: str | None = None) -> tuple[tuple[CampaignRow, ...], str | None, str]:
    """`(rows, None, '')` or `((), reason, detail)`. The three reasons are
    told apart because each needs a different fix: a missing row, a row
    with no share, or a person who already got every copy-angle. `channel`
    (2026-10-08) looks at that channel's rows only: fill asks once per
    channel, so Share % splits each channel's people over its own rows."""
    if channel is not None:
        rows = [r for r in rows if r.channel == channel]
    matched = sorted((r for r in rows if row_matches(cand, r)), key=lambda r: r.row)
    if not matched:
        return (), 'fill:no_row', f'{cand.persona}/{cand.level}/role_type={cand.role_type or ""}'
    shared = [r for r in matched if (r.share or 0) > 0]
    if not shared:
        return (), 'fill:no_share', 'rows ' + ','.join(str(r.row) for r in matched)
    untried = [r for r in shared if r.use_case not in cand.tried_use_cases]
    if not untried:
        return (), 'fill:exhausted_use_cases', ','.join(sorted(cand.tried_use_cases))
    return tuple(untried), None, ''


# ------------------------------------------------------------ chains (R2/R3)


def _levels(row: CampaignRow) -> frozenset[str]:
    return frozenset(row.target_levels or (row.target_level,))


def resolve_chain(head: CampaignRow, rows: Sequence[CampaignRow]) -> tuple[list[CampaignRow], dict | None]:
    """`([head, fallback, ...], bad)`. Each `Fallback` names the next row by
    its full name; the chain ends at a blank `Fallback`, or EARLY at a link
    that names no non-Archived row at the same level, names a row on the
    other channel, names two rows, or loops back into the chain. `bad` describes that link (None when the
    chain ended cleanly); it never raises."""
    chain = [head]
    while chain[-1].fallback:
        cur = chain[-1]
        hits = [r for r in rows if r.name == cur.fallback and r.status != STATUS_ARCHIVED]
        why = ''
        if not hits:
            why = 'no Live or Planning row has that name'
        elif len(hits) > 1:
            why = 'rows ' + ','.join(str(r.row) for r in hits) + ' share that name'
        elif _levels(hits[0]) != _levels(cur):
            why = f'row {hits[0].row} is {hits[0].target_level}, not {cur.target_level}'
        elif hits[0].channel != cur.channel:
            # A chain never changes channel (2026-10-08): the person was put
            # on this channel by the daily split, not by the walk.
            why = f'row {hits[0].row} is {hits[0].channel}, not {cur.channel}'
        elif any(r.row == hits[0].row for r in chain):
            why = f'cycle: row {hits[0].row} is already in the chain'
        if why:
            return chain, {'row': cur.row, 'name': cur.name, 'status': cur.status,
                           'fallback': cur.fallback, 'detail': why}
        chain.append(hits[0])
    return chain, None


def bad_fallbacks(rows: Sequence[CampaignRow]) -> list[dict]:
    """Every Live/Planning row whose `Fallback` link ends a chain early
    (`resolve_chain`'s `bad`), once each, by sheet row: the plan report's
    `campaign_rows_bad_fallback`, listed even when no pick reached it."""
    bad: dict[int, dict] = {}
    for r in rows:
        if r.status != STATUS_ARCHIVED and r.fallback:
            _chain, link = resolve_chain(r, rows)
            if link:
                bad[link['row']] = link
    return [bad[n] for n in sorted(bad)]


def chain_fact_names(chain: Sequence[CampaignRow],
                     magnet_fact_names: Sequence[str] = ()) -> list[str]:
    """The `ACCOUNT_FACT_NAMES` any row of the chain needs, in that tuple's
    order: what research must supply before the walk can choose.

    `magnet_fact_names` (sales hook x magnet, §3.6/§3.7; F8, F9.1): engineering-
    spec PLN-2 — "an allotment whose HEAD row has use_case == MAGNET_USE_CASE,
    status Live and channel Email" adds `magnet_fact_names`. The head row's
    own `required_vars` never names listing facts (it is `subject_1, email_1,
    email_2, email_3`), but its fit still depends on them through `magnet_fit`/
    `pairs.fit` whenever a Live pair's hook or magnet needs the listing
    signal — `run.plan` passes `ACCOUNT_FACT_NAMES` here exactly when that is
    true for this round's config, so such a chain still asks research for the
    same facts a listing-signal row would. Only the HEAD (`chain[0]`) is
    checked, and only when it is Live: a Fallback deeper in the chain that
    happens to be a magnet row, or a magnet head that is only Planning, never
    triggers this (it is not what the person is being sent right now)."""
    needed = {v for r in chain for v in r.required_vars}
    head = chain[0] if chain else None
    if (magnet_fact_names and head is not None and head.use_case == MAGNET_USE_CASE
            and head.channel == EMAIL and head.status == STATUS_LIVE):
        needed |= set(magnet_fact_names)
    return [n for n in ACCOUNT_FACT_NAMES if n in needed]


def walk(cand: Candidate, chain: Sequence[CampaignRow],
         facts: Mapping[str, Fact], *, magnet_fit=None) -> tuple[Assignment | None, str]:
    """The first row of `chain` this person may take (`row_matches`, a
    copy-angle not received, and — for a Live Email magnet row — a fitting
    hook x magnet pair) whose `WALK_FACT_NAMES` needs are all in `facts`
    (the account's unexpired facts plus `l3_first_name`), as an Assignment
    carrying those facts' values; or `(None, why)` naming what stopped each
    row.

    `magnet_fit` (sales hook x magnet, CONTEXT.md §3.6, Rev 5; F8, A23):
    `magnet_fit(cand) -> bool`, or `None` (the default) to never skip on
    it — a missing or invalid Outreach Copy config must never stop the
    walk. When a Live, Email, `MAGNET_USE_CASE` row's `magnet_fit(cand)` is
    False, the row counts as exhausted for this person exactly like an
    already-received copy-angle, and the walk takes its `Fallback`."""
    why = []
    for r in chain:
        if not row_matches(cand, r):
            why.append(f'row {r.row} does not fit the person')
            continue
        if r.use_case in cand.tried_use_cases:
            why.append(f'row {r.row} {r.use_case} already received')
            continue
        if (magnet_fit is not None and r.status == STATUS_LIVE and r.channel == EMAIL
                and r.use_case == MAGNET_USE_CASE and not magnet_fit(cand)):
            why.append(f'row {r.row} no fitting hook x magnet pair for this person right now')
            continue
        needs = [v for v in r.required_vars if v in WALK_FACT_NAMES]
        missing = [v for v in needs if v not in facts]
        if missing:
            why.append(f'row {r.row} missing {",".join(missing)}')
            continue
        dated = [facts[v] for v in needs if facts[v].expires is not None]
        expire = min(dated, key=lambda f: f.expires).expires_at if dated else None
        return Assignment(cand, r, head=chain[0], vars={v: facts[v].value for v in needs},
                          vars_expire=expire), ''
    return None, '; '.join(why)


def _best_first(c: Candidate) -> tuple:
    return (c.rank_key, c.record_id)


def _check_inputs(cands: Sequence[Candidate], rows_by_row: dict[int, CampaignRow]) -> None:
    seen: set[str] = set()
    for c in cands:
        if c.record_id in seen:
            raise ValueError(f'duplicate candidate {c.record_id}')
        seen.add(c.record_id)
        if not c.row_ids:
            raise ValueError(f'candidate {c.record_id} has no row_ids')
        for i in c.row_ids:
            row = rows_by_row.get(i)
            if row is None or (row.share or 0) <= 0 or row.status == STATUS_ARCHIVED:
                raise ValueError(f'candidate {c.record_id}: row {i} missing, Archived or has no share')


def _assign_group(members: list[Candidate], grows: list[CampaignRow]) -> tuple[list[Assignment], list[int]]:
    """Smooth weighted round-robin inside the quotas: each turn every row
    with quota left gains its share, the leader takes the next-best person
    and pays back the turn's total. Quotas are over rows every member may
    take, so no one ever needs an overflow row."""
    quota = largest_remainder([r.share for r in grows], len(members))
    current = {r.row: 0.0 for r in grows}
    left = {r.row: q for r, q in zip(grows, quota)}
    out: list[Assignment] = []
    for cand in members:
        active = [r for r in grows if left[r.row] > 0]
        for r in active:
            current[r.row] += r.share
        pick = max(active, key=lambda r: (current[r.row], -r.row))
        current[pick.row] -= sum(r.share for r in active)
        left[pick.row] -= 1
        out.append(Assignment(cand, pick))
    return out, quota


def _group_report(persona: str, row_ids: tuple[int, ...], grows: list[CampaignRow],
                  quota: list[int], assigned: list[Assignment]) -> dict:
    counts = {r.row: 0 for r in grows}
    for a in assigned:
        counts[a.row.row] += 1
    return {
        'persona': persona, 'row_ids': list(row_ids), 'size': len(assigned),
        'rows': [{'row': r.row, 'name': r.name, 'status': r.status, 'share': r.share,
                  'quota': q, 'assigned': counts[r.row]} for r, q in zip(grows, quota)],
    }


def _trim_channel(live_c: list[Assignment], rem: int) -> tuple[list[Assignment], list[Assignment]]:
    """Cut a channel's Live assignments to `rem`, weighting each row by how
    many it was assigned. Within a persona those counts already are its
    shares; shares are not comparable across levels (each level's shares
    sum to 100 on their own), so the counts are the proportional-to-shares
    cut. Each row keeps its best-ranked people."""
    if len(live_c) <= rem:
        return list(live_c), []
    by_row: dict[int, list[Assignment]] = {}
    for a in live_c:
        by_row.setdefault(a.row.row, []).append(a)
    row_nums = sorted(by_row)
    for n in row_nums:
        by_row[n].sort(key=lambda a: _best_first(a.candidate))
    keep = largest_remainder([len(by_row[n]) for n in row_nums], rem)
    kept: list[Assignment] = []
    trimmed: list[Assignment] = []
    for n, k in zip(row_nums, keep):
        kept.extend(by_row[n][:k])
        trimmed.extend(by_row[n][k:])
    return kept, trimmed


def _walk_report(landed: list[Assignment], no_fit: int, walked: bool) -> dict:
    counts: dict[tuple[int, int], list] = {}
    for a in landed:
        head = a.head or a.row
        counts.setdefault((head.row, a.row.row), [head, a.row, 0])[2] += 1
    return {
        'facts': walked,
        'fell_back': sum(1 for a in landed if a.fell_back),
        'no_row_fits': no_fit,
        'facts_pending': sum(1 for a in landed if a.facts_pending),
        'landed': [{'head': h.name, 'row': r.name, 'status': r.status, 'count': n}
                   for (_h, _r), (h, r, n) in sorted(counts.items())],
    }


def allocate(cands: Sequence[Candidate], rows: Sequence[CampaignRow],
             remaining: Mapping[str, int],
             facts: Mapping[str, Mapping[str, Fact]] | None = None, *,
             magnet_fact_names: Sequence[str] = (), magnet_fit=None) -> Allocation:
    """Assign every candidate to exactly one of: a pick (Live row, inside
    the channel's daily total), held (Planning row), trimmed (over the
    total), or no_row_fits (the chain walk found no row). `remaining` is the
    channel's daily total still open; a channel missing from it has nothing
    open.

    `facts` is `{account_id: {name: Fact}}`, the unexpired account facts
    with `l3_first_name` added by fill for every account. None = no facts
    file: nobody walks, every allotment keeps its head (`facts_pending`
    when its chain needs listing facts). With facts, an account that has
    no `listing_category` keeps the head too (`facts_pending`) when the
    head needs listing facts. Either way `facts_needed` lists, per
    account, the listing facts its head allotments' chains need.

    `magnet_fact_names` and `magnet_fit` (sales hook x magnet, CONTEXT.md
    §3.6/§3.7, Rev 5, F8/F9.1): passed straight to `chain_fact_names` and
    `walk` (see their docstrings). Both default to "no magnet awareness at
    all", so a caller that never passes them gets exactly today's
    behaviour."""
    rows_by_row = {r.row: r for r in rows}
    _check_inputs(cands, rows_by_row)
    order = sorted(cands, key=_best_first)

    # Sub-group by row set: people with different histories or departments
    # may take different rows, and quotas only cover rows everyone may take.
    grouped: dict[tuple[str, tuple[int, ...]], list[Candidate]] = {}
    for c in order:
        grouped.setdefault((c.persona, c.row_ids), []).append(c)
    keys = sorted(grouped, key=lambda k: (PERSONAS.index(k[0]) if k[0] in PERSONAS else len(PERSONAS), k[0], k[1]))

    result = Allocation()
    allotted: list[Assignment] = []
    for persona, row_ids in keys:
        members = grouped[(persona, row_ids)]
        grows = [rows_by_row[i] for i in row_ids]
        assigned, quota = _assign_group(members, grows)
        result.groups.append(_group_report(persona, row_ids, grows, quota, assigned))
        allotted.extend(assigned)

    # The walk (R3): head -> Fallback -> ..., per allotment.
    chains: dict[int, list[CampaignRow]] = {}
    landed: list[Assignment] = []
    needed: dict[str, set[str]] = {}
    for a in allotted:
        if a.row.row not in chains:
            chains[a.row.row] = resolve_chain(a.row, rows)[0]
        chain = chains[a.row.row]
        names = chain_fact_names(chain, magnet_fact_names)
        if names:
            needed.setdefault(a.candidate.account_id, set()).update(names)
        if facts is None:
            # PLN-2 test 1 / CONTEXT.md §3.7, "nothing else changes": the
            # magnet fold-in widens `facts_needed` (research is asked for
            # listing facts) but must never make a magnet pick itself
            # facts_pending — only the chain's OWN `required_vars` (never
            # listing names for a magnet row) decide that, exactly as
            # before this feature existed.
            own_names = chain_fact_names(chain)
            landed.append(dataclasses.replace(a, head=a.row, facts_pending=bool(own_names)))
            continue
        acc_facts = facts.get(a.candidate.account_id, {})
        if LISTING_CATEGORY not in acc_facts and any(v in ACCOUNT_FACT_NAMES
                                                     for v in a.row.required_vars):
            # Not researched (or expired): the walk can't tell "no listing"
            # from "unknown", so the pick waits on its head.
            landed.append(dataclasses.replace(a, head=a.row, facts_pending=True))
            continue
        got, why = walk(a.candidate, chain, acc_facts, magnet_fit=magnet_fit)
        if got is None:
            result.no_row_fits.append((a, f'head row {a.row.row} {a.row.name}: {why}'))
        else:
            landed.append(got)
    result.facts_needed = {acc: [n for n in ACCOUNT_FACT_NAMES if n in names]
                           for acc, names in needed.items()}
    result.walk = _walk_report(landed, len(result.no_row_fits), facts is not None)

    live: list[Assignment] = []
    for a in landed:
        if a.row.status == STATUS_PLANNING:
            result.held.append(a)
        elif a.row.status == STATUS_LIVE:
            live.append(a)
        else:  # unreachable: heads pass _check_inputs, fallbacks are never Archived
            raise ValueError(f'row {a.row.row} has status {a.row.status!r}')

    channels = sorted(set(remaining) | {a.row.channel for a in live + result.held})
    kept_all: list[Assignment] = []
    for ch in channels:
        rem = remaining.get(ch, 0)
        live_c = sorted((a for a in live if a.row.channel == ch), key=lambda a: _best_first(a.candidate))
        kept, trimmed = _trim_channel(live_c, rem)
        kept_all.extend(kept)
        result.trimmed.extend(trimmed)
        result.channels[ch] = {'remaining': rem, 'assigned_live': len(live_c),
                               'kept': len(kept), 'trimmed': len(trimmed)}

    result.picks = sorted(kept_all, key=lambda a: _best_first(a.candidate))
    result.held.sort(key=lambda a: _best_first(a.candidate))
    result.trimmed.sort(key=lambda a: _best_first(a.candidate))
    result.no_row_fits.sort(key=lambda t: _best_first(t[0].candidate))
    out_ids = [a.candidate.record_id for a in result.picks + result.held + result.trimmed]
    out_ids += [a.candidate.record_id for a, _why in result.no_row_fits]
    assert sorted(out_ids) == sorted(c.record_id for c in cands), 'allocator lost or duplicated a person'
    return result
