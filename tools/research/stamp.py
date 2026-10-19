"""
Node 7, the write tail (context/process/05-personalize.md): puts a judged
hook onto the person record and leaves a review artifact behind for Luka.

Two writes happen here and they are not the same kind of write. `stamp()`
touches Attio — real CRM state, gated by `--apply` like every other station
in this repo. `snapshot()` touches the repo — a JSON file under
`context/strategy/` that Luka diffs the approved batch against, and it is
written on dry runs too because a dry run is exactly when there is no Attio
record yet to review.

Fields are text and single-select, never multiselect, so the only Attio call
here is `attio.merge()` (PUT by id) — never `attio.append_multiselect()`,
and never `PUT /records?matching_attribute=` (tools/ingest/CLAUDE.md).

`RunDir` comes from `tools/research/state.py` (Unit A) — imported only for
typing, under TYPE_CHECKING, so this module has no hard runtime dependency
on a file it does not own.
"""
from __future__ import annotations

import json
import os
from typing import TYPE_CHECKING

from ..ingest.attio import Attio
from ..ingest.ledger import LedgerError, Stage  # noqa: F401  (LedgerError: caller's contract)

if TYPE_CHECKING:
    from .state import RunDir

STAGE = 'stamp'

# outreach_track's live Attio options include both "Mentorship" and
# "Advisor" for the same lane (01-crm-schema.md, open issue). This tool
# writes "Mentorship" and never "Advisor" until Luka rules — see
# tools/research/docs/known-issues.md, "things that will bite you again".
#
# 'sales' (LinkedIn sales picks, 2026-10-09) -> 'Direct Sale': an existing
# outreach_track option (01-crm-schema.md), the one schema.py and enrich.py
# already map to the 'sales' approach, so the track on the record matches the
# hook just written. No new option is created.
TRACK_BY_TIER = {'podcast': 'Podcast', 'mentorship': 'Mentorship', 'sales': 'Direct Sale'}


class SnapshotError(Exception):
    """Raised when `snapshot()` is asked to overwrite a file that exists."""


def _field(entry: dict, name: str, default=''):
    """A handful of person-identity fields (record_id, name, title, email,
    target_level, ...) come from `state.Person` and, depending on which
    stage last touched the row, show up either flat on the entry or nested
    under `entry['person']` (`intake._fresh_person_entry` nests; not every
    downstream reader agrees). Checking both here is a stopgap for that
    cross-module inconsistency, not a design choice — see
    tools/research/CLAUDE.md."""
    value = entry.get(name)
    if value:
        return value
    person = entry.get('person')
    if isinstance(person, dict):
        return person.get(name, default)
    return default


def lowercase_first(hook: str) -> str:
    """Lowercases only the opening character; the rest of the hook is left
    exactly as written. The Instantly template is
    `{{firstName}}, {{outreach_hook}}`, so the hook must read as a sentence
    continuation, not a fresh capitalised sentence."""
    if not hook:
        return hook
    return hook[0].lower() + hook[1:]


def capitalise_first(hook: str) -> str:
    """Upper-cases only the opening character ("i was..." -> "I was...");
    the rest of the hook is left exactly as written, so lowercase proper
    nouns and a mid-sentence "i" keep their intended looseness. A sales
    hook (LinkedIn sales pick) starts its own paragraph after
    "{{first_name}},\n\n", and a sentence start is always a capital (Luka
    2026-09-03: "Lowercase sentence-starts read broken")."""
    if not hook:
        return hook
    return hook[0].upper() + hook[1:]


def stored_hook(tier: str, hook: str) -> str:
    """The hook as Attio stores it: podcast/mentorship hooks continue the
    sentence after "{{firstName}}, " (lowercase first character); a sales
    hook is its own paragraph (capital first character)."""
    return capitalise_first(hook) if tier == 'sales' else lowercase_first(hook)


def stamp_values(entry: dict) -> dict:
    """The four fields a stamped person gets, and nothing else. `tier`
    selects the track ('podcast' -> 'Podcast', 'mentorship' -> 'Mentorship',
    'sales' -> 'Direct Sale');
    any other tier is a programming error upstream (identify/tier should
    never hand stamp a row with no tier), so this raises rather than
    guessing a track."""
    tier = entry.get('tier')
    if tier not in TRACK_BY_TIER:
        raise ValueError(f"stamp_values: unknown tier {tier!r}")
    return {
        'outreach_track': TRACK_BY_TIER[tier],
        'outreach_hook': stored_hook(tier, entry.get('hook', '')),
        'outreach_evidence': entry.get('evidence', ''),
        'hook_status': 'draft',
    }


