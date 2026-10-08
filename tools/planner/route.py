"""
Node 5 (context/process/04-decision-layer.md): a filled person's slice and
lane become a Campaigns-tab lookup, never a judgment. The tab is read once by
`sheet.read_campaigns` (node 5's own read, before this module runs) and every
row already carries its `status` (Live / Planning / Archived — only Live
routes, via `CampaignRow.live`) and `approach`/`function`/`use_case`
already read from its `Approach`/`Department`/`copy-angle` columns
(`sheet.py`, 2026-10-04 — the name is a label that must agree with them).

**One assigned row per pick (C3, 2026-10-05).** Fill's allocator gives
every pick exactly one Campaigns-tab row (`PersonPick.campaign_row`, split
by `Share %`); route checks only that row and hands dispatch exactly its
one campaign id. The field-matching path below is for a pick with no
assigned row.

**Match on fields, never on a string prefix.** Routing compares the
person's level, function, lane and size (and the account's sub-niche)
against the row's columns; it never matches a name prefix, and never the
persona column, which is description only. `SliceKey.as_prefix()` exists
only to put a readable key in the report and in a stop's `detail`; it is
never compared against a row's name.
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

**Sub-niche is TWO taxonomies in one multiselect, never one flat set.**
Attio's `sub_niche` field holds both which OPERATOR MODEL runs the
business (`Third-party PM`, `Owner-operator`) and which ASSET CLASS it
manages (`Residential - Multifamily`, `Residential - Single Family`,
`Commercial / Retail`, `Short-Term Rental`, `HOA / Community Association`,
`Student Housing`, plus `PM - General` — the old classifier's catch-all for
"asset class never set"). The Campaigns tab's sub-niche cell mixes tokens
from both freely (`'Third-party PM, Owner-operator, Multifamily'`) and uses
its own shorter spelling for the asset class (`Multifamily`, not
`Residential - Multifamily`). A flat `set & set` intersection therefore
excluded an account whenever its only recorded value sat in a taxonomy the
row never mentioned, or used the longer Attio spelling of a value the row
did list — 30 of the first live dry plan's 44 `route:sub_niche_excluded`
stops (`2026-09-15-pick-order-dry`) were exactly this: 15 `PM - General`
only (unknown asset class, should never exclude), 7 `Residential -
Multifamily` only (same value as the tab's `Multifamily`, different
spelling), and 8 more carrying a mix of asset-class values that included
one of those two.

`_sub_niche_applies()` fixes this: split both sides into operator-model and
asset-class tokens via `_TAXONOMY`'s normalisation table (case/whitespace/
hyphen-insensitive; `PM - General` maps to a KNOWN-but-unknown asset-class
token, distinct from a token nobody recognises). For each taxonomy the
row's cell actually constrains (has at least one value in), the account
must have a value in that taxonomy that intersects the row's set, OR have
no known value in that taxonomy at all — an unknown value is never grounds
for exclusion, in either direction. A taxonomy the row's cell never
mentions never constrains, and an empty cell still applies to everyone, as
before. Re-run same-day (`2026-09-15-subniche-dry`, same 81 picks, same
account order): `route:sub_niche_excluded` fell from 44 to 14, a strict
subset of the original 44 — every one of the remaining 14 is a genuine
asset-class mismatch, an account whose only value is `Commercial / Retail`
against rows that list only `Multifamily`. See `tools/planner/CLAUDE.md`
for the full before/after numbers.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from ..ingest.segment import key_and_facts
from . import models


@dataclass(frozen=True)
class SliceKey:
    approach: str
    function: str | None
    level: str
    persona: str | None
    size: str | None
    channel: str = 'Email'

    def as_prefix(self) -> str:
        """`'LinkedIn/podcast/Ops/L4/Owner/11-250'` — REPORTING ONLY, never
        matched against a campaign row's name (see the module docstring).
        The channel is prepended so a stop's detail reads unambiguously
        even when the same slice exists on both channels."""
        parts = (self.channel, self.approach, self.function, self.level,
                self.persona, self.size)
        return '/'.join(p for p in parts if p)


def slice_key(pick: models.PersonPick) -> SliceKey:
    """The tab key a pick routes by: the pick as is. (Until 2026-10-04 an
    L1 content pick folded to L2, because the tab had content rows at L2
    only; the tab now has a real L1 content row, so the fold is gone.)"""
    return SliceKey(
        approach=pick.lane, function=pick.function, level=pick.level,
        persona=pick.persona, size=pick.employee_range, channel=pick.channel,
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
    """CHANNEL-BLIND on purpose (2026-09-16) — the channel step lives in
    `matching_rows`, one level up, so a row that matches on every other
    field but the wrong channel still shows up in `matched` and can be
    told apart from "no row matches at all" (`route:no_live_row` vs
    `route:channel_mismatch`).

    The filters (2026-10-04): Status Live, approach, level, function, size.
    Level matches against the row's comma-split `target_levels` (a cell
    may hold a list, `'L3,L4'`), falling back to the single `target_level`
    string when the tuple is empty.

    Function: membership in the row's `Department` list (`row.departments`,
    the comma-split cell, 2026-10-05; `row.function` alone for a row built
    before that field existed), compared case-insensitively; an empty list
    (no Department, five-token name) is a wildcard. A person at an
    `ANY_FUNCTION_LEVELS` level (L4) is never filtered on function — C-suite
    rows reach executives in any department (our data files them under
    Ops), and an L4 row's Department says what the campaign is about, not
    who receives it.

    The persona COLUMN is NOT a filter: it is a human description ("Owner,
    CEO, COO, CFO, President", "Leasing Manager") and never compared against
    the pick. (Persona groups people at fill time; that is `allocate.py`.)

    Only a Live row applies (`row.live`, derived from the `Status` column):
    Planning and Archived rows never route. A Live row with a
    `name_mismatch` still applies here — `matching_rows` turns it into the
    declared `route:row_name_mismatch` stop rather than letting it vanish.
    """
    if not row.live:
        return False
    if row.approach != key.approach:
        return False
    if key.level not in (row.target_levels or (row.target_level,)):
        return False
    deps = row.departments or ((row.function,) if row.function else ())
    if (key.level not in models.ANY_FUNCTION_LEVELS and deps
            and (key.function or '').casefold() not in {d.casefold() for d in deps}):
        return False
    if not (key.size is None or row.employee_range == '' or _size_matches(row.employee_range, key.size)):
        return False
    return True


_OPERATOR_MODEL = 'operator_model'
_ASSET_CLASS = 'asset_class'


def _norm_token(text: str) -> str:
    """Case/whitespace/hyphen-insensitive key: lowercase, hyphens become
    spaces, runs of whitespace collapse to one. `'Residential - Multifamily'`
    and `'residential-multifamily'` both key to `'residential multifamily'`,
    which is also what `'Multifamily'` alone does NOT key to — the alias is
    handled by giving both spellings their own entry in `_TAXONOMY` below,
    not by this function trying to guess word-level synonyms."""
    text = (text or '').strip().lower().replace('-', ' ')
    return re.sub(r'\s+', ' ', text).strip()


# Every recognised `sub_niche` token, normalised-key -> (which taxonomy it
# belongs to, its canonical display value). `PM - General` is a KNOWN token
# that means "no real asset class was ever set" — its canonical value is
# `None`, which is deliberately different from an unrecognised token (also
# dropped, by `_taxonomy_values` below) only in intent, not in effect: both
# contribute nothing to match against, so both are equally non-exclusionary.
_TAXONOMY: dict[str, tuple[str, str | None]] = {
    _norm_token('Third-party PM'): (_OPERATOR_MODEL, 'Third-party PM'),
    _norm_token('Owner-operator'): (_OPERATOR_MODEL, 'Owner-operator'),
    _norm_token('Multifamily'): (_ASSET_CLASS, 'Multifamily'),
    _norm_token('Residential - Multifamily'): (_ASSET_CLASS, 'Multifamily'),
    _norm_token('Single Family'): (_ASSET_CLASS, 'Single Family'),
    _norm_token('Single-family'): (_ASSET_CLASS, 'Single Family'),
    _norm_token('Residential - Single Family'): (_ASSET_CLASS, 'Single Family'),
    _norm_token('Commercial / Retail'): (_ASSET_CLASS, 'Commercial / Retail'),
    _norm_token('Short-Term Rental'): (_ASSET_CLASS, 'Short-Term Rental'),
    _norm_token('HOA / Community Association'): (_ASSET_CLASS, 'HOA / Community Association'),
    _norm_token('Student Housing'): (_ASSET_CLASS, 'Student Housing'),
    _norm_token('PM - General'): (_ASSET_CLASS, None),
}


def _taxonomy_values(tokens: tuple[str, ...]) -> dict[str, set[str]]:
    """`tokens` split into `{'operator_model': {...}, 'asset_class': {...}}`
    canonical values. An unrecognised token and a known-but-unknown one
    (`PM - General`) both drop out here — neither is a value to match
    against, which is exactly what makes both non-exclusionary."""
    groups: dict[str, set[str]] = {_OPERATOR_MODEL: set(), _ASSET_CLASS: set()}
    for token in tokens:
        classified = _TAXONOMY.get(_norm_token(token))
        if classified is None:
            continue
        taxonomy, canonical = classified
        if canonical is not None:
            groups[taxonomy].add(canonical)
    return groups


def _sub_niche_applies(row: models.CampaignRow,
                       sub_niches: tuple[str, ...]) -> tuple[bool, tuple[str, ...]]:
    """The two-taxonomy rule (module docstring, "Sub-niche is TWO
    taxonomies"). A row with an empty `sub_niches` cell applies to every
    sub-niche. Otherwise, split both the row's cell and the account's
    values into operator-model and asset-class tokens: for each taxonomy
    the row's cell actually constrains (has at least one value in), the
    account must have a value in that taxonomy that intersects the row's
    set, OR have no known value in that taxonomy at all — unknown is never
    grounds for exclusion. A taxonomy the row's cell never mentions never
    constrains.

    Returns `(applies, failed_tokens)`: `failed_tokens` is the row's own
    canonical values in whichever taxonomy actually excluded the account
    (empty when it applies) — the caller folds these into a stop's detail
    so an operator can read WHY, not just which slice was checked.
    """
    if not row.sub_niches:
        return True, ()
    row_groups = _taxonomy_values(row.sub_niches)
    acct_groups = _taxonomy_values(sub_niches)
    failed: list[str] = []
    for taxonomy, row_values in row_groups.items():
        if not row_values:
            continue  # this row doesn't constrain this taxonomy at all
        acct_values = acct_groups[taxonomy]
        if not acct_values:
            continue  # account has no known value here -> unknown, never excludes
        if not (row_values & acct_values):
            failed.extend(sorted(row_values))
    return (not failed, tuple(failed))


def matching_rows(rows: list[models.CampaignRow], key: SliceKey,
                  sub_niches: tuple[str, ...],
                  ) -> tuple[list[models.CampaignRow], str | None, str | None]:
    """(usable rows, stop code or None, extra detail or None), in
    `reasons.ROUTE_PRECEDENCE` order:

      no row matched at all (channel-blind)                -> 'route:no_live_row'
      matched, but none share the key's CHANNEL              -> 'route:channel_mismatch'
      on-channel, but every row's name disagrees with its
        Approach/copy-angle columns (`row.name_mismatch`)    -> 'route:row_name_mismatch'
      consistent, but every row is excluded by the
        two-taxonomy sub-niche rule (`_sub_niche_applies`)   -> 'route:sub_niche_excluded'
      applicable, but every row's campaign_id is blank       -> 'route:no_campaign_id'
      else (rows, None, None)

    A name-mismatched row is dropped from the usable set even when another
    row survives; only when it was the ONLY on-channel match does the pick
    stop on it, with the row number(s) and the mismatch in the detail.

    The channel step (2026-09-16) runs BEFORE sub-niche/campaign-id, on
    `matched` — the same rows `_row_applies` (channel-blind) already
    found — so a pick whose slice structurally matches a live row of the
    OTHER channel gets the specific `route:channel_mismatch` stop, never
    the generic `route:no_live_row` that would suggest no row exists for
    this slice at all.

    The extra detail (only set for `route:sub_niche_excluded`) is the
    sorted, de-duplicated union of every matched row's `failed_tokens` —
    the canonical sub-niche values that excluded this account, across
    whichever taxonomy actually mismatched.
    """
    matched = [r for r in rows if _row_applies(r, key)]
    if not matched:
        return [], 'route:no_live_row', None

    on_channel = [r for r in matched if r.channel == key.channel]
    if not on_channel:
        return [], 'route:channel_mismatch', f'channel={key.channel}'

    consistent = [r for r in on_channel if not r.name_mismatch]
    if not consistent:
        detail = ' | '.join(f'row {r.row} {r.name}: {r.name_mismatch}' for r in on_channel)
        return [], 'route:row_name_mismatch', detail

    applicable: list[models.CampaignRow] = []
    failed_tokens: set[str] = set()
    for r in consistent:
        applies, failed = _sub_niche_applies(r, sub_niches)
        if applies:
            applicable.append(r)
        else:
            failed_tokens.update(failed)
    if not applicable:
        return [], 'route:sub_niche_excluded', ','.join(sorted(failed_tokens))

    usable = [r for r in applicable if r.campaign_id]
    if not usable:
        return [], 'route:no_campaign_id', None

    return usable, None, None


def routable(rows: list[models.CampaignRow], key: SliceKey,
            sub_niches: tuple[str, ...]) -> bool:
    """True when `matching_rows(...)` returns a non-empty usable list, OR
    stops only on a fixable defect of a Live row that otherwise fits the
    key: `route:no_campaign_id` (the id cell is still blank) or
    `route:row_name_mismatch` (the name disagrees with its columns). A
    read-only diagnostic for the field-matching path; fill no longer calls
    it (2026-10-05: the allocator picks rows by persona, level, Department
    and `Share %`), and `route_picks` calls `matching_rows` directly for
    the real stop code."""
    _usable, stop_code, _detail = matching_rows(rows, key, sub_niches)
    return stop_code in (None, 'route:no_campaign_id', 'route:row_name_mismatch')


def _route_assigned(pick: models.PersonPick, by_row: dict[int, models.CampaignRow],
                    ) -> tuple[models.Routed | None, str, str]:
    """`(Routed, '', '')` or `(None, stop code, detail)` for a pick fill
    already assigned to one row (C3, 2026-10-05: exactly one campaign per
    pick). Only that row is checked, in `ROUTE_PRECEDENCE` order; another
    row that would also fit is never considered, so the allocator's split
    by `Share %` reaches dispatch unchanged (via routing.json's
    `person_campaign` map, `with_people`)."""
    row = by_row.get(pick.campaign_row)
    prefix = f'row {pick.campaign_row}'
    if row is None or not row.live:
        status = row.status if row is not None else 'missing'
        return None, 'route:no_live_row', f'{prefix} ({status})'
    prefix = f'row {row.row} {row.name}'
    if row.channel != pick.channel:
        return None, 'route:channel_mismatch', f'{prefix} channel={pick.channel}'
    if row.channel == models.LINKEDIN and pick.level not in models.LINKEDIN_LEVELS:
        return None, 'route:linkedin_level', f'{prefix}: {pick.level}; LinkedIn takes L4/L3 only'
    if row.name_mismatch:
        return None, 'route:row_name_mismatch', f'{prefix}: {row.name_mismatch}'
    applies, failed = _sub_niche_applies(row, pick.sub_niches)
    if not applies:
        return None, 'route:sub_niche_excluded', f'{prefix} sub_niche_failed={",".join(failed)}'
    if not row.campaign_id:
        return None, 'route:no_campaign_id', prefix
    if row.use_case in pick.tried_use_cases:
        return None, 'route:exhausted_use_cases', ','.join(sorted(pick.tried_use_cases))
    return models.Routed(
        pick=pick, campaign_ids=(row.campaign_id,), use_cases=(row.use_case,),
        required_vars=tuple(sorted(row.required_vars)), channel=row.channel,
    ), '', ''


def route_picks(picks: list[models.PersonPick], rows: list[models.CampaignRow],
                 stage, e_lanes: set[str] | None = None,
                 ) -> tuple[list[models.Routed], dict[str, dict]]:
    """(routed, routing table). Every pick ARRIVES at `stage`.

    `e_lanes` is the set of `models.lane_key`s that have a row on today's
    month tab (P filled or blank; `sheet.e_lanes`). A routed pick whose
    lane is not in it is FLAGGED `route:no_e_row`, never stopped
    (integration pass, 2026-10-05): demand is the channel's daily total
    (`Total` / `LinkedIn total`), picks route by their campaign, and
    write-back stops `writeback:no_lane_row` for that lane's E. `None`
    skips the flag (unit tests, old callers).

    **A pick with `campaign_row` set** (every pick fill makes since
    2026-10-05) routes ONLY to that row (`_route_assigned`): one campaign
    id, one use case, the row's own required vars. Two such picks may
    share a dispatch segment with different rows: `with_people` writes
    each one's campaign into routing.json's `person_campaign` map and
    `routing_table` keeps each campaign's own required vars
    (`require_by_campaign`), so dispatch sends every person to exactly the
    campaign the allocator chose. The rest of this docstring describes the
    path for a pick with no assigned row (a hand-built pick, or a plan from
    before the allocator).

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
    by_row = {r.row: r for r in rows}

    for pick in picks:
        stage.arrive(pick)
        if pick.campaign_row is not None:
            one, stop_code, detail = _route_assigned(pick, by_row)
            if stop_code:
                stage.stop(pick, stop_code, detail=detail)
                continue
            stage.pass_on(pick)
            routed.append(one)
            row = by_row[pick.campaign_row]
            lane = models.lane_key(row.channel, row.approach)
            if e_lanes is not None and lane not in e_lanes:
                stage.flag(pick, 'route:no_e_row',
                           detail=f'row {row.row} {row.name}: no {lane} row on the month tab; '
                                  f'write-back stops writeback:no_lane_row for its E')
            continue
        if pick.channel == models.LINKEDIN and pick.level not in models.LINKEDIN_LEVELS:
            # Luka, 2026-10-08: LinkedIn is L4/L3 only, whatever a row says.
            stage.stop(pick, 'route:linkedin_level',
                       detail=f'{pick.level}; LinkedIn takes L4/L3 only')
            continue
        key = slice_key(pick)

        usable, stop_code, extra_detail = matching_rows(rows, key, pick.sub_niches)
        if stop_code:
            detail = key.as_prefix()
            if stop_code == 'route:sub_niche_excluded' and extra_detail:
                detail = f'{detail} sub_niche_failed={extra_detail}'
            elif extra_detail:
                detail = f'{detail} {extra_detail}'
            stage.stop(pick, stop_code, detail=detail)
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
            channel=pick.channel,
        ))

    table = routing_table(routed, stage)
    return routed, table


