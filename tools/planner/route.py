"""
Node 5 (context/process/04-decision-layer.md): a filled person's slice and
lane become a Campaigns-tab lookup, never a judgment. The tab is read once by
`sheet.read_campaigns` (node 5's own read, before this module runs) and every
row already carries `live` as a real bool and `approach`/`function`/
`use_case` already parsed off the campaign name (`sheet.py`).

**Match on fields, never on a string prefix.** The four podcast-L4 and four
mentorship-L4 rows on the live tab are named with FIVE tokens
(`podcast/L4/Owner/11-250/podcast`) — no function segment — so a literal
`name.startswith(...)` misses the entire L4 personalised lane, which is the
highest-value half of the batch. `SliceKey.as_prefix()` exists only to put a
readable key in the report and in a stop's `detail`; it is never compared
against a row's name.
**Size is a band containment check, never a string equality.** The Campaigns
tab's `employee_range` column holds a coarser, human-written band —
`"11-250"` today — that is not itself a legal Attio `employee_range` option
(`context/process/01-crm-schema.md`: the field is a fixed SYSTEM select,
`1-10, 11-50, 51-250, 251-1K, ...`). `04-decision-layer.md`'s own routing
table confirms the intent: "size | company employee_range | 11-250 today;
the gate already enforces 11-50 and 51-250" — the tab's band is meant to
cover every real Attio option inside it. `_size_matches()` parses both
sides as numeric `[lo, hi]` and matches when the row's band contains the
company's band; a literal `row.employee_range == key.size` fast path keeps
today's exact matches (and any future non-numeric option) working exactly
as before.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from ..ingest.segment import key_and_facts
from . import models
from .models import persona_for


@dataclass(frozen=True)
class SliceKey:
    approach: str
    function: str | None
    level: str
    persona: str | None
    size: str | None

    def as_prefix(self) -> str:
        """`'podcast/Ops/L4/Owner/11-250'` — REPORTING ONLY, never matched
        against a campaign row's name (see the module docstring)."""
        parts = (self.approach, self.function, self.level, self.persona, self.size)
        return '/'.join(p for p in parts if p)


def slice_key(pick: models.PersonPick) -> SliceKey:
    """The tab key a pick routes by. One fold: the content lane's copy is
    written for "Manager and IC segments" (content-campaign-copy-draft.md)
    and the tab carries content rows at L2 only, so an L1 content pick
    routes as L2 with L2's persona. Everything else is the pick as is;
    without the fold the first live plan (2026-09-15) benched 19 of 25
    picks as route:no_live_row while all 35 rows were live."""
    level, persona = pick.level, pick.persona
    if pick.lane == 'content' and level == 'L1':
        level = 'L2'
        persona = persona_for('L2', pick.function)
    return SliceKey(
        approach=pick.lane, function=pick.function, level=level,
        persona=persona, size=pick.employee_range,
    )


# `'1K'` / `'5K'` / `'10K'` etc. -> thousands; a bare number is itself.
_SIZE_SUFFIX = {'K': 1_000, 'M': 1_000_000}


def _size_bound(token: str) -> float:
    token = token.strip().upper()
    suffix = _SIZE_SUFFIX.get(token[-1]) if token else None
    return float(token[:-1]) * suffix if suffix else float(token)


def _parse_band(text: str) -> tuple[float, float] | None:
    """`'11-50'` -> `(11.0, 50.0)`; `'100K+'` -> `(100000.0, inf)`. `None`
    for anything that doesn't parse as a numeric band — the caller falls
    back to exact string equality, so a future non-numeric option degrades
    safely instead of matching everything."""
    text = (text or '').strip()
    if not text:
        return None
    if text.endswith('+'):
        try:
            return (_size_bound(text[:-1]), float('inf'))
        except ValueError:
            return None
    match = re.match(r'^(.+?)-(.+)$', text)
    if not match:
        return None
    try:
        return (_size_bound(match.group(1)), _size_bound(match.group(2)))
    except ValueError:
        return None


