"""
Sales email 1, the writer (loops/sales-hook-magnet CONTEXT.md §3.8,
engineering spec WV-1; PRD F11, F13.11, F22.12), NEAR-VERBATIM since Luka's
2026-10-28 ruling: "I don't want it to change much about the example unless
there is a grammatical or logical reason to change it."

Every sales magnet pick gets one email 1: the subject from its hook, then the
frame (`cfg.email_1_frame`, read from the config, never hard-coded) around
two slots: {{hook}} = the hook's Example and {{magnet}} = the magnet's Copy,
both as Luka typed them in the sheet, paragraph breaks included. The writer
agent changes words ONLY for:
  facts    the facts the hook's How-to-write names (listing name or month,
           the firm's short name, the role they hire for);
  grammar  typos and grammar ("for your leasing your listings" -> "for
           leasing your listings"), and any em or en dash;
  logic    where the hook and the magnet don't connect ("That's why" after a
           hook that gives no reason; "property managers" -> "leasing
           agents" after a hiring hook; the level's audience word).
It returns the final hook text, the final magnet text and a `changes` list
[{from, to, reason, why}]. Ingest diffs both texts against Example + Copy,
token by token: a change with no reason stops `email1:change_no_reason`, a
listed change that is not in the text stops `email1:change_not_made`, and a
changed word no listed change covers (or a moved paragraph break) stops
`email1:change_unlisted`. A fresh verifier agent reads it next
(`email1_verify.py`).

Model tail, like openers.py: Python never calls a model or the network
(Attio is read once, dry, for the firm names). Two steps here:

    python3 -m tools.research email1 prepare --plan FINAL-PLAN.json --batch B
            [--facts F]... [--config YAML] [--label L] [--today D] [--batch-size 10]
        one run dir (state.py), one prompt per chunk of up to 10 people at
        prompts/email1-NN.md, each naming responses/email1-NN.json. Prints
        `run <id>` and the prompt paths; 0 prompts prints `0 prompts written`
        and exits 1 (the openers convention batch.py sh_prepare accepts).
    python3 -m tools.research email1 ingest RESPONSES... --run RUN
        reads the writer's texts. A near-verbatim break stops the person; a
        content-rule break still passes: its findings become the verifier's
        required fixes (the judge.py pattern).

Who arrives: the final plan's picks whose use_case is `magnet`. Stops, in
order: bad_input, duplicate, not_email, no_email, no_pair_fits, config_copy
(also: the hook has no Example to start from). The pair is `pairs.fit` then
`pairs.assign` (a canary's `pin_pair` under an `e2e-` batch wins, F22.12).
Facts come only from the final plan's `facts_paths` (F8.8). The batch label
is `--batch`, kept as the state's top-level `batch`; the prompt chunk number
is `prompt_n` everywhere (F11.10).

Pair emails (Luka's ruling 2026-10-30): when the config has an 'Email 1 by
pair' row for the person's (hook, magnet), email 1 IS that text. Code fills
its slots (PAIR_SLOTS: {{company}} the short name, {{listing_name}},
{{listing_age}} = `listing_age(listing_days)`, {{hiring_role}} = the
hiring_title fact; {{first_name}} kept for review render) and nothing else
changes it. A slot with no value for this person stops them at prepare
(`email1:config_copy`, detail `slot_missing:<slot>`): never sent with a
blank. The writer only answers ok or hold for such a person; at ingest a
returned text that differs from the code-filled one by a single character
stops them (`email1:change_unlisted`). Pairs with no row keep the frame path
below, unchanged.

Fill split (F13.11): prepare fills `{{company}}` (the SHORT firm name,
reply_text.short_company_name) and `{{listing_name}}` in the subject and the
magnet Copy, and keeps every `{{first_name}}` for review render (RV-1).

State per person (beyond §3.8's list): `hook_example` and `magnet_copy` are
the sheet's texts (the diff base, never changed); `hook_line` and
`magnet_line` are the CURRENT slot texts (the sheet's at prepare, the
writer's after ingest, the final after verify-ingest); `frame` is the config
frame with `{{magnet}}` = `magnet_line` and `{{hook}}` kept; `changes` is the
current change list.
"""
from __future__ import annotations

import difflib
import json
import os
import re
from datetime import date

from ..ingest import outreach_copy as oc
from ..ingest.attio import Attio
from ..ingest.canary import is_canary
from ..ingest.reply_text import fix_company_names, has_full_company_name, short_company_name
from ..ingest.report import now_iso, write_report
from ..planner import pairs
from .facts import HIRING_FACT_NAMES, _alive, facts_for_files, load_facts, parse_date
from .judge import BANNED_TELLS
from .openers import (_DASHES, _HOW_LONG, LIGHT_LEVELS, _collect, _norm, _person, _run_label, _text,
                      allowed_numbers, is_linkedin, listing_rows, names_listing)
from .reasons import ledger as new_ledger
from .state import RunDir, find_run, open_run, slug

STAGE = 'email1'
DEFAULT_BATCH_SIZE = 10
E2E_PREFIX = 'e2e-'
# `{{first_name}}` survives prepare: review render fills it (RV-1, F13.11).
KEEP_FIRST = '{{first_name}}'
# The only reasons a word may change from the sheet (Luka 2026-10-28).
CHANGE_REASONS = ('facts', 'grammar', 'logic')
# A pair email is the whole body, so its frame is the one slot (assemble()
# then returns the code-filled text as is; the verifier reads it unchanged).
PAIR_FRAME = '{{hook}}'

SKILLS_LINE = (
    'Read .claude/skills/human-copy/SKILL.md and ' + oc.CONTRACT_DOC + ' (repo root) in full '
    'before answering. Use these repo copies only, never a copy from your home directory.'
)


# ------------------------------------------------------------------ input

def _first_name(name: str) -> str:
    """Display only (the greeting stays {{first_name}}): "C David Barton" is
    David, the way dispatch greets him."""
    words = [w for w in _text(name).split() if len(w.strip('.')) > 1]
    return words[0] if words else ''


def _pick(item: dict) -> dict:
    """One final-plan pick -> the fields this step uses (openers._person plus
    the sales magnet fields)."""
    p = _person(item)
    tried = item.get('tried_magnets')
    p.update({
        'name': _text(item.get('name')),
        'first_name': _first_name(item.get('name')) or p['first_name'],
        'email': _text(item.get('email')),
        'campaign_row': item.get('campaign_row'),
        'tried_magnets': sorted(_text(t) for t in tried if _text(t)) if isinstance(tried, list) else [],
        'pin_pair': _text(item.get('pin_pair')),
    })
    return p


def load_plan(path: str) -> dict:
    """The final plan JSON. Raises ValueError on a file that is not one."""
    with open(path) as f:
        try:
            doc = json.load(f)
        except json.JSONDecodeError as e:
            raise ValueError(f'{path}: not JSON ({e})') from None
    if not isinstance(doc, dict) or not isinstance(doc.get('picks'), list):
        raise ValueError(f'{path}: expected a final plan with a "picks" list')
    return doc


def campaign_names(plan: dict) -> dict:
    """campaign_row -> row name, from the final plan's allocation groups
    (the sheet's campaign name, matched on the pick's campaign_row)."""
    out: dict = {}
    alloc = plan.get('allocation') if isinstance(plan.get('allocation'), dict) else {}
    for group in alloc.get('groups') or []:
        for row in (group.get('rows') or []) if isinstance(group, dict) else []:
            if isinstance(row, dict) and row.get('row') is not None and _text(row.get('name')):
                out.setdefault(row['row'], _text(row['name']))
    return out


def _same_path(a: str, b: str) -> bool:
    return a == b or os.path.realpath(a) == os.path.realpath(b)


