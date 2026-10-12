"""
The sales-opener step (Luka, 2026-10-06): every sales email has ONE
personalized line, the opener, sent as `{{outreach_hook}}`. It is written
fresh per prospect from that firm's listing facts (listings.py -> the R1
facts file, facts.py); the rest of the email is fixed copy.

Model tail, like the hook pipeline's write stage: Python never calls a model
or the network. Three steps:

    python3 -m tools.research openers prepare --facts FACTS.json --people FILE --label L
        one run dir (state.py), one prompt per batch of up to 10 people at
        prompts/openers-NN.md, each naming its response path
        responses/openers-NN.json. A Claude Code subagent writes that file.
    python3 -m tools.research openers ingest RESPONSES... --run RUN_ID
        validates each opener, writes runs/<run_id>-openers.json (passed rows
        only) and the run report. A row the writer held ("hold": "<reason>")
        stops openers:held_by_writer, so it is never stamped.
    python3 -m tools.research openers stamp --run RUN_ID [--apply]
        outreach_hook = the opener exactly as written, hook_status = draft.
        Dry by default; Attio is only touched under --apply.

People file: the planner's plan JSON ({"picks": [...]}) or a CSV with
record_id, account_id, first_name, job_title, persona, company_domain,
campaign. Only an account whose live listing_category is with_days or
no_days is prompted; none or no facts -> openers:no_listing (the person goes
to content). Held picks (`hold`) and picks in another lane stop too, so a
sales opener never overwrites a podcast or mentorship hook. So do LinkedIn
picks (`openers:not_email`: their copy uses only `outreach_hook`, the hook
pipeline's) and email picks with no address that still need a contact
lookup (`openers:no_email`). `stamp` re-checks the channel and never writes
`outreach_hook` for a LinkedIn pick (`stamp:not_email`).

Ledger (stage `openers`, one row per person): passed = the person has an
opener that cleared every check. Prepare-time stops are carried into the
ingest report with their original code, so that report is the batch's full
account.
"""
from __future__ import annotations

import csv
import io
import json
import os
import re

from ..ingest.report import now_iso, write_report
from .facts import ACCOUNT_FACT_NAMES, _alive, facts_for_files, load_facts, parse_date
from .reasons import ledger as new_ledger
from .state import RunDir, find_run, open_run, slug
from .write import SKILLS_INSTRUCTION

STAGE = 'openers'
STAMP_STAGE = 'stamp'
PROMPTED = ('with_days', 'no_days')
DEFAULT_BATCH_SIZE = 10
MAX_WORDS = 45
MAX_SENTENCES = 2

SECTION_POINTER = (
    'Then follow the outreach-hooks section "The opener variable: one '
    'personalized line per email", Sales (listing campaigns).'
)
# outreach-hooks, sales bullets: human-copy rule 10 for the opener (a plain
# fact, never a question: the body asks the email's one question, Luka
# 2026-10-06), and "pick the one" (outreach-copy-voice: no data recital).
RULE_NO_DIAGNOSIS = ('State the fact; never diagnose why it happened, and never ask a question '
                     '(the email asks its one question at the end).')
RULE_PICK_ONE = ('Pick the one fact that makes the strongest plain observation for this '
                 'firm; do not recite every fact.')


# ------------------------------------------------------------------ input

def _text(v) -> str:
    return v.strip() if isinstance(v, str) else ''


def _domain(v) -> str:
    d = re.sub(r'^https?://', '', _text(v).lower())
    return re.sub(r'^www\.', '', d).split('/')[0]


