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


def short_of(account_id: str) -> str:
    return company_of(account_id)['short']


def person_of(rid: str) -> dict:
    return next(p for p in W['people'] + [W['podcast']] if p['record_id'] == rid)


class _Row:
    """A planner CampaignRow, duck-typed for `pairs.preflight_gaps`."""

    def __init__(self, camp: dict, level: str):
        self.row, self.name, self.persona = camp['row'], camp['name'], camp['persona']
        self.channel, self.use_case, self.status, self.share = 'Email', pairs.MAGNET_USE_CASE, 'Live', 25.0
        self.target_level, self.target_levels = level, (level,)


def launched_rows() -> list:
    return [_Row(camp, lvl) for lvl, camp in campaign_by_level().items()]


# ------------------------------------------------------------ the checks
# S carries the chain from one check to the next (one TemporaryDirectory).
S: dict = {}


def check_1_yaml() -> None:
    raw = sheet().raw()
    path, text = export_yaml(S['tmp'], raw)
    cfg = oc.load(path)
    S.update(raw=raw, yaml_path=path, yaml_text=text, cfg=cfg)
    check('loads(dumps(build(sheet))) is the same config', oc.dumps(cfg), text)
    check('the version is stored and recomputed', cfg.version.startswith('oc-') and len(cfg.version) == 13, True)
    check('the fingerprint is of this sheet', cfg.fingerprint, oc.fingerprint(raw))
    tampered = text.replace('a short walkthrough of how it works', 'a long walkthrough of how it works', 1)
    expect('the edit hit the file', tampered != text)
    try:
        oc.loads(tampered)
        expect('a hand edit of the YAML is refused config:tampered', False)
    except oc.ConfigError as e:
        check('a hand edit of the YAML is refused', e.code, 'config:tampered')
    check('the live sales pairs are the TEST pairs', [p.key for p in cfg.live_pairs()],
          ['H90x90', 'H90x91', 'H91x90', 'H91x91'])
    for lvl in oc.LEVELS:
        expect(f'{lvl} has an always-fit pair', bool(cfg.coverage()[lvl]['always']), cfg.coverage()[lvl])
    check('the 4 launched magnet rows have no pairs preflight gap', pairs.preflight_gaps(cfg, launched_rows()), [])
    # The control: with H90 (the only signal-free hook) off, every launched level is a gap.
    off = sheet()
    for i, entry in enumerate(off._hooks):
        if entry[0] == 'row' and entry[2][0] == 'H90':
            row = list(entry[2])
            row[4] = 'Idea'
            off._hooks[i] = ('row', entry[1], row)
    cfg_off, _ = oc.build(off.raw(), EXPORTED_AT)
    check('control: no always-fit pair -> a gap at each launched level',
          [g.level for g in pairs.preflight_gaps(oc.loads(oc.dumps(cfg_off)), launched_rows())],
          ['L4', 'L3', 'L2', 'L1'])


