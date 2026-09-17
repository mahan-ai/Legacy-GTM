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
from ..ingest import jev
from .state import stop_row

if TYPE_CHECKING:
    from .state import RunDir

STAGE = 'identify'

SKILLS_INSTRUCTION = (
    "Read ~/.claude/skills/outreach-hooks/SKILL.md and "
    "~/.claude/skills/human-copy/SKILL.md in full before answering."
)

_TASK = (
    "For each person below, judge whether the hits describe the SAME person "
    "(same company, city or title), pick the single strongest artifact, and "
    "extract the generalized theme the story is an example of "
    "(outreach-hooks: \"the specific selects, the general invites\")."
)

# the schema is reproduced verbatim from the WP7 spec; __BATCH__ is the only
# substitution, so a reader can diff this against the spec unchanged.
_SCHEMA = """{"stage":"identify","batch":__BATCH__,"people":[{"key":"","identity":"confirmed|collision|unknown",
  "company_matches":true,"city_matches":true,"title_matches":true,
  "artifact":{"url":"","kind":"podcast|interview|news|linkedin|award|about|video|none",
    "title":"","published":"","what":"","theme":"","provenance":""},"notes":""}]}"""

_HIT_TEXT_CHARS = 800


def _read_pack(run: 'RunDir', key: str) -> list[dict]:
    """Best-effort: a missing or unreadable pack is an empty evidence set,
    never a crash — `identify:no_artifact` is how that shows up downstream."""
    try:
        with open(run.pack_path(key)) as f:
            data = json.load(f)
    except (OSError, ValueError):
        return []
    if isinstance(data, dict):
        hits = data.get('hits', [])
        return hits if isinstance(hits, list) else []
    if isinstance(data, list):
        return data
    return []


def _who(entry: dict) -> dict:
    """`intake._fresh_person_entry` nests the actual person facts (name,
    title, company, city, domain, ...) under `entry['person']` — the entry
    itself carries the research-pipeline fields (status, identity, artifact,
    ...). A bare `entry.get('name')` silently returns '' for every row."""
    return entry.get('person') or {}


def _person_block(key: str, entry: dict, hits: list[dict]) -> str:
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
        parts = [SKILLS_INSTRUCTION, "", _TASK, ""]
        for key in keys:
            parts.append(_person_block(key, people[key], _read_pack(run, key)))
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


# Byte-identical to the prompt schema's artifact.kind enum. A value not on
# this list is dropped the same way enrich drops an unknown Attio option.
ARTIFACT_KINDS = (
    "podcast", "interview", "news", "linkedin", "award", "about", "video", "none",
)
_IDENTITY = ("confirmed", "collision", "unknown")
_HIT_CHOICE_CAP = 12


def _identify_questions(hits: list[dict]) -> dict[str, dict]:
    """Typed half of identify. Jev cannot write `what` / `theme` /
    `provenance` — those stay blank and a later generative pass (or a
    human) fills them. The questions here are the ones the ingest schema
    actually branches on."""
    hit_criteria = {jev.UNKNOWN: "None of these hits is about this person."}
    for i, hit in enumerate(hits[:_HIT_CHOICE_CAP]):
        url = (hit.get("url") or "").strip() or f"hit-{i}"
        title = (hit.get("title") or "")[:160]
        hit_criteria[str(i)] = f"{url} | {title}"
    return {
        "identity": jev.choice(
            "Do these hits describe the SAME person as the CRM row "
            "(same company, city, or title)? confirmed = yes, one person; "
            "collision = two different people mixed into the hits; "
            "unknown = cannot tell.",
            {
                "confirmed": "The hits are about the CRM person.",
                "collision": "The hits mix two different people.",
                "unknown": "Not enough to tell, or no matching hits.",
            },
        ),
        "company_matches": jev.noul(
            "Do the hits name the same company or domain as the CRM row?"
        ),
        "city_matches": jev.noul(
            "Do the hits place the person in the same city as the CRM row? "
            "If the CRM city is blank, treat a matching metro as yes."
        ),
        "title_matches": jev.noul(
            "Do the hits show the same (or a current equivalent) job title?"
        ),
        "artifact_kind": jev.choice(
            "What kind is the single strongest artifact for an outreach hook?",
            {k: k for k in ARTIFACT_KINDS},
        ),
        "artifact_hit": jev.choice(
            "Which evidence hit is that single strongest artifact?",
            hit_criteria,
        ),
    }


def decide(key: str, entry: dict, hits: list[dict], *,
           asker=None) -> dict:
    """One person, one System One call, one ingest-shaped row.

    `asker` is the injection seam (tests pass a fake; production is
    `jev.ask`). A skipped / low-confidence call returns identity
    `unknown` and artifact kind `none` — same as a worker that
    abstained, never a crash. String fields Jev cannot generate
    (`what`, `theme`, `provenance`) stay empty; url/title/published
    are copied from the chosen hit so ingest still has a pointer.
    """
    asker = asker or jev.ask
    hits = hits if isinstance(hits, list) else []
    resp = asker(_person_block(key, entry, hits), _identify_questions(hits))
    identity = resp.picked("identity", allow=_IDENTITY) or "unknown"
    kind = resp.picked("artifact_kind", allow=ARTIFACT_KINDS) or "none"
    hit_idx = resp.picked(
        "artifact_hit",
        allow=tuple(str(i) for i in range(min(len(hits), _HIT_CHOICE_CAP))),
    )
    chosen = hits[int(hit_idx)] if hit_idx is not None else {}
    if identity != "confirmed":
        kind = "none"
        chosen = {}
    if kind == "none":
        chosen = {}
    company_m = resp.yes("company_matches")
    city_m = resp.yes("city_matches")
    title_m = resp.yes("title_matches")
    return {
        "key": key,
        "identity": identity,
        "company_matches": True if company_m is None else company_m,
        "city_matches": True if city_m is None else city_m,
        "title_matches": True if title_m is None else title_m,
        "artifact": {
            "url": chosen.get("url") or "",
            "kind": kind,
            "title": chosen.get("title") or "",
            "published": (chosen.get("publishedDate") or "")[:10],
            "what": "",
            "theme": "",
            "provenance": "",
        },
        "notes": resp.skipped or "",
        "_jev": {
            "skipped": resp.skipped,
            "seconds": round(resp.seconds, 4),
            "usd": resp.usd,
            "input_tokens": resp.input_tokens,
            "identity_confidence": (resp.answers.get("identity") or jev.Answer("", "")).confidence,
            "kind_confidence": (resp.answers.get("artifact_kind") or jev.Answer("", "")).confidence,
            "title_noul": resp.noul("title_matches"),
            "company_noul": resp.noul("company_matches"),
            "city_noul": resp.noul("city_matches"),
        },
    }
