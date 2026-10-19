"""
Write: one hook per person, provenance + the thing + the general theme as
the invite (outreach-hooks + human-copy). Angles are assigned across the
WHOLE eligible set before any prompt is built, per outreach-hooks' "assign
angles first, write second". This module writes prompt files and parses
response files; it never calls a model and never touches the network itself
(context/process/05-personalize.md node 5).

`RunDir` comes from `tools/research/state.py` (Unit A) — imported only for
typing, under TYPE_CHECKING, so this module has no hard runtime dependency
on a file it does not own.
"""
from __future__ import annotations

import os
from typing import TYPE_CHECKING

from ..ingest.ledger import LedgerError, Stage  # noqa: F401  (LedgerError: caller's contract)
from .angles import MENTORSHIP_AVOID, NO_ARTIFACT_AVOID, NO_ARTIFACT_KIND, SALES_AVOID, assign_angles
from .state import stop_row

if TYPE_CHECKING:
    from .state import RunDir

STAGE = 'write'

# where prepare() parks keys that got no angle, so ingest() can stop them
# even though they never appear in any batch or model response.
NO_ANGLE_FIELD = 'write_no_angle'

# The one copy of the skills is the repo's own (.claude/skills/), so the
# laptop, the box and a Cursor VM (which has no ~/.claude) read the same
# rules. identify.py and judge.py import this line; openers.py too.
SKILLS_INSTRUCTION = (
    "Read .claude/skills/outreach-hooks/SKILL.md and "
    ".claude/skills/human-copy/SKILL.md (repo root) in full before answering."
)

# Business-only sources (Luka 2026-10-10, health 2026-10-16; the family,
# heritage and pageant examples from the 2026-10-19 bug hunt, P2). One text
# for the write and judge prompts, every tier.
SENSITIVE_RULE = (
    "Never build a hook on religion, family (parents, children, a spouse, a "
    "family-business origin story), health, age, or ethnicity and heritage "
    "(pageants included): business-only sources (Luka 2026-10-10). A hook "
    "built on one gets the verdict rewrite, from a business source or the "
    "no-artifact form."
)

_TASK = (
    "Write ONE hook per person, 30 to 45 words, shaped [provenance] + "
    "[the thing, one light phrase] + [invite framed around the GENERALIZED "
    "theme]. Lowercase the first word (the template is "
    "\"{{firstName}}, {{outreach_hook}}\"); sales-tier hooks are the "
    "exception, see the sales rules. No em dashes. Never name the "
    "company. End on the invite. Mentorship-tier people get the casual "
    "company-level phrasing, not a fabricated artifact. "
    + SENSITIVE_RULE
)

# Sales tier (2026-10-09): LinkedIn sales picks. The approved LinkedIn copy
# (context/strategy/linkedin-copy-2026-10.md, `li/sales/...`) puts the hook
# alone between "{{first_name}}," and the fixed proof + ask, so the hook
# itself carries no invite and no pitch. Added to a write or judge prompt
# only when that batch has a sales-tier person; judge.py imports this same
# text so both stages hold the hook to one set of rules.
SALES_RULES = (
    "Sales-tier people (tier: sales) are LinkedIn sales picks. Their hook is "
    "one personal line of 30 to 45 words, [provenance] + [the thing, one light "
    "phrase], and it ends on the thing: NO invite and NO ask, never a question, "
    "never a pitch, never a mention of AI, tours, the offer or the podcast. It "
    "sits alone between \"{{first_name}},\" and the fixed message, which "
    "carries the proof and the ask (\"Carroll, the Atlanta apartment operator, "
    "booked 40% of its tours with an ai assistant that answered every call. "
    "... Want me to send a short video of it booking a tour?\"). With no real "
    "artifact (artifact kind none), use the no-artifact linkedin form, e.g. "
    "\"I was looking for property management operators in <city> and found you "
    "on linkedin.\" (it may be shorter than 30 words), worded differently for "
    "each person. Sender voice comes from the pick's campaign id: '-mahan-' "
    "sends from Mahan's LinkedIn, so the hook speaks as Mahan and never tells "
    "Luka's own story; '-filip-' sends from Filip's LinkedIn, so the hook "
    "speaks as Filip: never 'my podcast', never 'my cofounder', never Luka's "
    "or Mahan's story, and the provenance is always online (googling, "
    "linkedin, an article), never a local one like 'driving through' or "
    "'here in <city>'; '-luka-' speaks as Luka. The hook starts its own "
    "paragraph after \"{{first_name}},\", so its first word starts with a "
    "capital (\"I was looking...\", \"Was digging into...\"), unlike the "
    "podcast and mentorship hooks; lowercase proper nouns and a mid-sentence "
    "\"i\" stay as they are. Otherwise the same voice rules as every hook: "
    "no em or en dashes, never name their company, never a discovery verb, "
    "and business-only sources: never religion, family (parents, children, "
    "a family-business origin story), health, age, or ethnicity and heritage "
    "(pageants included)."
)

