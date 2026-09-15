"""
Station 2 — Rank. The ledger unit here is the PERSON, unlike roster's
account: `stage.arrive(people)` takes the whole roster, one outcome per
person.

Classification (target level, role type -> function) reuses
`tools/ingest/enrich.py` unchanged — same lookup-table-first philosophy, same
Attio option lists, no reason to duplicate it — and, for the titles those
lookup tables genuinely cannot answer, the SAME model tail ingest uses
(`tools/ingest/llm.py`, imported not copied). This station adds the slice
(function/level/approach), the per-account pick with a lane-demand-aware
approach, and the URN -> public-slug resolve that only touches the picks
per account, never the whole roster (that ordering — rank before resolve —
is the entire reason this station exists before the resolve call, not after
it: resolving every roster row would pay for people nobody picked).

**Rank keeps candidates; dispatch picks one per slice (2026-09-15).** Rank
used to allow exactly ONE person per `function/level/approach` slice per
account, which on the 150-account run of 2026-09-15 cut 1,129 people
`rank:slice_taken` and left the email waterfall only ~3.6 names per account
— about 2 emailable contacts per account, against a required 4. The
distinct-slice rule is a DISPATCH rule (one active person per slice, where
the approach is actually known: `tools/planner/fill.py` /
`account_state.slices_collide`), not a discovery rule: there is no reason to
throw away a second Ops/L2 before anyone has tried to find her email. So
rank now keeps up to `per_slice_candidates` people per function x level and
`candidates_per_account` per account (config; 3 and 12), ordered L4-first
then regex-classified ahead of model-classified, and hands the whole bench
to the waterfall. `rank:slice_taken` and `rank:over_account_cap` still name
what is cut, now with the limit that cut it in the detail.

See context/process/02-find-people.md (stations 2-3) and
context/research/data/finder-bakeoff-2026-09-10/e6_urn_resolve.json for the
resolve output shape this station's join is built against.
"""
from __future__ import annotations

import re
import unicodedata

from .models import Person
from ..ingest import llm as ingest_llm
from ..ingest.enrich import classify, target_level

FUNCTION = {
    'Operations': 'Ops', 'Property Management': 'Ops', 'Executive / Owner': 'Ops',
    'Leasing': 'Leasing', 'Maintenance / Facilities': 'Maintenance',
}
LEVEL_ORDER = ('L4', 'L3', 'L2', 'L1')
_FUNCTION_ORDER = ('Ops', 'Leasing', 'Maintenance')
_LEGAL_SUFFIXES = {
    'llc', 'inc', 'corp', 'co', 'ltd', 'group', 'properties', 'management', 'realty',
}

# `config.json` is the real home of both rank-time candidate caps
# (`per_slice_candidates` 3, `candidates_per_account` 12). This is only the
# "a caller handed us a bare dict" fallback for the per-slice one; the
# account cap falls back instead to the caller's own `picks_per_account`,
# so an old call site keeps the cap it already passes.
PER_SLICE_CANDIDATES = 3

# The model tail answers `seniority` (one of enrich.SENIORITY), not a band —
# `target_level` is our own L1-L4 taxonomy and no model is asked to guess at
# it. This is the bridge, and it is the same mapping `enrich.target_level`'s
# own bands already encode: owners and C-suite are L4, VP/Director is L3,
# an unrecognised manager sits at L2 (the regex already catches the two
# manager titles that are NOT L2 — "property manager" L1, "operations
# manager" L3 — so anything still unclassified here is a manager the
# taxonomy has no rule for), and an IC is L1.
SENIORITY_TO_LEVEL = {
    'Owner/Founder': 'L4',
    'C-suite': 'L4',
    'VP/Director': 'L3',
    'Manager': 'L2',
    'IC': 'L1',
}


def _select_approach(level: str, l4_index: int, demand: dict[str, int] | None) -> str:
    """The read-only half of `choose_approach`: which lane this person
    WOULD take, given the counters as they stand right now — never
    mutates `demand`. `rank()` needs this answer before it knows whether
    the person survives the `slice_taken`/`over_account_cap` checks (the
    slice string is built from it), so the spend itself has to wait — see
    `_spend_approach`, called only for a person actually kept."""
    if level != 'L4':
        return 'sales'
    default = 'podcast' if l4_index % 2 == 0 else 'mentorship'
    if demand is None:
        return default
    for lane in ('podcast', 'mentorship'):
        if demand.get(lane, 0) > 0:
            return lane
    return default


