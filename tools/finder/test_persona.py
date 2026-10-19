"""
Tests for persona labelling (contract C7): `personas.json`, the pure
`persona_for_title`, the model tail in `label_records`, and the offline
replay. Stdlib only, no network (urlopen is replaced by a tripwire):

    python3 -m tools.finder.test_persona

Same FAILURES-list style as `test_finder.py`.
"""
from __future__ import annotations

import contextlib
import io
import json
import os
import sys
import tempfile
import urllib.request
from fractions import Fraction

from ..ingest.ledger import Ledger, LedgerError
from . import persona
from .budget import Budget
from .model import FixtureModel
from .models import Account, SourceRecord
from .reasons import FIND_FLAGS, FIND_REASONS

FAILURES: list[str] = []
_HERE = os.path.dirname(os.path.abspath(__file__))
_REPLAY = os.path.join(_HERE, 'fixtures', 'persona_replay')


def check(label: str, got, want) -> None:
    if got != want:
        FAILURES.append(f"{label}\n     got  {got!r}\n     want {want!r}")


def _no_network(*args, **kwargs):
    raise AssertionError('test_persona made a network call')


# ------------------------------------------------------------ C7 title table

C_RULE = ('C-suite', 'rule')
C_CHECK = ('C-suite', 'needs_company_check')
TITLE_TABLE = [
    # blank
    ('', (None, 'no_title')),
    (None, (None, 'no_title')),
    ('  -  ', (None, 'no_title')),
    # C-suite, rule
    ('Chief Executive Officer', C_RULE),
    ('CEO', C_RULE),
    ('President & CEO', C_RULE),
    ('President/CEO', C_RULE),
    ('Co-Founder', C_RULE),
    ('Founder & CEO', C_RULE),
    ('Owner', C_RULE),
    ('Co-Owner', C_RULE),
    ('Chief Financial Officer', C_RULE),
    ('Interim Chief Financial Officer', C_RULE),
    ('Chief Operating Officer', C_RULE),
    ('Chief Human Resources Officer', C_RULE),
    ('CTO', C_RULE),
    ('Principal', C_RULE),
    ('Managing Partner', C_RULE),
    ('Managing Member', C_RULE),
    ('Broker/Owner', C_RULE),
    ('Designated Broker', C_RULE),
    ('Managing Broker', C_RULE),
    ('Chairman & Co-Founder', C_RULE),
    ('Executive Vice President and Chief Operating Officer', C_RULE),
    # C-suite, needs a company check
    ('Partner', C_CHECK),
    ('CFO, Example Holdings', C_CHECK),
    ('President of Example Management Group', C_CHECK),
    ('Owner, Example Realty Kansas', C_CHECK),
    ('Sr. Vice President & Principal, Industrial', C_CHECK),
    ('Designated Broker (AZ license BR000000)', C_CHECK),
    ('CEO at Example Management LLC', C_CHECK),
    # a franchise word alone is not proof: the model checks the company
    ('Business Owner', C_CHECK),
    ('Operating Partner', C_CHECK),
    ('Regional Partner', C_CHECK),
    # 10-05 truth executives the rules used to drop (dlcmgmt.com, grandwelcome.com)
    ('Executive Vice President, Chief Financial, Legal, and Business Intelligence Officer',
     C_CHECK),
    # exclusions decided by the title
    ('Former CEO', (None, 'not_current')),
    ('Retired President', (None, 'not_current')),
    ('Ex-COO', (None, 'not_current')),
    ('Past President', (None, 'not_current')),
    ('Talent Acquisition Partner', (None, 'title_noise')),
    ('Business Partner', (None, 'title_noise')),
    ('Development Partner', (None, 'title_noise')),
    ('Executive Assistant to the CEO', (None, 'title_noise')),
    ('Owner Relations Manager', (None, 'title_noise')),
    ('Franchise Owner', (None, 'franchise_owner')),
    ('Independent Business Owner', (None, 'franchise_owner')),
    ('Board Member', (None, 'board_or_advisor')),
    ('Chairman', (None, 'board_or_advisor')),
    ('Advisor', (None, 'board_or_advisor')),
    ('Trustee', (None, 'board_or_advisor')),
    # heads
    ('Senior Vice President of Leasing', ('Head of leasing', 'rule')),
    ('VP Leasing', ('Head of leasing', 'rule')),
    ('Director of Leasing', ('Head of leasing', 'rule')),
    ('Leasing Director', ('Head of leasing', 'rule')),
    ('Regional Director of Leasing', ('Head of leasing', 'rule')),
    ('Head of Leasing', ('Head of leasing', 'rule')),
    ('VP of Operations', ('Head of operations', 'rule')),
    ('Vice President Operations', ('Head of operations', 'rule')),
    ('Regional Director of Operations', ('Head of operations', 'rule')),
    ('SVP, Operations', ('Head of operations', 'rule')),
    ('Head of Operations', ('Head of operations', 'rule')),
    # other department heads are not targets, even with "operations" in them
    ('Director of Property Management', (None, 'not_target')),
    ('VP of Property Management and Operations', (None, 'not_target')),
    ('Director of Maintenance', (None, 'not_target')),
    ('Vice President, Finance', (None, 'not_target')),
    ('IT Director', (None, 'not_target')),
    ('Director of Accounting', (None, 'not_target')),
    # commercial-side heads are not our targets (bug hunt 2026-10-19 P3);
    # a title that also names the residential side stays a head
    ('Director of Commercial Leasing', (None, 'not_target')),
    ('Director of Commercial Operations', (None, 'not_target')),
    ('VP, Commercial Leasing', (None, 'not_target')),
    ('Commercial Leasing Director', (None, 'not_target')),
    ('Director of Commercial and Residential Leasing', ('Head of leasing', 'rule')),
    ('VP of Operations, Commercial & Multifamily', ('Head of operations', 'rule')),
    ('Director of Residential Leasing', ('Head of leasing', 'rule')),
    # leasing staff
    ('Leasing Manager', ('Leasing manager', 'rule')),
    ('Senior Leasing Manager', ('Leasing manager', 'rule')),
    ('Leasing Team Lead', ('Leasing manager', 'rule')),
    ('Marketing & Leasing Manager', ('Leasing manager', 'rule')),
    ('Leasing Consultant', ('Leasing agent', 'rule')),
    ('Leasing Agent', ('Leasing agent', 'rule')),
    ('Leasing Specialist', ('Leasing agent', 'rule')),
    ('Leasing Professional', ('Leasing agent', 'rule')),
    # the model tail decides these (the spec does not name them)
    ('Leasing Associate', (None, 'unknown')),
    ('Leasing Supervisor', (None, 'unknown')),
    ('Leasing Coordinator', (None, 'unknown')),
    ('Assistant Director of Leasing', (None, 'unknown')),
    ('Vice President', (None, 'unknown')),
    ('Executive Vice President', (None, 'unknown')),
    ('Regional Vice President', (None, 'unknown')),
    ('Chief of Staff', (None, 'unknown')),
    # a C-suite token is never stopped by the not-target lists: the model reads it
    ('Broker/Manager, NV Lic#S.0012345', (None, 'unknown')),
    ('Broker', (None, 'unknown')),
    ('Chief Engineer', (None, 'unknown')),
    ('VP of Finance & CFO', C_RULE),
    # not targets
    ('Property Manager', (None, 'not_target')),
    ('Community Manager', (None, 'not_target')),
    ('Regional Manager', (None, 'not_target')),
    ('Operations Manager', (None, 'not_target')),
    ('Managing Director', (None, 'not_target')),
    ('Maintenance Technician', (None, 'not_target')),
    ('Principal Engineer', (None, 'not_target')),
    ('Staff Accountant', (None, 'not_target')),
    ('Coordinator', (None, 'not_target')),
    ('Real Estate Agent', (None, 'not_target')),
    ('Realtor', (None, 'not_target')),
]


