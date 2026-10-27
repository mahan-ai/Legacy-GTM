"""
TEST-1 (sales hook x magnet, phase 1; engineering spec §4 TEST-1, PRD F8.4,
F20.1, F21.5): the offline end-to-end chain, run over the REAL merged
modules. Only the outside clients are fakes: Attio, Smartlead, the S3 store
and the Sheets reader. No network, stdlib only.

    python3 -m tools.ingest.test_sales_chain

The chain, one check per link (each check prints `ok check N: ...`):

  1. The YAML (builder -> outreach_copy.build -> dumps, never hand-written)
     validates through loads, and every launched level (the 4 magnet rows)
     has an always-fit pair (`pairs.preflight_gaps` is empty).
  2. `email1 prepare` on a synthetic final plan (8 picks, 4 firms, L1-L4,
     p-dover-l1 already tried magnet 90) splits evenly and never gives
     p-dover-l1 magnet 90.
  3. Canned writer and verifier responses (good, the verifier fixes,
     magnet altered, "ai", em dash) through ingest, verify-prepare and
     verify-ingest: the bad ones stop with the WV codes.
  4. `review.render(..., email_vars=...)` on a fake Attio writes the §3.10
     send_vars and the §3.9 review_email.
  5. Luka edits one draft (a re-render keeps it: luka_edit_kept), then
     `approve_drafts.decide` + its flip approve every fresh draft.
  6. A dispatch dry run on fakes: each payload's custom_variables are
     exactly the 4 keys equal to the approved (edited) text, no `_` key;
     `smartlead.lead_body` turns email_1..3 into HTML and leaves subject_1
     raw; the enrollment carries hook_id, magnet_id and config_version.
  7. `magnet_context.ref_from_records` on those records (enrollment first,
     else send_vars), then `magnet_context.block` holds that magnet's reply
     context (asset token filled) and the hook's reply notes.
  8. `outreach_copy.require_fresh` with one changed cell gives config:stale
     (and an unchanged sheet passes).
  9. The podcast pick in the same routing gets a payload byte-identical to
     today's (fixtures/e2e/podcast-payload.json, made by origin/main's own
     dispatch, before any sales-magnet code) and to a podcast-only run.

Last line exactly `sales chain: 9 checks passed` (exit 0). Any failure
prints `FAIL check N (...): ...` lines and `sales chain: FAILED ...`, exit 1.
Fixtures: tools/ingest/fixtures/e2e/{chain-people.json, responses/*,
podcast-payload.json}. Every file it writes lives in a TemporaryDirectory.
"""
from __future__ import annotations

import copy
import importlib.util
import json
import os
import socket
import sys
import tempfile
import traceback
from contextlib import contextmanager
from datetime import date

from ..planner import pairs
from ..research import email1, email1_verify
from . import dispatch, magnet_context, review, sales_send as ss, smartlead
from . import outreach_copy as oc
from .attio import Attio
from .dispatch import CHANNELS_KEY, PEOPLE_KEY, PERSON_CAMPAIGN_KEY, Dispatcher, segment_key
from .fixtures.outreach_copy import builder
from .ledger import Ledger
from .reasons import REVIEW_FLAGS, REVIEW_REASONS
from .report import now_iso, write_report
from .test_ingest import _ICP, _FakeAttio, _FakeInstantly, _campaign, _company, _person
from .test_run_isolation import isolated_runs

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
FIX = os.path.join(HERE, 'fixtures', 'e2e')
WRITER_RESPONSE = os.path.join(FIX, 'responses', 'email1-01.json')
VERIFIER_RESPONSE = os.path.join(FIX, 'responses', 'verify1-01.json')
PODCAST_GOLDEN = os.path.join(FIX, 'podcast-payload.json')
APPROVE_DRAFTS = os.path.join(REPO, 'context', 'process', 'workflows', 'batch', 'approve_drafts.py')

with open(os.path.join(FIX, 'chain-people.json'), encoding='utf-8') as _f:
    W = json.load(_f)
