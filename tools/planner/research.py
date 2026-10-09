"""
Node 6 (context/process/04-decision-layer.md): a podcast or mentorship pick
does not reach dispatch until it carries an approved hook. This module never
writes copy — it only decides who is held, and hands `tools/research` the
exact input shape it already reads.

A stop here means "dispatch must hold this person until `hook_status` reads
approved" — it is a hold, not a discard. `PersonPick` carries no
`hook_status` field of its own (it is a live Attio fact, not a routing
decision), so it is read straight off `pick.person` via `Attio.value`, the
same way every other module in this repo reads a fact off a fetched record.
"""
from __future__ import annotations

from ..ingest.attio import Attio
from . import models

RESEARCH_LANES = ('podcast', 'mentorship')

# `outreach_track`'s Attio options are Title Case (`01-crm-schema.md`);
# `PersonPick.lane` is the lowercase Campaigns-tab vocabulary
# (`models.LANES`). `tools.research.intake._ALLOWED_LANES` checks the
# Title Case form, so the person_list handed to it must speak that case.
_LANE_LABEL = {'podcast': 'Podcast', 'mentorship': 'Mentorship'}

_HOLD_DETAIL = 'hold: dispatch must wait for hook_status=approved'


def _person_list_entry(pick: models.PersonPick, hook_status: str) -> dict:
    person, company = pick.person, pick.company
    return {
        'record_id': pick.record_id,
        'name': pick.name,
        'email': pick.email,
        'company': (Attio.value(company, 'name') or '') if company else '',
        'domain': (Attio.value(company, 'domains') or '') if company else '',
        'title': (Attio.value(person, 'title') or Attio.value(person, 'job_title') or ''),
        'city': Attio.value(person, 'city') or '',
        'lane': _LANE_LABEL.get(pick.lane, pick.lane),
        'hook_status': hook_status,
        'target_level': pick.level,
        # 2026-10-08: which channel the hook is for; `hookable` keeps a
        # LinkedIn pick even with no email (message 1 is the hook).
        'channel': pick.channel,
        'linkedin': pick.linkedin or '',
    }


def hookable(entries: list[dict]) -> list[dict]:
    """The research entries a hook can ever reach: an email on file, or a
    LinkedIn pick (its first message carries `{{outreach_hook}}`, no email
    needed). The batch workflow's hook step reads this list (its Prep
    step 3, `python3 -m tools.planner hookable`); until 2026-10-08 it kept
    email only, so a LinkedIn pick never got a hook."""
    return [e for e in entries if isinstance(e, dict) and (
        str(e.get('email') or '').strip() or e.get('channel') == models.LINKEDIN)]


def research_list(routed: list[models.Routed], stage) -> tuple[list[dict], list[dict]]:
    """(person_list, stamps). Podcast and mentorship picks, and LinkedIn
    picks of any lane, arrive at `stage` — an email sales or content pick is
    not a row of this stage at all.

      hook_status 'approved' -> stage.pass_on + stage.flag('research:already_approved')
      hook_status 'rejected' -> stage.stop('research:hook_rejected')
      anything else ('none', 'draft', blank) -> stage.stop('research:hook_pending')
        and one person_list entry; a BLANK hook_status also yields a
        `stamps` entry (`tools.research` never wrote one yet).

    `person_list` entries are exactly the `person_list` source shape
    `tools.research.intake.parse_source` reads:
    `{'record_id','name','email','company','domain','title','city','lane',
    'hook_status','target_level'}` plus `channel` and `linkedin`
    (2026-10-08; the reader ignores keys it does not know), so the file can
    be handed straight to
    `python3 -m tools.research prepare --from <path> --label <date>-planner`.
    """
    person_list: list[dict] = []
    stamps: list[dict] = []

    for r in routed:
        pick = r.pick
        # A LinkedIn pick's message 1 is its hook in every lane (sales
        # included: the LinkedIn copy opens on {{outreach_hook}}), so it is
        # researched whatever its lane (2026-10-09: li1's 4 LinkedIn sales
        # picks reached the engine path with no hook).
        if pick.lane not in RESEARCH_LANES and pick.channel != models.LINKEDIN:
            continue
        stage.arrive(pick)

        hook_status = Attio.value(pick.person, 'hook_status') or ''

        if hook_status == 'approved':
            stage.pass_on(pick)
            stage.flag(pick, 'research:already_approved')
            continue

        if hook_status == 'rejected':
            stage.stop(pick, 'research:hook_rejected', detail=_HOLD_DETAIL)
            continue

        # anything else: 'none', 'draft', or blank
        stage.stop(pick, 'research:hook_pending', detail=_HOLD_DETAIL)
        person_list.append(_person_list_entry(pick, hook_status))
        if not hook_status:
            stamps.append({'record_id': pick.record_id})

    return person_list, stamps


def stamp_hook_status(attio, stamps: list[dict], *, apply: bool) -> list[dict]:
    """`attio.merge('people', record_id, {'hook_status': 'none'})` for each
    stamp, under `--apply` only — dry run counts and returns the intent.
    `'none'` is LOWERCASE — the Attio option titles are
    none/draft/approved/rejected in lowercase on purpose (`schema.py`), and a
    wrong-case option cannot be un-created.

    This is the ONLY Attio write `plan --apply` performs. Returns one
    `{'record_id','written':bool,'error':str|None}` per stamp; never raises.
    """
    results: list[dict] = []
    for stamp in stamps:
        record_id = stamp.get('record_id')
        entry = {'record_id': record_id, 'written': False, 'error': None}
        if apply:
            try:
                attio.merge('people', record_id, {'hook_status': 'none'})
                entry['written'] = True
            except Exception as e:  # never raises out of a run
                entry['error'] = str(e)[:160]
        results.append(entry)
    return results