def _person(item: dict) -> dict:
    """One plan pick or CSV row -> the fields this step uses."""
    campaigns = item.get('campaign_ids')
    if not isinstance(campaigns, list):
        campaigns = [item.get('campaign')] if _text(item.get('campaign')) else []
    first = _text(item.get('first_name')) or (_text(item.get('name')).split(' ')[0]
                                              if _text(item.get('name')) else '')
    return {
        'record_id': _text(item.get('record_id')),
        'account_id': _text(item.get('account_id')),
        'first_name': first,
        'job_title': _text(item.get('job_title')),
        'persona': _text(item.get('persona')),
        'level': _text(item.get('level')),
        'company_domain': _domain(item.get('company_domain') or item.get('domain')),
        'use_case': _text(item.get('use_case')),
        'campaign_ids': [_text(c) for c in campaigns if _text(c)],
        'lane': _text(item.get('lane')).lower(),
        # `hold` only: the planner's `queued: true` means the person IS in the
        # Campaign queue (run.py), exactly who needs an opener.
        'held': bool(item.get('hold')),
        # The plan's channel ('Email' / 'LinkedIn'), and whether the pick has
        # an address yet. A row that carries none of these (the CSV shape)
        # reads as an email pick that needs no lookup.
        'channel': _text(item.get('channel')),
        'has_email': bool(_text(item.get('email'))),
        'needs_contact': _yes(item.get('needs_contact')),
    }


def _yes(v) -> bool:
    return v is True or _text(v).lower() in ('true', '1', 'yes')


def is_linkedin(person: dict) -> bool:
    return _text(person.get('channel')).lower() == 'linkedin'


def load_people(path: str) -> list[dict]:
    """Plan JSON ({"picks": [...]}, or a bare list) or CSV -> person rows.
    Raises ValueError on a file that is neither."""
    with open(path, newline='') as f:
        text = f.read()
    if text.lstrip()[:1] in ('[', '{'):
        try:
            data = json.loads(text)
        except json.JSONDecodeError as e:
            raise ValueError(f'{path}: not JSON ({e})') from None
        if isinstance(data, dict):
            data = data.get('picks')
        if not isinstance(data, list):
            raise ValueError(f'{path}: expected a "picks" list or a JSON list')
        return [_person(x if isinstance(x, dict) else {}) for x in data]
    rows = list(csv.DictReader(io.StringIO(text)))
    if rows and 'record_id' not in rows[0]:
        raise ValueError(f'{path}: CSV has no record_id column')
    return [_person(r) for r in rows]


def load_copy(path: str | None) -> dict[str, str]:
    if not path:
        return {}
    with open(path) as f:
        data = json.load(f)
    if not isinstance(data, dict) or not all(isinstance(v, str) for v in data.values()):
        raise ValueError(f'{path}: --copy must be a JSON object of name -> body text')
    return data


def body_for(person: dict, copy: dict[str, str]) -> str:
    """use_case first, then each campaign id, in order."""
    for key in [person['use_case'], *person['campaign_ids']]:
        if key and key in copy:
            return copy[key]
    return ''


def listing_rows(paths: list[str], docs: list[list[dict]], *, account_id: str,
                 today: str) -> tuple[dict[str, str], dict[str, dict]]:
    """The account's live listing set (facts.facts_for_files decides which
    values win, expiry included) plus, for each chosen value, the fact row it
    came from so the prompt can carry its evidence and source_url."""
    values = facts_for_files(paths, account_id=account_id, today=today)
    values = {k: v for k, v in values.items() if k in ACCOUNT_FACT_NAMES}
    day = parse_date(today, 'today').isoformat()
    live = [f for facts in docs for f in facts
            if f.get('account_id') == account_id and f.get('scope') == 'account'
            and f['name'] in ACCOUNT_FACT_NAMES and _alive(f, day)]
    cats = [f for f in live if f['name'] == 'listing_category'
            and f['value'] == values.get('listing_category')]
    found = max((f['found_at'] for f in cats), default=None)
    rows: dict[str, dict] = {}
    for name, value in values.items():
        match = [f for f in live if f['name'] == name and f['value'] == value
                 and f['found_at'] == found]
        if match:
            rows[name] = match[-1]
    return values, rows


def allowed_numbers(rows: dict[str, dict]) -> list[str]:
    """Every digit run in every fact value and evidence for the account
    (street numbers, '2-bed', days, a price in the evidence). URLs are left
    out: their ids are not facts."""
    found: set[str] = set()
    for fact in rows.values():
        for field in ('value', 'evidence'):
            text = re.sub(r'https?://\S+', ' ', fact.get(field) or '')  # URL ids inside evidence are not facts
            found.update(re.findall(r'\d+', text))
    return sorted(found, key=lambda s: (len(s), s))


# ----------------------------------------------------------------- prompt

_SCHEMA = ('{"batch": __BATCH__, "people": [{"record_id": "", "opener": "", '
           '"facts_used": ["listing_name", "listing_days"], "evidence": "fact · url", '
           '"hold": ""}]}')