def _spend_approach(level: str, approach: str, demand: dict[str, int] | None) -> None:
    """Mutates `demand` in place for a person already assigned `approach`
    by `_select_approach` — called exactly once per person actually
    appended to `picks`, never for one rejected by `rank:slice_taken` or
    `rank:over_account_cap`. Spending a lane counter on a person who is
    then rejected would silently under-fill that lane's demand for the
    rest of the batch (the planner asked for N podcast/mentorship picks;
    only people who are KEPT may count against that N)."""
    if demand is None:
        return
    if level != 'L4':
        if demand.get('sales', 0) > 0:
            demand['sales'] -= 1
        return
    if demand.get(approach, 0) > 0:
        demand[approach] -= 1


def choose_approach(level: str, l4_index: int, demand: dict[str, int] | None) -> str:
    """The approach half of a slice: select (`_select_approach`) then spend
    (`_spend_approach`) in one call — kept as the public, all-in-one entry
    point other callers and tests use.

    No demand: L1-L3 are always 'sales'; L4 alternates 'podcast'/'mentorship'
    by `l4_index % 2` (decisions.md: mentorship is an equal split with
    podcast). With demand: spend the lane counters — in descending priority
    for the level's eligible lanes (L4: podcast then mentorship; L1-L3:
    sales) — decrementing `demand` in place, falling back to the default
    rule the moment a lane's counter hits zero. `demand` is a dict the
    caller already copied; this function mutates it as the spending ledger.
    """
    approach = _select_approach(level, l4_index, demand)
    _spend_approach(level, approach, demand)
    return approach


def _norm(s: str | None) -> str:
    """casefold, strip accents and punctuation — the join key for both the
    name match and the loose company match below."""
    if not s:
        return ''
    s = unicodedata.normalize('NFKD', s)
    s = ''.join(c for c in s if not unicodedata.combining(c))
    return re.sub(r'[^a-z0-9]', '', s.casefold())


def _company_key(name: str | None) -> str:
    if not name:
        return ''
    s = unicodedata.normalize('NFKD', name)
    s = ''.join(c for c in s if not unicodedata.combining(c))
    s = re.sub(r'[^a-z0-9 ]', ' ', s.casefold())
    words = [w for w in s.split() if w not in _LEGAL_SUFFIXES]
    return ''.join(words)


def _company_matches(resolved: str | None, roster_company: str | None,
                      account_name: str | None) -> bool:
    key = _company_key(resolved)
    if not key:
        # Nothing to compare against — never punish a blank as a leaver.
        return True
    return key == _company_key(roster_company) or key == _company_key(account_name)


def classify_people(people: list[Person]) -> None:
    """The deterministic tier, in place: `tools/ingest/enrich.py`'s lookup
    tables and nothing else. A person both tables answered is marked
    `title_source='regex'`; anything they could not answer stays `None` and
    is what `classify_tail` sends to the model."""
    for person in people:
        person.target_level = target_level(person.job_title)
        person.role_type = classify(person.job_title).role_type
        person.function = FUNCTION.get(person.role_type)
        person.title_source = 'regex' if (person.target_level and person.role_type) else None