# a one-line gloss of what each angle means, for prompt clarity only — not
# copied from the outreach-hooks skill (which is never pasted, it changes).
_ANGLE_GLOSS: dict[str, str] = {
    'chatgpt': 'opened as if found via an AI chat search',
    'googling a topic': 'opened as if found while googling a topic',
    'googled the company': "opened as if found while googling the person's field",
    'looking for guests': 'opened as if found while scouting podcast guests',
    'reading up on a topic': 'opened as if found while reading up on a topic',
    'listened to a podcast': 'opened as if found via another podcast appearance',
    'their about page': 'opened as if found on their own about page',
    'linkedin feed': 'opened as if the post surfaced in a linkedin feed',
    'searching linkedin for a topic': 'opened as if found searching linkedin for a topic',
    'rabbit hole on a topic': 'opened as if found deep in a research rabbit hole',
    'digging through company history': 'opened as if found digging through history',
    'digging into a market': 'opened as if found digging into a market or metro',
    'industry article by name': 'opened as if found in a named trade article',
    'watched a video': 'opened as if found after watching a video',
}

_SCHEMA = ('{"stage":"write","batch":__BATCH__,"people":[{"key":"","angle":"",'
           '"hook":"","evidence":"finding · url","topic":""}]}')


def _who(entry: dict) -> dict:
    """`intake._fresh_person_entry` nests the actual person facts (name,
    title, company, city, domain, ...) under `entry['person']` — the entry
    itself carries the research-pipeline fields (status, tier, angle, hook,
    ...). A bare `entry.get('name')` silently returns '' for every row."""
    return entry.get('person') or {}


def _person_block(key: str, person: dict) -> str:
    who = _who(person)
    artifact = person.get('artifact') or {}
    angle = person.get('angle', '')
    lines = [
        f"### {key}",
        f"- first name: {(who.get('name') or '').split(' ')[0]}",
        f"- title: {who.get('title', '')}",
        f"- city: {who.get('city', '')}",
        f"- tier: {person.get('tier', '')}",
        f"- angle: {angle} ({_ANGLE_GLOSS.get(angle, '')})",
        f"- artifact url: {artifact.get('url', '')}",
        f"- artifact title: {artifact.get('title', '')}",
        f"- artifact what: {artifact.get('what', '')}",
        f"- artifact theme: {artifact.get('theme', '')}",
        f"- artifact provenance: {artifact.get('provenance', '')}",
        "",
    ]
    return "\n".join(lines)


def _write(path: str, text: str) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w') as f:
        f.write(text)


def prepare(run: 'RunDir', state: dict, *, batch_size: int = 10) -> list[str]:
    """Eligible: status 'tiered'. Chunks eligible keys into groups of
    `batch_size` FIRST, in sorted-key order, then assigns one angle per
    person WITHIN each chunk (outreach-hooks / 05-personalize.md node 5:
    "a batch does not open ten emails the same way" — a batch of ten, not
    the whole run). Angles are free to repeat across different chunks —
    only `assign_angles`'s own `taken` set for THAT chunk excludes anyone
    else already assigned an angle in it — so a run of any size can make
    progress instead of exhausting the 14-entry catalog after one batch.

    A person with no artifact (kind 'none') is placed as kind 'linkedin'
    in every tier, off chatgpt (`angles.NO_ARTIFACT_AVOID`), and when a
    chunk runs out of free angles `assign_angles` reuses the least-used
    fitting one, so '' now means no angle fits that kind at all.

    A key that lands on '' within its chunk is recorded fresh in
    `state[NO_ANGLE_FIELD]` (this call's set, not unioned onto a prior
    one — a re-`prepare` recomputes both the batches and the no-angle list
    from whoever is still eligible right now) and left out of that
    chunk's prompt batch, so `ingest` can stop it with write:no_angle
    without needing a model response for it. Writes one prompt per
    non-empty chunk.

    `batch_size` still defaults to 10 here — unlike identify's prompt,
    this one carries no evidence-hit text (one artifact summary per
    person), so a real 10-person batch in the run that surfaced identify's
    81 KB defect stayed under 3 KB (tools/research/runs/2026-09-15-batch-4-acc,
    decisions.md 2026-09-15 16:00)."""
    people = state.setdefault('people', {})
    eligible = sorted(k for k, v in people.items() if v.get('status') == 'tiered')
    chunks = [eligible[i:i + batch_size] for i in range(0, len(eligible), batch_size)]

    batches: list[list[str]] = []
    no_angle: list[str] = []
    for chunk in chunks:
        candidates = []
        avoid: dict[str, frozenset[str]] = {}
        for key in chunk:
            kind = (people[key].get('artifact') or {}).get('kind') or 'none'
            skip: frozenset[str] = frozenset()
            if kind == 'none':
                # No artifact, any tier: the "found you on linkedin" form
                # (SALES_RULES' form for sales; outreach-hooks' thin-artifact
                # hook for podcast and mentorship).
                kind, skip = NO_ARTIFACT_KIND, NO_ARTIFACT_AVOID
            if people[key].get('tier') == 'sales':
                skip = skip | SALES_AVOID
            if people[key].get('tier') == 'mentorship':
                skip = skip | MENTORSHIP_AVOID
            if skip:
                avoid[key] = skip
            candidates.append((key, kind))
        assigned = assign_angles(candidates, taken=frozenset(), avoid=avoid)

        batch_keys: list[str] = []
        for key in chunk:
            angle = assigned.get(key, '')
            people[key]['angle'] = angle
            if angle:
                batch_keys.append(key)
            else:
                no_angle.append(key)
        if batch_keys:
            batches.append(batch_keys)

    state[NO_ANGLE_FIELD] = sorted(no_angle)
    state.setdefault('batches', {})[STAGE] = batches

    paths: list[str] = []
    for n, keys in enumerate(batches, start=1):
        parts = [SKILLS_INSTRUCTION, "", _TASK, ""]
        if any(people[key].get('tier') == 'sales' for key in keys):
            parts.extend([SALES_RULES, ""])
        for key in keys:
            parts.append(_person_block(key, people[key]))
        parts.append(
            f"This batch has {len(keys)} people; your people array must have "
            f"exactly {len(keys)} entries with these keys: {', '.join(keys)}."
        )
        parts.append("")
        parts.append("Respond with JSON matching this schema exactly:")
        parts.append("```json")
        parts.append(_SCHEMA.replace('__BATCH__', str(n)))
        parts.append("```")
        parts.append("")
        parts.append(f"Write the JSON to: {run.response_path(STAGE, n)}")
        parts.append("Write that JSON file and nothing else.")

        path = run.prompt_path(STAGE, n)
        _write(path, "\n".join(parts))
        paths.append(path)

    return paths