def stamp(run: RunDir, state: dict, attio: Attio, stage: Stage, *, apply: bool) -> dict:
    """Runs the `stamp` ledger stage over every person in `state['people']`
    whose status is 'judged'. Everyone else (already stamped, dropped
    earlier, still mid-pipeline) never arrives at this stage at all — only a
    row this stage actually decides something about counts toward its
    ledger.

    Stop order matches the check order: missing `record_id` first (nothing
    to write to), then a blank hook (nothing worth writing), then a failed
    or empty Attio response under `--apply` (wrote nothing when it should
    have). A dry run passes the row without any of those three ever firing,
    flags it `stamp:dry_run`, and relies on `attio.dry_run` being true so
    the PUT never leaves the process — `attio.writes_skipped` is what the
    CLI reads for its own DRY RUN line, not a count kept here.
    """
    people = state.setdefault('people', {})
    judged = sorted(k for k, v in people.items() if v.get('status') == 'judged')
    stage.arrive(judged)

    for key in judged:
        entry = people[key]

        record_id = _field(entry, 'record_id')
        if not record_id:
            stage.stop(key, 'stamp:no_person_record')
            continue

        hook = entry.get('hook')
        if not hook or not hook.strip():
            stage.stop(key, 'stamp:hook_missing')
            continue

        values = stamp_values(entry)
        try:
            result = attio.merge('people', record_id, {
                'outreach_track': values['outreach_track'],
                'outreach_hook': values['outreach_hook'],
                'outreach_evidence': values['outreach_evidence'],
                'hook_status': values['hook_status'],
            })
        except Exception as e:  # AttioError or anything else the client raises
            stage.stop(key, 'stamp:write_failed', detail=str(e))
            continue

        if apply and result is None:
            stage.stop(key, 'stamp:write_failed', detail='attio.merge returned None')
            continue

        if not apply:
            stage.flag(key, 'stamp:dry_run')

        stage.pass_on(key)
        entry.update(values)
        entry['status'] = 'stamped'

    return state


def snapshot(state: dict, path: str) -> dict:
    """Writes the batch snapshot JSON that `outreach-copy-principles.md`
    calls the working copy Luka diffs against — the exact
    `data-hook-drafts-<batch>.json` shape, one entry per stamped person,
    keyed by EMAIL (not the internal `state['people']` key, which may be a
    record id or a slug): `{email: {name, title, angle, topic, hook,
    evidence, target_level}}`.

    Written unconditionally for anyone whose `status` is 'stamped', dry run
    included — this file is the review artifact, not a CRM write, so a dry
    run producing it is the whole point (Luka reviews before `--apply` ever
    runs).

    Refuses to overwrite a file that already exists, full stop — there is no
    "unless explicitly named" carve-out here on purpose: `data-hook-drafts-
    batch-4.json` is the approved answer key the acceptance run is scored
    against, and the surest way to never clobber it is to never clobber
    anything this function is pointed at. A caller who wants a fresh file
    picks a fresh path.
    """
    if os.path.exists(path):
        raise SnapshotError(
            f"refusing to overwrite existing snapshot {path}; "
            f"pass a different path"
        )
    payload = {}
    for entry in (state.get('people') or {}).values():
        if entry.get('status') != 'stamped':
            continue
        email = _field(entry, 'email')
        if not email:
            continue
        payload[email] = {
            'name': _field(entry, 'name'),
            'title': _field(entry, 'title'),
            'angle': entry.get('angle'),
            'topic': entry.get('topic'),
            'hook': entry.get('hook'),
            'evidence': entry.get('evidence'),
            'target_level': _field(entry, 'target_level'),
        }
    parent = os.path.dirname(path)
    if parent:
        os.makedirs(parent, exist_ok=True)
    with open(path, 'w') as f:
        f.write(json.dumps(payload, indent=1))
        f.write('\n')
    return payload