_TASK = """Write ONE opener per person below: the single personalized line of a sales email.

- One or two sentences, written fresh for this prospect from the facts. Never a fill-in-the-blank sentence.
- Name exactly one listing, the listing_name given (the body that follows says "that listing").
- Use only the facts below. No invented numbers: every number you write must appear in that person's facts. Never round, never guess a day count.
- No em dashes or en dashes.
- If you name the firm at all, use the name people say ("Atrium"), never its full name ("Atrium Management Company"). Luka, 2026-10-12: never the entire company name in any email.
- Never explain their business to them: state the fact, never diagnose why it happened.
- Never a question: no question mark anywhere. The body asks the email's one question at the end.
- Pick the one fact that makes the strongest plain observation for this firm; do not recite every fact.
- Leasing managers and leasing agents (level L2 or L1): only say the listing is up, with the listing as the subject of the sentence ("829 Blue Hill Ln is up for rent over in Atlanta."). No how long it has been up, no day count, no price cuts, no vacancy count: to them it reads like a dig at their team. Owners and heads of leasing (L4, L3) may say how long it has been up or mention price cuts.
- A day count is true on the research date and grows every day after. Prefer the listed month ("listed since mid July") when the facts give the date, or give the count as is; never add days.
- Never narrate how you found it (no saw / read / noticed / came across / caught / stumbled on / checked out).
- Vary the sentence shape across the batch: no two openers start with the same three words.
- Keep the case you would type it in: the opener is its own paragraph, sent exactly as written.
- Hold instead of writing when this person must get no email: set "hold" to the reason and leave "opener" empty. Use hold when the person left the firm or is deceased, the listing is gone, not theirs, commercial or up 70+ days, or the firm is outside the ICP. Otherwise leave "hold" empty."""


def _fact_line(name: str, fact: dict) -> str:
    url = fact.get('source_url') or '(derived, no url)'
    return f"  - {name}: {fact['value']} · evidence: {fact.get('evidence') or '(none)'} · source: {url}"


def _person_block(p: dict) -> str:
    lines = [
        f"### {p['record_id']}",
        f"- first name: {p['first_name'] or '(unknown)'}",
        f"- job title: {p['job_title'] or '(unknown)'}",
        f"- persona / level: {p['persona'] or '?'} / {p['level'] or '?'}",
        f"- firm domain: {p['company_domain'] or '(unknown)'}",
        "- facts:",
    ]
    lines += [_fact_line(n, p['facts'][n]) for n in ACCOUNT_FACT_NAMES if n in p['facts']]
    if p.get('body'):
        lines += ["- the fixed email body that follows your opener:", "", "  > "
                  + p['body'].replace('\n', '\n  > ')]
    lines.append("")
    return "\n".join(lines)


def build_prompt(run: RunDir, n: int, total: int, batch: list[dict]) -> str:
    ids = [p['record_id'] for p in batch]
    parts = [
        SKILLS_INSTRUCTION,
        SECTION_POINTER,
        "",
        f"# Sales openers · batch {n} of {total} · run {run.run_id}",
        "",
        _TASK,
        "",
        f"For this batch: {RULE_NO_DIAGNOSIS} {RULE_PICK_ONE}",
        "",
        "## The people",
        "",
    ]
    parts += [_person_block(p) for p in batch]
    parts += [
        f"This batch has {len(batch)} people; your people array must have exactly "
        f"{len(batch)} entries with these record_ids: {', '.join(ids)}.",
        "",
        "Respond with JSON matching this schema exactly (facts_used names the facts the "
        "opener uses; evidence is the fact and its source url):",
        "```json",
        _SCHEMA.replace('__BATCH__', str(n)),
        "```",
        "",
        f"Write the JSON to: {run.response_path(STAGE, n)}",
        "Write that JSON file and nothing else.",
        "",
    ]
    return "\n".join(parts)


# ---------------------------------------------------------------- prepare

def _run_label(run: RunDir) -> str:
    return run.run_id[11:] if len(run.run_id) > 11 else run.run_id


def openers_path(run: RunDir) -> str:
    return os.path.join(os.path.dirname(run.root), f'{run.run_id}-openers.json')


