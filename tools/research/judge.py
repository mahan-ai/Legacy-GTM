"""
Judge: regex first, then one model pass per ten for specificity, voice and
diversity (context/process/05-personalize.md node 6). The regex layer is
pure and runs twice, once while building the prompt (its findings become
the "required fixes" shown to the model) and again on whatever hook comes
back, so a model that ignores the fix list is caught by the same rule that
flagged it.

`RunDir` comes from `tools/research/state.py` (Unit A), imported only for
typing, under TYPE_CHECKING, so this module has no hard runtime dependency
on a file it does not own.

Written as the escape below so this source file never contains a real em
dash (tools/ingest/preflight.py does the same).
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import TYPE_CHECKING

from ..ingest.ledger import LedgerError, Stage  # noqa: F401  (LedgerError: caller's contract)
from .state import stop_row
from .write import SALES_RULES, SENSITIVE_RULE, SKILLS_INSTRUCTION

if TYPE_CHECKING:
    from .state import RunDir

STAGE = 'judge'

EM_DASH = "\u2014"   # written as the escape so this file never contains one
_EN_DASH = "\u2013"  # same U+2014/U+2013 check the spec asks for

_TASK = (
    "Judge specificity, voice and diversity across these ten hooks. Return "
    "'pass' when a hook is good as written, or 'rewrite' with a corrected "
    "hook that fixes every listed required fix. Never name the company. No "
    "em dashes. Lowercase the first word (a sales-tier hook starts with a "
    "capital instead, see the sales rules). Return 'hold' (reasons say why) "
    "when the person must get no email: the person left or is deceased, the "
    "listing is gone, not theirs, commercial or over 70 days, or the firm is "
    "outside the ICP. " + SENSITIVE_RULE
)

_SCHEMA = ('{"stage":"judge","batch":__BATCH__,"people":[{"key":"","verdict":"pass|rewrite|hold",'
           '"reasons":[""],"hook":""}]}')


@dataclass(frozen=True)
class Finding:
    code: str
    detail: str


BANNED_TELLS: tuple[str, ...] = (
    'that story stayed with me', 'resonated with me', 'i hope this finds you well',
    'quick question', 'just checking in', 'i wanted to reach out',
    'came across your profile', 'caught my attention', 'caught my eye',
    'no small feat', 'masterclass', 'not just', 'leverage', 'unlock',
    'seamless', 'streamline', 'game-changer', 'cutting-edge', 'empower',
    'elevate', 'robust', 'transformative', 'furthermore', 'moreover',
    'in addition', 'at its core', 'when it comes to', 'in conclusion',
    'at the end of the day', 'studies show', 'experts agree', "it's no secret",
)

LEGAL_SUFFIXES: frozenset[str] = frozenset({
    'llc', 'inc', 'corp', 'co', 'ltd', 'lp', 'llp', 'plc', 'group', 'holdings',
})

_MENTORSHIP_INVITE_PHRASES: tuple[str, ...] = (
    'advising', 'advise', 'pick your brain', '20 minutes', 'a call',
    'keep me honest', 'your take',
    # Luka's approved mentorship endings (outreach-hooks "opener variable",
    # 2026-10-06): the hook ends on an advice lead-in and the body asks.
    'learn from', 'in my corner',
)

# Sales tier (2026-10-09): the hook carries NO ask (the LinkedIn message
# after it asks), so any invite phrase, or a question mark, is a finding.
_SALES_ASK_PHRASES: tuple[str, ...] = _MENTORSHIP_INVITE_PHRASES + (
    'would love', "i'd love", 'id love', 'love to hear', 'would you',
)
# ...and it never pitches: no AI, tours or the offer (30 days, free).
_SALES_PITCH_RE = re.compile(
    r'\b(ai|a\.i|artificial intelligence|chatgpt|tours?|touring|free|trial|'
    r'30[- ]days?|thirty days|assistant|voice agent)\b',
    re.IGNORECASE,
)

GENERIC_TOKENS: frozenset[str] = frozenset({
    'property', 'properties', 'management', 'managers', 'realty', 'real',
    'estate', 'companies', 'company', 'partners', 'services', 'associates',
    'homes', 'living', 'life', 'residential', 'communities', 'apartments',
    'street', 'north', 'south', 'east', 'west', 'american', 'national',
    'first', 'the', 'and', 'of', 'at', 'a',
})

MAX_CHARS = 320

_TOKEN_RE = re.compile(r'[a-z0-9]+')
_PUNCT_RE = re.compile(r"[^a-z0-9\s]")
# the narrow rule: only fires on "(i) <verb> your/his/her/their ..." at the
# very start of the hook. 'i was reading up on property managers in dallas'
# and 'was digging into the des moines market' must NOT match this; 'was'
# is not one of the discovery verbs, so the alternation never engages.
_DISCOVERY_VERB_RE = re.compile(
    r'^\s*(i\s+)?(saw|read|noticed|came across|caught|stumbled (up)?on|checked out)'
    r'\s+(your|his|her|their)\b',
    re.IGNORECASE,
)


def company_tokens(company: str, domain: str = '') -> set[str]:
    """Lowercase, split on non-alphanumerics, drop LEGAL_SUFFIXES and
    GENERIC_TOKENS, keep only tokens of 4+ characters. The domain's
    second-level label (the part before the first dot) is filtered the
    same way and folded in."""
    def _filtered(text: str) -> set[str]:
        out = set()
        for word in _TOKEN_RE.findall((text or '').lower()):
            if word in LEGAL_SUFFIXES or word in GENERIC_TOKENS:
                continue
            if len(word) >= 4:
                out.add(word)
        return out

    tokens = _filtered(company)
    if domain:
        label = domain.lower().split('.')[0]
        tokens |= _filtered(label)
    return tokens


def opener_key(hook: str) -> str:
    """First four words, lowercased, punctuation stripped, the identity a
    duplicate opener is caught by."""
    cleaned = _PUNCT_RE.sub('', (hook or '').lower())
    return ' '.join(cleaned.split()[:4])


def regex_judge(hook: str, *, company: str, domain: str = '', tier: str = '',
                 batch_openers: list[str] | None = None) -> list[Finding]:
    """Every check below always runs, never short-circuits, so a hook
    with three problems reports all three.

    `tier` makes the invite check lane-aware (the podcast/mentorship split,
    context/strategy/advisor-pilot-batch-1.md). `tier == 'mentorship'` never
    wants a podcast mention (that is the wrong lane, `judge:wrong_lane_invite`)
    and instead accepts an invite phrase drawn from the approved advisor copy
    (`_MENTORSHIP_INVITE_PHRASES`) or a question mark / "would love to" ask
    form; a mentorship hook that only describes and never asks is still
    `judge:no_invite`. `tier == 'sales'` (a LinkedIn sales pick) wants NO
    invite at all: a podcast mention is `judge:wrong_lane_invite`, any ask
    (a question mark or an invite phrase) is `judge:sales_ask`, and a
    mention of AI, tours or the offer is `judge:sales_pitch`. Every other
    tier value (including '' — a person
    tier.py or the upstream lane hasn't labeled yet) keeps today's rule: a
    literal "podcast" mention is required."""
    text = hook or ''
    findings: list[Finding] = []

    if EM_DASH in text or _EN_DASH in text:
        findings.append(Finding('judge:em_dash', 'em or en dash present'))

    named = sorted(t for t in company_tokens(company, domain)
                    if re.search(rf'\b{re.escape(t)}\b', text, re.IGNORECASE))
    if named:
        findings.append(Finding('judge:company_named', ', '.join(named)))

    # podcast/mentorship hooks continue "Name, " so a capital reads wrong; a
    # sales hook is its own paragraph and stamp capitalises it (bug hunt
    # 2026-10-19 P1), so its case is never a finding.
    if tier != 'sales' and text[:1].isupper():
        findings.append(Finding('judge:capitalised_opener', text[:1]))

    if len(text) > MAX_CHARS:
        findings.append(Finding('judge:too_long', str(len(text))))

    tells = [phrase for phrase in BANNED_TELLS
             if re.search(rf'\b{re.escape(phrase)}\b', text, re.IGNORECASE)]
    if tells:
        findings.append(Finding('judge:banned_tell', ', '.join(tells)))

    if _DISCOVERY_VERB_RE.match(text):
        findings.append(Finding('judge:discovery_verb', text[:40]))

    mentions_podcast = bool(re.search(r'\bpodcast\b', text, re.IGNORECASE))
    if tier == 'sales':
        if mentions_podcast:
            findings.append(Finding('judge:wrong_lane_invite', 'sales hook names the podcast'))
        asks = [p for p in _SALES_ASK_PHRASES
                if re.search(rf'\b{re.escape(p)}\b', text, re.IGNORECASE)]
        if '?' in text:
            asks.insert(0, '?')
        if asks:
            findings.append(Finding('judge:sales_ask', ', '.join(asks)))
        pitch = sorted({m.group(0).lower() for m in _SALES_PITCH_RE.finditer(text)})
        if pitch:
            findings.append(Finding('judge:sales_pitch', ', '.join(pitch)))
    elif tier == 'mentorship':
        if mentions_podcast:
            findings.append(Finding('judge:wrong_lane_invite',
                                     'mentorship hook names the podcast'))
        else:
            has_phrase = any(
                re.search(rf'\b{re.escape(p)}\b', text, re.IGNORECASE)
                for p in _MENTORSHIP_INVITE_PHRASES
            )
            has_ask_form = '?' in text or bool(
                re.search(r'\bwould love to\b', text, re.IGNORECASE))
            if not (has_phrase or has_ask_form):
                findings.append(Finding('judge:no_invite', 'no advisor invite phrase'))
    elif not mentions_podcast:
        findings.append(Finding('judge:no_invite', 'no "podcast" mention'))

    if batch_openers is not None:
        key = opener_key(text)
        if key and key in batch_openers:
            findings.append(Finding('judge:duplicate_opener', key))

    return findings


# upstream lane values (Attio outreach_track, title case, set by the
# decision layer before tier.py ever runs) mapped to the lowercase tier
# vocabulary regex_judge's invite check reads. Mirrors tier.py's own
# _FIXED_LANE_TIER so the two never drift.
_LANE_TIER: dict[str, str] = {'Podcast': 'podcast', 'Mentorship': 'mentorship',
                              'Sales': 'sales'}


def _effective_tier(entry: dict, who: dict) -> str:
    """`entry['tier']` (tier.py's own field, set once tier has run) wins
    outright. Falls back to the person's upstream lane
    (`who['lane']`, e.g. Attio's `outreach_track`) for a row judge sees
    before tier.py has labeled it. '' means neither is set, and
    `regex_judge` treats that the same as 'podcast' (today's behavior)."""
    tier = entry.get('tier', '')
    if tier:
        return tier
    return _LANE_TIER.get(who.get('lane', ''), '')


def _who(entry: dict) -> dict:
    """`intake._fresh_person_entry` nests the actual person facts (name,
    company, domain, ...) under `entry['person']`, the entry itself carries
    the research-pipeline fields (status, tier, angle, hook, ...). A bare
    `entry.get('company')` silently returns '' for every row, which would
    make `judge:company_named` never fire in a real run."""
    return entry.get('person') or {}


def _write(path: str, text: str) -> None:
    import os
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w') as f:
        f.write(text)


def _person_block(key: str, person: dict, findings: list[Finding]) -> str:
    artifact = person.get('artifact') or {}
    lines = [
        f"### {key}",
        f"- tier: {person.get('tier', '')}",
        f"- angle: {person.get('angle', '')}",
        f"- theme: {artifact.get('theme', '')}",
        f"- hook: {person.get('hook', '')}",
    ]
    if findings:
        lines.append("- required fixes:")
        for f in findings:
            lines.append(f"  - {f.code}: {f.detail}" if f.detail else f"  - {f.code}")
    else:
        lines.append("- required fixes: none")
    lines.append("")
    return "\n".join(lines)


def prepare(run: 'RunDir', state: dict, *, batch_size: int = 10) -> list[str]:
    """Eligible: status 'written'. Runs `regex_judge` on every hook first
    (duplicate-opener context accumulated within the batch, in the same
    sorted-key order the batch itself is built in) and carries the findings
    into the prompt as "required fixes". No network, no model.

    `batch_size` stays 10: this prompt carries one hook plus its regex
    findings per person, no evidence-hit text, and a real 10-person batch
    in the run that surfaced identify's 81 KB defect stayed under 3 KB
    (tools/research/runs/2026-09-15-batch-4-acc, decisions.md 2026-09-15
    16:00) — the same problem identify's default batch size was cut for
    does not apply here."""
    people = state.setdefault('people', {})
    eligible = sorted(k for k, v in people.items() if v.get('status') == 'written')
    batches = [eligible[i:i + batch_size] for i in range(0, len(eligible), batch_size)]
    state.setdefault('batches', {})[STAGE] = batches

    paths: list[str] = []
    for n, keys in enumerate(batches, start=1):
        batch_openers: list[str] = []
        blocks: list[str] = []
        for key in keys:
            person = people[key]
            who = _who(person)
            hook = person.get('hook', '')
            findings = regex_judge(
                hook, company=who.get('company', ''),
                domain=who.get('domain', ''), tier=_effective_tier(person, who),
                batch_openers=batch_openers,
            )
            blocks.append(_person_block(key, person, findings))
            opener = opener_key(hook)
            if opener:
                batch_openers.append(opener)

        parts = [SKILLS_INSTRUCTION, "", _TASK, ""]
        if any(_effective_tier(people[key], _who(people[key])) == 'sales' for key in keys):
            parts.extend([SALES_RULES, ""])
        parts.extend(blocks)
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
    """Final hook = the rewritten one when verdict is 'rewrite' and it is
    non-empty, else the original. Re-run `regex_judge` on the final hook
    with `batch_openers` accumulated across the WHOLE run in sorted-key
    order, so the result is order-deterministic and the first hook with a
    given opener wins regardless of which prompt batch it came from.

    Verdict 'hold' -> stop judge:hold (reasons in `detail`) and `stop_row`
    (status 'stopped'), before any regex: stamp only takes 'judged', so a
    held person is never stamped.

    Zero findings -> pass, status 'judged'. Findings remain -> stop
    judge:rewrite_failed (codes joined in `detail`), drop the person's tier
    to mentorship and clear their angle (so the next write pass reassigns
    one instead of it self-blocking via `taken`), and flag
    judge:dropped_to_mentorship. A sales-tier person keeps sales and is
    requeued unflagged. Every regex finding is recorded as a flag
    regardless of whether the row ends up stopped.

    `judge:unparseable_response` and `judge:not_in_response` also call
    `state.stop_row` (status 'stopped') so `prepare judge`'s 'written'
    eligibility filter can't re-batch them. `judge:rewrite_failed`
    deliberately does NOT — it sets `status = 'tiered'` itself, on purpose,
    to requeue the row a tier down through write/judge again, which
    `stop_row`'s 'stopped' would undo.

    A structurally valid response whose `people` list is a DIFFERENT
    LENGTH than the batch it answers stops every key in that batch with
    judge:not_in_response — a short response is untrustworthy as a whole,
    never partially salvaged by trusting whichever verdicts happened to
    come back (see identify.ingest's docstring for the incident this
    guards against).
    """
    people = state.setdefault('people', {})
    batches = state.get('batches', {}).get(STAGE, [])
    summary = {
        'passed': 0, 'stopped': 0, 'extra_keys': 0,
        'rewritten': 0, 'model_reject': 0, 'dropped_to_mentorship': 0, 'held': 0,
    }

    all_keys = [k for batch in batches for k in batch]
    stage.arrive(all_keys)

    verdicts: dict[str, dict] = {}
    for n, batch_keys in enumerate(batches, start=1):
        response = responses[n - 1] if n - 1 < len(responses) else None
        if not isinstance(response, dict) or not isinstance(response.get('people'), list):
            for key in batch_keys:
                stage.stop(key, 'judge:unparseable_response')
                stop_row(state, key, STAGE, 'judge:unparseable_response')
                summary['stopped'] += 1
            continue

        people_list = response['people']
        if len(people_list) != len(batch_keys):
            detail = f"response had {len(people_list)} people, batch sent {len(batch_keys)}"
            for key in batch_keys:
                stage.stop(key, 'judge:not_in_response', detail=detail)
                stop_row(state, key, STAGE, 'judge:not_in_response', detail)
                summary['stopped'] += 1
            continue

        by_key = {row['key']: row for row in people_list
                  if isinstance(row, dict) and 'key' in row}

        for key in batch_keys:
            row = by_key.get(key)
            if row is None:
                stage.stop(key, 'judge:not_in_response')
                stop_row(state, key, STAGE, 'judge:not_in_response')
                summary['stopped'] += 1
                continue
            verdicts[key] = row

        summary['extra_keys'] += len(set(by_key) - set(batch_keys))

    batch_openers: list[str] = []
    for key in sorted(verdicts):
        row = verdicts[key]
        person = people[key]
        original_hook = person.get('hook', '')
        verdict = row.get('verdict')
        if isinstance(verdict, str) and verdict.strip().lower() == 'hold':  # 'HOLD' too
            why = row.get('reasons')
            why = [str(r) for r in why if r] if isinstance(why, list) else [str(why or '')]
            detail = '; '.join(r for r in why if r.strip()) or 'no reason given'
            stage.stop(key, 'judge:hold', detail=detail)
            stop_row(state, key, STAGE, 'judge:hold', detail)
            summary['stopped'] += 1
            summary['held'] += 1
            continue
        rewritten_hook = (row.get('hook') or '').strip()
        final_hook = rewritten_hook if verdict == 'rewrite' and rewritten_hook else original_hook

        who = _who(person)
        findings = regex_judge(
            final_hook, company=who.get('company', ''),
            domain=who.get('domain', ''), tier=_effective_tier(person, who),
            batch_openers=batch_openers,
        )
        for finding in findings:
            stage.flag(key, finding.code, finding.detail)

        if findings:
            codes = ','.join(f.code for f in findings)
            stage.stop(key, 'judge:rewrite_failed', detail=codes)
            summary['stopped'] += 1
            person['status'] = 'tiered'  # requeued for the next write pass
            person['angle'] = ''
            # A sales pick stays sales: a mentorship hook would open a
            # LinkedIn sales message with an advice ask.
            if _effective_tier(person, who) == 'sales':
                person['tier'] = 'sales'
            else:
                person['tier'] = 'mentorship'  # picked up a tier down next run
                stage.flag(key, 'judge:dropped_to_mentorship')
                summary['dropped_to_mentorship'] += 1
            continue

        opener = opener_key(final_hook)
        if opener:
            batch_openers.append(opener)

        person['hook'] = final_hook
        person['status'] = 'judged'
        if final_hook != original_hook:
            stage.flag(key, 'judge:rewritten')
            summary['rewritten'] += 1
        if verdict == 'rewrite':
            stage.flag(key, 'judge:model_reject')
            summary['model_reject'] += 1

        stage.pass_on(key)
        summary['passed'] += 1

    return summary