def classify_tail(people: list[Person], *, classifier=None, budget=None) -> dict:
    """The model tail — `tools/ingest/llm.py`'s `classify_titles`, imported,
    never reimplemented — over the DISTINCT titles the lookup tables left
    blank, and only those. Fills `role_type`/`function` and (via
    `SENIORITY_TO_LEVEL`) `target_level` where each is still unset, marks
    those people `title_source='model'`, and returns a stats dict for the
    run report.

    Three things this deliberately never does:

    - **Never overwrite the regex.** A table answer is the better evidence
      (it is a rule someone wrote down); the model only fills blanks. A
      title the regex classified into a function we don't route (Finance,
      Sales & BD) is NOT sent — the regex could classify it, the answer
      just isn't one we want, and asking a model to disagree with our own
      rule is how a taxonomy rots.
    - **Never crash a run.** No `OPENROUTER_API_KEY`, no network, a 429, a
      malformed reply — every one of them comes back as "no answers", the
      rows keep their existing `rank:unclassified_title` /
      `rank:unmapped_function` stop, and `skipped` in the returned dict
      says which so the report can say it out loud.
    - **Never spend silently.** The cost is metered on `budget` under
      `llm_classify` (`config['unit_cost_usd']`), gated before the call
      like every other paid step in this tool, and charged per DISTINCT
      title actually sent. It is an estimate, not a receipt — OpenRouter
      reports the true cost per request and `tools/ingest/llm.py` (which
      this tool only reads) does not return it — so the rate in
      `config.json` is a measured per-title average, rounded up.

    `classifier` is the injection seam: `None` means the real
    `llm.classify_titles` (gated on `llm.available()`); a callable means
    use it as-is (the tests' fake), no availability check.
    """
    info: dict = {
        'model': None, 'titles_pending': 0, 'titles_sent': 0, 'titles_resolved': 0,
        'people_pending': 0, 'people_filled': 0, 'usd': 0.0, 'skipped': None,
    }
    pending = [p for p in people
               if p.job_title and (p.target_level is None or p.role_type is None)]
    info['people_pending'] = len(pending)
    titles = list(dict.fromkeys(p.job_title for p in pending))
    info['titles_pending'] = len(titles)
    if not titles:
        return info

    use_real = classifier is None
    if use_real:
        classifier = ingest_llm.classify_titles
        info['model'] = ingest_llm.model_name()
        if not ingest_llm.available():
            # The key is simply absent from .env — say so, stop nothing
            # differently, and let the rows keep the reason they already
            # have.
            info['skipped'] = 'no_api_key: OPENROUTER_API_KEY not set'
            return info

    if budget is not None and budget.would_exceed('llm_classify', len(titles)):
        info['skipped'] = 'budget_exceeded'
        return info

    try:
        answers = classifier(titles) or {}
    except Exception as exc:                      # noqa: BLE001 — see docstring
        info['skipped'] = f'error: {type(exc).__name__}: {exc}'[:200]
        return info

    info['titles_sent'] = len(titles)
    info['titles_resolved'] = len(answers)
    if not answers:
        # Nothing came back at all (network, 429, every line malformed).
        # Charge nothing: there is no answer to have paid for.
        info['skipped'] = 'no_answers'
        return info
    if budget is not None:
        before = getattr(budget, 'spent_usd', 0.0)
        budget.charge('llm_classify', n=len(titles))
        info['usd'] = round(getattr(budget, 'spent_usd', before) - before, 6)

    for person in pending:
        got = answers.get(person.job_title)
        if not got:
            continue
        filled = False
        if person.role_type is None and getattr(got, 'role_type', None):
            person.role_type = got.role_type
            person.function = FUNCTION.get(got.role_type)
            filled = True
        if person.target_level is None and getattr(got, 'seniority', None):
            level = SENIORITY_TO_LEVEL.get(got.seniority)
            if level:
                person.target_level = level
                filled = True
        if filled:
            person.title_source = 'model'
            info['people_filled'] += 1
    return info