def prepare(facts_paths, people, label: str | None = None, today: str | None = None, *,
            copy_path: str | None = None, root: str | None = None,
            batch_size: int = DEFAULT_BATCH_SIZE) -> dict:
    """Facts file(s) + people file (or parsed rows) -> a fresh run with one
    prompt per batch. No network. A bad input file never raises: the report
    is written with the error and the result says so.
    Returns {run, prompts, report_path, report, ledger, error}."""
    started = now_iso()
    if isinstance(facts_paths, str):
        facts_paths = [facts_paths]
    source = people if isinstance(people, str) else '(in-memory rows)'
    label = label or (slug(os.path.splitext(os.path.basename(people))[0])
                      if isinstance(people, str) else 'openers')

    lg = new_ledger()
    stage = lg.stage(STAGE)
    run = open_run(label, root=root, resume=False)
    prompts: list[str] = []
    skipped: list[dict] = []
    picked: list[dict] = []
    error = None
    today_s = ''

    def skip(lid: str, reason: str, detail: str) -> None:
        stage.stop(lid, reason, detail)
        skipped.append({'id': lid, 'reason': reason, 'detail': detail})

    try:
        today_s = parse_date(today or started[:10], 'today').isoformat()
        rows = load_people(people) if isinstance(people, str) else [_person(r) for r in people]
        docs = [load_facts(p) for p in facts_paths]
        copy = load_copy(copy_path)

        seen: set[str] = set()
        for n, p in enumerate(rows, start=1):
            rid = p['record_id']
            where = f"row {n} ({p['company_domain'] or p['first_name'] or 'blank'})"
            if not rid:
                lid = f'row-{n}'
                stage.arrive(lid)
                skip(lid, 'openers:bad_input', f'{where}: no record_id')
                continue
            if rid in seen:
                lid = f'{rid}@row-{n}'
                stage.arrive(lid)
                skip(lid, 'openers:duplicate', f'{where}: record_id already listed')
                continue
            seen.add(rid)
            stage.arrive(rid)
            if not p['account_id']:
                skip(rid, 'openers:bad_input', f'{where}: no account_id')
                continue
            if p['held']:
                skip(rid, 'openers:held', f'{where}: pick is held')
                continue
            if p['lane'] and p['lane'] != 'sales':
                skip(rid, 'openers:not_sales', f"{where}: lane {p['lane']}")
                continue
            # 10-09: 22 of 194 openers went to LinkedIn picks and 22 to email
            # picks with no address; neither can ever send one.
            if is_linkedin(p):
                skip(rid, 'openers:not_email',
                     f'{where}: LinkedIn pick, its copy uses only the hook')
                continue
            if not p['has_email'] and p['needs_contact']:
                skip(rid, 'openers:no_email', f'{where}: no email yet, still needs a contact lookup')
                continue
            values, fact_rows = listing_rows(facts_paths, docs, account_id=p['account_id'],
                                             today=today_s)
            cat = values.get('listing_category')
            if cat not in PROMPTED or 'listing_name' not in fact_rows:
                skip(rid, 'openers:no_listing',
                     f"{where}: listing_category {cat or 'missing or expired'}")
                continue
            p = {**p, 'category': cat, 'listing_name': values['listing_name'],
                 'facts': fact_rows, 'allowed_numbers': allowed_numbers(fact_rows),
                 'body': body_for(p, copy)}
            if copy and not p['body']:
                stage.flag(rid, 'openers:no_copy', f'{where}: no --copy body for '
                           f"{[p['use_case'], *p['campaign_ids']]}")
            picked.append(p)

        batches = [picked[i:i + batch_size] for i in range(0, len(picked), batch_size)]
        for n, batch in enumerate(batches, start=1):
            path = run.prompt_path(STAGE, n)
            with open(path, 'w') as f:
                f.write(build_prompt(run, n, len(batches), batch))
            prompts.append(path)
            for p in batch:
                stage.pass_on(p['record_id'])
    except Exception as e:  # the report must survive the failure it describes
        error = f'{type(e).__name__}: {e}'
        batches = []

    state = {
        'kind': 'openers', 'run_id': run.run_id, 'label': label, 'started': started,
        'today': today_s, 'source': source, 'facts_paths': list(facts_paths),
        'copy': copy_path or '',
        'people': {p['record_id']: p for p in picked} if not error else {},
        'batches': {STAGE: [[p['record_id'] for p in b] for b in batches]},
        'skipped': skipped,
    }
    run.save(state)
    extra = {'run_id': run.run_id, 'today': today_s, 'source': source, 'prompts': prompts}
    if error:
        extra['prepare_error'] = error
    report_path, report = write_report(
        tool='research', label=f'{_run_label(run)}-openers-prepare', ledger=lg,
        started=started, ended=now_iso(), applied=None, extra=extra,
        directory=os.path.dirname(run.root),
    )
    return {'run': run, 'prompts': prompts, 'report_path': report_path,
            'report': report, 'ledger': lg, 'error': error}