def test_title_table() -> None:
    for title, want in TITLE_TABLE:
        check(f'persona_for_title({title!r})', persona.persona_for_title(title), want)
    for _, (_, reason) in TITLE_TABLE:
        if reason not in persona.RULE_REASONS:
            FAILURES.append(f'table reason {reason!r} not in RULE_REASONS')


# The C7 table the build orchestrator fixed for WP-A (2026-10-05). Titles
# with a comma inside are real titles from the 10-05 pulls ("Owner, NAI
# Alliance"; an assistant's "Executive Assistant, Executive Vice President &
# COO"), not two titles. Amended by the WP-A review fixes (2026-10-05):
# 'Business Owner', 'Operating Partner' and 'Regional Partner' moved from
# franchise_owner to a company check, because at a small independent firm
# 'Business Owner' is the owner's own LinkedIn title.
REQUIRED_C7 = {
    C_RULE: ['Owner', 'Co-Owner', 'Founder', 'Co-Founder', 'President', 'CEO',
             'Chief Executive Officer', 'COO', 'CFO', 'Chief Financial Officer',
             'Interim Chief Financial Officer', 'Chief Marketing Officer',
             'Chief Human Resources Officer', 'Chief People Officer', 'CTO', 'Principal',
             'Managing Partner', 'Managing Member', 'Broker/Owner', 'Broker-Owner',
             'Designated Broker', 'Managing Broker',
             'Executive Vice President and Chief Operating Officer',
             'Executive Vice President & COO',
             'Chief Executive Officer (and Founder)', 'Board Member & Co-Founder',
             'Chairman & Co-Founder'],
    C_CHECK: ['Partner', 'Owner, NAI Alliance', 'President of BMG Laurel',
              'Co-founder, Apartments & Rental Homes', 'Business Owner', 'Operating Partner',
              'Regional Partner'],
    (None, 'title_noise'): ['Talent Acquisition Partner', 'Talent Acquisition Business Partner',
                            'Business Partner', 'Development Partner',
                            'Managing Development Partner', 'Partner Success Manager',
                            'People and Talent Partner', 'Executive Assistant',
                            'Executive Assistant, Executive Vice President & COO',
                            'Owner Support Specialist'],
    (None, 'franchise_owner'): ['Franchise Owner', 'Franchise Owner / COO',
                                'Independent Business Owner'],
    (None, 'board_or_advisor'): ['Board Member', 'Board Chair', 'Vice Chair', 'Chairman',
                                 'Advisor'],
    (None, 'not_current'): ['Former CEO', 'Retired President', 'In Memoriam'],
    ('Head of leasing', 'rule'): ['Director of Leasing', 'Head of Leasing', 'VP Leasing',
                                  'Leasing Director', 'Regional Director of Leasing',
                                  'VP Operations and Leasing'],
    ('Head of operations', 'rule'): ['VP of Operations', 'Vice President, Operations',
                                     'Senior Vice President, Operations',
                                     'Director of Operations', 'Head of Operations',
                                     'Regional Director of Operations'],
    (None, 'not_target'): ['Director of Property Management', 'VP of Property Management',
                           'Head of Property Management', 'Director of Accounting',
                           'VP of Finance', 'Director of Marketing', 'Director of Maintenance',
                           'Operations Manager', 'Managing Director', 'Property Manager',
                           'Community Manager', 'Maintenance Technician', 'Principal Engineer'],
    ('Leasing manager', 'rule'): ['Leasing Manager', 'Senior Leasing Manager',
                                  'Regional Leasing Manager', 'Leasing Team Lead'],
    ('Leasing agent', 'rule'): ['Leasing Agent', 'Leasing Consultant', 'Leasing Specialist',
                                'Leasing Professional'],
    (None, 'unknown'): ['Resident Ambassador', 'Leasing Supervisor', 'Leasing Associate',
                        'Executive Director', 'General Manager'],
    (None, 'no_title'): ['', None],
}