def _size_matches(row_range: str, key_size: str) -> bool:
    """A row's `employee_range` matches a company's Attio band when they are
    the same literal string, or — the real-world case, see this module's
    docstring — when the row's band numerically CONTAINS the narrower
    company band (`'11-250'` contains both `'11-50'` and `'51-250'`)."""
    if row_range == key_size:
        return True
    row_band = _parse_band(row_range)
    key_band = _parse_band(key_size)
    if row_band is None or key_band is None:
        return False
    return row_band[0] <= key_band[0] and key_band[1] <= row_band[1]


def _row_applies(row: models.CampaignRow, key: SliceKey) -> bool:
    if not row.live:
        return False
    if row.approach != key.approach:
        return False
    if not (row.function is None or row.function == key.function):
        return False
    if row.target_level != key.level:
        return False
    if not (key.persona is None or row.persona == '' or row.persona == key.persona):
        return False
    if not (key.size is None or row.employee_range == '' or _size_matches(row.employee_range, key.size)):
        return False
    return True


def _sub_niche_applies(row: models.CampaignRow, sub_niches: tuple[str, ...]) -> bool:
    """A row with an empty `sub_niches` tuple applies to every sub-niche; a
    company with no sub_niche at all (`sub_niches` empty) is never excluded
    — there is nothing to exclude it against."""
    if not row.sub_niches:
        return True
    if not sub_niches:
        return True
    return bool(set(row.sub_niches) & set(sub_niches))


def matching_rows(rows: list[models.CampaignRow], key: SliceKey,
                  sub_niches: tuple[str, ...]) -> tuple[list[models.CampaignRow], str | None]:
    """(usable rows, stop code or None), in `reasons.ROUTE_PRECEDENCE` order:

      no row matched at all                                -> 'route:no_live_row'
      matched, but every row's non-empty sub_niches is
        disjoint from `sub_niches`                          -> 'route:sub_niche_excluded'
      applicable, but every row's campaign_id is blank       -> 'route:no_campaign_id'
      else (rows, None)
    """
    matched = [r for r in rows if _row_applies(r, key)]
    if not matched:
        return [], 'route:no_live_row'

    applicable = [r for r in matched if _sub_niche_applies(r, sub_niches)]
    if not applicable:
        return [], 'route:sub_niche_excluded'

    usable = [r for r in applicable if r.campaign_id]
    if not usable:
        return [], 'route:no_campaign_id'

    return usable, None


def route_picks(picks: list[models.PersonPick], rows: list[models.CampaignRow],
                 stage) -> tuple[list[models.Routed], dict[str, dict]]:
    """(routed, routing table). Every pick ARRIVES at `stage`.

    `matching_rows()` decides applicability and usability first — its stop
    code, if any, is the stop, with `SliceKey.as_prefix()` as the `detail`.
    Then every row whose `use_case` the person has already been through
    (`pick.tried_use_cases`) is dropped; nothing left ->
    'route:exhausted_use_cases' (detail: the tried tokens, sorted). More than
    one distinct use case left -> `stage.flag(pick, 'route:multi_use_case')`
    — informational, not a hold.

    HAND DISPATCH ALL the surviving campaign ids — never pre-assign one.
    `tools.ingest.dispatch.assign` already does the even split and re-checks
    enrollment history per person with a read filtered on the person
    reference, which sees person-only enrollment rows this tool's
    company-scoped read cannot. One rule, one owner: the planner proposes the
    candidate set, dispatch picks within it.
    """
    routed: list[models.Routed] = []

    for pick in picks:
        stage.arrive(pick)
        key = slice_key(pick)

        usable, stop_code = matching_rows(rows, key, pick.sub_niches)
        if stop_code:
            stage.stop(pick, stop_code, detail=key.as_prefix())
            continue

        surviving = [r for r in usable if r.use_case not in pick.tried_use_cases]
        if not surviving:
            detail = ','.join(sorted(pick.tried_use_cases))
            stage.stop(pick, 'route:exhausted_use_cases', detail=detail)
            continue

        use_cases = sorted({r.use_case for r in surviving})
        if len(use_cases) > 1:
            stage.flag(pick, 'route:multi_use_case')

        campaign_ids = sorted({r.campaign_id for r in surviving})
        required_vars = sorted({v for r in surviving for v in r.required_vars})

        stage.pass_on(pick)
        routed.append(models.Routed(
            pick=pick, campaign_ids=tuple(campaign_ids),
            use_cases=tuple(use_cases), required_vars=tuple(required_vars),
        ))

    table = routing_table(routed, stage)
    return routed, table