# ------------------------------------------------------------------ checks

_DASHES = ('—', '–')
_ABBREV = {'st', 'ave', 'rd', 'dr', 'blvd', 'ln', 'ct', 'pl', 'apt', 'no', 'mr', 'mrs',
           'ms', 'hwy', 'pkwy', 'cir', 'ter', 'n', 's', 'e', 'w', 'jr', 'sr', 'mt', 'ft'}
_DIRECTIONS = {'n', 's', 'e', 'w', 'ne', 'nw', 'se', 'sw', 'north', 'south', 'east', 'west'}
_GENERIC = {'apartments', 'apartment', 'apts', 'homes', 'townhomes', 'community',
            'residences', 'the'}
# human-copy: "Banned discovery verbs in openers: saw, read, noticed, came
# across, caught, stumbled on, checked out, 'caught my attention/eye'".
_DISCOVERY_START = re.compile(
    r"^\W*(?:(?:i|we)\s+)?(?:just\s+|recently\s+)?"
    r"(?:saw|read|noticed|came\s+across|caught|stumbled(?:\s+(?:up)?on|\s+across)?"
    r"|checked\s+out)\b",
    re.IGNORECASE)
_CAUGHT_MY = re.compile(r'\bcaught\s+my\s+(?:attention|eye)\b', re.IGNORECASE)


def _norm(text: str) -> str:
    return ' '.join(re.sub(r'[^a-z0-9]+', ' ', (text or '').lower()).split())


def sentences(text: str) -> int:
    """Sentence count. A '.' after a street abbreviation (St., Ave.) or a
    single initial does not end a sentence; casual lowercase starts count."""
    count, start = 0, 0
    for m in re.finditer(r'[.!?]+(?=\s|$)', text):
        piece = text[start:m.start()]
        last = re.findall(r'[A-Za-z]+$', piece)
        if m.group() == '.' and last and last[0].lower() in _ABBREV and m.end() < len(text):
            continue
        if piece.strip():
            count += 1
        start = m.end()
    if text[start:].strip():
        count += 1
    return count


def names_listing(opener: str, listing_name: str) -> bool:
    """The full listing name, or for an address the street number followed
    (within two words) by the first non-direction street word, or for a
    community/unit the community name without its generic suffix."""
    o, name = _norm(opener), _norm(listing_name)
    if not name:
        return False
    if f' {name} ' in f' {o} ':
        return True
    toks, otoks = name.split(), o.split()
    if toks[0].isdigit() and len(toks) > 1:
        street = next((t for t in toks[1:] if t not in _DIRECTIONS), toks[1])
        for i, t in enumerate(otoks):
            if t == toks[0] and street in otoks[i + 1:i + 3]:
                return True
        return False
    community = re.split(r'\bat\b', name)[-1].strip() if ' at ' in f' {name} ' else name
    core = ' '.join(t for t in community.split() if t not in _GENERIC)
    return bool(core) and f' {core} ' in f' {o} '


# Leasing managers and agents get the light fact only (Luka, 2026-10-06): no
# day count, price cut or vacancy count, and no "since <month>" either.
LIGHT_LEVELS = ('L1', 'L2')
_HOW_LONG = re.compile(r'\bsince\b|\bdays?\b|\bweeks?\b|\bmonths?\b|\bprice (?:cut|drop)s?\b|'
                       r'\b(?:january|february|march|april|may|june|july|august|september|'
                       r'october|november|december)\b', re.IGNORECASE)