def test_required_c7_table() -> None:
    seen: dict = {}
    for want, titles in REQUIRED_C7.items():
        for title in titles:
            if title in seen:  # each title lands in exactly one bucket
                FAILURES.append(f'C7 table lists {title!r} twice ({seen[title]} and {want})')
            seen[title] = want
            check(f'C7 persona_for_title({title!r})', persona.persona_for_title(title), want)
    check('C7 table size', len(seen), 95)
    check('C7 reasons are all declared',
          {r for _, r in REQUIRED_C7} - set(persona.RULE_REASONS), set())
    # Heads of property management are not a persona (Luka, 2026-10-05).
    check('no property management persona',
          any('property' in p.lower() for p in persona.PERSONA_NAMES), False)


def test_normalise() -> None:
    check('normalise', persona.normalise_title('  Sr. VP, Leasing & Marketing!! '),
          'sr vp leasing and marketing')
    check('normalise blank', persona.normalise_title(None), '')


def test_title_priority() -> None:
    tp = persona.title_priority
    c = persona.load_personas()['raw']['personas'][0]['priority']
    for title, want in [('Owner', 'owner'), ('Co-Founder & CEO', 'founder'), ('CEO', 'ceo'),
                        ('President', 'president'), ('COO', 'coo'), ('Principal', 'principal'),
                        ('Designated Broker', 'designated broker'), ('CFO', 'cfo'),
                        ('Chief Marketing Officer', 'chief'), ('Partner', 'partner'),
                        ('Managing Partner', 'managing partner'), ('Broker-Owner', 'owner')]:
        check(f'C-suite priority {title}', tp('C-suite', title), c.index(want))
    check('C-suite no match ranks last', tp('C-suite', 'Board Member'), len(c))
    lead = persona.load_personas()['raw']['personas'][1]['priority']
    for title, want in [('SVP Leasing', 'svp'), ('VP of Leasing', 'vp'),
                        ('Head of Leasing', 'head of leasing'),
                        ('Director of Leasing', 'director of leasing'),
                        ('Regional Leasing Director', 'leasing director')]:
        check(f'Head of leasing priority {title}', tp('Head of leasing', title), lead.index(want))
    check('ops evp first', tp('Head of operations', 'EVP Operations'), 3)
    check('ops director', tp('Head of operations', 'Director of Operations'), 7)
    check('lm plain and senior tie', (tp('Leasing manager', 'Leasing Manager'),
                                      tp('Leasing manager', 'Senior Leasing Manager')), (0, 0))
    check('lm team lead', tp('Leasing manager', 'Leasing Team Lead'), 1)
    check('la consultant', tp('Leasing agent', 'Leasing Consultant'), 0)
    check('la agent', tp('Leasing agent', 'Leasing Agent'), 1)
    order = sorted(['Partner', 'CFO', 'Owner', 'CEO'], key=lambda t: tp('C-suite', t))
    check('best-first sort', order, ['Owner', 'CEO', 'CFO', 'Partner'])
    try:
        tp('Head of property management', 'x')
        FAILURES.append('title_priority accepted an unknown persona')
    except ValueError:
        pass