def set_rows(docs: list[list[dict]], *, account_id: str, today: str, values: dict,
             names: tuple, category: str) -> dict:
    """The fact row behind each chosen value of one fact set (the hiring
    set), from the pass whose category won (facts.facts_for_files), so the
    prompt carries its evidence and source. The listing set uses
    openers.listing_rows."""
    day = parse_date(today, 'today').isoformat()
    live = [f for facts in docs for f in facts
            if f.get('account_id') == account_id and f.get('scope') == 'account'
            and f['name'] in names and _alive(f, day)]
    found = max((f['found_at'] for f in live if f['name'] == category
                 and f['value'] == values.get(category)), default=None)
    rows: dict = {}
    for name in names:
        match = [f for f in live if f['name'] == name and f['value'] == values.get(name)
                 and f['found_at'] == found]
        if match:
            rows[name] = match[-1]
    return rows


def signal_rows(hook, magnet, lrows: dict, hrows: dict) -> dict:
    """The facts the writer sees: the hook signal's own set, plus the
    listing name when the magnet line names it. `hiring_posted` never goes
    in copy, so the writer never sees it."""
    rows: dict = {}
    if hook.signal == 'listing':
        rows.update(lrows)
    if hook.signal == 'hiring':
        rows.update({k: v for k, v in hrows.items() if k != 'hiring_posted'})
    if 'listing_name' in magnet.placeholders and 'listing_name' in lrows:
        rows.setdefault('listing_name', lrows['listing_name'])
    return rows


def listing_age(raw) -> str:
    """{{listing_age}} from the listing_days fact: whole weeks, rounded down
    (35 -> '5 weeks', 41 -> '5 weeks'; never overstates how long), and the
    day count under 14 days ('9 days', '1 day'). '' when there is no usable
    day count: the slot then has no value and the person is held."""
    try:
        days = int(str(raw).strip())
    except (TypeError, ValueError):
        return ''
    if days < 1:
        return ''
    if days < 14:
        return f"{days} day{'' if days == 1 else 's'}"
    return f'{days // 7} weeks'


def pair_slot_values(p: dict, values: dict, listing_name: str) -> dict:
    """Every pair-email slot's value for this person ('' = no value: the
    person is held, never sent with a blank). Facts only from `values`
    (facts_for_files over the final plan's facts_paths); nothing invented."""
    return {
        'first_name': KEEP_FIRST if _text(p.get('first_name')) else '',
        'company': _text(p.get('company_short')),
        'listing_name': listing_name,
        'listing_age': (listing_age(values.get('listing_days'))
                        if values.get('listing_category') == 'with_days' else ''),
        'hiring_role': _text(values.get('hiring_title')) if values.get('hiring_category') == 'hiring' else '',
    }


def pair_slots_needed(pe: dict) -> list[str]:
    return list(dict.fromkeys(oc.placeholders(pe['subject']) + oc.placeholders(pe['body'])))


def pair_rows_shown(needed: list, hook, magnet, lrows: dict, hrows: dict) -> dict:
    """The facts the writer sees for a pair email: the hook signal's set,
    plus every set a slot of the email is filled from."""
    rows = signal_rows(hook, magnet, lrows, hrows)
    if {'listing_name', 'listing_age'} & set(needed):
        rows.update(lrows)
    if 'hiring_role' in needed:
        rows.update({k: v for k, v in hrows.items() if k != 'hiring_posted'})
    return rows


# ----------------------------------------------------------------- prompt

WRITER_TASK = """Each person below gets one first sales email built from Luka's own words in the sheet: the hook's Example goes where {{hook}} is and the magnet's Copy goes where {{magnet}} is. Luka's rule: "I don't want it to change much about the example unless there is a grammatical or logical reason to change it." So start from that text and keep it.

Change a word ONLY for one of these three reasons:
- facts: the facts the hook's "how to write it" names, for THIS person, from the facts listed for them (the listing's name, the month it went up, the firm's short name, the role they are hiring for). The Example's own listing, month, firm or role are samples; replace them. Use only listed facts: every number must come from one of them; never guess.
- grammar: a typo or a grammar slip in the sheet text (e.g. "for your leasing your listings" -> "for leasing your listings", "tend come to use" -> "tend to come to us"). An em or en dash is always a grammar fix (use a comma or a full stop).
- logic: where the hook and the magnet do not connect as one email (e.g. "That's why" after a hook that gives no reason; "property managers" -> "leasing agents" after a hook about hiring leasing agents; the audience word that fits this person's level). Make the smallest change that connects them.

Nothing else changes: no rewording for style, no new ideas, no extra sentence beyond what a logic fix needs, no question or ask of your own, never "ai" (AI, A.I.) added by you, no discovery verb or AI tell added by you, never the rent or a price cut, no greeting and no sign-off (the email has both). Keep every paragraph break exactly where the sheet has it. If you name the firm, use the short name given ("Atrium"), never its full name.

List EVERY change in "changes", one entry per changed phrase: "from" = the exact words of the Example or Copy you replaced, "to" = the exact words you put in their place (either may be "" for a pure insertion or deletion), "reason" = facts, grammar or logic, "why" = one short line. Text you did not change gets no entry. Code compares your texts with the Example and the Copy word by word: a changed word no listed change covers, a listed change that is not in your text, or a change with no reason stops this person's email.

Return the WHOLE final hook text in "hook_text" and the WHOLE final magnet text in "magnet_text" (paragraph breaks as \\n\\n), even when you changed nothing.

Hold instead of writing when this person must get no email: set "hold" to the reason and leave both texts empty. Hold when the person left the firm or is deceased; the listing is gone, not theirs, or commercial; the role is not residential leasing; the firm is outside the ICP; or the email cannot be made true with these three kinds of change. Otherwise leave "hold" empty."""

_SCHEMA = ('{"prompt_n": __N__, "people": [{"record_id": "", "hook_text": "", "magnet_text": "", '
           '"changes": [{"from": "", "to": "", "reason": "facts", "why": ""}], '
           '"facts_used": ["listing_name"], "hold": ""}]}')


PAIR_TASK = """Some people below are marked FINAL. Luka wrote their email 1 himself, once for their hook x magnet pair, and code filled its slots ({{company}}, {{listing_name}}, {{listing_age}}, {{hiring_role}}) from this person's facts. You change NOTHING in a FINAL email: not a word, not a comma, not a line break. Read it as the person it goes to, then answer only:
- "verdict": "ok" when it is true for this person and every filled slot reads right;
- "verdict": "hold" with "hold" set to the reason, when a fact looks wrong for this person (they left the firm; the listing is gone, not theirs, or commercial; the role is not residential leasing; the firm is outside the ICP) or a filled slot reads badly in its sentence (e.g. a job title that does not fit).
Return no email text for a FINAL person. A FINAL entry that carries any email text differing from the email shown by even one character stops that person's email."""

_PAIR_SCHEMA = '{"record_id": "", "verdict": "ok", "hold": ""}'


def clean(text) -> str:
    """Sheet or agent text as it is sent: CRLF to LF, the spaces inside a
    line collapsed, lines right-stripped, 3+ newlines down to one blank line,
    ends stripped. Paragraph breaks survive."""
    text = str(text or '').replace('\r\n', '\n').replace('\r', '\n')
    text = '\n'.join(' '.join(line.split()) for line in text.split('\n'))
    return re.sub(r'\n{3,}', '\n\n', text).strip()


_SLOT = re.compile(r'\{\{(hook|magnet)\}\}')


