"""
Node 1 (context/process/05-personalize.md): picks arrive from the decision
layer with lane and slice; anyone in another lane or with an approved hook
already is dropped before a single Exa search is spent on them.

Three input shapes, one output: a list of `state.Person`. `enrich_from_attio`
is read-only — it only ever resolves and reads, never writes a field back to
Attio — and `attio=None` is a legitimate, fully-supported call: every person
just keeps a blank `record_id` and gets flagged `intake:no_record` instead of
stopped, since a research run against a hand-built person_list (no CRM yet)
is a normal way to use this tool.
"""
from __future__ import annotations

from ..ingest.ledger import Stage
from .state import Person, slug

SOURCE_SHAPES = ('hook_snapshot', 'person_list', 'id_list')

# Lanes intake lets through to research. Anything else (Direct Sale, Content
# advice, Advisor, ...) is another lane's person and stops here
# (decisions.md, "the L3/L4 pool is split 50/50 between podcast and
# mentorship"; cross-lane exclusion is enforced upstream of this tool too).
#
# 'Sales' (2026-10-09): the planner sends LinkedIn picks of every lane here,
# because LinkedIn message 1 opens on {{outreach_hook}} in the sales lane too
# (tools/planner/research.py). It writes the lane as the Campaigns-tab word,
# lowercase 'sales', so both spellings are accepted and stored as 'Sales'.
# Attio's 'Direct Sale' alone still stops: it does not say the person is a
# LinkedIn pick, and an email sales pick gets an opener (openers.py), never a
# hook. So a 'Sales' row passes only when its own `channel` says LinkedIn;
# an email or channel-less sales row stops here whatever list it came in.
SALES_LANE = 'Sales'
_LANE_ALIASES = {'sales': SALES_LANE}
_ALLOWED_LANES = ('', 'Not assigned', 'Podcast', 'Mentorship', SALES_LANE)
_ALLOWED_LEVELS = ('L3', 'L4')


def detect_shape(raw) -> str:
    """`hook_snapshot`: a dict keyed by email whose values are dicts
    carrying `name` (the data-hook-drafts-batch-4.json shape). `person_list`:
    a list of dicts. `id_list`: a list of strings (email addresses) — the
    only identifier `enrich_from_attio` can resolve without a name."""
    if isinstance(raw, dict):
        if raw and all(isinstance(v, dict) and 'name' in v for v in raw.values()):
            return 'hook_snapshot'
        raise ValueError('dict source must map email -> {"name": ..., ...}')
    if isinstance(raw, list):
        if not raw or all(isinstance(v, dict) for v in raw):
            return 'person_list'
        if all(isinstance(v, str) for v in raw):
            return 'id_list'
    raise ValueError(f'unrecognized source shape: {type(raw).__name__}')


def _domain_of(email: str) -> str:
    email = (email or '').strip().lower()
    return email.split('@', 1)[1] if '@' in email else ''


def _key_for(record_id: str, email: str, name: str, anchor: str) -> str:
    if record_id:
        return record_id
    if email:
        return email
    return slug(f'{name}|{anchor}')


def parse_source(raw, shape: str | None = None) -> list[Person]:
    """Turns a source blob into `Person`s. `shape` is detected when omitted.

    CRITICAL — answer-key hygiene: on the hook_snapshot shape this reads
    ONLY name, title, target_level and the email key. It MUST drop `hook`,
    `angle`, `topic` and `evidence` — those fields are the acceptance
    answer key, and letting them reach state.json or a prompt file
    invalidates the whole acceptance run.
    """
    shape = shape or detect_shape(raw)

    if shape == 'hook_snapshot':
        out = []
        for email, d in raw.items():
            email = (email or '').strip().lower()
            name = (d.get('name') or '').strip()
            title = (d.get('title') or '').strip()
            target_level = (d.get('target_level') or '').strip()
            domain = _domain_of(email)
            out.append(Person(
                key=_key_for('', email, name, domain),
                name=name, domain=domain, title=title,
                email=email, target_level=target_level,
            ))
        return out

    if shape == 'person_list':
        out = []
        for d in raw:
            name = (d.get('name') or '').strip()
            email = (d.get('email') or '').strip().lower()
            company = (d.get('company') or '').strip()
            domain = (d.get('domain') or '').strip() or _domain_of(email)
            record_id = (d.get('record_id') or '').strip()
            out.append(Person(
                key=_key_for(record_id, email, name, company or domain),
                name=name, company=company, domain=domain,
                title=(d.get('title') or '').strip(),
                city=(d.get('city') or '').strip(),
                email=email, record_id=record_id,
                lane=(d.get('lane') or '').strip(),
                hook_status=(d.get('hook_status') or '').strip(),
                target_level=(d.get('target_level') or '').strip(),
                channel=(d.get('channel') or '').strip(),
            ))
        return out

    if shape == 'id_list':
        # A bare list of identifiers is a list of email addresses — the one
        # identifier enrich_from_attio can resolve with no name to fall
        # back on.
        out = []
        for item in raw:
            email = (item or '').strip().lower()
            out.append(Person(key=email, email=email, domain=_domain_of(email)))
        return out

    raise ValueError(f'unknown source shape: {shape}')


