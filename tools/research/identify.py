"""
Identify: confirm same person, pick the single strongest artifact, extract
the generalized theme (outreach-hooks: "the specific selects, the general
invites"). This module writes prompt files and parses response files; it
never calls a model and never touches the network itself
(context/process/05-personalize.md node 3).

`RunDir` (prompt_path / response_path / pack_path) and the person records in
`state['people']` come from `tools/research/state.py` and `intake.py`
(Unit A) — imported only for typing, under TYPE_CHECKING, so this module has
no hard runtime dependency on files it does not own.
"""
from __future__ import annotations

import json
import os
from typing import TYPE_CHECKING

from ..ingest.ledger import LedgerError, Stage  # noqa: F401  (LedgerError: caller's contract)
from .state import stop_row
from .write import SKILLS_INSTRUCTION  # one line, shared by every stage

if TYPE_CHECKING:
    from .state import RunDir

STAGE = 'identify'

_TASK = (
    "For each person below, judge whether the hits describe the SAME person "
    "(same company, city or title), pick the single strongest artifact, and "
    "extract the generalized theme the story is an example of "
    "(outreach-hooks: \"the specific selects, the general invites\")."
)

# 2026-10-23 cost trim (context/process/19-exa-cost-trim.md): the agent's own
# searches find 40% of chosen artifacts and the "left the firm" flags, so
# they stay, capped, and never repeat what discover already paid for.
_SEARCH_RULES = (
    "Exa budget: start from the evidence hits. At most 4 Exa calls per person, "
    "at most 2 wordings of the same question, and never re-run a query listed "
    "under \"Already searched\" (or a close rewording). Keep one call for the "
    "\"still at the firm?\" check when the hits hint at a sale, merger, new "
    "role or retirement."
)

# the schema is reproduced verbatim from the WP7 spec; __BATCH__ is the only
# substitution, so a reader can diff this against the spec unchanged.
_SCHEMA = """{"stage":"identify","batch":__BATCH__,"people":[{"key":"","identity":"confirmed|collision|unknown",
  "company_matches":true,"city_matches":true,"title_matches":true,
  "artifact":{"url":"","kind":"podcast|interview|news|linkedin|award|about|video|none",
    "title":"","published":"","what":"","theme":"","provenance":""},"notes":""}]}"""

_HIT_TEXT_CHARS = 800


def _read_pack_full(run: 'RunDir', key: str) -> tuple[list[dict], list[str]]:
    """(hits, queries already searched). Best-effort: a missing or
    unreadable pack is an empty evidence set, never a crash —
    `identify:no_artifact` is how that shows up downstream. A pack written
    before 2026-10-23 has no `searched`, so it lists none."""
    try:
        with open(run.pack_path(key)) as f:
            data = json.load(f)
    except (OSError, ValueError):
        return [], []
    if isinstance(data, dict):
        hits = data.get('hits', [])
        searched = [q[1] for q in data.get('searched') or []
                    if isinstance(q, (list, tuple)) and len(q) == 2 and isinstance(q[1], str) and q[1]]
        return (hits if isinstance(hits, list) else []), searched
    if isinstance(data, list):
        return data, []
    return [], []


def _read_pack(run: 'RunDir', key: str) -> list[dict]:
    return _read_pack_full(run, key)[0]


def _who(entry: dict) -> dict:
    """`intake._fresh_person_entry` nests the actual person facts (name,
    title, company, city, domain, ...) under `entry['person']` — the entry
    itself carries the research-pipeline fields (status, identity, artifact,
    ...). A bare `entry.get('name')` silently returns '' for every row."""
    return entry.get('person') or {}


def _person_block(key: str, entry: dict, hits: list[dict], searched: list[str] = ()) -> str:
    who = _who(entry)
    lines = [
        f"### {key}",
        f"- name: {who.get('name', '')}",
        f"- title: {who.get('title', '')}",
        f"- company: {who.get('company', '')}",
        f"- city: {who.get('city', '')}",
        f"- domain: {who.get('domain', '')}",
        "",
        "Evidence hits:",
    ]
    if not hits:
        lines.append("(no hits found)")
    else:
        for i, hit in enumerate(hits, start=1):
            text = (hit.get('text') or '')[:_HIT_TEXT_CHARS]
            lines.append(f"{i}. url: {hit.get('url', '')}")
            lines.append(f"   title: {hit.get('title', '')}")
            lines.append(f"   published: {hit.get('publishedDate', '')}")
            lines.append(f"   author: {hit.get('author', '')}")
            lines.append(f"   text: {text}")
    if searched:
        lines.append("")
        lines.append("Already searched (don't run these again):")
        lines.extend(f"- {q}" for q in searched)
    lines.append("")
    return "\n".join(lines)


def _write(path: str, text: str) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w') as f:
        f.write(text)