def check_2_prepare() -> None:
    from ..research.facts import facts_for_files
    cfg, tmp = S['cfg'], S['tmp']
    facts_path = write_facts(tmp)
    plan_path, plan = final_plan(tmp, facts_path)
    attio = ChainAttio(attio_people(), attio_companies(), attio_enrollments(), dry_run=True)
    res = email1.prepare(plan_path, batch=B, config_path=S['yaml_path'], today=TODAY,
                         root=os.path.join(tmp, 'research'), attio=attio)
    S.update(facts_path=facts_path, plan_path=plan_path, plan=plan, run=res['run'])
    check('prepare error', res['error'], None)
    stage = next(s for s in res['report']['stages'] if s['name'] == email1.STAGE)
    check('arrivals: the 8 magnet picks (the podcast pick never arrives), all prompted, balanced',
          (stage['arrived'], stage['passed'], stage['stopped'], res['report']['balanced']), (8, 8, [], True))
    check('one prompt for 8 people', len(res['prompts']), 1)
    check('company names read once, from Attio', [b[:2] for b in attio.batches], [('by_ids', 'companies')])
    state = res['run'].load()
    check('the state carries --batch', state['batch'], B)
    got = {rid: (p['hook_id'], p['magnet_id']) for rid, p in state['people'].items()}
    check('every pick got a pair', sorted(got), sorted(p['record_id'] for p in W['people']))
    fits = {}
    for p in W['people']:
        values = facts_for_files([facts_path], account_id=p['account_id'], today=TODAY)
        fits[p['record_id']] = pairs.fit(cfg, p['level'], values, frozenset(p.get('tried_magnets', ())),
                                         date.fromisoformat(TODAY))
    for rid, (h, m) in got.items():
        expect(f'{rid}: {h}x{m} is one of its fitting pairs', (h, m) in fits[rid].options, fits[rid].options)
    # The even split (F8.2, F8.3): per (level, set of fitting hooks) the hook counts differ by at most 1.
    groups: dict = {}
    for p in W['people']:
        key = (p['level'], tuple(sorted({h for h, _ in fits[p['record_id']].options})))
        groups.setdefault(key, {h: 0 for h in key[1]})[got[p['record_id']][0]] += 1
    for key, counts in sorted(groups.items()):
        expect(f'hook split {key}: counts differ by at most 1', max(counts.values()) - min(counts.values()) <= 1,
               counts)
    check('both hooks were offered somewhere (the split is not vacuous)',
          sorted(k for k in groups if len(k[1]) == 2), [('L3', ('H90', 'H91')), ('L4', ('H90', 'H91'))])
    magnets = [m for _, m in got.values()]
    check('the magnet split over the batch is even', (magnets.count('90'), magnets.count('91')), (4, 4))
    for acc in sorted({p['account_id'] for p in W['people']}):
        mine = [got[p['record_id']][1] for p in W['people'] if p['account_id'] == acc]
        check(f'colleagues at {acc} get different magnets', len(set(mine)), len(mine))
    # F8.4: the magnet already sent to this person is never offered or chosen again.
    check(f'{TRIED} tried magnet 90: no fitting pair offers 90', [m for _, m in fits[TRIED].options if m == '90'], [])
    check(f'{TRIED} never gets magnet 90', got[TRIED][1], '91')
    check(f'{TRIED} the plan carries its tried magnet', next(
        x for x in plan['picks'] if x['record_id'] == TRIED)['tried_magnets'], ['90'])
    # Deterministic: the same picks in reverse order give the same pairs.
    rev_plan = dict(plan, picks=list(reversed(plan['picks'])))
    rev_path = os.path.join(tmp, 'reversed-final-plan.json')
    with open(rev_path, 'w', encoding='utf-8') as f:
        json.dump(rev_plan, f)
    again = email1.prepare(rev_path, batch=B, config_path=S['yaml_path'], today=TODAY,
                           root=os.path.join(tmp, 'research-rev'), attio=attio)
    check('shuffled input, same pairs', {r: (p['hook_id'], p['magnet_id'])
                                         for r, p in again['run'].load()['people'].items()}, got)
    for rid, p in state['people'].items():
        m = cfg.magnet(p['magnet_id'])
        want = m.copy.replace('{{company}}', short_of(p['account_id']))
        check(f'{rid}: the magnet line is the sheet copy, short firm name filled', p['magnet_line'], want)
    S['pairs'] = got