def check_opener(opener: str, person: dict) -> list[tuple[str, str]]:
    """Every failed check as (code, detail), in stop order. Pure."""
    out: list[tuple[str, str]] = []
    if any(d in opener for d in _DASHES):
        out.append(('openers:em_dash', 'em or en dash present'))
    words, sents = len(opener.split()), sentences(opener)
    if words > MAX_WORDS or sents > MAX_SENTENCES:
        out.append(('openers:too_long', f'{words} words, {sents} sentences'))
    if _DISCOVERY_START.match(opener) or _CAUGHT_MY.search(opener):
        out.append(('openers:discovery_verb', opener[:40]))
    if not names_listing(opener, person.get('listing_name', '')):
        out.append(('openers:missing_listing', f"listing {person.get('listing_name')!r} not named"))
    allowed = set(person.get('allowed_numbers') or [])
    invented = [d for d in re.findall(r'\d+', opener) if d not in allowed]
    if invented:
        out.append(('openers:invented_number', f'{sorted(set(invented))} not in the facts'))
    if '?' in opener:
        out.append(('openers:question', 'the body asks the one question, never the opener'))
    if (person.get('level') or '').upper() in LIGHT_LEVELS:
        name_digits = set(re.findall(r'\d+', person.get('listing_name') or ''))
        extra = sorted({d for d in re.findall(r'\d+', opener) if d not in name_digits})
        if extra or _HOW_LONG.search(opener):
            out.append(('openers:level_detail',
                        f"{person.get('level')} opener says how long or a count: "
                        f"{extra or _HOW_LONG.search(opener).group(0)}"))
    return out


def shape_key(opener: str) -> str:
    return ' '.join(_norm(opener).split()[:3])


# ----------------------------------------------------------------- ingest

_SUFFIX_RE = re.compile(r'-(\d+)\.json$')


def _row_error(row) -> str | None:
    if not isinstance(row, dict):
        return f'entry is {type(row).__name__}, not an object'
    if not isinstance(row.get('opener'), str) or not row['opener'].strip():
        return 'opener missing or not a non-empty string'
    used = row.get('facts_used', [])
    if not isinstance(used, list) or not all(isinstance(x, str) for x in used):
        return 'facts_used is not a list of strings'
    if not isinstance(row.get('evidence', ''), str):
        return 'evidence is not a string'
    return None


def _collect(paths: list[str]) -> tuple[dict, dict, list[str]]:
    """-> (record_id -> [rows], bad batch n -> error, file errors)."""
    by_id: dict[str, list] = {}
    bad: dict[int, str] = {}
    errors: list[str] = []
    for path in dict.fromkeys(os.path.abspath(p) for p in paths):
        m = _SUFFIX_RE.search(os.path.basename(path))
        n = int(m.group(1)) if m else None
        try:
            with open(path) as f:
                data = json.load(f)
        except (OSError, json.JSONDecodeError) as e:
            err = f'{os.path.basename(path)}: unreadable ({e})'
        else:
            if isinstance(data, dict) and isinstance(data.get('people'), list):
                for row in data['people']:
                    rid = _text(row.get('record_id')) if isinstance(row, dict) else ''
                    if rid:
                        by_id.setdefault(rid, []).append(row)
                continue
            err = f'{os.path.basename(path)}: not an object with a "people" list'
            if isinstance(data, dict) and isinstance(data.get('batch'), int):
                n = data['batch']
        errors.append(err)
        if n is not None:
            bad[n] = err
    return by_id, bad, errors