def enrich_from_attio(people: list[Person], attio) -> list[Person]:
    """READ-ONLY. Resolves each person against Attio (`Attio(dry_run=True)`)
    to backfill record_id, company, city, title, target_level, `lane`
    (from `outreach_track`, only when the source gave none) and
    `hook_status`. `attio=None` skips entirely —
    every person keeps a blank record_id, which `intake` flags rather than
    stops."""
    if attio is None:
        return people

    from ..ingest.attio import Attio  # local: only needed for its two
    # staticmethods (value, record_id), never to construct a client here.

    for p in people:
        record = None
        # The planner's research file carries the Attio record id: use it
        # first. A name + company query was the old fallback for people with
        # no email, but `company` is a record reference and Attio rejects
        # `{'company': {'$eq': <name>}}` outright (400, 2026-10-07: the first
        # batch whose hook picks had no email crashed prepare identify).
        if p.record_id and hasattr(attio, 'by_ids'):
            record = attio.by_ids('people', [p.record_id]).get(p.record_id)
        if record is None and p.email:
            record = attio.resolve_by('people', 'email_addresses', p.email)
        if record is None and p.name and hasattr(attio, 'query'):
            found = attio.query('people', {'name': {'$eq': p.name}}, limit=2)
            # Two people share the name: no guess.
            record = found[0] if len(found) == 1 else None
        if not record:
            continue

        record_id = Attio.record_id(record)
        if record_id:
            p.record_id = record_id
        company = Attio.value(record, 'company')
        if company:
            p.company = company
        city = Attio.value(record, 'city')
        if city:
            p.city = city
        title = Attio.value(record, 'title') or Attio.value(record, 'job_title')
        if title:
            p.title = title
        target_level = Attio.value(record, 'target_level')
        if target_level:
            p.target_level = target_level
        # A lane the source already set (the planner's pick) wins: Attio's
        # outreach_track is the old lane tag (tools/planner/fill.py), and
        # letting it override would write e.g. a podcast hook for a pick
        # the planner put in a LinkedIn sales campaign.
        lane = Attio.value(record, 'outreach_track')
        if lane and not p.lane:
            p.lane = lane
        hook_status = Attio.value(record, 'hook_status')
        if hook_status:
            p.hook_status = hook_status

    return people


def _fresh_person_entry(p: Person) -> dict:
    return {
        'person': p.to_json(),
        'status': 'intake',
        'stop': {'stage': '', 'reason': '', 'detail': ''},
        'pack': '',
        'identity': '',
        'artifact': {'url': '', 'kind': '', 'title': '', 'published': '',
                     'what': '', 'theme': '', 'provenance': ''},
        'tier': '', 'angle': '', 'hook': '', 'evidence': '', 'topic': '',
        'judge': {'findings': [], 'verdict': '', 'rewritten': False},
    }


def intake(people: list[Person], stage: Stage, state: dict) -> list[Person]:
    """Runs the `intake` ledger stage. Precedence is first-match-wins so
    every stopped row lands in exactly one bucket:

    1. key already seen this call     -> intake:duplicate
    2. no usable name                 -> intake:no_name
    3. hook_status == 'approved'      -> intake:hook_approved
    4. lane not in the allowed set,
       or Sales not on LinkedIn       -> intake:other_lane (detail = lane)
    5. target_level set, not L3/L4    -> intake:not_target_level (detail = level)
    6. no company AND no domain       -> intake:no_company

    Anyone left passes; a passing row with no city or no record_id is
    flagged, never stopped, and is written into `state['people']`.

    Arrives one person at a time rather than the whole list at once: the
    ledger tracks one row per id (`Person.ledger_id` is `key`), so a second
    Person sharing an already-arrived key can't arrive again under that same
    id — `Stage.arrive` raises the moment a row shows up twice. A genuine
    duplicate gets its own synthetic row identity for the ledger instead
    (the same trick tools/ingest's `clean` stage uses for in-batch
    duplicates via `row:{i}`), with the real key kept in `detail` so the
    report still names who was dropped.
    """
    seen: set[str] = set()
    passed: list[Person] = []

    for i, p in enumerate(people):
        key = p.key

        if key in seen:
            dup_id = f'{key}#dup{i}'
            stage.arrive(dup_id)
            stage.stop(dup_id, 'intake:duplicate', detail=key)
            continue
        seen.add(key)
        stage.arrive(p)

        if not p.name:
            stage.stop(p, 'intake:no_name')
            continue

        if p.hook_status == 'approved':
            stage.stop(p, 'intake:hook_approved')
            continue

        p.lane = _LANE_ALIASES.get(p.lane, p.lane)
        if p.lane not in _ALLOWED_LANES:
            stage.stop(p, 'intake:other_lane', detail=p.lane)
            continue
        if p.lane == SALES_LANE and p.channel.lower() != 'linkedin':
            stage.stop(p, 'intake:other_lane',
                       detail=f'Sales on {p.channel or "no channel"}: hooks are LinkedIn only')
            continue

        if p.target_level and p.target_level not in _ALLOWED_LEVELS:
            stage.stop(p, 'intake:not_target_level', detail=p.target_level)
            continue

        if not p.company and not p.domain:
            stage.stop(p, 'intake:no_company')
            continue

        if not p.city:
            stage.flag(p, 'intake:no_city')
        if not p.record_id:
            stage.flag(p, 'intake:no_record')

        stage.pass_on(p)
        state['people'][key] = _fresh_person_entry(p)
        passed.append(p)

    return passed
