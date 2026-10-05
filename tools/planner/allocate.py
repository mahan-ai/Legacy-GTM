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
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Mapping, Sequence

from .models import (
    LINKEDIN, PERSONAS, STATUS_ARCHIVED, STATUS_LIVE, STATUS_PLANNING, CampaignRow,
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
    has_linkedin: bool = False
    employee_range: str | None = None
    sub_niches: tuple[str, ...] = ()
    row_ids: tuple[int, ...] = ()

    @property
    def ledger_id(self) -> str:
        return self.record_id


@dataclass(frozen=True)
class Assignment:
    candidate: Candidate
    row: CampaignRow


@dataclass
class Allocation:
    picks: list[Assignment] = field(default_factory=list)    # Live, inside the daily total, best-first
    held: list[Assignment] = field(default_factory=list)     # Planning rows -> fill:held_planning
    trimmed: list[Assignment] = field(default_factory=list)  # over the channel total -> fill:over_daily_total
    groups: list[dict] = field(default_factory=list)
    channels: dict[str, dict] = field(default_factory=dict)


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
    needs a profile. Any other spelling is a sheet typo and never routes."""
    if row.channel == EMAIL:
        return True
    return row.channel == LINKEDIN and cand.has_linkedin


def row_matches(cand: Candidate, row: CampaignRow) -> bool:
    """Could this row ever take this person? Live and Planning both count,
    because a Planning row's share is held, not handed to the Live rows."""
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
    return _channel_matches(cand, row)


def eligible_rows(cand: Candidate,
                  rows: Sequence[CampaignRow]) -> tuple[tuple[CampaignRow, ...], str | None, str]:
    """`(rows, None, '')` or `((), reason, detail)`. The three reasons are
    told apart because each needs a different fix: a missing row, a row
    with no share, or a person who already got every copy-angle."""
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


def allocate(cands: Sequence[Candidate], rows: Sequence[CampaignRow],
             remaining: Mapping[str, int]) -> Allocation:
    """Assign every candidate to exactly one of: a pick (Live row, inside
    the channel's daily total), held (Planning row), or trimmed (over the
    total). `remaining` is the channel's daily total still open; a channel
    missing from it has nothing open."""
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
    live: list[Assignment] = []
    for persona, row_ids in keys:
        members = grouped[(persona, row_ids)]
        grows = [rows_by_row[i] for i in row_ids]
        assigned, quota = _assign_group(members, grows)
        result.groups.append(_group_report(persona, row_ids, grows, quota, assigned))
        for a in assigned:
            if a.row.status == STATUS_PLANNING:
                result.held.append(a)
            elif a.row.status == STATUS_LIVE:
                live.append(a)
            else:  # unreachable: _check_inputs only lets eligible rows through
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
    out_ids = [a.candidate.record_id for a in result.picks + result.held + result.trimmed]
    assert sorted(out_ids) == sorted(c.record_id for c in cands), 'allocator lost or duplicated a person'
    return result