B = W['batch']
TODAY = W['today']
TRIED = 'p-dover-l1'            # tried_magnets ['90'] in the fixture
EDITED = 'p-atrium-l4'          # the person whose draft Luka edits (check 5)
EXPORTED_AT = '2026-10-26T00:00:00Z'
PER_LEAD_STEPS = [{'steps': [
    {'type': 'email', 'delay': 3, 'delay_unit': 'days',
     'variants': [{'subject': '{{subject_1}}', 'body': '{{email_1}}'}]},
    {'delay': 5, 'delay_unit': 'days', 'variants': [{'subject': '', 'body': '{{email_2}}'}]},
    {'delay': 0, 'delay_unit': 'days', 'variants': [{'subject': '', 'body': '{{email_3}}'}]},
]}]

FAILURES: list[str] = []
CURRENT = ['']                  # the check now running, prefixed to every failure


def check(label: str, got, want) -> None:
    if got != want:
        FAILURES.append(f'{CURRENT[0]}: {label}\n     got  {got!r}\n     want {want!r}')


def expect(label: str, cond: bool, detail='') -> None:
    if not cond:
        FAILURES.append(f'{CURRENT[0]}: {label}' + (f' ({detail})' if detail != '' else ''))


@contextmanager
def no_network():
    """Every socket connect raises: the chain must never reach a live system."""
    def boom(*a, **k):
        raise AssertionError('network call attempted')
    saved = (socket.socket.connect, socket.create_connection)
    socket.socket.connect = boom
    socket.create_connection = boom
    try:
        yield
    finally:
        socket.socket.connect, socket.create_connection = saved


def independent_html(text: str) -> str:
    """The Smartlead HTML rule written out here on its own (2026-10-08
    Gmail-proven): <p> per paragraph, <br> per line, & < > escaped. Never
    `smartlead.html_field`, so a change there cannot pass by agreeing with
    itself."""
    out = []
    for para in str(text).strip().split('\n\n'):
        if para.strip():
            lines = [ln.replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;')
                     for ln in para.split('\n')]
            out.append('<p>' + '<br>'.join(lines) + '</p>')
    return ''.join(out)


# ------------------------------------------------------------------ fakes

class ChainAttio(_FakeAttio):
    """test_ingest's dispatch fake (queue list, by-id reads, referencing),
    plus what a chain needs: `merge` lands on the stored records when not a
    dry run (review render, Luka's edit, approve), and every `create` body
    is kept, dry run too (the dry-run dispatch's enrollment)."""

    SELECTS = {'hook_status', 'outcome'}

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self.create_bodies: list[tuple[str, dict]] = []

    def create(self, obj, values):
        self.create_bodies.append((obj, copy.deepcopy(values)))
        return super().create(obj, values)

    def merge(self, obj, record_id, values):
        out = super().merge(obj, record_id, values)
        if not self.dry_run:
            rec = next(r for r in self._records[obj] if r['id']['record_id'] == record_id)
            for slug, v in values.items():
                rec['values'][slug] = ([{'option': {'title': v}}] if slug in self.SELECTS
                                       else [{'value': v}])
        return out

    def record(self, obj, rid) -> dict:
        return next(r for r in self._records[obj] if r['id']['record_id'] == rid)


class ChainSmartlead(_FakeInstantly):
    """A Smartlead stand-in for the campaign reads preflight and review make;
    `add_lead` keeps every payload exactly as dispatch handed it over (dry
    run included) and pushes nothing."""

    def __init__(self, campaigns, **kw):
        super().__init__(campaigns, **kw)
        self.name = 'smartlead'
        self.payloads: dict[str, tuple[str, dict]] = {}

    def add_lead(self, cid, lead):
        self.payloads[lead['email']] = (cid, copy.deepcopy(lead))
        return super().add_lead(cid, lead)


class FakeSheet:
    """The Sheets reader `outreach_copy.read_sheet` takes: `.get(a1)` -> rows."""

    def __init__(self, raw: dict):
        self.by_range = {a1: copy.deepcopy(raw[name]) for name, a1 in oc.RANGES.items()}
        self.calls: list[str] = []

    def get(self, a1):
        self.calls.append(a1)
        return copy.deepcopy(self.by_range[a1])