def ingest(run, responses: list[str], *, root: str | None = None) -> dict:
    """Response files -> runs/<run_id>-openers.json + run report. Bad
    responses are ledger stops, never raises; a crash lands in the report.
    Returns {run, openers_path, openers, report_path, report, ledger, error}."""
    started = now_iso()
    if not isinstance(run, RunDir):
        run = find_run(run, root=root)
    state = run.load()
    if state.get('kind') != 'openers':
        raise ValueError(f'{run.run_id} is not an openers run (no openers state.json)')

    lg = new_ledger()
    stage = lg.stage(STAGE)
    people: dict = state.get('people', {})
    batches: list = state.get('batches', {}).get(STAGE, [])
    batch_of = {rid: n for n, b in enumerate(batches, start=1) for rid in b}
    passed: list[dict] = []
    extra: dict = {'run_id': run.run_id, 'today': state.get('today')}
    error = out_path = None
    try:
        for s in state.get('skipped', []):
            stage.arrive(s['id'])
            stage.stop(s['id'], s['reason'], s['detail'] + ' (carried from prepare)')
        stage.arrive([rid for b in batches for rid in b])
        by_id, bad, file_errors = _collect(responses)

        for n, batch in enumerate(batches, start=1):
            batch_passed: list[dict] = []
            for rid in batch:
                rows = by_id.get(rid) or []
                distinct = {json.dumps(r, sort_keys=True) for r in rows}
                if not rows:
                    if batch_of[rid] in bad:
                        stage.stop(rid, 'openers:bad_shape', bad[batch_of[rid]])
                    else:
                        stage.stop(rid, 'openers:no_response', 'in no response file')
                    continue
                if len(distinct) > 1:
                    stage.stop(rid, 'openers:bad_shape', f'{len(distinct)} conflicting answers')
                    continue
                hold = rows[0].get('hold') if isinstance(rows[0], dict) else None
                if hold:  # the writer says no email: stop before any check or stamp
                    stage.stop(rid, 'openers:held_by_writer',
                               _text(hold) or f'hold {hold!r}, no reason given')
                    continue
                err = _row_error(rows[0])
                if err:
                    stage.stop(rid, 'openers:bad_shape', err)
                    continue
                opener = rows[0]['opener'].strip()
                fails = check_opener(opener, people[rid])
                if fails:
                    stage.stop(rid, fails[0][0], '; '.join(f'{c}: {d}' for c, d in fails))
                    continue
                stage.pass_on(rid)
                batch_passed.append({
                    'record_id': rid, 'account_id': people[rid]['account_id'],
                    'opener': opener, 'evidence': rows[0].get('evidence', ''),
                    'facts_used': rows[0].get('facts_used', []),
                })
            keys: dict[str, list[str]] = {}
            for row in batch_passed:
                keys.setdefault(shape_key(row['opener']), []).append(row['record_id'])
            for key, ids in keys.items():
                if len(ids) > 1:
                    for rid in ids:
                        stage.flag(rid, 'openers:same_shape', f'"{key}" shared by {len(ids)}')
            passed += batch_passed

        out_path = openers_path(run)
        tmp = f'{out_path}.tmp'
        with open(tmp, 'w') as f:
            f.write(json.dumps(passed, indent=1))
            f.write('\n')
        os.replace(tmp, out_path)
        extra.update({'openers_path': out_path, 'openers_written': len(passed),
                      'file_errors': file_errors,
                      'unknown_record_ids': sorted(set(by_id) - set(batch_of))})
    except Exception as e:  # the report must survive the failure it describes
        error = f'{type(e).__name__}: {e}'
        extra['ingest_error'] = error

    state['ingested_at'] = now_iso()
    run.save(state)
    report_path, report = write_report(
        tool='research', label=f'{_run_label(run)}-openers-ingest', ledger=lg,
        started=started, ended=now_iso(), applied=None, extra=extra,
        directory=os.path.dirname(run.root),
    )
    return {'run': run, 'openers_path': out_path, 'openers': passed,
            'report_path': report_path, 'report': report, 'ledger': lg, 'error': error}


# ------------------------------------------------------------------ stamp

def stamp_values(row: dict) -> dict:
    """The opener exactly as written (never stamp.lowercase_first: a sales
    opener is its own paragraph) and the approval switch Luka uses."""
    return {'outreach_hook': row.get('opener', ''), 'hook_status': 'draft'}


def linkedin_ids(state: dict) -> set[str]:
    """Record ids on a LinkedIn pick: the channel each person carried into
    prepare, plus the plan file the run was prepared from (a run prepared
    before prepare kept the channel carries none in its state)."""
    ids = {rid for rid, p in (state.get('people') or {}).items() if is_linkedin(p)}
    source = state.get('source')
    if isinstance(source, str) and os.path.isfile(source):
        try:
            ids |= {p['record_id'] for p in load_people(source) if is_linkedin(p)}
        except (OSError, ValueError):
            pass  # the run's own state above still applies
    return ids