def test_priority_is_the_planners_test() -> None:
    """A reader of personas.json that ranks with `entry.casefold() in
    title.casefold()` (a planner draft did, 2026-10-05) must agree with
    title_priority. Every entry must be a plain fragment that test can
    match, or the best-first pick silently differs."""
    raw = persona.load_personas()['raw']
    for p in raw['personas']:
        for entry in p['priority']:
            if any(ch in entry for ch in '\\^$()[]|*+?{}') or entry != entry.casefold():
                FAILURES.append(f"{p['name']} priority {entry!r} is not a plain lowercase fragment")

    def planner_rank(title: str, entries: list[str]) -> int:
        for i, entry in enumerate(entries):
            if entry.casefold() in (title or '').casefold():
                return i
        return len(entries)

    titles = ['Owner', 'CEO', 'Partner', 'Co-Owner & President', 'Chief Operating Officer',
              'Managing Partner', 'Leasing Manager', 'VP of Leasing', 'Director of Operations',
              'Leasing Consultant', 'Broker/Owner', 'CFO']
    for p in raw['personas']:
        for title in titles:
            check(f"planner and finder agree: {p['name']} / {title}",
                  persona.title_priority(p['name'], title), planner_rank(title, p['priority']))
    c = raw['personas'][0]['priority']
    check('the review case: Owner, CEO and Partner rank apart (planner test)',
          [planner_rank(t, c) for t in ('Owner', 'CEO', 'Partner')],
          [c.index('owner'), c.index('ceo'), c.index('partner')])


def test_levels_and_role_types() -> None:
    check('levels', [persona.level_for(p) for p in persona.PERSONA_NAMES],
          ['L4', 'L3', 'L3', 'L2', 'L1'])
    rt = persona.role_type_for
    for title, want in [('CFO', 'Finance'), ('Chief Marketing Officer', 'Sales & BD'),
                        ('CMO', 'Sales & BD'), ('COO', 'Operations'),
                        ('CHRO', 'Admin / Office'), ('Chief People Officer', 'Admin / Office'),
                        ('CEO', 'Executive / Owner'), ('President', 'Executive / Owner'),
                        ('Owner', 'Executive / Owner'), ('CTO', 'Other')]:
        check(f'role_type C-suite {title}', rt('C-suite', title), want)
    check('role_type head of leasing', rt('Head of leasing', 'VP of Leasing'), 'Leasing')
    check('role_type head of ops', rt('Head of operations', 'VP of Operations'), 'Operations')
    check('role_type leasing manager', rt('Leasing manager', 'Leasing Manager'), 'Leasing')
    check('role_type leasing agent', rt('Leasing agent', 'Leasing Agent'), 'Leasing')


def test_load_personas_rejects_drift() -> None:
    with open(persona.DEFAULT_PATH) as f:
        good = json.load(f)
    with tempfile.TemporaryDirectory() as tmp:
        bad = json.loads(json.dumps(good))
        bad['exclusions'][0]['reason'] = 'franchisee'
        path = os.path.join(tmp, 'bad.json')
        with open(path, 'w') as f:
            json.dump(bad, f)
        try:
            persona.load_personas(path)
            FAILURES.append('load_personas accepted an unknown exclusion')
        except ValueError:
            pass
        bad = json.loads(json.dumps(good))
        bad['personas'][2]['name'] = 'Head of property management'
        path2 = os.path.join(tmp, 'bad2.json')
        with open(path2, 'w') as f:
            json.dump(bad, f)
        try:
            persona.load_personas(path2)
            FAILURES.append('load_personas accepted an unknown persona')
        except ValueError:
            pass
    loaded = persona.load_personas()
    check('cached per path', persona.load_personas(persona.DEFAULT_PATH) is loaded, True)
    check('model labels', tuple(loaded['raw']['model_labels']), persona.MODEL_LABELS)
    check('company-only exclusions have no patterns',
          [loaded['exclusions'][r] for r in ('different_company', 'side_business')], [[], []])


def test_label_system() -> None:
    text = persona.build_label_system()
    for needle in ('C-suite | L4', 'franchise_owner |', 'not_target', '{"n":0,"label":',
                   'rule_guess'):
        if needle not in text:
            FAILURES.append(f'label system prompt lacks {needle!r}')


# ------------------------------------------------------------ label_records