def check_3_writer_verifier() -> None:
    from ..research.reasons import REASONS
    run, tmp = S['run'], S['tmp']
    ing = email1.ingest(run, [WRITER_RESPONSE], root=os.path.join(tmp, 'research'))
    check('ingest error, balanced', (ing['error'], ing['report']['balanced']), (None, True))
    check('every writer row is written (findings go to the verifier)', len(ing['written']), 8)
    state = run.load()['people']
    fixes = {rid: sorted({f['code'] for f in p['required_fixes']}) for rid, p in state.items() if p['required_fixes']}
    check('the writer findings became required fixes', fixes, {
        'p-atrium-l3': ['email1:bad_join'],                                   # a question: the verifier fixes it
        'p-harbor-l3': ['email1:bad_join', 'email1:invented_number'],        # magnet altered
        'p-bluehill-l2': ['email1:says_ai'],                                  # "ai"
        'p-dover-l2': ['email1:em_dash']})                                    # em dash
    vp = email1_verify.verify_prepare(run, root=os.path.join(tmp, 'research'))
    check('verify-prepare: one prompt, balanced', (len(vp['prompts']), vp['report']['balanced']), (1, True))
    vi = email1_verify.verify_ingest(run, [VERIFIER_RESPONSE], root=os.path.join(tmp, 'research'))
    check('verify-ingest error, balanced', (vi['error'], vi['report']['balanced']), (None, True))
    stage = next(s for s in vi['report']['stages'] if s['name'] == email1_verify.STAGE)
    stops = {s['id']: (s['reason'], s.get('detail', '')) for s in stage['stopped']}
    check('the bad ones stop verify1:fix_failed', {r: c for r, (c, _) in stops.items()}, {
        'p-harbor-l3': 'verify1:fix_failed', 'p-bluehill-l2': 'verify1:fix_failed',
        'p-dover-l2': 'verify1:fix_failed'})
    for rid, code in (('p-harbor-l3', 'email1:bad_join'), ('p-bluehill-l2', 'email1:says_ai'),
                      ('p-dover-l2', 'email1:em_dash')):
        expect(f'{rid} stops naming {code}', code in stops.get(rid, ('', ''))[1], stops.get(rid))
    expect('every stop code is in the verify1 vocabulary', {c for c, _ in stops.values()} <= REASONS['verify1'])
    check('the clean fix is flagged verify1:fixed',
          [(f['id'], f['reason']) for f in stage['flags'] if f['reason'] == 'verify1:fixed'],
          [('p-atrium-l3', 'verify1:fixed')])
    with open(vi['verified_path'], encoding='utf-8') as f:
        verified = json.load(f)
    good = ['p-atrium-l3', 'p-atrium-l4', 'p-bluehill-l1', 'p-dover-l1', 'p-harbor-l4']
    check('the verified file: batch, config, the 5 who passed', (verified['batch'], verified['config_version'],
          sorted(verified['people'])), (B, S['cfg'].version, good))
    writer = {r['record_id']: r for r in json.load(open(WRITER_RESPONSE, encoding='utf-8'))['people']}
    verifier = {r['record_id']: r for r in json.load(open(VERIFIER_RESPONSE, encoding='utf-8'))['people']}
    lines = {}
    for rid, row in verified['people'].items():
        check(f'{rid}: exactly the §3.8 keys', sorted(row), sorted(email1_verify.VERIFIED_KEYS))
        v = verifier[rid]
        line = v['hook_line'] if v['verdict'] == 'fix' else writer[rid]['hook_line']
        magnet_line = state[rid]['magnet_line']
        check(f'{rid}: email 1 = the frame, the final hook line, the magnet line word for word',
              row['email_1'], f'Hi {{{{first_name}}}},\n\n{line} {magnet_line}\n\nBest,\nLuka')
        check(f'{rid}: the pair is the one prepare chose', (row['hook_id'], row['magnet_id']), S['pairs'][rid])
        lines[rid] = line
    S.update(verified_path=vi['verified_path'], hook_lines=lines, verifier=verifier)


def render(attio, provider, email_vars, batch):
    led = Ledger('ingest', REVIEW_REASONS, REVIEW_FLAGS)
    started = now_iso()
    result = review.render(S['routing'], attio, provider, led, email_vars=email_vars, batch=batch)
    # The applied review report, as `review run` persists it (tmp dir only):
    # dispatch and approve_drafts read `rendered_ids` from the newest one.
    path, rep = write_report(tool='ingest', label=f'{batch}-review', ledger=led, started=started, ended=now_iso(),
                             applied=True, extra={'review': result}, directory=S['reports'])
    return result, rep, path