class FakeS3:
    """The reply Lambda's store, `get_text(key)` only (magnet_context.load)."""

    def __init__(self, objects: dict):
        self.objects = dict(objects)
        self.calls: list[str] = []

    def get_text(self, key):
        self.calls.append(key)
        return self.objects.get(key)


# ------------------------------------------------------------ the world

def sheet():
    """The phase-1 TEST rows (CONTEXT.md §2.4): H90/H91 Live, magnets 90/91
    Live, asset 90 Live, every stage-1/2 tick."""
    return builder.test_set_stage_1_2()


def export_yaml(tmp: str, raw: dict) -> tuple[str, str]:
    """builder raw -> build -> dumps -> a tmp YAML; (path, text)."""
    cfg, problems = oc.build(raw, EXPORTED_AT)
    errors = [f'{p.code} {p.tab} {p.row} {p.message}' for p in problems if p.severity == 'error']
    if cfg is None or errors:
        raise AssertionError(f'the fixture config does not build: {errors}')
    text = oc.dumps(cfg)
    path = os.path.join(tmp, 'outreach-copy.yaml')
    with open(path, 'w', encoding='utf-8') as f:
        f.write(text)
    return path, text


def campaign_by_level() -> dict:
    return {lvl: W['campaigns'][lvl] for lvl in oc.LEVELS}


def company_of(account_id: str) -> dict:
    return next(c for c in W['companies'] if c['id'] == account_id)


def write_facts(tmp: str) -> str:
    """The listing research of the 4 firms, in the facts-file contract
    (tools/research/facts.py), found today, alive 2 days."""
    facts = []
    for lf in W['listing_facts']:
        base = {'scope': 'account', 'account_id': lf['account_id'], 'domain': lf['domain'],
                'found_at': TODAY, 'expires_at': '2026-10-28'}
        facts.append({**base, 'name': 'listing_category', 'value': lf['category'], 'source_url': '',
                      'evidence': 'chain fixture'})
        if lf['category'] == 'with_days':
            facts.append({**base, 'name': 'listing_name', 'value': lf['name'], 'source_url': lf['source_url'],
                          'evidence': 'on the firm feed today'})
            facts.append({**base, 'name': 'listing_days', 'value': lf['days'], 'source_url': lf['source_url'],
                          'evidence': f"listed {lf['days']} days ago"})
    path = os.path.join(tmp, f'{TODAY}-{B}-listings-facts.json')
    with open(path, 'w', encoding='utf-8') as f:
        json.dump({'run_id': f'{TODAY}-{B}-listings', 'generated_at': f'{TODAY}T09:00:00Z', 'facts': facts}, f,
                  indent=1)
    return path


def pick_of(p: dict, lane: str, use_case: str, camp: dict) -> dict:
    co = company_of(p['account_id'])
    pick = {'record_id': p['record_id'], 'account_id': p['account_id'], 'name': f"{p['first']} {p['last']}",
            'email': p['email'], 'level': p['level'], 'persona': camp['persona'], 'lane': lane,
            'channel': 'Email', 'campaign_row': camp['row'], 'campaign_ids': [camp['id']],
            'use_case': use_case, 'use_cases': [use_case], 'needs_contact': False,
            'company_domain': co['domain'], 'job_title': p['job_title'], 'hold': False, 'queued': True}
    if p.get('tried_magnets'):
        pick['tried_magnets'] = sorted(p['tried_magnets'])
    return pick


def final_plan(tmp: str, facts_path: str) -> tuple[str, dict]:
    """A synthetic final plan in the planner's shape: the 8 magnet picks (best
    first) and the podcast pick, the allocation rows that name each
    campaign_row, and the facts file the round researched."""
    camps = campaign_by_level()
    picks = [pick_of(p, 'sales', pairs.MAGNET_USE_CASE, camps[p['level']]) for p in W['people']]
    picks.append(pick_of(W['podcast'], 'podcast', 'guest-invite', W['campaigns']['podcast']))
    groups = []
    for camp in list(camps.values()) + [W['campaigns']['podcast']]:
        n = sum(1 for p in picks if p['campaign_row'] == camp['row'])
        groups.append({'persona': camp['persona'], 'row_ids': [camp['row']], 'size': n,
                       'rows': [{'row': camp['row'], 'name': camp['name'], 'status': 'Live', 'share': 100.0,
                                 'quota': n, 'assigned': n}]})
    plan = {'date': TODAY, 'picks': picks, 'allocation': {'groups': groups}, 'facts_paths': [facts_path]}
    path = os.path.join(tmp, f'{TODAY}-{B}-final-plan.json')
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(plan, f, indent=1)
    return path, plan