ACCT = Account(record_id='rec-a', name='Example Homes', domain='example-homes.test',
               linkedin=None, employee_range=None, sub_niche=[], sweep_state=None,
               catch_all=None, email_convention=None)


def rec(first, last, title, *, source='linkedin', company_match=None, current=True,
        profile_company=None, seq=0) -> SourceRecord:
    slug = f'{first}-{last}-{seq}'.lower()
    return SourceRecord(account=ACCT, source=source, first_name=first, last_name=last,
                        job_title=title, company_match=company_match, current=current,
                        profile_company=profile_company, seq=seq,
                        linkedin=f'https://www.linkedin.com/in/{slug}' if source == 'linkedin'
                        else None)


def _stage():
    ledger = Ledger('finder', FIND_REASONS, FIND_FLAGS)
    return ledger, ledger.stage('label')


def _outcomes(stage) -> tuple[dict, dict]:
    d = stage.to_dict()
    stops = {s['id']: (s['reason'], s['detail']) for s in d['stopped']}
    flags: dict = {}
    for f in d['flags']:
        flags.setdefault(f['id'], []).append((f['reason'], f['detail']))
    return stops, flags


def _records() -> list[SourceRecord]:
    return [
        rec('', 'Nofirst', 'CEO'),                                             # 0 no_name
        rec('Gone', 'Away', 'CEO', current=False),                              # 1 not_current
        rec('No', 'Title', ''),                                                 # 2 no_title
        rec('Tal', 'Partner', 'Talent Acquisition Partner'),                    # 3 title_noise
        rec('Rule', 'Keeper', 'Chief Executive Officer', source='website'),     # 4 rule keep
        rec('Mis', 'Match', 'Leasing Manager', company_match=False,
            profile_company='Other Co'),                                        # 5 mismatch, confirmed
        rec('Pat', 'Partner', 'Partner'),                                       # 6 check confirmed
        rec('Dif', 'Co', 'President, Example Holdings'),                       # 7 check -> exclusion
        rec('Dis', 'Agree', 'Owner, Sample Group'),                            # 8 check -> disagreed
        rec('Lea', 'Coord', 'Leasing Coordinator'),                             # 9 unknown -> persona
        rec('Vic', 'Pres', 'Vice President'),                                   # 10 unknown -> exclusion
        rec('Che', 'Staff', 'Chief of Staff'),                                  # 11 unknown -> unanswered
        rec('Pat', 'Partner', 'Partner', seq=1),                                # 12 dedup row with 6
        rec('Bad', 'Label', 'Executive Vice President'),                        # 13 invalid label
    ]


LABELS = {'Leasing Manager': 'Leasing manager', 'Partner': 'C-suite',
          'President, Example Holdings': 'different_company',
          'Owner, Sample Group': 'Head of leasing', 'Leasing Coordinator': 'Leasing agent',
          'Vice President': 'not_target', 'Executive Vice President': 'CEO'}


def test_label_records_with_model() -> None:
    records = _records()
    ledger, stage = _stage()
    model = FixtureModel(labels=LABELS, usd_per_call=0.002)
    budget = Budget(1.0, {'llm_persona': 0.00005})
    stats: dict = {}
    kept = persona.label_records(records, stage, model=model, budget=budget,
                                 config={'persona_model': {'batch': 4}}, model_stats=stats)
    stops, flags = _outcomes(stage)
    ids = [r.ledger_id for r in records]
    check('stop no_name', stops.get(ids[0]), ('label:no_name', ''))
    check('stop not_current', stops.get(ids[1]), ('label:not_current', 'no current position'))
    check('stop no_title', stops.get(ids[2]), ('label:no_title', ''))
    check('stop title_noise', stops.get(ids[3]),
          ('label:title_noise', 'Talent Acquisition Partner'))
    check('rule keep', (records[4].persona, records[4].persona_source), ('C-suite', 'rule'))
    check('mismatch flags', flags.get(ids[5]),
          [('label:company_mismatch', 'Other Co'), ('label:model', 'confirmed')])
    check('mismatch confirmed', (records[5].persona, records[5].persona_source),
          ('Leasing manager', 'model'))
    check('check confirmed', (records[6].persona, records[6].persona_source), ('C-suite', 'model'))
    check('check confirmed flag', flags.get(ids[6]), [('label:model', 'confirmed')])
    check('check -> exclusion', stops.get(ids[7]), ('label:different_company', 'model'))
    check('check disagreed keeps rule', records[8].persona, 'C-suite')
    check('check disagreed flag', flags.get(ids[8]), [('label:model_disagreed', 'Head of leasing')])
    check('unknown -> persona', (records[9].persona, records[9].persona_source),
          ('Leasing agent', 'model'))
    check('unknown -> persona flag', flags.get(ids[9]), [('label:model', 'Leasing agent')])
    check('unknown -> exclusion', stops.get(ids[10]), ('label:not_target', 'model'))
    check('unknown unanswered', stops.get(ids[11]), ('label:unclassified', 'no_answer'))
    check('dedup row shares answer', records[12].persona_source, 'model')
    check('invalid label is no answer', stops.get(ids[13]), ('label:unclassified', 'no_answer'))
    check('kept in input order', [records.index(r) for r in kept], [4, 5, 6, 8, 9, 12])
    check('persona set on every record',
          all(r.persona_reason for r in records), True)
    # rows 11 and 13 come back unanswered and are asked once more
    check('stats', {k: stats[k] for k in ('rows_sent', 'distinct_rows', 'batches', 'answered',
                                          'retried')},
          {'rows_sent': 10, 'distinct_rows': 8, 'batches': 3, 'answered': 6, 'retried': 2})
    check('usd charged from the model', (stats['usd'], round(budget.spent_usd, 6)), (0.006, 0.006))
    check('two calls and one retry', [c[0] for c in model.calls], ['label_personas'] * 3)
    retry = [json.loads(line)['title'] for line in model.calls[2][1].splitlines()[1:]]
    check('the retry sends only the unanswered rows', retry,
          ['Chief of Staff', 'Executive Vice President'])
    check('unanswered rows counted per account', stats['unanswered'], {'example-homes.test': 2})
    sent = [json.loads(line) for line in model.calls[0][1].splitlines()[1:]]
    check('row shape', sorted(sent[0]),
          ['account', 'company_on_profile', 'n', 'rule_guess', 'source', 'title'])
    check('account text', sent[0]['account'], 'Example Homes (example-homes.test)')
    try:
        ledger.balance()
    except LedgerError as e:
        FAILURES.append(f'label stage unbalanced: {e}')