def expected_email(rid: str) -> dict:
    """The §3.10 send_vars and §3.9 review_email for one verified person,
    built here from the fixtures and the sheet copy (not from the code under
    test): frame, final hook line, magnet line, greeting name, short firm."""
    cfg, (h, m) = S['cfg'], S['pairs'][rid]
    hook, magnet, p = cfg.hook(h), cfg.magnet(m), person_of(rid)
    short = short_of(p['account_id'])
    fill = {'{{first_name}}': p['first'], '{{company}}': short}

    def filled(text):
        for k, v in fill.items():
            text = text.replace(k, v)
        return text
    email_1 = f"Hi {p['first']},\n\n{S['hook_lines'][rid]} {filled(magnet.copy)}\n\nBest,\nLuka"
    camp = W['campaigns'][p['level']]
    sv = {'_campaign': camp['name'], '_hook_id': h, '_magnet_id': m, '_config_version': cfg.version, '_batch': B,
          'subject_1': filled(hook.subject), 'email_1': email_1,
          'email_2': filled(magnet.email_2), 'email_3': filled(magnet.email_3)}
    v = S['verifier'][rid]
    note = v['verdict'] + ': ' + '; '.join(v['reasons'])
    label = f'{hook.id} {hook.name} x {magnet.id} {magnet.name}'
    text = f"Campaign: {camp['name']}\nPair: {label}\nVerifier: {note}\n\nSubject: {sv['subject_1']}\n\n{email_1}"
    return {'send_vars': sv, 'review_email': text}


def check_4_review_render() -> None:
    S['reports'] = os.path.join(S['tmp'], 'reports')
    attio = ChainAttio(attio_people(), attio_companies(), attio_enrollments(), dry_run=False)
    provider = ChainSmartlead(provider_campaigns(), dry_run=True)
    S.update(attio=attio, provider_campaigns=provider_campaigns())
    S['routing'] = routing_for(S['plan'], attio)
    email_vars, batch = review.load_email_vars([S['verified_path']])
    check('the --vars file names the batch', batch, B)
    result, rep, path = render(attio, provider, email_vars, batch)
    check('render balanced', rep['balanced'], True)
    stopped = {s['id']: s['reason'] for st in rep['stages'] for s in st['stopped']}
    check('the 3 the verifier stopped have no email 1 to render', stopped, {
        'p-harbor-l3': 'review:no_email1', 'p-bluehill-l2': 'review:no_email1', 'p-dover-l2': 'review:no_email1'})
    outcomes = {r['record_id']: r['outcome'] for r in result['renders']}
    pod = W['podcast']['record_id']
    check('5 per-lead renders and the podcast pick, every one written', outcomes, {
        **{rid: 'rendered' for rid in S['hook_lines']}, pod: 'reset_to_draft'})
    for rid in sorted(S['hook_lines']):
        rec = attio.record('people', rid)
        want = expected_email(rid)
        sv = json.loads(Attio.value(rec, 'send_vars'))
        check(f'{rid}: send_vars keys are exactly the F13.1 nine', sorted(sv),
              ['_batch', '_campaign', '_config_version', '_hook_id', '_magnet_id', 'email_1', 'email_2', 'email_3',
               'subject_1'])
        check(f'{rid}: the §3.10 send_vars', sv, want['send_vars'])
        check(f'{rid}: the §3.9 review_email', Attio.value(rec, 'review_email'), want['review_email'])
        check(f'{rid}: hook_status draft', Attio.value(rec, 'hook_status'), 'draft')
        check(f'{rid}: the review_email parses back to the subject and email 1',
              ss.parse_review_email(Attio.value(rec, 'review_email')),
              (want['send_vars']['subject_1'], want['send_vars']['email_1']))
        expect(f'{rid}: no _expires_at, no braces left', '_expires_at' not in sv and '{{' not in json.dumps(sv), sv)
    check(f'{TRIED}: rendered with magnet 91, never 90',
          json.loads(Attio.value(attio.record('people', TRIED), 'send_vars'))['_magnet_id'], '91')
    S['render_result'] = result