def routing_table(routed: list[models.Routed], stage) -> dict[str, dict]:
    """The EXACT shape `tools.ingest.dispatch.normalize_routing` consumes:

        {"<segment key>": {"campaigns": ["cid", ...], "require": ["var", ...],
                           "require_by_campaign": {"cid": ["var", ...]}}}

    plus, once `with_people()` has been applied on the way to disk, the
    RESERVED top-level keys (`people`, `channels`, `person_channel`,
    `person_campaign`, `person_vars`, `person_vars_expire`) — never a
    segment (see `with_people`).

    `require` stays the union over the segment (what an older dispatch
    reads); `require_by_campaign` (2026-10-05 integration pass) keeps each
    campaign's OWN required vars, so a sales pick sharing a segment with a
    podcast pick is never held on the podcast row's `outreach_hook`.

    The key is `tools.ingest.segment.key_and_facts(r.pick.person,
    r.pick.company)[0]` — called here, never re-derived. It is `niche /
    sub_niche / employee_range / seniority / role_type / outreach_track`,
    a DIFFERENT vocabulary from the Campaigns-tab slice key above; conflating
    the two is the failure mode this function exists to avoid.

    Two picks that share a segment key have their campaign ids and required
    vars UNIONed (sorted, de-duplicated) and the second one is flagged
    'route:segment_merged'. For assigned picks the union is harmless:
    dispatch takes each person's one campaign from `person_campaign` and
    that campaign's vars from `require_by_campaign`. The field-matching
    path still lets dispatch pick within the set, by design.
    """
    table: dict[str, dict] = {}
    for r in routed:
        key, _facts = key_and_facts(r.pick.person, r.pick.company)
        entry = table.get(key)
        if entry is None:
            entry = table[key] = {'campaigns': [], 'require': [], 'require_by_campaign': {}}
        else:
            stage.flag(r.pick, 'route:segment_merged')
        entry['campaigns'] = sorted(set(entry['campaigns']) | set(r.campaign_ids))
        entry['require'] = sorted(set(entry['require']) | set(r.required_vars))
        by_cid = entry['require_by_campaign']
        for cid in r.campaign_ids:
            by_cid[cid] = sorted(set(by_cid.get(cid, [])) | set(r.required_vars))
    return table


# The RESERVED top-level keys of a routing.json — never a segment key. A
# real segment key is always six " / "-joined parts
# (`ingest.segment.key_and_facts`), so none of these three names can ever
# collide with one. `PEOPLE_KEY` is `tools.ingest.dispatch.PEOPLE_KEY` on
# the reading side; `CHANNELS_KEY`/`PERSON_CHANNEL_KEY` are new
# (2026-09-16) and dispatch tolerates their absence — an old routing.json
# with neither key still works, exactly as one without `people` did before
# the 25-account fix.
PEOPLE_KEY = 'people'
CHANNELS_KEY = 'channels'          # {campaign_id: channel}
PERSON_CHANNEL_KEY = 'person_channel'  # {person record id: channel}
# {person record id: campaign id} (2026-10-05 integration pass, C6: exactly
# one campaign per pick). `tools.ingest.dispatch.PERSON_CAMPAIGN_KEY` on the
# reading side; absent in older routing files, which dispatch still splits
# evenly over the segment's ids.
PERSON_CAMPAIGN_KEY = 'person_campaign'
# R4 (16-research-driven-allocation.md, 2026-10-05): {person record id:
# {name: value}}, the walk facts each routed pick's row needs (listing
# facts, `l3_first_name`), merged into the lead's custom variables at
# dispatch; and {person record id: the earliest R1 `expires_at` among
# them} (a pick using only `l3_first_name` has no entry). Both keys are
# always written, `{}` when empty. They are the render step's INPUT only
# (decisions.md 2026-10-05, send_vars): `tools.ingest.review render` writes
# them into the person's `send_vars` in Attio, and dispatch sends from
# `send_vars`, never from these keys.
PERSON_VARS_KEY = 'person_vars'
PERSON_VARS_EXPIRE_KEY = 'person_vars_expire'


def with_people(table: dict[str, dict], pick_dicts: list[dict],
                routed: list[models.Routed]) -> dict:
    """The routing table plus this batch's allowlist and channel maps,
    ready to write to disk.

    **Why `people` exists** (decisions.md 2026-09-15, "batches of 25
    accounts, no more"). The planner picks 25 accounts and at most 4 people
    each, but dispatch's population is the whole Campaign queue and routing
    is by SEGMENT — so every queued person who happened to share a segment
    key with one of the batch's picks rode along. The first dry loop on 25
    accounts held 791 people. `people` bounds dispatch to exactly this
    batch's picks; everyone else stops `dispatch:not_in_batch`.

    **One source, by construction.** `pick_dicts` is the SAME list `run.plan`
    writes into plan.json's `picks` — not a re-derivation from `routed`, not a
    second pass over `picks` — so the plan and the allowlist cannot disagree.
    **Only ROUTED picks are on it** (2026-10-05). A pick stopped at `route`
    whose segment another pick routed would otherwise ride that segment to
    a campaign the planner refused it (`route:no_campaign_id`,
    `route:no_live_row`, ...); off the allowlist, dispatch stops it
    `dispatch:not_in_batch`.

    `person_campaign` (2026-10-05 integration pass) maps each routed pick
    with exactly one campaign id to that id, so dispatch sends the person
    to the allocator's row rather than splitting a shared segment evenly.

    `person_vars` / `person_vars_expire` (R4, 2026-10-05) carry each ROUTED
    pick's walk facts (`PersonPick.vars`) and their earliest `expires_at`
    (`PersonPick.vars_expire`); only picks with vars appear, and only those
    with an expiring fact appear in the second map.

    Sorted and de-duplicated; a pick dict with no `record_id` (a dry-run
    person with no Attio record yet) is skipped rather than written as null.

    `channels` (2026-09-16, built from `routed` — the same `route_picks()`
    output the caller already has, never re-derived) lets dispatch choose a
    provider per CAMPAIGN row without re-reading the sheet: it maps a
    routed campaign id to the channel it was routed on (a campaign id
    belongs to exactly one channel by construction, so last-write-wins is
    safe here). It is skipped entirely for a `Routed` whose pick carries no
    `record_id` yet, same as `people`.

    `person_channel` (2026-09-16; **fixed 2026-09-17** to cover every pick,
    not just routed ones) maps EVERY pick in `pick_dicts` — the same
    complete set `people` is built from, routed or not — to its own
    `PersonPick.channel`, never to `routed`'s (necessarily smaller) subset.
    `routed` only holds picks that cleared `route`; a pick the planner
    stopped (`route:channel_mismatch`, `route:no_campaign_id`,
    `route:sub_niche_excluded`, …) is still ON the allowlist (`people`,
    above) but used to be ABSENT from `person_channel` — dispatch's
    `person_channels.get(record_id, 'Email')` then defaulted a stopped
    LinkedIn pick to Email, making them look eligible for that segment's
    Email campaign at dispatch time even though the planner explicitly
    refused them a channel. Reading the channel off `pick_dicts` (which
    dispatch never sees directly — only `routing.json`'s maps) closes that
    gap: every pick's channel is now recorded, whether it routed or not.
    """
    out = dict(table)
    routed_ids = {r.pick.record_id for r in routed if r.pick.record_id}
    out[PEOPLE_KEY] = sorted({d.get('record_id') for d in pick_dicts
                              if d.get('record_id') in routed_ids})
    channels: dict[str, str] = {}
    for r in routed:
        for cid in r.campaign_ids:
            channels[cid] = r.channel
    person_channel: dict[str, str] = {
        d['record_id']: d.get('channel', 'Email')
        for d in pick_dicts if d.get('record_id')
    }
    out[CHANNELS_KEY] = channels
    out[PERSON_CHANNEL_KEY] = person_channel
    # Only a routed pick with exactly ONE campaign (every allocator pick) is
    # pinned; a field-matching pick with several keeps dispatch's even split.
    out[PERSON_CAMPAIGN_KEY] = {
        r.pick.record_id: r.campaign_ids[0]
        for r in routed if r.pick.record_id and len(r.campaign_ids) == 1
    }
    with_vars = [r.pick for r in routed if r.pick.record_id and r.pick.vars]
    out[PERSON_VARS_KEY] = {p.record_id: dict(p.vars) for p in with_vars}
    out[PERSON_VARS_EXPIRE_KEY] = {p.record_id: p.vars_expire for p in with_vars
                                   if p.vars_expire}
    return out