def test_label_records_account_text() -> None:
    """C9: the model reads the account as `identity.label_account_text`
    built it, so a building name in Attio comes with the firm's own name."""
    records = [rec('Mis', 'Match', 'Leasing Manager', company_match=False,
                   profile_company='IRT Living')]
    _ledger, stage = _stage()
    model = FixtureModel(labels=LABELS)
    text = 'Highland Ridge Apartments, which calls itself IRT Living on its website (irtliving.com)'
    persona.label_records(records, stage, model=model, config={},
                          account_texts={'example-homes.test': text})
    sent = json.loads(model.calls[0][1].splitlines()[1])
    check('account text from the identity station', sent['account'], text)
    _ledger, stage = _stage()
    model = FixtureModel(labels=LABELS)
    persona.label_records(records, stage, model=model, config={},
                          account_texts={'other.test': text})
    check('another account\'s text is never used',
          json.loads(model.calls[0][1].splitlines()[1])['account'],
          'Example Homes (example-homes.test)')


def test_label_records_without_model() -> None:
    records = _records()
    ledger, stage = _stage()
    stats: dict = {}
    kept = persona.label_records(records, stage, model=None, config={},
                                 model_stats=stats)
    stops, flags = _outcomes(stage)
    ids = [r.ledger_id for r in records]
    # fail closed: a company-check row is never banked on the rule's guess
    for n in (5, 6, 7, 8, 12):
        check(f'no model: check row {n} stops unchecked', stops.get(ids[n]),
              ('label:unchecked', 'no_model'))
        check(f'no model: check row {n} has no persona', records[n].persona, None)
    check('no model: no skipped flag any more', flags.get(ids[6]), None)
    check('no model: unknown unclassified', stops.get(ids[9]), ('label:unclassified', 'no_model'))
    check('no model: stats', (stats['rows_sent'], stats['batches'], stats['skipped']),
          (0, 0, {'no_model': 8}))
    check('no model: every unanswered record counted', stats['unanswered'],
          {'example-homes.test': 9})
    check('no model: kept', [records.index(r) for r in kept], [4])
    check('no model: balanced', ledger.balanced(), True)

    records = _records()
    ledger, stage = _stage()
    persona.label_records(records, stage, model=FixtureModel(labels=LABELS, available=False))
    stops, _ = _outcomes(stage)
    check('unavailable model = no_model', stops.get(records[9].ledger_id),
          ('label:unclassified', 'no_model'))


