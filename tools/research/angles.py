"""
Angles: one distinct hook opener per person in a batch, assigned BEFORE any
hook is written (outreach-hooks: "assign angles first, write second"). Pure
data plus one deterministic greedy assignment — no prompt, no model, no
network (context/process/05-personalize.md node 5, write.py's first step).

`ANGLES` is compared character-for-character against batch 4's approved
`angle` values in acceptance (`context/strategy/data-hook-drafts-batch-4.json`),
so the strings here must never be reworded.
"""
from __future__ import annotations

ANGLES: tuple[str, ...] = (
    'chatgpt',
    'googling a topic',
    'googled the company',
    'looking for guests',
    'reading up on a topic',
    'listened to a podcast',
    'their about page',
    'linkedin feed',
    'searching linkedin for a topic',
    'rabbit hole on a topic',
    'digging through company history',
    'digging into a market',
    'industry article by name',
    'watched a video',
)

# The artifact kinds `identify.py` can hand back (including 'none' — no
# artifact at all, which only 'chatgpt' fits here; write.prepare re-places
# a no-artifact person as NO_ARTIFACT_KIND before assigning).
_ALL_KINDS: frozenset[str] = frozenset({
    'podcast', 'interview', 'news', 'linkedin', 'award', 'about', 'video', 'none',
})

# angle -> the artifact kinds it fits. `chatgpt` fits everything because it
# never claims to have found a specific artifact at all.
ANGLE_FITS: dict[str, frozenset[str]] = {
    'chatgpt': _ALL_KINDS,
    'googling a topic': frozenset({'news', 'interview', 'about', 'award', 'linkedin'}),
    'googled the company': frozenset({'about', 'news'}),
    'looking for guests': frozenset({'linkedin', 'podcast', 'interview', 'news'}),
    'reading up on a topic': frozenset({'news', 'interview'}),
    'listened to a podcast': frozenset({'podcast', 'video'}),
    'their about page': frozenset({'about'}),
    'linkedin feed': frozenset({'linkedin'}),
    'searching linkedin for a topic': frozenset({'linkedin'}),
    'rabbit hole on a topic': frozenset({'news', 'about', 'award'}),
    'digging through company history': frozenset({'about', 'news'}),
    'digging into a market': frozenset({'news', 'interview'}),
    'industry article by name': frozenset({'news', 'interview'}),
    'watched a video': frozenset({'video', 'podcast'}),
}


# A sales hook (LinkedIn sales pick, 2026-10-09) never mentions AI or the
# podcast, so it never opens on a chatgpt search or a podcast-guest search.
SALES_AVOID: frozenset[str] = frozenset({'chatgpt', 'looking for guests'})

# No artifact (kind 'none'), any tier: the hook is the no-artifact form, "i
# was looking for <operators> in <city> and found you on linkedin"
# (outreach-hooks, thin artifact). write.prepare places the person as kind
# 'linkedin' and keeps them off a chatgpt search, which claims something of
# theirs came up. 'none' alone fits only chatgpt: on 10-09 the second
# no-artifact person in a chunk got no angle (write:no_angle).
NO_ARTIFACT_KIND = 'linkedin'
# 'linkedin feed' and 'googling a topic' claim something of theirs surfaced
# (a post, a search hit) that a no-artifact person does not have; the honest
# forms are 'searching linkedin for a topic' and, for podcast, 'looking for
# guests' (2026-10-12, review of the 10-12 angle fix).
NO_ARTIFACT_AVOID: frozenset[str] = frozenset({'chatgpt', 'linkedin feed', 'googling a topic'})

# A mentorship hook never mentions the podcast (judge:wrong_lane_invite), so
# a mentorship person never opens on a podcast-guest search (13 such
# assignments in October, each one held by the judge).
MENTORSHIP_AVOID: frozenset[str] = frozenset({'looking for guests'})


def _free_fits(kind: str, used: set[str], avoid: frozenset[str] = frozenset()) -> list[str]:
    """Angles that fit `kind` and are not already `used` (or in `avoid`), in
    canonical `ANGLES` order (so the choice among ties is deterministic)."""
    return [a for a in ANGLES if a not in used and a not in avoid and kind in ANGLE_FITS[a]]


def assign_angles(people: list[tuple[str, str]], *,
                   taken: frozenset[str] = frozenset(),
                   avoid: dict[str, frozenset[str]] | None = None) -> dict[str, str]:
    """One distinct angle per person in `people` (`[(key, artifact_kind)]`),
    excluding `taken` (angles already used elsewhere in the same run).

    Deterministic and greedy: at every step, the person with the fewest
    still-free fitting angles goes next (ties broken by key ascending) —
    the scarcest person picks first, recomputed after each assignment since
    an earlier pick can consume the one angle a later person needed. A
    person left with no free fitting angle reuses the least-used fitting
    one (ties in `ANGLES` order) rather than lose their email (2026-10-12).
    Only a person no angle fits at all maps to `''`; the caller
    (`write.ingest`) is the one that turns that into `write:no_angle`.
    `avoid` maps a key to angles that person may never take (`SALES_AVOID`).
    """
    avoid = avoid or {}
    kind_by_key = dict(people)
    unassigned = set(kind_by_key)
    used = set(taken)
    uses: dict[str, int] = dict.fromkeys(taken, 1)
    result: dict[str, str] = {}

    def fits_of(k: str) -> list[str]:
        return _free_fits(kind_by_key[k], used, avoid.get(k, frozenset()))

    while unassigned:
        ordered = sorted(unassigned, key=lambda k: (len(fits_of(k)), k))
        key = ordered[0]
        fits = fits_of(key)
        if not fits:  # every fitting angle is used: reuse, never drop
            fits = sorted(_free_fits(kind_by_key[key], set(), avoid.get(key, frozenset())),
                          key=lambda a: uses.get(a, 0))
        angle = fits[0] if fits else ''
        result[key] = angle
        if angle:
            used.add(angle)
            uses[angle] = uses.get(angle, 0) + 1
        unassigned.discard(key)

    return result