# Luka's edit of one draft in Attio's "To approve" view: his own subject and
# hook line (with &, < and > in it, so the HTML step has something to escape).
EDIT_SUBJECT = 'leasing calls at Atrium'
EDIT_LINE = 'Luka here: I run Nairon & we pick up leasing calls <after 6pm> for teams like Atrium.'


def check_5_edit_and_approve() -> None:
    attio = S['attio']
    rec = attio.record('people', EDITED)
    before_sv = Attio.value(rec, 'send_vars')
    draft = Attio.value(rec, 'review_email')
    head, body = draft.split('\n\nSubject: ', 1)
    old_subject, old_email = body.split('\n\n', 1)
    new_email = old_email.replace(S['hook_lines'][EDITED], EDIT_LINE)
    expect('the edit replaced the hook line', new_email != old_email)
    edited = f'{head}\n\nSubject: {EDIT_SUBJECT}\n\n{new_email}'
    attio.merge('people', EDITED, {'review_email': edited})
    check('review.luka_edited sees his edit', review.luka_edited(edited, json.loads(before_sv)), True)
    # A re-render of the same batch keeps his words (luka_edit_kept) and leaves the rest as they were.
    email_vars, batch = review.load_email_vars([S['verified_path']])
    result, rep, path = render(attio, ChainSmartlead(provider_campaigns(), dry_run=True), email_vars, batch)
    outcomes = {r['record_id']: r['outcome'] for r in result['renders']}
    check('re-render: his edit kept, every other draft unchanged', outcomes, {
        **{rid: 'unchanged' for rid in S['hook_lines']}, EDITED: 'luka_edit_kept', W['podcast']['record_id']: 'unchanged'})
    check('re-render flags review:luka_edit_kept', [(f['id'], f['reason']) for st in rep['stages']
                                                    for f in st['flags'] if f['reason'] == 'review:luka_edit_kept'],
          [(EDITED, 'review:luka_edit_kept')])
    check('his review_email and the send_vars are untouched by the re-render',
          (Attio.value(attio.record('people', EDITED), 'review_email'),
           Attio.value(attio.record('people', EDITED), 'send_vars')), (edited, before_sv))
    # Luka says "approved": approve_drafts.decide on the batch's newest review report, then its flip.
    ad = load_approve_drafts()
    rpath, rdoc, problem = ss.review_report(B, directory=S['reports'])
    check('the newest applied review report is the re-render', (rpath, problem), (path, None))
    email_ids = [p['record_id'] for p in S['plan']['picks'] if p['channel'] == 'Email']
    dec = ad.decide(B, S['plan'], attio.by_ids('people', email_ids), review=(rpath, rdoc, problem))
    want_flip = sorted(list(S['hook_lines']) + [W['podcast']['record_id']])
    check('approve: every fresh draft flips (the 5 per-lead and the podcast pick); none stale or rejected',
          (sorted(dec['flip']), sorted(dec['fresh']), dec['stale'], dec['rejected']),
          (want_flip, sorted(S['hook_lines']), [], []))
    for rid in dec['flip']:
        attio.merge('people', rid, {dispatch.HOOK_STATUS: dispatch.APPROVED})
    after = attio.by_ids('people', email_ids)
    check('read-back: those 6 approved, the 3 stopped ones untouched',
          {rid: Attio.value(after[rid], dispatch.HOOK_STATUS) for rid in email_ids},
          {**{rid: 'approved' for rid in want_flip}, 'p-harbor-l3': None, 'p-bluehill-l2': None, 'p-dover-l2': None})
    check('approved keeps his words', Attio.value(after[EDITED], 'review_email'), edited)
    S['rendered_ids'] = ss.rendered_ids(rdoc)
    S['approved_text'] = {rid: (EDIT_SUBJECT, new_email) if rid == EDITED else
                          (expected_email(rid)['send_vars']['subject_1'], expected_email(rid)['send_vars']['email_1'])
                          for rid in S['hook_lines']}