def test_label_records_budget_and_errors() -> None:
    records = _records()
    ledger, stage = _stage()
    # The persona model is never gated on the cap, only charged (2026-10-09
    # reach leak: at a spent $0.20 account cap every row stopped unchecked).
    model = FixtureModel(labels=LABELS, usd_per_call=0.002)
    stats: dict = {}
    spent = Budget(0.0, {'llm_persona': 0.00005})
    persona.label_records(records, stage, model=model, budget=spent, model_stats=stats)
    stops, flags = _outcomes(stage)
    check('spent cap: the model is still asked', len(model.calls) > 0, True)
    check('spent cap: nothing skipped for budget', stats['skipped'].get('budget'), None)
    check('spent cap: the check row is confirmed, not unchecked',
          (stops.get(records[6].ledger_id), records[6].persona, records[6].persona_source),
          (None, 'C-suite', 'model'))
    check('spent cap: the spend is still charged', spent.by_kind.get('llm_persona', 0.0) > 0, True)
    check('spent cap: balanced', ledger.balanced(), True)

    records = _records()
    ledger, stage = _stage()
    stats = {}
    persona.label_records(records, stage, model=FixtureModel(fail=True), model_stats=stats)
    stops, flags = _outcomes(stage)
    check('model error: skipped', stats['skipped'], {'model_error': 8})
    check('model error: retried once', (stats['retried'], stats['batches']), (8, 2))
    check('model error: check row stops unchecked', stops.get(records[6].ledger_id),
          ('label:unchecked', 'model_error'))
    check('model error: unknown unclassified', stops.get(records[9].ledger_id),
          ('label:unclassified', 'model_error'))
    check('model error: no spend', stats['usd'], 0.0)
    check('model error: balanced', ledger.balanced(), True)

    budget = Budget(1.0, {'llm_persona': 0.00005})
    records = _records()
    ledger, stage = _stage()
    persona.label_records(records, stage, model=FixtureModel(labels=LABELS, usd_per_call=None),
                          budget=budget)
    check('estimate charged when the model reports no cost (8 rows + 2 retried)',
          round(budget.spent_usd, 6), round(10 * 0.00005, 6))


# ------------------------------------------------------------------ replay

def _replay(model, tmp) -> tuple[int, dict]:
    with contextlib.redirect_stdout(io.StringIO()):
        return persona.replay(os.path.join(_REPLAY, 'linkedin.json'),
                              os.path.join(_REPLAY, 'website.json'),
                              os.path.join(_REPLAY, 'merged.json'),
                              model=model, cap_usd=1.0, label='persona-replay-test',
                              runs_dir=tmp)


def test_replay_no_model() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        code, report = _replay(None, tmp)
        files = os.listdir(tmp)
    m = report['report']['metrics']
    check('replay exit', code, 0)
    check('replay report written', len(files), 1)
    check('replay truth (C-only executive left out)', m['truth'], 6)
    check('replay records and dupes', (m['records'], m['duplicate_records']), (17, 1))
    # without the model the company-check rows stop label:unchecked, so
    # only the rule-certain executives are predicted
    check('replay no-model numbers',
          (m['predicted'], m['hits'], m['exec_recall'], m['precision']),
          (3, 3, 0.5, 1.0))
    check('replay rules numbers',
          (m['rules_predicted'], m['rules_hits'], m['rules_recall'], m['rules_precision']),
          (6, 4, 0.6667, 0.6667))
    check('replay misses', sorted(x['name'] for x in report['report']['misses']),
          ['Fay Fox', 'Pat Park', 'Rae Ross'])
    fps = {x['name']: x['merged_excluded'] for x in report['report']['false_positives']}
    check('replay false positives: the unchecked rows are not banked', fps, {})
    check('is_executive ignored: Property Manager not predicted',
          any(r['title'] == 'Property Manager'
              for x in report['report']['false_positives'] for r in x['records']), False)
    stage = report['stages'][0]
    check('replay ledger', (stage['name'], stage['arrived'], report['balanced']),
          ('label', 17, True))
    check('replay applied false', report['applied'], False)


def test_replay_with_model() -> None:
    labels = {'President, Baker Holdings': 'side_business', 'Partner': 'C-suite',
              'Owner, Beta Realty Kansas': 'franchise_owner',
              'Regional Vice President': 'Head of operations',
              'Leasing Coordinator': 'Leasing agent'}
    model = FixtureModel(labels=labels, usd_per_call=0.001)
    with tempfile.TemporaryDirectory() as tmp:
        code, report = _replay(model, tmp)
    m = report['report']['metrics']
    check('replay+model exit', code, 0)
    check('replay+model numbers',
          (m['predicted'], m['hits'], m['exec_recall'], m['precision']),
          (4, 4, 0.6667, 1.0))
    check('replay+model rules numbers unchanged',
          (m['rules_predicted'], m['rules_hits']), (6, 4))
    check('replay+model false positives', report['report']['false_positives'], [])
    check('replay+model rows', (m['model']['distinct_rows'], m['model']['rows_sent']), (5, 5))
    check('replay+model cost', report['cost'], {'llm_usd': 0.001})
    stopped = sorted(s['reason'] for s in report['stages'][0]['stopped'])
    check('replay+model stops', stopped,
          ['label:board_or_advisor', 'label:franchise_owner', 'label:franchise_owner',
           'label:no_name', 'label:no_title', 'label:not_target', 'label:side_business',
           'label:title_noise'])