def prepare(run: 'RunDir', state: dict, *, batch_size: int = 5) -> list[str]:
    """Eligible: status 'researched'. Batches of `batch_size` in sorted-key
    order, recorded into `state['batches']['identify']`. Writes one prompt
    per batch and returns the paths. No network, no model.

    Default 5, not 10: identify's prompt carries every evidence hit's text
    (up to `_HIT_TEXT_CHARS` per hit, several hits per person), which is
    what actually made a real 10-person batch hit 81 KB and made a Sonnet
    worker silently drop the last person while reporting success
    (tools/research/runs/2026-09-15-batch-4-acc, decisions.md 2026-09-15
    16:00). write's and judge's prompts carry no evidence text (one
    artifact summary / one hook each) and stayed under 3 KB for the same
    people in that run, so only this stage's default changed."""
    people = state.setdefault('people', {})
    eligible = sorted(k for k, v in people.items() if v.get('status') == 'researched')
    batches = [eligible[i:i + batch_size] for i in range(0, len(eligible), batch_size)]
    state.setdefault('batches', {})[STAGE] = batches

    paths: list[str] = []
    for n, keys in enumerate(batches, start=1):
        parts = [SKILLS_INSTRUCTION, "", _TASK, "", _SEARCH_RULES, ""]
        for key in keys:
            parts.append(_person_block(key, people[key], *_read_pack_full(run, key)))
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
    """Reconciles each batch's response against `state['batches']['identify']`.

    identity 'collision' -> stop identify:collision. identity anything other
    than 'confirmed' -> stop identify:no_match. identity 'confirmed' -> pass,
    store identity + artifact, status 'identified'; `title_matches is False`
    flags identify:stale_title, `artifact.kind == 'none'` flags
    identify:no_artifact. Both flags land on a row that still passes.

    Every stop also calls `state.stop_row` so `state['people'][key]['status']`
    actually becomes 'stopped' — the ledger alone isn't enough, since
    `prepare identify`'s eligibility filter reads `status`, not the ledger,
    and a row left at 'researched' gets re-batched and re-spent forever.

    A response whose `people` list is structurally valid (a dict, a list)
    but a DIFFERENT LENGTH than the batch it answers stops every key in
    that batch with `identify:not_in_response`, never just the specific
    key(s) that happen to be missing by name. A short response that still
    matches on the keys it does carry is exactly the failure mode that hid
    a dropped person as a "success" (see `prepare`'s docstring) — a batch
    that came back short is untrustworthy as a whole, not partially
    salvageable by trusting whichever rows happened to line up.
    """
    people = state.setdefault('people', {})
    batches = state.get('batches', {}).get(STAGE, [])
    summary = {
        'passed': 0, 'stopped': 0, 'extra_keys': 0,
        'stale_title': 0, 'no_artifact': 0,
    }

    all_keys = [k for batch in batches for k in batch]
    stage.arrive(all_keys)

    for n, batch_keys in enumerate(batches, start=1):
        response = responses[n - 1] if n - 1 < len(responses) else None
        if not isinstance(response, dict) or not isinstance(response.get('people'), list):
            for key in batch_keys:
                stage.stop(key, 'identify:unparseable_response')
                stop_row(state, key, STAGE, 'identify:unparseable_response')
                summary['stopped'] += 1
            continue

        people_list = response['people']
        if len(people_list) != len(batch_keys):
            detail = f"response had {len(people_list)} people, batch sent {len(batch_keys)}"
            for key in batch_keys:
                stage.stop(key, 'identify:not_in_response', detail=detail)
                stop_row(state, key, STAGE, 'identify:not_in_response', detail)
                summary['stopped'] += 1
            continue

        by_key = {row['key']: row for row in people_list
                  if isinstance(row, dict) and 'key' in row}

        for key in batch_keys:
            row = by_key.get(key)
            if row is None:
                stage.stop(key, 'identify:not_in_response')
                stop_row(state, key, STAGE, 'identify:not_in_response')
                summary['stopped'] += 1
                continue

            identity = row.get('identity')
            if identity == 'collision':
                stage.stop(key, 'identify:collision')
                stop_row(state, key, STAGE, 'identify:collision')
                summary['stopped'] += 1
                continue
            if identity != 'confirmed':
                stage.stop(key, 'identify:no_match')
                stop_row(state, key, STAGE, 'identify:no_match')
                summary['stopped'] += 1
                continue

            artifact = row.get('artifact') or {}
            people[key]['identity'] = identity
            people[key]['artifact'] = artifact
            people[key]['status'] = 'identified'

            if row.get('title_matches') is False:
                stage.flag(key, 'identify:stale_title')
                summary['stale_title'] += 1
            if artifact.get('kind') == 'none':
                stage.flag(key, 'identify:no_artifact')
                summary['no_artifact'] += 1

            stage.pass_on(key)
            summary['passed'] += 1

        summary['extra_keys'] += len(set(by_key) - set(batch_keys))

    return summary