def routing_table(routed: list[models.Routed], stage) -> dict[str, dict]:
    """The EXACT shape `tools.ingest.dispatch.normalize_routing` consumes:

        {"<segment key>": {"campaigns": ["cid", ...], "require": ["var", ...]}}

    plus, once `with_people()` has been applied on the way to disk, the one
    RESERVED top-level key `"people": [record id, ...]` — the batch
    allowlist, never a segment (see `with_people`).

    The key is `tools.ingest.segment.key_and_facts(r.pick.person,
    r.pick.company)[0]` — called here, never re-derived. It is `niche /
    sub_niche / employee_range / seniority / role_type / outreach_track`,
    a DIFFERENT vocabulary from the Campaigns-tab slice key above; conflating
    the two is the failure mode this function exists to avoid.

    Two picks that share a segment key have their campaign ids and required
    vars UNIONed (sorted, de-duplicated) and the second one is flagged
    'route:segment_merged'. Union is safe for `require` because
    `outreach_track` is part of the segment key, so a segment never mixes
    lanes.
    """
    table: dict[str, dict] = {}
    for r in routed:
        key, _facts = key_and_facts(r.pick.person, r.pick.company)
        entry = table.get(key)
        if entry is None:
            table[key] = {
                'campaigns': sorted(r.campaign_ids),
                'require': sorted(r.required_vars),
            }
            continue
        stage.flag(r.pick, 'route:segment_merged')
        entry['campaigns'] = sorted(set(entry['campaigns']) | set(r.campaign_ids))
        entry['require'] = sorted(set(entry['require']) | set(r.required_vars))
    return table


# The reserved top-level key of a routing.json. `tools.ingest.dispatch.
# PEOPLE_KEY` is the same string on the reading side; a real segment key is
# always six " / "-joined parts (`ingest.segment.key_and_facts`), so the two
# namespaces cannot collide.
PEOPLE_KEY = 'people'


def with_people(table: dict[str, dict], pick_dicts: list[dict]) -> dict:
    """The routing table plus this batch's allowlist, ready to write to disk.

    **Why it exists** (decisions.md 2026-09-15, "batches of 25 accounts, no
    more"). The planner picks 25 accounts and at most 4 people each, but
    dispatch's population is the whole Campaign queue and routing is by
    SEGMENT — so every queued person who happened to share a segment key with
    one of the batch's picks rode along. The first dry loop on 25 accounts
    held 791 people. `people` bounds dispatch to exactly this batch's picks;
    everyone else stops `dispatch:not_in_batch`.

    **One source, by construction.** `pick_dicts` is the SAME list `run.plan`
    writes into plan.json's `picks` — not a re-derivation from `routed`, not a
    second pass over `picks` — so the plan and the allowlist cannot disagree.
    Every pick is on it, routed or not: a pick the routing table has no
    segment for is already stopped at `route`, and listing it here keeps the
    allowlist meaning "the batch", not "the routable part of the batch".

    Sorted and de-duplicated; a pick dict with no `record_id` (a dry-run
    person with no Attio record yet) is skipped rather than written as null.
    """
    out = dict(table)
    out[PEOPLE_KEY] = sorted({d.get('record_id') for d in pick_dicts
                              if d.get('record_id')})
    return out