_SPEC = os.path.join(_REPLAY, 'spec')


def _spec_replay(model, tmp) -> tuple[int, dict]:
    with contextlib.redirect_stdout(io.StringIO()):
        return persona.replay(os.path.join(_SPEC, 'linkedin.json'),
                              os.path.join(_SPEC, 'website.json'),
                              os.path.join(_SPEC, 'merged.json'),
                              model=model, cap_usd=1.0, label='persona-replay-spec',
                              runs_dir=tmp)


def _fractions(m: dict) -> tuple:
    """(recall, precision, rules recall, rules precision) as exact fractions,
    plus a check that the report's rounded floats are those fractions."""
    out = (Fraction(m['hits'], m['truth']), Fraction(m['hits'], m['predicted']),
           Fraction(m['rules_hits'], m['truth']), Fraction(m['rules_hits'], m['rules_predicted']))
    check('report floats are the fractions',
          (m['exec_recall'], m['precision'], m['rules_recall'], m['rules_precision']),
          tuple(round(float(f), 4) for f in out))
    return out


def test_replay_spec_fixture() -> None:
    """The replay shape the orchestrator fixed: 2 accounts, 4 truth executives
    from A or B (LinkedIn-only, website-only, both, and an 'Owner, X Co' the
    model decides), one C-only executive left out of truth, and three
    non-truth rows the rules must not call C-suite."""
    one = Fraction(1)
    with tempfile.TemporaryDirectory() as tmp:
        code, report = _spec_replay(None, tmp)
    m = report['report']['metrics']
    check('spec replay exit', code, 0)
    check('spec truth: 4 A/B executives, the C-only one left out', m['truth'], 4)
    check('spec records', (m['records'], m['duplicate_records']), (9, 0))
    # rules alone still read 4/4; without the model the "Owner, X Co" row
    # is unchecked, so it is not banked (fail closed)
    check('spec no model: recall 3/4, precision 3/3; rules-only 4/4', _fractions(m),
          (Fraction(3, 4), one, one, one))
    check('spec no model: the unchecked owner is the only miss',
          ([x['name'] for x in report['report']['misses']], report['report']['false_positives']),
          (['Oz Oakes'], []))
    stage = report['stages'][0]
    check('spec label ledger',
          (stage['arrived'], stage['passed'], sorted(s['reason'] for s in stage['stopped'])),
          (9, 5, ['label:franchise_owner', 'label:not_target', 'label:title_noise',
                  'label:unchecked']))
    check('spec Owner, X Co stops unchecked without a model',
          [(s['reason'], s['detail']) for s in stage['stopped'] if s['reason'] == 'label:unchecked'],
          [('label:unchecked', 'no_model')])

    with tempfile.TemporaryDirectory() as tmp:
        model = FixtureModel(labels={'Owner, Oakes Property Co': 'C-suite'}, usd_per_call=0.001)
        code, report = _spec_replay(model, tmp)
    m = report['report']['metrics']
    check('spec model confirms: recall 4/4, precision 4/4', _fractions(m), (one, one, one, one))
    check('spec model sees only the company-check row',
          (m['model']['rows_sent'], m['model']['answered']), (1, 1))

    with tempfile.TemporaryDirectory() as tmp:
        model = FixtureModel(labels={'Owner, Oakes Property Co': 'different_company'})
        code, report = _spec_replay(model, tmp)
    m = report['report']['metrics']
    check('spec model rejects: recall 3/4, precision 3/3; rules-only still 4/4',
          _fractions(m), (Fraction(3, 4), one, one, one))
    check('spec model rejects: the miss is Oz Oakes',
          [x['name'] for x in report['report']['misses']], ['Oz Oakes'])


def test_main_cli() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = persona.main(['--replay', os.path.join(_REPLAY, 'linkedin.json'),
                                 os.path.join(_REPLAY, 'website.json'),
                                 '--truth', os.path.join(_REPLAY, 'merged.json'),
                                 '--no-model', '--runs-dir', tmp, '--label', 'cli'])
        check('cli exit', code, 0)
        check('cli prints recall', 'exec recall 50.0%' in out.getvalue(), True)
        check('cli wrote one report', len(os.listdir(tmp)), 1)


def main() -> int:
    urllib.request.urlopen = _no_network
    tests = [v for k, v in sorted(globals().items()) if k.startswith('test_') and callable(v)]
    for t in tests:
        try:
            t()
        except Exception as e:  # a crash is a failure, not an abort
            FAILURES.append(f'{t.__name__} raised {type(e).__name__}: {e}')
    if FAILURES:
        print(f'{len(FAILURES)} FAILURE(S)')
        for f in FAILURES:
            print(' -', f)
        return 1
    print(f'OK  {len(tests)} tests, {len(TITLE_TABLE)} titles')
    return 0


if __name__ == '__main__':
    sys.exit(main())