def assemble(person: dict, hook_text: str, magnet_text: str | None = None) -> str:
    """The email 1 body: the config's frame (`email_1_frame`, both slots)
    with the hook and magnet texts in place. A state without
    `email_1_frame` (an older run) uses `frame`, whose magnet is filled."""
    magnet = person.get('magnet_line', '') if magnet_text is None else magnet_text
    frame = person.get('email_1_frame') or person.get('frame') or ''
    return _SLOT.sub(lambda m: hook_text if m.group(1) == 'hook' else magnet, frame)


def quote(text: str) -> str:
    """A markdown quote block, line for line (blank lines kept)."""
    return '\n'.join(('> ' + line) if line else '>' for line in text.split('\n'))


def arriving(person: dict, hook_text: str | None = None, magnet_text: str | None = None) -> str:
    """The email as it will arrive (subject, then the body). Defaults: the
    person's current hook and magnet texts."""
    hook = person.get('hook_line') or person.get('hook_example', '') if hook_text is None else hook_text
    return f"Subject: {person['subject_1']}\n\n" + assemble(person, hook, magnet_text)


def fact_line(name: str, fact: dict) -> str:
    url = fact.get('source_url') or '(derived, no url)'
    return f"  - {name}: {fact['value']} · evidence: {fact.get('evidence') or '(none)'} · source: {url}"


def firm_line(person: dict) -> str:
    short, full = person['company_short'], person['company_full']
    if full and full.strip().lower() != short.strip().lower():
        return f'- firm: {short} (never write the full name "{full}")'
    return f'- firm: {short}'


def sheet_lines(p: dict) -> list[str]:
    """The two sheet texts, quoted exactly (the diff base)."""
    return [f"- the hook's Example, exactly as in the sheet (the {{{{hook}}}} text):", '',
            quote(p['hook_example']), '',
            f"- the magnet's Copy, exactly as in the sheet (the {{{{magnet}}}} text):", '',
            quote(p['magnet_copy']), '']


def pair_block(p: dict) -> str:
    """A FINAL person: Luka's pair email as written, the slot values, and
    the email as it arrives. The writer answers ok or hold only."""
    hook, magnet, tpl = p['hook'], p['magnet'], p['pair_template']
    lines = [
        f"### {p['record_id']}",
        '- FINAL: Luka wrote this email for the pair; answer "ok" or "hold" only, change nothing',
        f"- recipient: {p['name'] or '(unknown)'} · {p['job_title'] or '(title unknown)'} · "
        f"level {p['level']} · persona {p['persona'] or '?'}",
        firm_line(p),
        f"- hook {p['hook_id']} · {hook['name']} (signal: {hook['signal']})",
        "- facts:" if p['facts'] else "- facts: none (this email needs no research fact)",
    ]
    lines += [fact_line(n, p['facts'][n]) for n in sorted(p['facts'])]
    lines += [f"- magnet {p['magnet_id']} · {magnet['name']} · what they get: {magnet['what_they_get']}",
              "- Luka's email 1 for this pair, exactly as he wrote it (slots in {{ }}):", '',
              quote(f"Subject: {tpl['subject']}\n\n{tpl['body']}"), '',
              '- slots code filled for this person: '
              + ('; '.join(f'{{{{{k}}}}} = "{v}"' for k, v in p['slots'].items()) or 'none'), '',
              '- the email as it arrives (FINAL; {{first_name}} is filled at send):', '',
              quote(arriving(p)), '']
    return '\n'.join(lines)


def person_block(p: dict) -> str:
    if p.get('pair_email'):
        return pair_block(p)
    hook, magnet = p['hook'], p['magnet']
    lines = [
        f"### {p['record_id']}",
        f"- recipient: {p['name'] or '(unknown)'} · {p['job_title'] or '(title unknown)'} · "
        f"level {p['level']} · persona {p['persona'] or '?'}",
        firm_line(p),
        f"- hook {p['hook_id']} · {hook['name']} (signal: {hook['signal']})",
        f"  - how to write it: {hook['how_to_write']}",
        f"  - criteria: {hook['criteria_text'] or 'none'}",
        "- signal facts:" if p['facts'] else "- signal facts: none (this hook needs no research fact)",
    ]
    lines += [fact_line(n, p['facts'][n]) for n in sorted(p['facts'])]
    lines += [f"- magnet {p['magnet_id']} · {magnet['name']} · what they get: {magnet['what_they_get']}"]
    lines += sheet_lines(p)
    lines += ["- the email as it arrives before any change (subject and frame are fixed):", "",
              quote(arriving(p, p['hook_example'], p['magnet_copy'])), ""]
    return '\n'.join(lines)


def build_prompt(run: RunDir, n: int, total: int, chunk: list[dict], version: str) -> str:
    ids = [p['record_id'] for p in chunk]
    parts = [
        SKILLS_LINE,
        '',
        f'# Sales email 1 · writer · prompt {n} of {total} · run {run.run_id} · config {version}',
        '',
        WRITER_TASK,
        '',
    ]
    finals = [p['record_id'] for p in chunk if p.get('pair_email')]
    if finals:  # a chunk with no pair email is the frame prompt, byte for byte
        parts += [PAIR_TASK, '']
    parts += [
        '## The people',
        '',
    ]
    parts += [person_block(p) for p in chunk]
    parts += [
        f'This prompt has {len(chunk)} people; your people array must have exactly {len(chunk)} '
        f"entries with these record_ids: {', '.join(ids)}.",
        '',
        'Respond with JSON matching this schema exactly (facts_used names the facts your changes use):',
        '```json',
        _SCHEMA.replace('__N__', str(n)),
        '```',
        '',
    ]
    if finals:
        parts += [f"For each FINAL person ({', '.join(finals)}) the entry is only:", '```json', _PAIR_SCHEMA,
                  '```', '']
    parts += [
        f'Write the JSON to: {run.response_path(STAGE, n)}',
        'Write that JSON file and nothing else.',
        '',
    ]
    return '\n'.join(parts)


# ---------------------------------------------------------------- prepare

def email1_path(run: RunDir) -> str:
    """Where verify-ingest writes the verified file (the only per-lead input
    review render takes)."""
    return os.path.join(os.path.dirname(run.root), f'{run.run_id}-email1-verified.json')


def _default_attio():
    return Attio(dry_run=True)


def pin_of(p: dict, batch: str, company_full: str) -> tuple[str, str] | None:
    """The canary's pinned pair, honoured only under an `e2e-` batch label for
    a canary (`canary.is_canary`, F22.12). Anyone else's pin is ignored."""
    m = re.fullmatch(r'(H\d+)x(\d+)', p.get('pin_pair') or '')
    if not m or not batch.startswith(E2E_PREFIX) or not is_canary(p.get('email'), company_full):
        return None
    return m.group(1), m.group(2)


def fill_values(company_short: str, listing_name: str) -> dict:
    """The fill split (F13.11): company and listing name now, first name kept."""
    values = {'company': company_short, 'first_name': KEEP_FIRST}
    if listing_name:
        values['listing_name'] = listing_name
    return values


def example_text(example: str, values: dict) -> str:
    """The hook's Example as the diff base: placeholders filled like the
    Copy where they can be (an unfillable one stays for the writer to fill
    as a fact), paragraph breaks kept."""
    try:
        return clean(oc.fill(example, values))
    except oc.ConfigError:
        return clean(example)


def frame_of(email_1_frame: str, magnet_text: str) -> str:
    """The config frame with `{{magnet}}` filled and `{{hook}}` kept (what
    review tables use to pull the hook text back out of email_1)."""
    return email_1_frame.replace('{{magnet}}', magnet_text)