def rank(people: list[Person], stage, *, apify, demand: dict[str, int] | None,
         picks_per_account: int, budget, config: dict,
         classifier=None, use_llm: bool = True,
         llm_stats: dict | None = None) -> list[Person]:
    """Classify, pick the account's candidate bench, resolve its slugs.

    `use_llm=False` (the CLI's `--no-llm`) skips the model tail entirely —
    the pre-2026-09-15 behaviour, kept as the one-flag way to reproduce an
    old run. `classifier` injects a fake for the tests. `llm_stats`, when a
    dict is passed, is filled in place with what the tail did, so `run.py`
    can put it in the report without this function changing its return
    type.
    """
    stage.arrive(people)

    classify_people(people)
    tail = (classify_tail(people, classifier=classifier, budget=budget)
            if use_llm else
            {'skipped': 'disabled: --no-llm', 'people_pending': 0, 'people_filled': 0,
             'titles_pending': 0, 'titles_sent': 0, 'titles_resolved': 0, 'usd': 0.0,
             'model': None})
    if llm_stats is not None:
        llm_stats.clear()
        llm_stats.update(tail)

    per_slice = int(config.get('per_slice_candidates') or PER_SLICE_CANDIDATES)
    account_cap = int(config.get('candidates_per_account') or picks_per_account)

    demand_copy = dict(demand) if demand is not None else None
    l4_index = 0
    level_rank = {lvl: i for i, lvl in enumerate(LEVEL_ORDER)}
    function_rank = {fn: i for i, fn in enumerate(_FUNCTION_ORDER)}

    by_account: dict[str, list[Person]] = {}
    account_order: list[str] = []
    for person in people:
        key = person.account.domain
        if key not in by_account:
            by_account[key] = []
            account_order.append(key)
        by_account[key].append(person)

    picks: list[Person] = []
    # (start, end) into `picks`, per account in `account_order` — the
    # window the profile-resolve join below matches back onto, since the
    # single resolve call concatenates every account's picks in this order.
    account_windows: list[tuple[int, int]] = []

    for key in account_order:
        roster = by_account[key]
        # Level first (L4 down to L1), then title confidence — a person the
        # regex tables classified outranks one the model did, so a model
        # guess never takes a seat from a deterministic classification —
        # then function, then roster order for a stable tie-break.
        ordered = sorted(
            enumerate(roster),
            key=lambda pair: (
                level_rank.get(pair[1].target_level, len(LEVEL_ORDER)),
                0 if pair[1].title_source == 'regex' else 1,
                function_rank.get(pair[1].function, len(_FUNCTION_ORDER)),
                pair[0],
            ),
        )
        # function/level -> how many candidates this account has kept there.
        # Keyed on the TWO-token bucket, never the full slice: the approach
        # is a lane decision the planner makes at fill time, so two L4s in
        # different lanes are still the same discovery bucket here.
        slice_counts: dict[str, int] = {}
        account_picks = 0
        start = len(picks)

        for _, person in ordered:
            if not person.first_name or not person.last_name:
                stage.stop(person, 'rank:no_name')
                continue
            if person.target_level is None:
                stage.stop(person, 'rank:unclassified_title')
                continue
            if person.function is None:
                stage.stop(person, 'rank:unmapped_function')
                continue

            bucket = f'{person.function}/{person.target_level}'

            # No `--demand` file: this run has no lane-demand signal at all,
            # so the approach is UNKNOWN, not a guess. Emitting a lane here
            # (2026-09-15 defect) meant every no-demand run stamped
            # `.../sales` on L1-L4 alike and ingest wrote it to Attio
            # verbatim — a lane the finder never decided. The slice stays
            # two tokens (`function/level`); `account_state.slices_collide`
            # already treats a short slice as colliding with any longer one
            # that shares its prefix, so dispatch still admits only one
            # person per function+level at an account with no decided lane.
            if demand_copy is None:
                approach = None
                person.approach = None
                person.slice = bucket
            else:
                approach = _select_approach(person.target_level, l4_index, demand_copy)
                person.approach = approach
                person.slice = f'{bucket}/{approach}'

            if slice_counts.get(bucket, 0) >= per_slice:
                stage.stop(person, 'rank:slice_taken',
                           detail=f'{bucket}: {per_slice} candidates already kept')
                continue
            if account_picks >= account_cap:
                stage.stop(person, 'rank:over_account_cap',
                           detail=f'{account_cap} candidates already kept')
                continue

            # Only now — the person is actually kept — spend the lane
            # counter and advance the L4 alternation. A person rejected by
            # either check above never touches `demand_copy` or `l4_index`.
            # Both are no-ops when there was no demand to begin with.
            if demand_copy is not None:
                _spend_approach(person.target_level, approach, demand_copy)
                if person.target_level == 'L4':
                    l4_index += 1

            slice_counts[bucket] = slice_counts.get(bucket, 0) + 1
            account_picks += 1
            picks.append(person)

        account_windows.append((start, len(picks)))

    if not picks:
        return []

    if budget.would_exceed('profile_resolve', len(picks)):
        for person in picks:
            stage.stop(person, 'rank:budget_exceeded')
        return []

    run = apify.run_actor(config['apify']['profile_actor'], {
        'profileIds': [p.urn for p in picks],
        'profileScraperMode': config['apify']['profile_mode'],
    })
    budget.charge('profile_resolve', n=len(picks), usd=run.usd)

    if run.status != 'SUCCEEDED':
        for person in picks:
            stage.flag(person, 'rank:resolve_failed')
        if config.get('drop_on_resolve_failure'):
            for person in picks:
                stage.stop(person, 'rank:resolve_failed')
            return []
        for person in picks:
            stage.pass_on(person)
        return picks

    results: list[Person] = []
    for start, end in account_windows:
        window_people = picks[start:end]
        window_items = run.items[start:end]

        by_name: dict[str, list[int]] = {}
        for idx, item in enumerate(window_items):
            key = _norm(item.get('firstName')) + '|' + _norm(item.get('lastName'))
            by_name.setdefault(key, []).append(idx)

        for local_idx, person in enumerate(window_people):
            key = _norm(person.first_name) + '|' + _norm(person.last_name)
            candidates = by_name.get(key, [])
            item = None
            if len(candidates) == 1:
                item = window_items[candidates[0]]
            elif len(candidates) > 1 and local_idx < len(window_items):
                # Ambiguous name match within the account — fall back to the
                # dataset index, since `profileIds` and the dataset items
                # are positionally aligned for one run.
                item = window_items[local_idx]

            if item is None:
                stage.flag(person, 'rank:slug_unresolved')
                stage.pass_on(person)
                results.append(person)
                continue

            positions = item.get('currentPosition') or []
            resolved_company = positions[0].get('companyName') if positions else None
            if not _company_matches(resolved_company, person.roster_company,
                                     person.account.name):
                stage.stop(person, 'rank:left_company')
                continue

            linkedin_url = item.get('linkedinUrl')
            if not linkedin_url and item.get('publicIdentifier'):
                linkedin_url = f"https://www.linkedin.com/in/{item['publicIdentifier']}"
            person.linkedin = linkedin_url or person.linkedin

            stage.pass_on(person)
            results.append(person)

    return results