def ingest(run: 'RunDir', state: dict, responses: list[dict], stage: Stage) -> dict:
    """Empty or whitespace-only hook -> stop write:refused. No assigned
    angle -> stop write:no_angle (covers both the keys `prepare` never
    batched, and a defensive re-check for anyone whose angle was cleared
    since). Otherwise pass: store hook/evidence/topic, keep the tool's own
    angle authoritative even if the response disagrees (noted in the
    summary), status 'written'.

    Every stop also calls `state.stop_row` so `state['people'][key]['status']`
    becomes 'stopped' — without it a stopped row stays at 'tiered' and
    `prepare write`'s eligibility filter (also 'tiered') re-batches it
    forever.

    A structurally valid response whose `people` list is a DIFFERENT
    LENGTH than the batch it answers stops every key in that batch with
    write:not_in_response — a short response is untrustworthy as a whole,
    never partially salvaged by trusting whichever rows happened to come
    back (see identify.ingest's docstring for the incident this guards
    against)."""
    people = state.setdefault('people', {})
    batches = state.get('batches', {}).get(STAGE, [])
    no_angle_keys = state.get(NO_ANGLE_FIELD, [])
    summary = {
        'passed': 0, 'stopped': 0, 'extra_keys': 0, 'angle_disagreement': 0,
    }

    all_keys = list(no_angle_keys) + [k for batch in batches for k in batch]
    stage.arrive(all_keys)

    for key in no_angle_keys:
        stage.stop(key, 'write:no_angle')
        stop_row(state, key, STAGE, 'write:no_angle')
        summary['stopped'] += 1

    for n, batch_keys in enumerate(batches, start=1):
        response = responses[n - 1] if n - 1 < len(responses) else None
        if not isinstance(response, dict) or not isinstance(response.get('people'), list):
            for key in batch_keys:
                stage.stop(key, 'write:unparseable_response')
                stop_row(state, key, STAGE, 'write:unparseable_response')
                summary['stopped'] += 1
            continue

        people_list = response['people']
        if len(people_list) != len(batch_keys):
            detail = f"response had {len(people_list)} people, batch sent {len(batch_keys)}"
            for key in batch_keys:
                stage.stop(key, 'write:not_in_response', detail=detail)
                stop_row(state, key, STAGE, 'write:not_in_response', detail)
                summary['stopped'] += 1
            continue

        by_key = {row['key']: row for row in people_list
                  if isinstance(row, dict) and 'key' in row}

        for key in batch_keys:
            row = by_key.get(key)
            if row is None:
                stage.stop(key, 'write:not_in_response')
                stop_row(state, key, STAGE, 'write:not_in_response')
                summary['stopped'] += 1
                continue

            angle = people[key].get('angle', '')
            if not angle:
                stage.stop(key, 'write:no_angle')
                stop_row(state, key, STAGE, 'write:no_angle')
                summary['stopped'] += 1
                continue

            hook = (row.get('hook') or '').strip()
            if not hook:
                stage.stop(key, 'write:refused')
                stop_row(state, key, STAGE, 'write:refused')
                summary['stopped'] += 1
                continue

            if row.get('angle') and row['angle'] != angle:
                summary['angle_disagreement'] += 1

            people[key]['hook'] = hook
            people[key]['evidence'] = row.get('evidence', '')
            people[key]['topic'] = row.get('topic', '')
            people[key]['angle'] = angle  # the tool's assignment stays authoritative
            people[key]['status'] = 'written'

            stage.pass_on(key)
            summary['passed'] += 1

        summary['extra_keys'] += len(set(by_key) - set(batch_keys))

    return summary