def prepare(plan_path: str, *, batch: str | None = None, facts=None, config_path: str | None = None,
            label: str | None = None, today: str | None = None, root: str | None = None,
            batch_size: int = DEFAULT_BATCH_SIZE, attio=None) -> dict:
    """Final plan -> a fresh run with one prompt per chunk of up to
    `batch_size` people. Never raises on bad input: the report is written
    with the error and every arrival is accounted for. `attio` (tests) is a
    client with `by_ids`; default `Attio(dry_run=True)`, read once.
    Returns {run, prompts, report_path, report, ledger, error}."""
    started = now_iso()
    batch = _text(batch)
    facts = [facts] if isinstance(facts, str) else list(facts or [])
    label = label or (f'{slug(batch)}-email1' if batch else 'email1')
    lg = new_ledger()
    stage = lg.stage(STAGE)
    run = open_run(label, root=root, resume=False)
    prompts: list[str] = []
    skipped: list[dict] = []
    picked: list[dict] = []
    chunks: list[list[dict]] = []
    error = None
    today_s = ''
    cfg = None
    facts_paths: list[str] = []

    def skip(lid: str, reason: str, detail: str) -> None:
        stage.stop(lid, reason, detail)
        skipped.append({'id': lid, 'reason': reason, 'detail': detail})

    try:
        today_s = parse_date(today or started[:10], 'today').isoformat()
        today_d = date.fromisoformat(today_s)
        plan = load_plan(plan_path)
        facts_paths = [str(x) for x in plan.get('facts_paths') or [] if _text(x)]
        rows = [_pick(x) for x in plan['picks']
                if isinstance(x, dict) and _text(x.get('use_case')) == pairs.MAGNET_USE_CASE]

        problems: list[str] = []
        if not batch:
            problems.append('no --batch: prepare must be told the batch label')
        outside = [f for f in facts if not any(_same_path(f, p) for p in facts_paths)]
        if outside:
            problems.append(f"--facts {outside} not in the final plan's facts_paths")
        try:
            cfg = oc.load(config_path)
        except oc.ConfigError as e:
            problems.append(f'outreach copy {e.code}: {e.detail}')
        docs: list = []
        if not problems:
            try:
                docs = [load_facts(p) for p in facts_paths]
            except (OSError, ValueError) as e:
                problems.append(f'facts unreadable: {e}')
        names = campaign_names(plan)

        seen: set[str] = set()
        live: list[dict] = []
        for n, p in enumerate(rows, start=1):
            rid = p['record_id']
            where = f"row {n} ({p['company_domain'] or p['name'] or 'blank'})"
            lid = rid if rid and rid not in seen else (f'{rid}@row-{n}' if rid else f'row-{n}')
            stage.arrive(lid)
            if not rid:
                skip(lid, 'email1:bad_input', f'{where}: no record_id')
            elif problems:
                skip(lid, 'email1:bad_input', f"{where}: {'; '.join(problems)}")
            elif rid in seen:
                skip(lid, 'email1:duplicate', f'{where}: record_id already listed')
            elif not p['account_id'] or not p['level']:
                skip(lid, 'email1:bad_input', f"{where}: no {'account_id' if not p['account_id'] else 'level'}")
            elif not p['campaign_ids']:
                skip(lid, 'email1:bad_input', f'{where}: empty campaign_ids')
            elif p['campaign_row'] not in names:
                skip(lid, 'email1:bad_input',
                     f"{where}: campaign_row {p['campaign_row']!r} not in the plan's allocation rows")
            else:
                live.append({**p, 'campaign_name': names[p['campaign_row']]})
            if rid:
                seen.add(rid)

        companies: dict = {}
        if live:
            try:
                client = attio if attio is not None else _default_attio()
                companies = client.by_ids('companies', sorted({p['account_id'] for p in live}))
            except Exception as e:  # noqa: BLE001 - no names, no prompts: every arrival is a stop
                for p in live:
                    skip(p['record_id'], 'email1:bad_input',
                         f'company names unreadable: {type(e).__name__}: {e}')
                live = []

        candidates: list[dict] = []
        items: list = []
        chosen: dict = {}
        for p in live:
            rid, where = p['record_id'], p['company_domain'] or p['name']
            company = companies.get(p['account_id'])
            if company is None:
                skip(rid, 'email1:bad_input', f"{where}: no Attio company {p['account_id']}")
                continue
            full = _text(Attio.value(company, 'name'))
            p = {**p, 'company_full': full, 'company_short': short_company_name(full) if full else ''}
            if is_linkedin(p) or _text(p['channel']).lower() not in ('', 'email'):
                skip(rid, 'email1:not_email', f"{where}: channel {p['channel']!r}")
                continue
            if not p['has_email'] and p['needs_contact']:
                skip(rid, 'email1:no_email', f'{where}: no email yet, still needs a contact lookup')
                continue
            values = facts_for_files(facts_paths, account_id=p['account_id'], today=today_s)
            fit = pairs.fit(cfg, p['level'], values, frozenset(p['tried_magnets']), today_d)
            if fit.unknown:
                stage.flag(rid, 'email1:pair_partial',
                           f"{where}: never researched {', '.join(fit.unknown)}: those pairs not offered")
            pin = pin_of(p, batch, full)
            if pin is not None and pin not in fit.options:
                skip(rid, 'email1:no_pair_fits', f"{where}: pinned {pin[0]}x{pin[1]} is not among "
                     f"the person's fitting pairs {list(fit.options)} ({fit.why})")
                continue
            if not fit.options:
                skip(rid, 'email1:no_pair_fits', f"{where}: level {p['level']}: {fit.why}")
                continue
            if pin is not None:
                chosen[rid] = pin
            else:
                items.append(pairs.PairItem(rid, p['account_id'], p['level'], fit.options))
            candidates.append({**p, '_values': values})
        chosen.update(pairs.assign(items))

        for p in candidates:
            rid, values = p['record_id'], p.pop('_values')
            h, m = chosen[rid]
            hook, magnet = cfg.hook(h), cfg.magnet(m)
            _lv, lrows = listing_rows(facts_paths, docs, account_id=p['account_id'], today=today_s)
            hrows = set_rows(docs, account_id=p['account_id'], today=today_s, values=values,
                             names=HIRING_FACT_NAMES, category='hiring_category')
            listing_name = _text(values.get('listing_name')) if values.get('listing_category') in (
                'with_days', 'no_days') else ''
            pe = cfg.pair_email(h, m)
            if pe is not None:
                # Luka's email for this pair: code fills the slots, nothing
                # else changes it; a slot with no value holds the person.
                slots = pair_slot_values(p, values, listing_name)
                needed = pair_slots_needed(pe)
                follow = oc.placeholders(f'{magnet.email_2}\n{magnet.email_3}')
                missing = [x for x in needed if not slots.get(x)]
                if 'listing_name' in follow and not listing_name and 'listing_name' not in missing:
                    missing.append('listing_name')   # email 2/3 (the magnet's) name the listing too
                if missing:
                    skip(rid, 'email1:config_copy',
                         f"slot_missing:{missing[0]}: {h}x{m}'s email needs {{{{{missing[0]}}}}} and "
                         f"{p['company_domain'] or p['name']}'s research has no value for it"
                         + (f" (also {', '.join(missing[1:])})" if len(missing) > 1 else ''))
                    continue
                used = {x: slots[x] for x in needed}
                subject_1 = oc.fill(pe['subject'], used).strip()
                hook_example = pair_body = oc.fill(pe['body'], used)
                magnet_copy = ''
                shown = pair_rows_shown(needed, hook, magnet, lrows, hrows)
            else:
                try:
                    fv = fill_values(p['company_short'], listing_name)
                    subject_1 = oc.fill(hook.subject, fv).strip()
                    magnet_copy = clean(oc.fill(magnet.copy, fv))
                    if not subject_1 or not magnet_copy:
                        raise oc.ConfigError('config:missing_value', 'empty subject or magnet Copy')
                    if not clean(hook.example):
                        raise oc.ConfigError('config:missing_value', f'hook {h} has no Example to start from')
                except oc.ConfigError as e:
                    skip(rid, 'email1:config_copy', f'{h}x{m}: {e.code} {e.detail}')
                    continue
                hook_example = example_text(hook.example, fv)
                shown = signal_rows(hook, magnet, lrows, hrows)
            nums = allowed_numbers(shown)
            nums = sorted(set(nums) | set(re.findall(r'\d+', p['company_short'])), key=lambda s: (len(s), s))
            person = {
                'record_id': rid, 'account_id': p['account_id'], 'name': p['name'],
                'first_name': p['first_name'], 'email': p['email'], 'job_title': p['job_title'],
                'level': p['level'], 'persona': p['persona'], 'domain': p['company_domain'],
                'company_full': p['company_full'], 'company_short': p['company_short'],
                'campaign_id': p['campaign_ids'][0], 'campaign_name': p['campaign_name'],
                'prompt_n': 0, 'hook_id': h, 'magnet_id': m, 'config_version': cfg.version,
                'pair_label': pairs.pair_label(cfg, h, m),
                'pinned': pin_of(p, batch, p['company_full']) is not None,
                'hook': {'name': hook.name, 'signal': hook.signal, 'subject': hook.subject,
                         'how_to_write': hook.how_to_write, 'example': hook.example,
                         'criteria': dict(hook.criteria), 'criteria_text': hook.criteria_text},
                'magnet': {'name': magnet.name, 'what_they_get': magnet.what_they_get},
                'facts': shown, 'allowed_numbers': nums,
                'listing_name': listing_name if hook.signal == 'listing' or 'listing_name' in shown else '',
                'listing_days': _text(values.get('listing_days')) if hook.signal == 'listing' else '',
                'hiring_title': _text(values.get('hiring_title')) if hook.signal == 'hiring' else '',
                'subject_1': subject_1, 'hook_example': hook_example, 'magnet_copy': magnet_copy,
                'email_1_frame': cfg.email_1_frame, 'magnet_line': magnet_copy,
                'frame': frame_of(cfg.email_1_frame, magnet_copy),
                'email_2_template': magnet.email_2, 'email_3_template': magnet.email_3,
                'values': {'listing_name': listing_name} if 'listing_name' in magnet.placeholders else {},
                'status': 'prompted', 'verdict': '', 'hook_line': '', 'changes': [], 'email_1': '',
                'required_fixes': [], 'stop': None,
            }
            if pe is not None:
                person.update({
                    'pair_email': True, 'pair_template': {'subject': pe['subject'], 'body': pe['body']},
                    'slots': used, 'pair_body': pair_body, 'email_1_frame': PAIR_FRAME, 'frame': PAIR_FRAME,
                    'listing_name': listing_name if 'listing_name' in used else person['listing_name'],
                    'hiring_title': used.get('hiring_role') or person['hiring_title'],
                })
            picked.append(person)

        chunks = [picked[i:i + batch_size] for i in range(0, len(picked), batch_size)]
        for n, chunk in enumerate(chunks, start=1):
            for person in chunk:
                person['prompt_n'] = n
            path = run.prompt_path(STAGE, n)
            with open(path, 'w') as f:
                f.write(build_prompt(run, n, len(chunks), chunk, cfg.version))
            prompts.append(path)
            for person in chunk:
                stage.pass_on(person['record_id'])
    except Exception as e:  # the report must survive the failure it describes
        error = f'{type(e).__name__}: {e}'
        chunks, prompts = [], []

    state = {
        'kind': 'email1', 'run_id': run.run_id, 'label': label, 'batch': batch,
        'started': started, 'today': today_s, 'source': plan_path, 'facts_paths': facts_paths,
        'config_path': config_path or '', 'config_version': cfg.version if cfg else '',
        'people': {p['record_id']: p for p in picked} if not error else {},
        'batches': {STAGE: [[p['record_id'] for p in c] for c in chunks]},
        'skipped': skipped,
    }
    run.save(state)
    extra = {'run_id': run.run_id, 'batch': batch, 'today': today_s, 'source': plan_path,
             'config_version': state['config_version'], 'prompts': prompts}
    if error:
        extra['prepare_error'] = error
    report_path, report = write_report(
        tool='research', label=f'{_run_label(run)}-prepare', ledger=lg,
        started=started, ended=now_iso(), applied=None, extra=extra,
        directory=os.path.dirname(run.root),
    )
    return {'run': run, 'prompts': prompts, 'report_path': report_path,
            'report': report, 'ledger': lg, 'error': error}