def attio_people() -> list[dict]:
    """Attio person records: the magnet picks with no hook and no status
    yet (review render writes both), the podcast pick as today (an approved
    researched hook)."""
    out = []
    for p in W['people']:
        out.append(_person(p['record_id'], p['first'], p['last'], p['email'], company=p['account_id'],
                           hook=None, hook_status=None, level=p['level']))
    pod = W['podcast']
    out.append(_person(pod['record_id'], pod['first'], pod['last'], pod['email'], company=pod['account_id'],
                       hook=pod['outreach_hook'], hook_status='approved', level=pod['level']))
    return out


def attio_companies() -> list[dict]:
    return [_company(c['id'], name=c['name'], size=c['size']) for c in W['companies']]


def attio_enrollments() -> list[dict]:
    out = []
    for e in W['enrollments']:
        values = {'person': [{'target_record_id': e['person']}],
                  'campaign_name': [{'value': e['campaign_name']}],
                  'smartlead_campaign_id': [{'value': e['campaign_id']}], 'provider': [{'value': 'smartlead'}],
                  'outcome': [{'option': {'title': e['outcome']}}]}
        for k in ss.ENROLLMENT_FIELDS:
            values[k] = [{'value': e[k]}]
        out.append({'id': {'record_id': f"enr-{e['person']}-{e['campaign_id']}"}, 'values': values})
    return out


def provider_campaigns() -> dict:
    """The 4 magnet campaigns (one variant per step, the 4 per-lead
    variables) and today's podcast campaign, as the provider returns them."""
    out = {c['id']: _campaign(id=c['id'], name=c['name'], sequences=copy.deepcopy(PER_LEAD_STEPS))
           for c in campaign_by_level().values()}
    pod = W['campaigns']['podcast']
    out[pod['id']] = _campaign(id=pod['id'], name=pod['name'])
    return out


def required_vars(cid: str) -> list[str]:
    return list(ss.PER_LEAD_VARS) if cid != W['campaigns']['podcast']['id'] else ['firstName', 'outreach_hook']


def routing_for(plan: dict, attio: ChainAttio, rids=None) -> dict:
    """The final routing the planner writes for these picks: one segment
    entry per segment key with its campaigns and required variables, the
    batch's people, one campaign per person, every campaign on Email."""
    rids = [p['record_id'] for p in plan['picks']] if rids is None else list(rids)
    by_rid = {p['record_id']: p for p in plan['picks']}
    routing: dict = {}
    for rid in rids:
        person = attio.record('people', rid)
        company = attio.record('companies', by_rid[rid]['account_id'])
        key = segment_key(person, company)[0]
        cid = by_rid[rid]['campaign_ids'][0]
        entry = routing.setdefault(key, {'campaigns': [], 'require': [], 'require_by_campaign': {}})
        if cid not in entry['campaigns']:
            entry['campaigns'].append(cid)
            entry['require_by_campaign'][cid] = required_vars(cid)
    routing[PEOPLE_KEY] = list(rids)
    routing[PERSON_CAMPAIGN_KEY] = {rid: by_rid[rid]['campaign_ids'][0] for rid in rids}
    routing[CHANNELS_KEY] = {by_rid[rid]['campaign_ids'][0]: 'Email' for rid in rids}
    return routing


def load_approve_drafts():
    """context/process/workflows/batch/approve_drafts.py, the step Luka's
    "approved" runs (a script, not a package module)."""
    spec = importlib.util.spec_from_file_location('chain_approve_drafts', APPROVE_DRAFTS)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod
