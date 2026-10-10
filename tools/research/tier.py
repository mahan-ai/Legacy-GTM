"""
Tier: podcast when the identify stage confirmed a real artifact, mentorship
otherwise. Pure logic plus one ledger stage — no prompt, no model, no network
(context/process/05-personalize.md node 4; decisions.md "Mentorship: equal
split with podcast").
"""
from __future__ import annotations

from ..ingest.ledger import LedgerError, Stage  # noqa: F401  (LedgerError: caller's contract)

STAGE = 'tier'

# strength order for deciding who gets moved down when the podcast lane is
# oversubscribed: a real personal story (podcast/interview/news/award) beats
# a thin one (linkedin/video/about). Anything unranked sorts as weak.
_STRONG_KINDS = frozenset({'podcast', 'interview', 'news', 'award'})

# `outreach_track` values the decision layer's planner may already have
# written on a person before handing them to this tool (title case, matching
# Attio's schema — see tools/research/docs/known-issues.md, "things that will bite you
# again"). `intake.enrich_from_attio` reads that into `Person.lane`, nested
# at `entry['person']['lane']` by `intake._fresh_person_entry`.
# decisions.md, "Mentorship — equal split with podcast": "the artifact does
# not decide the lane" — so a person who already carries one of these two
# values keeps it, full stop; the artifact-strength rule below is only the
# fallback for someone nobody has assigned a lane to yet ('' or
# 'Not assigned', `intake._ALLOWED_LANES`'s other two values).
# 'Sales' (2026-10-09, intake.SALES_LANE): a LinkedIn sales pick gets a
# sales hook, never moved by `balance_lanes`.
_FIXED_LANE_TIER: dict[str, str] = {'Podcast': 'podcast', 'Mentorship': 'mentorship',
                                    'Sales': 'sales'}


def _fixed_tier(entry: dict) -> str | None:
    """The tier a lane already decided upstream maps to, or None when this
    person has no fixed lane yet and `tier_for`'s own rule must decide."""
    person = entry.get('person')
    lane = person.get('lane') if isinstance(person, dict) else None
    return _FIXED_LANE_TIER.get(lane)


def tier_for(entry: dict) -> str:
    """A lane the decision layer already fixed (`_fixed_tier`) wins outright
    and is returned unchanged. Otherwise: 'podcast' when identity is
    confirmed and a real artifact was found, else 'mentorship'. A person
    with no artifact and no fixed lane can never be podcast tier, which is
    what makes `balance_lanes` a one-way (podcast -> mentorship) move over
    that fallback pool: there is nothing to promote."""
    fixed = _fixed_tier(entry)
    if fixed is not None:
        return fixed
    artifact = entry.get('artifact') or {}
    kind = artifact.get('kind', '')
    if kind not in ('', 'none') and entry.get('identity') == 'confirmed':
        return 'podcast'
    return 'mentorship'


class _WeakestFirst:
    """Sort helper: wraps a string so comparisons invert, letting one sort
    key mix an ascending field (kind rank) with a descending one (published)
    without assuming `published` is a parseable date — plain string order is
    enough, we only need "more recent sorts first within the same rank"."""
    __slots__ = ('value',)

    def __init__(self, value: str):
        self.value = value or ''

    def __lt__(self, other: '_WeakestFirst') -> bool:
        return other.value < self.value

    def __eq__(self, other) -> bool:
        return isinstance(other, _WeakestFirst) and self.value == other.value


def _strength_key(entry: dict, key: str):
    artifact = entry.get('artifact') or {}
    kind = artifact.get('kind', '')
    rank = 0 if kind in _STRONG_KINDS else 1
    return (rank, _WeakestFirst(artifact.get('published', '')), key)


def balance_lanes(entries: list[tuple[str, dict]]) -> dict[str, str]:
    """`podcast_cap = (n + 1) // 2` over the people whose lane is NOT
    already fixed upstream — a person the decision layer already put in
    Podcast or Mentorship (`_fixed_tier`) keeps that lane untouched,
    counted in neither `n` nor the surplus pool, per decisions.md ("the
    artifact does not decide the lane"). Applying the cap to them too is
    exactly what would silently overwrite a planner's own assignment
    (concretely: force-demoting a Mentorship-assigned person who happens
    to have a confirmed interview, then stamping that back to Attio as
    "Podcast" — a create-only-schema field a human then has to fix by
    hand).

    Only ever moves podcast-tier people DOWN to mentorship — a person with
    no artifact can never be promoted. When podcast is oversubscribed
    within the fallback (no-fixed-lane) pool, the surplus is chosen by
    artifact strength ascending (weak kind, then stale `published`, then
    key) and the weakest are the ones moved. Never stops a row."""
    entry_by_key = dict(entries)
    tiers = {key: tier_for(entry) for key, entry in entries}

    balancable_keys = [key for key, entry in entries if _fixed_tier(entry) is None]
    podcast_cap = (len(balancable_keys) + 1) // 2

    podcast_keys = [key for key in balancable_keys if tiers[key] == 'podcast']
    surplus = len(podcast_keys) - podcast_cap
    if surplus <= 0:
        return tiers

    # ascending by strength puts the strongest artifacts first and the
    # weakest last; the weakest `surplus` entries are the tail of that order.
    ordered = sorted(podcast_keys, key=lambda k: _strength_key(entry_by_key[k], k))
    for key in ordered[-surplus:]:
        tiers[key] = 'mentorship'
    return tiers


def tier(state: dict, stage: Stage) -> dict:
    """Runs the ledger stage over every identified person: arrive, balance
    the lanes, then pass every one on (REASONS['tier'] is deliberately
    empty — this stage never stops a row). Sets `state['people'][key]['tier']`
    and `status = 'tiered'`; a person moved down is flagged
    `tier:moved_to_mentorship`. Returns `{key: final_tier}`."""
    people = state.setdefault('people', {})
    keys = sorted(k for k, v in people.items() if v.get('status') == 'identified')
    stage.arrive(keys)

    entries = [(k, people[k]) for k in keys]
    tiers = balance_lanes(entries)

    for key in keys:
        original = tier_for(people[key])
        final = tiers[key]
        people[key]['tier'] = final
        people[key]['status'] = 'tiered'
        if final != original:
            stage.flag(key, 'tier:moved_to_mentorship')
        stage.pass_on(key)

    return tiers