# ------------------------------------------------------------------ checks
#
# Two kinds, both pure and never short-circuiting:
#  - verbatim_problems: Luka's near-verbatim rule. Stops at ingest (the
#    writer broke the contract); `verify1:fix_failed` at verify-ingest.
#  - check_text: content rules. Whole-text rules (dashes, the full firm
#    name, unfilled variables, the subject, the signal named) hold for every
#    word. Voice rules (never "ai", discovery verbs, AI tells, numbers, asks,
#    greetings, how-long detail for L1/L2) count only words the agents ADDED:
#    a rule fires when the final text has more hits than Luka's sheet text,
#    because his own words are his call (e.g. M92's "our proprietary AI").
#    The old one-fresh-line rules are gone: the 25-word / 2-sentence cap,
#    the end-stop and magnet-echo joins, the same-shape and 80-word flags.

_PARA, _LINE = '\u00b6', '\u21b5'
_BREAKS = (_PARA, _LINE)
_QUOTES = str.maketrans({'\u2019': "'", '\u2018': "'", '\u201c': '"', '\u201d': '"'})
_TOKEN = re.compile(r"[\w']+|[^\w\s]")


def tokens(text) -> list[str]:
    """Words (an apostrophe stays inside its word) and each punctuation mark
    as its own token, curly quotes made straight, plus a ¶ token per
    paragraph break and a ↵ token per single line break, so a moved break is
    a changed token and a listed phrase matches with or without its full
    stop."""
    out: list[str] = []
    text = clean(text).translate(_QUOTES)
    if not text:
        return out
    for n, para in enumerate(re.split(r'\n\s*\n', text)):
        if n:
            out.append(_PARA)
        for k, line in enumerate(para.split('\n')):
            if k:
                out.append(_LINE)
            out += _TOKEN.findall(line)
    return out


def _show(toks: list[str]) -> str:
    return ' '.join(toks) if toks else '(nothing)'


def _mark(hay: list[str], needle: list[str], cov: list[bool]) -> bool:
    """Marks every occurrence of `needle` in `hay`; True when there is one."""
    n, found = len(needle), False
    for i in range(len(hay) - n + 1):
        if hay[i:i + n] == needle:
            found = True
            cov[i:i + n] = [True] * n
    return found


def change_label(c: dict) -> str:
    return f"\"{_text(c.get('from'))}\" -> \"{_text(c.get('to'))}\""