def stamp(run, *, apply: bool = False, attio=None, root: str | None = None) -> dict:
    """runs/<run_id>-openers.json -> Attio person records. Dry by default:
    no client is built and no call is made; the report lists what would be
    written. Under apply, `attio` (an ingest.attio.Attio with dry_run False)
    is built here unless one is passed in.
    Returns {run, writes, report_path, report, ledger, error}."""
    started = now_iso()
    if not isinstance(run, RunDir):
        run = find_run(run, root=root)
    lg = new_ledger()
    stage = lg.stage(STAMP_STAGE)
    writes: list[dict] = []
    error = None
    try:
        with open(openers_path(run)) as f:
            rows = json.load(f)
        if not isinstance(rows, list):
            raise ValueError(f'{openers_path(run)}: expected a list')
        linkedin = linkedin_ids(run.load())
        if apply and attio is None:
            from ..ingest.attio import Attio
            attio = Attio(dry_run=False)
        for n, row in enumerate(rows, start=1):
            rid = _text(row.get('record_id')) if isinstance(row, dict) else ''
            lid = rid or f'row-{n}'
            stage.arrive(lid)
            if not rid:
                stage.stop(lid, 'stamp:no_person_record')
                continue
            if rid in linkedin:  # safety net behind prepare's openers:not_email
                stage.stop(rid, 'stamp:not_email',
                           'LinkedIn pick: outreach_hook is its LinkedIn message')
                continue
            values = stamp_values(row)
            if not values['outreach_hook'].strip():
                stage.stop(rid, 'stamp:hook_missing')
                continue
            if apply:
                try:
                    result = attio.merge('people', rid, values)
                except Exception as e:  # AttioError or anything the client raises
                    stage.stop(rid, 'stamp:write_failed', str(e))
                    continue
                if result is None:
                    stage.stop(rid, 'stamp:write_failed', 'attio.merge returned None')
                    continue
            else:
                stage.flag(rid, 'stamp:dry_run')
            stage.pass_on(rid)
            writes.append({'record_id': rid, **values})
    except Exception as e:
        error = f'{type(e).__name__}: {e}'

    extra = {'run_id': run.run_id, 'writes': writes}
    if error:
        extra['stamp_error'] = error
    report_path, report = write_report(
        tool='research', label=f'{_run_label(run)}-openers-stamp', ledger=lg,
        started=started, ended=now_iso(), applied=apply, extra=extra,
        directory=os.path.dirname(run.root),
    )
    return {'run': run, 'writes': writes, 'report_path': report_path, 'report': report,
            'ledger': lg, 'error': error}


# -------------------------------------------------------------------- CLI

def render(result: dict, action: str, *, apply: bool = False) -> tuple[str, int]:
    """Printable summary + exit code. Never prints nothing."""
    lines: list[str] = [f"run {result['run'].run_id}"]
    report = result['report']
    if result.get('error'):
        lines.append(f"{action} error: {result['error']}")
    if action == 'prepare':
        lines += result['prompts'] or ['0 prompts written: every person stopped (see ledger)']
    elif action == 'ingest' and result.get('openers_path'):
        lines.append(f"openers {result['openers_path']}  ({len(result['openers'])} passed)")
    elif action == 'stamp':
        if not apply:
            lines.append(f"DRY RUN: {len(result['writes'])} Attio writes suppressed")
        for w in result['writes']:
            lines.append(f"  {w['record_id']}  hook_status={w['hook_status']}  "
                         f"outreach_hook={w['outreach_hook']!r}")
    lines.append(result['ledger'].render())
    flags: dict[str, list[str]] = {}
    for stg in report.get('stages', []):
        for fl in stg.get('flags', []):
            flags.setdefault(fl['reason'], []).append(fl['id'])
    if flags:
        lines.append('-- flags (still passed) --')
        lines += [f'  {code}  ({len(ids)})  {", ".join(ids[:5])}' for code, ids in flags.items()]
    if result.get('report_path'):
        lines.append(f"report {result['report_path']}")
    ok = report['balanced'] and not result.get('error')
    if action == 'prepare':
        ok = ok and bool(result['prompts'])
    return '\n'.join(lines), 0 if ok else 1