def verbatim_problems(person: dict, hook_text: str, magnet_text: str, changes: list) -> list:
    """[(code, detail)] for Luka's near-verbatim rule: every listed change
    has a reason (facts, grammar or logic) and a why; every listed change is
    in the text (its `from` in the Example or Copy, its `to` in the final
    text); and every word that differs between the sheet text and the final
    text, slot by slot, is covered by a listed change's from (sheet side)
    and to (final side). A paragraph or line break that moved is never
    covered. Coverage is per token over every occurrence of a change's
    words, so a phrase listed once covers each place it was changed."""
    if person.get('pair_email'):
        return pair_problems(person, hook_text, magnet_text, changes)
    out: list[tuple[str, str]] = []
    full = person.get('company_full') or ''
    slots = [('hook', tokens(person.get('hook_example')), tokens(hook_text)),
             ('magnet', tokens(person.get('magnet_copy')), tokens(magnet_text))]
    base_cov = [[False] * len(b) for _n, b, _f in slots]
    final_cov = [[False] * len(f) for _n, _b, f in slots]
    for c in changes:
        reason, why = _text(c.get('reason')).lower(), _text(c.get('why'))
        if reason not in CHANGE_REASONS or not why:
            out.append(('email1:change_no_reason', f"{change_label(c)}: reason {c.get('reason')!r}"
                        + ('' if why else ', no why')))
        frm = tokens(c.get('from'))
        to = tokens(fix_company_names(c.get('to'), [full]) if full else c.get('to'))
        if frm == to:
            out.append(('email1:change_not_made', f'{change_label(c)}: changes nothing'))
            continue
        if frm and not any([_mark(b, frm, cov) for (_n, b, _f), cov in zip(slots, base_cov)]):
            out.append(('email1:change_not_made', f'{change_label(c)}: "from" is not in the Example or Copy'))
        if to and not any([_mark(f, to, cov) for (_n, _b, f), cov in zip(slots, final_cov)]):
            out.append(('email1:change_not_made', f'{change_label(c)}: "to" is not in the final text'))
    for (name, b, f), bcov, fcov in zip(slots, base_cov, final_cov):
        ops = difflib.SequenceMatcher(None, b, f, autojunk=False).get_opcodes()
        for tag, i1, i2, j1, j2 in ops:
            if tag == 'equal':
                continue
            was, now = b[i1:i2], f[j1:j2]
            if any(t in _BREAKS for t in was + now):
                out.append(('email1:change_unlisted', f'{name}: a paragraph or line break changed near '
                            f'"{_show(was)}" -> "{_show(now)}": keep the breaks as the sheet has them'))
            elif not (all(bcov[i1:i2]) and all(fcov[j1:j2])):
                out.append(('email1:change_unlisted',
                            f'{name}: "{_show(was)}" -> "{_show(now)}" is in no listed change'))
    return out


def first_difference(got, want: str) -> str:
    """Where two texts first differ, for a stop's detail."""
    if not isinstance(got, str):
        return f'(a {type(got).__name__}, not text)'
    i = next((k for k, (a, b) in enumerate(zip(got, want)) if a != b), min(len(got), len(want)))
    return f'at character {i + 1}: {got[i:i + 24]!r} where the code has {want[i:i + 24]!r}'


def pair_problems(person: dict, hook_text, magnet_text, changes: list) -> list:
    """A pair email is final: any listed change, or a text that is not the
    code-filled email character for character, is a problem."""
    out: list[tuple[str, str]] = []
    if changes:
        out.append(('email1:change_unlisted', f'pair email is final: {len(changes)} change(s) listed'))
    want = person.get('pair_body') or ''
    if hook_text != want:
        out.append(('email1:change_unlisted', 'pair email is final: the text differs from the code-filled email '
                    + first_difference(hook_text, want)))
    if magnet_text:
        out.append(('email1:change_unlisted', 'pair email is final: it has no magnet slot to fill'))
    return out


def pair_answer(person: dict, row) -> tuple[str, str] | None:
    """The writer's answer for a FINAL person: None = ok. A hold is a hold;
    any returned email text must equal the code-filled text exactly, or the
    person is stopped (never sent)."""
    if not isinstance(row, dict):
        return 'email1:bad_shape', f'entry is {type(row).__name__}, not an object'
    verdict = _text(row.get('verdict')).lower()
    if verdict == 'hold' or row.get('hold'):
        return 'email1:held_by_writer', _text(row.get('hold')) or 'hold, no reason given'
    body, subject = person.get('pair_body') or '', person.get('subject_1') or ''
    for key, want in (('email_1', body), ('body', body), ('hook_text', body),
                      ('subject', subject), ('subject_1', subject), ('magnet_text', '')):
        got = row.get(key)
        if got in (None, ''):
            continue
        if got != want:
            return 'email1:change_unlisted', (f'pair email is final: the returned {key} differs from the '
                                              f'code-filled one {first_difference(got, want)}')
    if row.get('changes'):
        return 'email1:change_unlisted', 'pair email is final: the answer lists changes'
    if verdict != 'ok':
        return 'email1:bad_shape', f"verdict {row.get('verdict')!r}: a FINAL person's answer is ok or hold"
    return None


def stop_of(problems: list) -> tuple[str, str]:
    """One stop for a list of (code, detail): the first code, every detail
    of that code, and the other codes named."""
    code = problems[0][0]
    detail = '; '.join(d for c, d in problems if c == code)
    others = sorted({c for c, _ in problems} - {code})
    return code, detail + (f" (also {', '.join(others)})" if others else '')


# Whole-word ai, a.i. or "artificial intelligence"; 'said', 'aim', 'email'
# and 'Thai' never match.
_SAYS_AI = re.compile(r'(?i)(?<![a-z0-9])(?:a\.i\.?|ai)(?![a-z0-9])|\bartificial\s+intelligence\b')
_DISCOVERY = re.compile(r'(?i)\b(?:saw|read|noticed|came\s+across|stumbled\s+(?:up)?on|stumbled\s+across|'
                        r'checked\s+out|caught\s+my\s+(?:attention|eye))\b')
_ANY_VAR = re.compile(r'\{\{([^{}]*)\}\}')
_FIRST_VARS = ('first_name', 'firstName')
_ASKS = ('would you', 'want me to', 'interested in', 'just say yes', 'let me know', 'can i')
_GREETING = re.compile(r'(?i)^\W*(?:hi|hey|hello|dear|greetings|good\s+(?:morning|afternoon|evening))\b')
_SIGN_OFF = re.compile(r'(?i)\bbest,|\bluka\b')
# L1/L2: a day, week or month count (the light-fact rule, openers.py).
_DAY_COUNT = re.compile(r'(?i)\b\d+\s+(?:days?|weeks?|months?)\b')
# Words a job title shares with every post: the signal is the rest.
_TITLE_GENERIC = frozenset({
    'a', 'an', 'the', 'and', 'or', 'of', 'for', 'to', 'in', 'at', 'with', 'on', 'job', 'role',
    'position', 'opening', 'opportunity', 'hiring', 'now', 'sr', 'jr', 'senior', 'junior', 'i', 'ii',
    'iii', 'full', 'part', 'time', 'fulltime', 'parttime', 'remote', 'hybrid', 'temp', 'temporary',
})


def _count(pattern, text: str) -> int:
    return len(pattern.findall(text or ''))


def _phrase_count(phrase: str, text: str) -> int:
    return f' {_norm(text)} '.count(f' {_norm(phrase)} ')


def _title_words(title: str) -> list[str]:
    return [w for w in _norm(title).split() if w not in _TITLE_GENERIC and not w.isdigit()]


def _names_title(line: str, title: str) -> list[str]:
    """The title's non-generic words the text leaves out (a plural counts)."""
    words = set(_norm(line).split())
    return [w for w in _title_words(title)
            if not ({w, w + 's', w[:-1] if w.endswith('s') else w} & words)]


def _extras(person: dict) -> set[str]:
    """listing_days // 7 and round(listing_days / 7): a writer may say weeks."""
    raw = person.get('listing_days') or ((person.get('facts') or {}).get('listing_days') or {}).get('value')
    try:
        days = int(str(raw).strip())
    except (TypeError, ValueError):
        return set()
    return {str(days // 7), str(round(days / 7))}


def _fix(text: str, full: str) -> str:
    return fix_company_names(text, [full]) if full else text


def check_text(person: dict, hook_text: str, magnet_text: str | None = None) -> tuple[str, str, list, list]:
    """(hook after the company fix, magnet after the company fix, findings
    [(code, detail)], flags [(code, detail)]). Findings are the verifier's
    required fixes and verify-ingest's stops; flags are notes."""
    if person.get('pair_email'):
        # Luka's own words with code-filled slots: no content rule applies and
        # nothing is cleaned or shortened (pair_problems compares exactly).
        return hook_text, ('' if magnet_text is None else magnet_text), [], []
    findings: list[tuple[str, str]] = []
    flags: list[tuple[str, str]] = []
    full, short = person.get('company_full') or '', person.get('company_short') or ''
    raw_hook = clean(hook_text)
    raw_magnet = clean(person.get('magnet_line') if magnet_text is None else magnet_text)
    hook, magnet = _fix(raw_hook, full), _fix(raw_magnet, full)
    if (hook, magnet) != (raw_hook, raw_magnet):
        flags.append(('email1:company_shortened', f'{full!r} -> {short!r}'))
    subject = person.get('subject_1') or ''
    whole = f'{subject}\n{assemble(person, hook, magnet)}'
    final = f'{hook}\n\n{magnet}'
    sheet = f"{clean(person.get('hook_example'))}\n\n{clean(person.get('magnet_copy') or person.get('magnet_line'))}"
    level = (person.get('level') or '').upper()
    signal = (person.get('hook') or {}).get('signal') or 'none'
    listing = person.get('listing_name') or ''

    # every word: hard rules
    if any(d in whole for d in _DASHES):
        findings.append(('email1:em_dash', 'em or en dash present: a grammar fix'))
    if full and has_full_company_name(whole, [full]):
        findings.append(('email1:full_company_name', f'{full!r} still named; write {short!r}'))
    unfilled = sorted({m.group(0) for m in _ANY_VAR.finditer(whole)
                       if m.group(1).strip() not in _FIRST_VARS})
    if unfilled:
        findings.append(('email1:unfilled_variable', ', '.join(unfilled)))
    if not subject.strip():
        findings.append(('email1:subject', 'empty subject'))
    elif listing and names_listing(subject, listing):
        findings.append(('email1:subject', f'the subject names the listing {listing!r}'))
    if signal == 'listing' and not names_listing(hook, listing):
        findings.append(('email1:missing_signal', f'listing {listing!r} not named in the hook'))
    if signal == 'hiring':
        missing = _names_title(hook, person.get('hiring_title') or '')
        if missing or not _title_words(person.get('hiring_title') or ''):
            findings.append(('email1:missing_signal',
                             f"job title {person.get('hiring_title')!r}: {missing or 'no title'} not named"))

    # added words only: voice rules
    if _count(_SAYS_AI, final) > _count(_SAYS_AI, sheet):
        findings.append(('email1:says_ai', 'added "ai" (or a.i., artificial intelligence) to the sheet text'))
    if _count(_DISCOVERY, final) > _count(_DISCOVERY, sheet):
        findings.append(('email1:discovery_verb', 'added a discovery verb (saw, read, noticed, came across...)'))
    tells = [t for t in BANNED_TELLS if _phrase_count(t, final) > _phrase_count(t, sheet)]
    if tells:
        findings.append(('email1:banned_tell', ', '.join(tells)))
    allowed = set(person.get('allowed_numbers') or []) | _extras(person)
    sheet_nums, final_nums = re.findall(r'\d+', sheet), re.findall(r'\d+', final)
    invented = sorted({d for d in final_nums if d not in allowed and final_nums.count(d) > sheet_nums.count(d)})
    if invented:
        findings.append(('email1:invented_number', f'{invented} not in the facts or the sheet text'))
    joins = []
    if final.count('?') > sheet.count('?'):
        joins.append('an added question mark')
    joins += [f'an added ask "{a}"' for a in _ASKS if _phrase_count(a, final) > _phrase_count(a, sheet)]
    if _GREETING.match(hook) and not _GREETING.match(clean(person.get('hook_example'))):
        joins.append('a greeting (the frame has one)')
    if _count(_SIGN_OFF, final) > _count(_SIGN_OFF, sheet):
        joins.append('a sign-off (the frame has one)')
    if not hook:
        joins.append('empty hook text')
    if not magnet:
        joins.append('empty magnet text')
    if joins:
        findings.append(('email1:bad_join', '; '.join(joins)))
    example = clean(person.get('hook_example'))
    if level in LIGHT_LEVELS and signal == 'listing' and any(
            _count(rx, hook) > _count(rx, example) for rx in (_HOW_LONG, _DAY_COUNT)):
        findings.append(('email1:level_detail', f'{level}: added how-long detail (a day or week count, '
                                                'a month) to the hook'))
    return hook, magnet, findings, flags


def check_email1(hook_line: str, person: dict) -> tuple[str, list, list]:
    """(hook after the company fix, findings, flags) with the person's
    current magnet text: the shape the batch report tables call."""
    hook, _magnet, findings, flags = check_text(person, hook_line, None)
    return hook, findings, flags


# ----------------------------------------------------------------- ingest

_SUFFIX_RE = re.compile(r'-(\d+)\.json$')


def read_responses(paths: list[str], key: str = 'prompt_n') -> tuple[dict, list[str]]:
    """prompt_n -> [people list or None (unreadable)] per response file, plus
    file errors. The number comes from the file name (-NN.json), else from
    the JSON's `prompt_n`."""
    by_n: dict[int, list] = {}
    errors: list[str] = []
    for path in dict.fromkeys(os.path.abspath(p) for p in paths):
        m = _SUFFIX_RE.search(os.path.basename(path))
        n = int(m.group(1)) if m else None
        people = None
        try:
            with open(path) as f:
                data = json.load(f)
        except (OSError, json.JSONDecodeError) as e:
            errors.append(f'{os.path.basename(path)}: unreadable ({e})')
        else:
            if isinstance(data, dict) and isinstance(data.get('people'), list):
                people = data['people']
            else:
                errors.append(f'{os.path.basename(path)}: not an object with a "people" list')
            if n is None and isinstance(data, dict) and isinstance(data.get(key), int):
                n = data[key]
        if n is not None:
            by_n.setdefault(n, []).append(people)
    return by_n, errors


def chunk_fate(n: int, chunk: list[str], by_n: dict) -> tuple[str, str] | None:
    """A whole-chunk stop: ('not_in_response', detail) when a response for
    prompt n lists more or fewer people than the prompt, ('bad_shape',
    detail) when its only response file is unreadable; else None."""
    files = by_n.get(n) or []
    for people in files:
        if people is not None and len(people) != len(chunk):
            return 'not_in_response', f'prompt {n} has {len(chunk)} people, the response lists {len(people)}'
    if files and all(people is None for people in files):
        return 'bad_shape', f'the response for prompt {n} is unreadable'
    return None


def changes_error(changes) -> str | None:
    """The `changes` list's shape (its content is verbatim_problems')."""
    if not isinstance(changes, list):
        return 'changes is not a list'
    for i, c in enumerate(changes):
        if not isinstance(c, dict):
            return f'changes[{i}] is {type(c).__name__}, not an object'
        for key in ('from', 'to', 'reason', 'why'):
            if not isinstance(c.get(key, ''), str):
                return f'changes[{i}].{key} is not a string'
    return None


def writer_row_error(row) -> str | None:
    if not isinstance(row, dict):
        return f'entry is {type(row).__name__}, not an object'
    for key in ('hook_text', 'magnet_text'):
        if not isinstance(row.get(key), str) or not row[key].strip():
            return f'{key} missing or not a non-empty string'
    err = changes_error(row.get('changes', []))
    if err:
        return err
    used = row.get('facts_used', [])
    if not isinstance(used, list) or not all(isinstance(x, str) for x in used):
        return 'facts_used is not a list of strings'
    return None


def fixed_changes(changes: list, full: str) -> list[dict]:
    """The change list as stored: the four keys as clean text, reason
    lowercased, the full firm name in a `to` shortened like the text."""
    return [{'from': clean(c.get('from')), 'to': clean(_fix(clean(c.get('to')), full)),
             'reason': _text(c.get('reason')).lower(), 'why': _text(c.get('why'))} for c in changes]


def set_texts(person: dict, hook: str, magnet: str, changes: list) -> None:
    """The person's current slot texts, frame and email 1."""
    person.update({'hook_line': hook, 'magnet_line': magnet, 'changes': changes,
                   'frame': frame_of(person.get('email_1_frame') or '{{hook}} {{magnet}}', magnet),
                   'email_1': assemble(person, hook, magnet)})


def _stopped(person: dict, stage: str, reason: str, detail: str) -> None:
    person['status'] = 'stopped'
    person['stop'] = {'stage': stage, 'reason': reason, 'detail': detail}
    if stage == STAGE:  # stopped at the writer: never sent to the verifier
        person['writer_line'] = ''


def ingest(run, responses: list[str], *, root: str | None = None) -> dict:
    """The writer's response files -> state.json (status written or
    stopped, the final hook and magnet texts, the changes, the assembled
    email 1, the required fixes) and the run report. A near-verbatim break
    stops the person (email1:change_no_reason / change_not_made /
    change_unlisted); a content-rule finding rides to the verifier. Bad responses are ledger stops, never raises; a crash
    lands in the report. Returns {run, written, report_path, report, ledger, error}."""
    started = now_iso()
    if not isinstance(run, RunDir):
        run = find_run(run, root=root)
    state = run.load()
    if state.get('kind') != 'email1':
        raise ValueError(f'{run.run_id} is not an email1 run (no email1 state.json)')

    lg = new_ledger()
    stage = lg.stage(STAGE)
    people: dict = state.get('people', {})
    chunks: list = state.get('batches', {}).get(STAGE, [])
    written: list[str] = []
    extra: dict = {'run_id': run.run_id, 'batch': state.get('batch'), 'today': state.get('today')}
    error = None
    try:
        for s in state.get('skipped', []):
            stage.arrive(s['id'])
            stage.stop(s['id'], s['reason'], s['detail'] + ' (carried from prepare)')
        stage.arrive([rid for c in chunks for rid in c])
        by_id, _bad, _errs = _collect(responses)
        by_n, file_errors = read_responses(responses)

        def stop(rid: str, reason: str, detail: str) -> None:
            stage.stop(rid, reason, detail)
            _stopped(people[rid], STAGE, reason, detail)

        for n, chunk in enumerate(chunks, start=1):
            fate = chunk_fate(n, chunk, by_n)
            if fate:
                for rid in chunk:
                    stop(rid, f'email1:{fate[0]}', fate[1])
                continue
            for rid in chunk:
                person = people[rid]
                rows = by_id.get(rid) or []
                distinct = {json.dumps(r, sort_keys=True) for r in rows}
                if not rows:
                    stop(rid, 'email1:no_response', 'in no response file')
                    continue
                if len(distinct) > 1:
                    stop(rid, 'email1:bad_shape', f'{len(distinct)} conflicting answers')
                    continue
                row = rows[0]
                if person.get('pair_email'):
                    fate = pair_answer(person, row)
                    if fate:
                        stop(rid, *fate)
                        continue
                    body = person['pair_body']
                    set_texts(person, body, '', [])
                    person.update({
                        # writer_line non-empty: verify-prepare's "written" test
                        # (email1_verify._written), so the verifier reads it too.
                        'status': 'written', 'stop': None, 'writer_line': body,
                        'written': {'hook_text': body, 'magnet_text': '', 'changes': []},
                        'facts_used': [], 'required_fixes': [],
                    })
                    stage.pass_on(rid)
                    written.append(rid)
                    continue
                hold = row.get('hold') if isinstance(row, dict) else None
                if hold:
                    stop(rid, 'email1:held_by_writer', _text(hold) or f'hold {hold!r}, no reason given')
                    continue
                err = writer_row_error(row)
                if err:
                    stop(rid, 'email1:bad_shape', err)
                    continue
                hook, magnet, findings, notes = check_text(person, row['hook_text'], row['magnet_text'])
                changes = fixed_changes(row.get('changes', []), person.get('company_full') or '')
                broken = verbatim_problems(person, hook, magnet, changes)
                if broken:
                    stop(rid, *stop_of(broken))
                    continue
                for code, detail in findings + notes:
                    stage.flag(rid, code, detail)
                set_texts(person, hook, magnet, changes)
                person.update({
                    'status': 'written', 'stop': None, 'writer_line': clean(row['hook_text']),
                    'written': {'hook_text': hook, 'magnet_text': magnet, 'changes': changes},
                    'facts_used': row.get('facts_used', []),
                    'required_fixes': [{'code': c, 'detail': d} for c, d in findings],
                })
                stage.pass_on(rid)
                written.append(rid)
        extra.update({'written': len(written), 'file_errors': file_errors,
                      'unknown_record_ids': sorted(set(by_id) - set(people)),
                      'required_fixes': sum(1 for r in written if people[r]['required_fixes'])})
    except Exception as e:  # the report must survive the failure it describes
        error = f'{type(e).__name__}: {e}'
        extra['ingest_error'] = error

    state['ingested_at'] = now_iso()
    run.save(state)
    report_path, report = write_report(
        tool='research', label=f'{_run_label(run)}-ingest', ledger=lg,
        started=started, ended=now_iso(), applied=None, extra=extra,
        directory=os.path.dirname(run.root),
    )
    return {'run': run, 'written': written, 'report_path': report_path, 'report': report,
            'ledger': lg, 'error': error}


# -------------------------------------------------------------------- CLI

def render(result: dict, action: str) -> tuple[str, int]:
    """Printable summary + exit code. Never prints nothing. `prepare` and
    `verify-prepare` print `run <id>` then the prompt paths (0 prompts:
    `0 prompts written`, exit 1)."""
    lines: list[str] = [f"run {result['run'].run_id}"]
    report = result['report']
    if result.get('error'):
        lines.append(f"{action} error: {result['error']}")
    prepare_like = action in ('prepare', 'verify-prepare')
    if prepare_like:
        lines += result['prompts'] or ['0 prompts written: every person stopped (see ledger)']
    elif action == 'ingest':
        lines.append(f"written {len(result.get('written') or [])} (findings go to the verifier "
                     "as required fixes)")
    elif action == 'verify-ingest' and result.get('verified_path'):
        lines.append(f"verified {result['verified_path']}  ({len(result['verified'])} people)")
    lines.append(result['ledger'].render())
    flags: dict[str, list[str]] = {}
    for stg in report.get('stages', []):
        for fl in stg.get('flags', []):
            flags.setdefault(fl['reason'], []).append(fl['id'])
    if flags:
        lines.append('-- flags --')
        lines += [f'  {code}  ({len(ids)})  {", ".join(ids[:5])}' for code, ids in flags.items()]
    if result.get('report_path'):
        lines.append(f"report {result['report_path']}")
    ok = report['balanced'] and not result.get('error')
    if prepare_like:
        ok = ok and bool(result['prompts'])
    return '\n'.join(lines), 0 if ok else 1
