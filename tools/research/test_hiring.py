"""
Tests for the hiring signal (hiring.py, SIG-H2, PRD F10) and its fact set
(facts.py, F10.8).

The fixtures are `tools/research/fixtures/hiring/`: the canary's three real
treg bodies recorded in PROBE-0 line 3 (`live-2026-10-26/`), synthetic bodies
in the same vendor shapes for six fictional `.example` firms (`calls.json`),
their Attio records (`attio.json`), the cohort (`cohort.txt`) and the
stage-3 outreach copy config (`outreach-copy.yaml`, builder output, never
hand-written: HIR-18 rebuilds it). Every treg call goes through
`hiring.FixtureTreg`, the real `TregClient.call` with only the HTTP replaced.

    python3 -m tools.research.test_hiring

No network (sockets are patched to raise). No writes outside
tempfile.TemporaryDirectory().
"""
from __future__ import annotations

import contextlib
import io
import json
import os
import socket
import sys
import tempfile
from datetime import date

from ..ingest import outreach_copy as oc
from ..ingest import report as report_mod
from ..ingest.fixtures.outreach_copy import builder
from . import facts as facts_mod
from . import hiring
from .reasons import FLAGS, REASONS

FIX = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'fixtures', 'hiring')
COHORT = os.path.join(FIX, 'cohort.txt')
YAML = os.path.join(FIX, 'outreach-copy.yaml')
TODAY = '2026-10-26'
FAILURES: list[str] = []
PASSED: list[str] = []

A, B, C = (f'5b0e6c1a-1000-4a7e-9f10-00000000000{x}' for x in 'abc')
D, E, F = (f'5b0e6c1a-1000-4a7e-9f10-00000000000{x}' for x in 'def')
GHOST = '5b0e6c1a-1000-4a7e-9f10-0000000000ff'


def check(label: str, got, want) -> None:
    if got != want:
        FAILURES.append(f'{label}: got {got!r}, want {want!r}')


@contextlib.contextmanager
def no_network():
    def boom(*a, **k):
        raise AssertionError('network call attempted')
    saved = (socket.socket.connect, socket.create_connection)
    socket.socket.connect = boom
    socket.create_connection = boom
    try:
        yield
    finally:
        socket.socket.connect, socket.create_connection = saved


def config(tmp: str, sheet, name: str = 'oc.yaml') -> str:
    """builder -> build -> dumps -> a tmp YAML."""
    cfg, problems = oc.build(sheet.raw(), '2026-10-26T00:00:00Z')
    errors = [str(p) for p in problems if p.severity == 'error']
    if cfg is None or errors:
        raise AssertionError(f'builder sheet does not build: {errors}')
    path = os.path.join(tmp, name)
    with open(path, 'w') as f:
        f.write(oc.dumps(cfg))
    return path


def stage3(tmp: str) -> str:
    return config(tmp, builder.swap_to_stage_3(builder.test_set_stage_1_2()), 's3.yaml')


def replay(tmp: str, *, client=None, today: str = TODAY, cohorts=None, label: str = 'fx',
           cap_usd: float = hiring.DEFAULT_CAP_USD, threads: int = 1, apply: bool = True,
           config_path: str | None = YAML, attio=None, fixtures_dir: str | None = None):
    """(exit code, report, printed lines, client): one run into tmp/runs."""
    client = client if client is not None else hiring.FixtureTreg(FIX, cap_usd=cap_usd)
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
        code, rep = hiring.run_hiring(cohorts=cohorts or [COHORT], label=label, cap_usd=cap_usd, today=today,
                                      apply=apply, config_path=config_path, fixtures_dir=fixtures_dir,
                                      client=client, attio=attio if attio is not None else hiring.FixtureAttio(FIX),
                                      runs_directory=os.path.join(tmp, 'runs'), threads=threads)
    return code, rep, out.getvalue().splitlines(), client


def accounts(rep: dict) -> dict:
    return {a['account_id']: a for a in rep['report']['accounts']}


def real_stops(rep: dict) -> set:
    """The stops of every account that has an identity (GHOST has none)."""
    return {a['stop'] for a in rep['report']['accounts'] if a['account_id'] != GHOST}


def facts_file(tmp: str, today: str = TODAY, label: str = 'fx') -> str:
    return hiring.facts_path_for(os.path.join(tmp, 'runs'), today, label)


def drop_entry(client, endpoint: str, key: str):
    client.entries.pop((endpoint, key), None)
    return client


def set_entry(client, endpoint: str, key: str, *responses: dict):
    client.entries[(endpoint, key)] = list(responses)
    return client


# ---------------------------------------------------------------- the tests


def test_exact_name_match() -> None:
    """HIR-1 (F10.4): an Indeed row counts only on an exact normalised
    employer name; 'Atrium Health' never matches Atrium Management."""
    check('HIR-1 legal suffix dropped', hiring.norm_employer('Greystar Real Estate Partners LLC'),
          'greystar real estate partners')
    check('HIR-1 punctuation and &', hiring.norm_employer('Elm & Ivy Homes, Inc.'), 'elm and ivy homes')
    check('HIR-1 accents', hiring.norm_employer('Résidences Café LP'), 'residences cafe')
    kept, _ = hiring.name_variants('Atrium Management Company', 'Atrium Management')
    keys = {hiring.norm_employer(v) for v in kept}
    check('HIR-1 Atrium Health is not a match', hiring.norm_employer('Atrium Health') in keys, False)
    check('HIR-1 Atrium Management is', hiring.norm_employer('Atrium Management') in keys, True)
    check('HIR-1 no prefix match', hiring.norm_employer('Atrium Management Group') in keys, False)
    with tempfile.TemporaryDirectory() as tmp:
        code, rep, lines, client = replay(tmp)
        b = accounts(rep)[B]
        check('HIR-1 replay exit', code, 0)
        check('HIR-1 Atrium cited employer', (b['cited'] or {}).get('employer'), 'Atrium Management')
        check('HIR-1 Atrium cited post', (b['cited'] or {}).get('url'), 'https://www.indeed.com/viewjob?jk=fx0000000000000c')
        plain = [q for q in b['indeed_queries'] if q['q'] == 'Atrium Management Company leasing'][0]
        check('HIR-1 the Atrium Health row was another employer', (plain['kept'], plain['other_employer']), (1, 1))


def test_generic_variants_dropped() -> None:
    """HIR-2: a name under 4 characters or only generic words never matches."""
    kept, dropped = hiring.name_variants('AFI | Property Management', 'AFI Residential')
    check('HIR-2 variants', (kept, dropped), (['AFI Residential'], ['AFI', 'Property Management']))
    check('HIR-2 generic', [hiring.is_generic(x) for x in ('AFI', 'Property Management', 'The Realty Group',
                                                           'Sage Ventures', 'Haley Residential')],
          [True, True, True, False, False])
    kept, dropped = hiring.name_variants('Sage Ventures / Sage', 'Sage Ventures')
    check('HIR-2 duplicates by key, slash split', (kept, dropped), (['Sage Ventures', 'Sage'], []))
    with tempfile.TemporaryDirectory() as tmp:
        _, rep, _, client = replay(tmp)
        f = accounts(rep)[F]
        check('HIR-2 AFI flags', f['flags'], ['hiring:name_dropped', 'hiring:indeed_unknown'])
        queries = [b['query'] for e, b in client.sent if e == hiring.INDEED and 'AFI' in b['query']]
        check('HIR-2 AFI searched only by its usable name', sorted(set(queries)),
              ['AFI Residential leasing', 'company:"AFI Residential"'])


def test_other_company_rows_dropped() -> None:
    """HIR-3: LinkedIn rows are matched by company page, never by name."""
    with tempfile.TemporaryDirectory() as tmp:
        _, rep, _, _ = replay(tmp)
        a = accounts(rep)[A]
        check('HIR-3 linkedin read', (a['linkedin']['rows'], a['linkedin']['other_company'], a['linkedin']['kept']),
              (2, 1, 1))
        check('HIR-3 the other page never cited', (a['cited'] or {}).get('raw'), 'Leasing Consultant - The Marlowe')
    check('HIR-3 slug', hiring.page_slug('https://www.LinkedIn.com/company/Greystar/?trk=x'), 'greystar')
    check('HIR-3 no slug', hiring.page_slug('https://www.linkedin.com/in/someone'), '')


def test_title_rules() -> None:
    """HIR-4 (F10, rule 4): titles are checked in code."""
    has = ['leasing']
    check('HIR-4 commercial', hiring.title_ok('Commercial Leasing Specialist', has), False)
    check('HIR-4 talent pool', hiring.title_ok('Join Our Talent Pool - Leasing', has), False)
    check('HIR-4 office manager kept', hiring.title_ok('Leasing Office Manager', has), True)
    h92 = ['leasing agent', 'leasing consultant']
    check('HIR-4 plural', hiring.title_ok('Leasing Agents (Weekend)', h92), True)
    check('HIR-4 word start only', hiring.title_ok('Subleasing Agent', h92), False)
    check('HIR-4 not in has', hiring.title_ok('Leasing Professional - Cantera', h92), False)
    check('HIR-4 title_not', hiring.title_ok('Regional Leasing Consultant', h92, ['regional']), False)
    check('HIR-4 blank', hiring.title_ok('', h92), False)
    with tempfile.TemporaryDirectory() as tmp:
        _, rep, _, _ = replay(tmp)
        d = accounts(rep)[D]
        check('HIR-4 Northwind none + title_rejected', (d['category'], d['flags']), ('none', ['hiring:title_rejected']))


def test_stale_only() -> None:
    """HIR-5 (F10.4): a 35-day-old post gives none plus stale_only; the
    window's first day still counts."""
    with tempfile.TemporaryDirectory() as tmp:
        _, rep, _, client = replay(tmp)
        c = accounts(rep)[C]
        check('HIR-5 Cedar Point', (c['category'], c['flags']), ('none', ['hiring:linkedin_differs', 'hiring:stale_only']))
    with tempfile.TemporaryDirectory() as tmp:
        client = hiring.FixtureTreg(FIX)
        key = 'company:"Cedar Point Property Group"'
        body = json.loads(json.dumps(client.entries[(hiring.INDEED, key)][0]['body']))
        body['rows'][0]['published'] = '2026-09-26T05:00:00Z'      # exactly posted_within_days ago
        set_entry(client, hiring.INDEED, key, {'body': body})
        _, rep, _, _ = replay(tmp, client=client)
        c = accounts(rep)[C]
        check('HIR-5 day 30 counts', (c['category'], (c['cited'] or {}).get('posted')), ('hiring', '2026-09-26'))


def test_indeed_empty_is_unknown() -> None:
    """HIR-6 (F10.4): an empty Indeed answer gives 2 calls, then unknown;
    every search unknown is `hiring:indeed_unknown`, category none, and no
    wording anywhere says 'not hiring'."""
    with tempfile.TemporaryDirectory() as tmp:
        _, rep, lines, client = replay(tmp)
        e = accounts(rep)[E]
        sent = [b['query'] for ep, b in client.sent if ep == hiring.INDEED and 'Elm & Ivy' in b['query']]
        check('HIR-6 each empty search twice', sorted(sent),
              sorted(['company:"Elm & Ivy Homes"'] * 2 + ['Elm & Ivy Homes leasing'] * 2))
        check('HIR-6 notes', [(q['calls'], q['status']) for q in e['indeed_queries']], [(2, 'unknown'), (2, 'unknown')])
        check('HIR-6 warning read', 'block or verification page' in ' '.join(e['indeed_queries'][0]['warnings']), True)
        check('HIR-6 Elm & Ivy', (e['category'], e['flags']), ('none', ['hiring:no_linkedin', 'hiring:indeed_unknown']))
        text = '\n'.join(lines) + open(facts_file(tmp)).read()
        check('HIR-6 never "not hiring"', 'not hiring' in text.lower(), False)


def test_canary_failed() -> None:
    """HIR-7 (F10.3): a failed canary prints the `!!!` line first (right
    after the price line), skips every account with no facts, exits 0, and
    no hiring pair can be offered."""
    with tempfile.TemporaryDirectory() as tmp:
        client = drop_entry(hiring.FixtureTreg(FIX), hiring.INDEED, hiring.CANARY['indeed_query'])
        code, rep, lines, client = replay(tmp, client=client)
        check('HIR-7 exit 0', code, 0)
        check('HIR-7 price line first', lines[0].startswith('hiring: 7 accounts, estimate $'), True)
        check('HIR-7 the alarm next', lines[1].startswith('!!! HIRING CANARY FAILED: indeed'), True)
        check('HIR-7 round red flag', 'VENDOR FAILED' in lines[1], True)
        check('HIR-7 canary', (rep['report']['canary']['indeed'], rep['report']['canary']['linkedin']), ('failed', 'ok'))
        check('HIR-7 Indeed canary tried twice',
              [b['query'] for ep, b in client.sent if ep == hiring.INDEED], [hiring.CANARY['indeed_query']] * 2)
        check('HIR-7 no account read', [b for ep, b in client.sent if ep == hiring.D2L and b['domain'] != 'greystar.com'], [])
        check('HIR-7 every account skipped', sorted({tuple(a['flags']) for a in rep['report']['accounts']
                                                     if not a['stop']}), [('hiring:canary_failed',)])
        check('HIR-7 summary', [x for x in lines if x.startswith('hiring: 0 checked')][0].endswith(
              'skipped 6 (canary failed); canary indeed failed, linkedin ok'), True)
        check('HIR-7 no facts', facts_mod.load_facts(facts_file(tmp)), [])
        from ..planner import pairs
        cfg = oc.load(YAML)
        got = facts_mod.facts_for_files([facts_file(tmp)], account_id=A, today=TODAY)
        fit = pairs.fit(cfg, 'L3', got, frozenset(), date.fromisoformat(TODAY))
        check('HIR-7 no hiring pair offered', [k for k in fit.options if k[0] == 'H92'], [])
        check('HIR-7 hiring is unknown', 'hiring' in fit.unknown, True)


def test_cap_stops_later_accounts() -> None:
    """HIR-8 (F10.2): an account starts only while the cap covers its worst
    case; later ones stop `hiring:cap_reached`; the spend stays under the cap."""
    with tempfile.TemporaryDirectory() as tmp:
        cap = 0.009
        client = hiring.FixtureTreg(FIX, cap_usd=cap, bill=True)
        code, rep, lines, client = replay(tmp, client=client, cap_usd=cap)
        stops = [(a['account_id'], a['stop']) for a in rep['report']['accounts']]
        capped = [rid for rid, s in stops if s == 'hiring:cap_reached']
        check('HIR-8 exit 0', code, 0)
        check('HIR-8 later accounts capped', capped, [E, F])
        check('HIR-8 earlier ones ran', [rid for rid, s in stops if s is None], [A, B, C, D])
        check('HIR-8 spend under the cap', 0 < client.spent_usd <= cap, True)
        check('HIR-8 balanced', rep['balanced'], True)
        check('HIR-8 spend line', any(x.startswith('spend $0.00') and '(cap $0.01)' in x for x in lines), True)
    with tempfile.TemporaryDirectory() as tmp:
        code, rep, lines, client = replay(tmp, client=hiring.FixtureTreg(FIX, bill=True), cap_usd=0.001)
        check('HIR-8 a cap under the canary: nothing called', (code, client.sent), (0, []))
        check('HIR-8 ... every account capped', real_stops(rep), {'hiring:cap_reached'})
        check('HIR-8 ... the one with no identity says so', accounts(rep)[GHOST]['stop'], 'hiring:no_identity')


def test_signal_off() -> None:
    """HIR-9 (F10.5): no Live hiring hook (stage 1-2), or no readable
    config: `hiring: off`, exit 0, nothing read, nothing written, $0."""
    with tempfile.TemporaryDirectory() as tmp:
        s12 = config(tmp, builder.test_set_stage_1_2(), 's12.yaml')
        for name, path in (('stage 1-2', s12), ('no config', os.path.join(tmp, 'missing.yaml'))):
            code, rep, lines, client = replay(tmp, config_path=path)
            check(f'HIR-9 {name} exit', code, 0)
            check(f'HIR-9 {name} first line', lines[0].startswith('hiring: off ('), True)
            check(f'HIR-9 {name} no call', client.sent, [])
            check(f'HIR-9 {name} nothing written', os.path.exists(os.path.join(tmp, 'runs')), False)
            stopped = rep['ledger'].stage('hiring').to_dict()['stopped']
            check(f'HIR-9 {name} stops', sorted({s['reason'] for s in stopped}),
                  ['hiring:bad_input', 'hiring:duplicate', 'hiring:signal_off'])
        check('HIR-9 the reason named', 'no Live sales hook has signal hiring' in replay(tmp, config_path=s12)[2][0], True)


def test_facts_load_and_stay_consistent() -> None:
    """HIR-10 (F10.8): the facts file loads through load_facts and
    facts_for_files; a `none` category with no source_url is valid; two
    passes with different found_at never mix title, board or posted."""
    with tempfile.TemporaryDirectory() as tmp:
        replay(tmp)
        p1 = facts_file(tmp)
        rows = facts_mod.load_facts(p1)
        check('HIR-10 loads', len(rows), 18)
        none_c = [r for r in rows if r['account_id'] == C][0]
        check('HIR-10 none has no source_url', (none_c['name'], none_c['value'], none_c['source_url']),
              ('hiring_category', 'none', ''))
        check('HIR-10 one set', facts_mod.facts_for_files([p1], account_id=A, today=TODAY),
              {'hiring_category': 'hiring', 'hiring_title': 'Leasing Consultant', 'hiring_board': 'LinkedIn',
               'hiring_city': 'Tampa', 'hiring_posted': '2026-10-20'})
        check('HIR-10 expires_at = found_at + 2', {(r['found_at'], r['expires_at']) for r in rows},
              {(TODAY, '2026-10-28')})
        names = {r['name'] for r in rows}
        check('HIR-10 only the hiring names', names <= set(facts_mod.HIRING_FACT_NAMES), True)
        # a later pass on which A shows nothing: its set wins whole, no stale title rides along
        client = hiring.FixtureTreg(FIX)
        drop_entry(client, hiring.JOBS, 'https://www.linkedin.com/company/bayline-residential')
        drop_entry(client, hiring.INDEED, 'company:"Bayline Residential"')
        replay(tmp, client=client, today='2026-10-27', label='fx2')
        p2 = facts_file(tmp, '2026-10-27', 'fx2')
        for order in ([p1, p2], [p2, p1]):
            check(f'HIR-10 latest pass wins whole ({len(order)})',
                  facts_mod.facts_for_files(order, account_id=A, today='2026-10-27'), {'hiring_category': 'none'})
        both = [f for f in facts_mod.load_facts(p1) + facts_mod.load_facts(p2) if f['account_id'] == A]
        check('HIR-10 facts_for over both passes never mixes them',
              facts_mod.facts_for(both, account_id=A, today='2026-10-27'), {'hiring_category': 'none'})
        # a none fact with no source_url passes write_facts too
        out = os.path.join(tmp, 'w.json')
        facts_mod.write_facts(out, 'w', [none_c])
        check('HIR-10 write_facts + load_facts', facts_mod.load_facts(out), [none_c])


def test_linkedin_cited_first() -> None:
    """HIR-11: fresh posts on both boards cite the LinkedIn one (matched by
    page), even when Indeed's is newer."""
    with tempfile.TemporaryDirectory() as tmp:
        _, rep, _, _ = replay(tmp)
        a = accounts(rep)[A]
        check('HIR-11 cited', ((a['cited'] or {}).get('board'), (a['cited'] or {}).get('posted')), ('LinkedIn', '2026-10-20'))
        company_q = [q for q in a['indeed_queries'] if q['q'] == 'company:"Bayline Residential"'][0]
        check('HIR-11 the newer Indeed post was kept too', company_q['kept'], 1)


def test_title_and_city_cleaning() -> None:
    """HIR-12: the role alone, the city alone."""
    for raw, want in (('Leasing Consultant - Sunset View', 'Leasing Consultant'),
                      ('Leasing Consultant (Part-Time) - Overture Kierland', 'Leasing Consultant'),
                      ('Leasing Agent | Bilingual', 'Leasing Agent'),
                      ('Leasing Professional – The Pierpont', 'Leasing Professional'),
                      ('Leasing Agent', 'Leasing Agent')):
        check(f'HIR-12 title {raw!r}', hiring.clean_title(raw), want)
    for loc, want in (('Beaverton, OR 97006', 'Beaverton'), ('Glen Burnie, MD', 'Glen Burnie'),
                      ({'city': 'Sarasota', 'country_code': 'US'}, 'Sarasota'), ('Remote', ''), (None, '')):
        check(f'HIR-12 city {loc!r}', hiring.city_of(loc), want)


def test_existing_facts_file_exits_2() -> None:
    """HIR-13: one label, one run: an existing facts file exits 2 and spends nothing."""
    with tempfile.TemporaryDirectory() as tmp:
        code1 = replay(tmp)[0]
        code2, _, _, client = replay(tmp)
        check('HIR-13 first run', code1, 0)
        check('HIR-13 second run refused', (code2, client.sent), (2, []))


def test_treg_refused() -> None:
    """HIR-14 (F10.4): a 402 from treg gives `hiring:treg_refused` plus the
    alarm, and no call after it; no TREG_TOKEN is the same refusal."""
    refusal = {'status': 402, 'treg_error': True, 'body': {'error': 'insufficient_balance', 'balance_micro': 0}}
    with tempfile.TemporaryDirectory() as tmp:
        client = set_entry(hiring.FixtureTreg(FIX), hiring.D2L, 'cedarpoint.example', refusal)
        code, rep, lines, client = replay(tmp, client=client)
        stops = {a['account_id']: a['stop'] for a in rep['report']['accounts']}
        check('HIR-14 exit 0', code, 0)
        check('HIR-14 alarm first after the price', lines[1].startswith('!!! treg refused (402 balance)'), True)
        check('HIR-14 the refused account and every later one',
              [stops[x] for x in (A, B, C, D, E, F)],
              [None, None, 'hiring:treg_refused', 'hiring:treg_refused', 'hiring:treg_refused', 'hiring:treg_refused'])
        check('HIR-14 no call after the refusal', client.sent[-1], (hiring.D2L, {'domain': 'cedarpoint.example'}))
        check('HIR-14 balanced', rep['balanced'], True)
    with tempfile.TemporaryDirectory() as tmp:
        client = set_entry(hiring.FixtureTreg(FIX), hiring.D2L, 'greystar.com', refusal)
        _, rep, lines, _ = replay(tmp, client=client)
        check('HIR-14 refused in the canary: every account', real_stops(rep), {'hiring:treg_refused'})
        check('HIR-14 ... no canary alarm on top', [x[:24] for x in lines if x.startswith('!!!')],
              ['!!! treg refused (402 ba'])
    saved = os.environ.pop('TREG_TOKEN', None)
    try:
        with tempfile.TemporaryDirectory() as tmp:
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code, rep = hiring.run_hiring(cohorts=[COHORT], label='fx', today=TODAY, apply=True,
                                              config_path=YAML, attio=hiring.FixtureAttio(FIX),
                                              runs_directory=os.path.join(tmp, 'runs'))
            lines = out.getvalue().splitlines()
            check('HIR-14 no token: exit 0', code, 0)
            check('HIR-14 no token: alarm', lines[1].startswith('!!! treg: TREG_TOKEN MISSING'), True)
            check('HIR-14 no token: every account', real_stops(rep), {'hiring:treg_refused'})
    finally:
        if saved is not None:
            os.environ['TREG_TOKEN'] = saved


def test_threads_keep_input_order() -> None:
    """HIR-15: 4 threads give exactly what 1 thread gives, in input order."""
    with tempfile.TemporaryDirectory() as tmp:
        _, r1, l1, _ = replay(tmp, threads=1, label='t1')
        _, r4, l4, _ = replay(tmp, threads=4, label='t4')
        strip = lambda rep: [{k: v for k, v in a.items()} for a in rep['report']['accounts']]
        check('HIR-15 same rows, same order', strip(r4), strip(r1))
        check('HIR-15 same facts', facts_mod.load_facts(facts_file(tmp, label='t4')),
              facts_mod.load_facts(facts_file(tmp, label='t1')))
        check('HIR-15 same summary', l4[1], l1[1])


def test_dry_run() -> None:
    """HIR-16 (F10.1): dry by default: the price line first, nothing called,
    nothing written; the estimate for a 25-account batch is under $0.05."""
    with tempfile.TemporaryDirectory() as tmp:
        code, rep, lines, client = replay(tmp, apply=False)
        check('HIR-16 exit', code, 0)
        check('HIR-16 price line', lines[0], f'hiring: 7 accounts, estimate ${hiring.estimate_usd(7):.4f}, '
                                             'cap $0.05 (treg PAYG)')
        check('HIR-16 dry line', lines[-1].startswith('DRY RUN: nothing read, nothing spent'), True)
        check('HIR-16 no call', client.sent, [])
        check('HIR-16 nothing written', os.path.exists(os.path.join(tmp, 'runs')), False)
    check('HIR-16 25 accounts under $0.05', 0.03 < hiring.estimate_usd(25) < 0.05, True)
    check('HIR-16 worst case leaves room', hiring.canary_worst_usd() + 13 * hiring.worst_case_usd() < 0.05, True)


def test_cli_verify_shape() -> None:
    """HIR-17: the done statement's command, through `python3 -m
    tools.research`: the price line, the summary with both canary sources
    ok, spend $0.0000, exit 0. Runs land in a temp runs dir (the seam)."""
    from . import __main__ as cli
    with tempfile.TemporaryDirectory() as tmp:
        saved, report_mod.RUNS_DIR = report_mod.RUNS_DIR, tmp
        try:
            out = io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
                code = cli.main(['hiring', '--cohort', COHORT, '--label', 'fx-verify', '--fixtures', FIX,
                                 '--today', TODAY, '--apply'])
                again = cli.main(['hiring', '--cohort', COHORT, '--label', 'fx-verify', '--fixtures', FIX,
                                  '--today', TODAY, '--apply'])
                bad_day = cli.main(['hiring', '--cohort', COHORT, '--label', 'x', '--today', '26-10-2026'])
                no_file = cli.main(['hiring', '--cohort', os.path.join(tmp, 'none.txt'), '--label', 'x',
                                    '--config', YAML])
        finally:
            report_mod.RUNS_DIR = saved
        lines = out.getvalue().splitlines()
        check('HIR-17 exit', (code, again, bad_day, no_file), (0, 2, 2, 2))
        check('HIR-17 price line', lines[0].startswith('hiring: 7 accounts, estimate $') and
              lines[0].endswith(', cap $0.05 (treg PAYG)'), True)
        check('HIR-17 summary', lines[1], 'hiring: 6 checked -> hiring 3, none 3 (indeed unknown 2), stopped 3 '
                                          '(bad_input 1, duplicate 1, no_identity 1); canary indeed ok, linkedin ok')
        check('HIR-17 spend', [x for x in lines if x.startswith('spend ')], ['spend $0.0000 over 36 calls (cap $0.05)'])
        check('HIR-17 facts path', os.path.exists(os.path.join(tmp, 'research', '2026-10-26-fx-verify-hiring-facts.json')),
              True)
        check('HIR-17 balanced', any(x.startswith('hiring  arrived 9  passed 6  stopped 3  BALANCED') for x in lines), True)


def test_fixtures_are_what_they_say() -> None:
    """HIR-18: the fixture config is builder output, and the canary reads the
    bodies PROBE-0 recorded."""
    cfg, _ = oc.build(builder.swap_to_stage_3(builder.test_set_stage_1_2()).raw(), '2026-10-26T00:00:00Z')
    with open(YAML) as f:
        check('HIR-18 outreach-copy.yaml == builder stage 3', f.read(), oc.dumps(cfg))
    with tempfile.TemporaryDirectory() as tmp:
        _, _, _, client = replay(tmp)
        check('HIR-18 the canary went first, on the recorded keys', [hiring.request_key(e, b) for e, b in client.sent[:3]],
              ['greystar.com', 'https://www.linkedin.com/company/greystar', 'Greystar leasing consultant'])
        recorded = {e['file'] for e in json.load(open(os.path.join(FIX, 'calls.json')))['calls'] if 'file' in e}
        check('HIR-18 recorded bodies', sorted(recorded), sorted(
            f'live-2026-10-26/{n}' for n in os.listdir(os.path.join(FIX, 'live-2026-10-26'))))


def test_pairs_follow_the_facts() -> None:
    """HIR-19: what the planner does with the facts (pairs.fit, W2): H92 is
    offered at a hiring firm, never at a none firm."""
    from ..planner import pairs
    cfg = oc.load(YAML)
    today = date.fromisoformat(TODAY)
    with tempfile.TemporaryDirectory() as tmp:
        replay(tmp)
        for rid, want in ((A, ['H92x90', 'H92x91']), (C, []), (E, [])):
            got = facts_mod.facts_for_files([facts_file(tmp)], account_id=rid, today=TODAY)
            fit = pairs.fit(cfg, 'L3', got, frozenset(), today)
            check(f'HIR-19 {rid[-2:]} H92 pairs', sorted(f'{h}x{m}' for h, m in fit.options if h == 'H92'), want)


def test_window_union() -> None:
    """HIR-20: the window comes from every Live hiring hook in a live pair:
    the smallest posted_within_days, the union of title_has, the
    intersection of title_not."""
    b = builder.swap_to_stage_3(builder.test_set_stage_1_2())
    for i, entry in enumerate(b._hooks):
        if entry[0] == 'row' and entry[2][0] == 'H92':
            row = list(entry[2])
            row[7] = 'posted_within_days: 30\ntitle_has: leasing agent, leasing consultant\ntitle_not: regional, intern'
            b._hooks[i] = ('row', entry[1], row)
    b.hook('sales', 'H94', 'TEST · Hiring a leasing manager', subject='leasing manager role', status='Live',
           signal_text='A leasing manager role', levels='L4, L3', signal='hiring',
           criteria='posted_within_days: 14\ntitle_has: leasing manager\ntitle_not: intern',
           how_to_write='Name the role.', example='You have a leasing manager role up.',
           reply_notes='Say we saw the post.')
    b.matrix_row('sales', 'H94', 'TEST · Hiring a leasing manager', {'90': 'TRUE'})
    with tempfile.TemporaryDirectory() as tmp:
        win, why = hiring.window(config(tmp, b, 'two.yaml'))
        check('HIR-20 window', (win['days'], win['title_has'], win['title_not'], win['hooks']),
              (14, ['leasing agent', 'leasing consultant', 'leasing manager'], ['intern'], ['H92', 'H94']))
        win, why = hiring.window(stage3(tmp))
        check('HIR-20 stage 3', (win['days'], win['title_has'], win['title_not']),
              (30, ['leasing agent', 'leasing consultant'], []))
        check('HIR-20 stage 1-2 off', hiring.window(config(tmp, builder.test_set_stage_1_2(), 's12.yaml'))[0], None)


def test_linkedin_flags() -> None:
    """HIR-21: linkedin_differs (the domain's page wins), no_linkedin, and a
    failed LinkedIn read is `hiring:linkedin_unknown`, never 'no posts'."""
    with tempfile.TemporaryDirectory() as tmp:
        _, rep, _, client = replay(tmp)
        rows = accounts(rep)
        check('HIR-21 Cedar Point uses the domain page', (rows[C]['linkedin_used'], rows[C]['linkedin_source']),
              ('https://www.linkedin.com/company/cedar-point-property-group', 'domain'))
        check('HIR-21 Northwind falls back to Attio', rows[D]['linkedin_source'], 'attio')
        check('HIR-21 Elm & Ivy has none', (rows[E]['linkedin_used'], 'hiring:no_linkedin' in rows[E]['flags']), ('', True))
    with tempfile.TemporaryDirectory() as tmp:
        client = set_entry(hiring.FixtureTreg(FIX), hiring.JOBS, 'https://www.linkedin.com/company/bayline-residential',
                           {'status': 500, 'body': {'error': 'upstream'}})
        _, rep, _, _ = replay(tmp, client=client)
        a = accounts(rep)[A]
        check('HIR-21 failed read flagged', 'hiring:linkedin_unknown' in a['flags'], True)
        check('HIR-21 ... Indeed still cites', ((a['cited'] or {}).get('board'), a['category']), ('Indeed', 'hiring'))


def test_vocabulary() -> None:
    """HIR-22: every code hiring.py can write is in reasons.py (§3.12)."""
    src = open(hiring.__file__).read()
    import re as _re
    used = set(_re.findall(r"'(hiring:[a-z_]+)'", src))
    known = REASONS['hiring'] | FLAGS['hiring']
    check('HIR-22 unknown codes', sorted(used - known), [])
    for code in ('bad_input', 'duplicate', 'signal_off', 'no_identity', 'cap_reached', 'treg_refused'):
        check(f'HIR-22 stop {code}', f'hiring:{code}' in REASONS['hiring'], True)
    for code in ('linkedin_differs', 'no_linkedin', 'indeed_unknown', 'name_dropped', 'stale_only',
                 'title_rejected', 'canary_failed'):
        check(f'HIR-22 flag {code}', f'hiring:{code}' in FLAGS['hiring'], True)
    check('HIR-22 no model call', any(x in src for x in ('anthropic', 'openrouter', 'complete_json')), False)


def test_no_usable_account() -> None:
    """HIR-23: a cohort with no usable line spends nothing (no canary) and
    raises no alarm."""
    with tempfile.TemporaryDirectory() as tmp:
        bad = os.path.join(tmp, 'bad.txt')
        with open(bad, 'w') as f:
            f.write('# a comment\nnot an id\n')
        code, rep, lines, client = replay(tmp, cohorts=[bad])
        check('HIR-23 exit, no call', (code, client.sent), (0, []))
        check('HIR-23 no alarm', [x for x in lines if x.startswith('!!!')], [])
        check('HIR-23 stopped bad_input', rep['report']['counts']['stopped'], {'bad_input': 1})


def test_posted_date_stays_on_its_row() -> None:
    """HIR-24 (§3.5, F10.7): the posting date is only in hiring_posted's
    evidence. email1 hides that row from the writer but prints every other
    row's evidence and lets its digits through the number check, so no other
    row may carry the date or its parts."""
    import types
    from . import email1
    from .openers import allowed_numbers
    with tempfile.TemporaryDirectory() as tmp:
        replay(tmp)
        rows = facts_mod.load_facts(facts_file(tmp))
        hiring_ids = sorted({r['account_id'] for r in rows if r['name'] == 'hiring_posted'})
        check('HIR-24 hiring accounts in the fixture', len(hiring_ids), 3)
        hook = types.SimpleNamespace(signal='hiring')
        magnet = types.SimpleNamespace(placeholders=())
        for acc in hiring_ids:
            mine = {r['name']: r for r in rows if r['account_id'] == acc}
            posted = mine['hiring_posted']['value']
            check(f'HIR-24 {acc[-1]} hiring_posted evidence keeps the date',
                  posted in mine['hiring_posted']['evidence'], True)
            check(f'HIR-24 {acc[-1]} no other row names the date',
                  [n for n, r in mine.items() if n != 'hiring_posted' and posted in (r.get('evidence') or '')], [])
            shown = email1.signal_rows(hook, magnet, {}, mine)
            text = '\n'.join(email1.fact_line(n, r) for n, r in shown.items())
            check(f'HIR-24 {acc[-1]} the writer never sees the date', (posted in text, 'posted' in text), (False, False))
            parts = set(posted.split('-')) | {posted[5:7].lstrip('0'), posted[8:].lstrip('0')}
            check(f'HIR-24 {acc[-1]} no date part is an allowed number',
                  sorted(parts & set(allowed_numbers(shown))), [])


def _canary_body(name: str, edit) -> dict:
    """A recorded canary body with `edit(row)` applied to every row."""
    with open(os.path.join(FIX, 'live-2026-10-26', name)) as f:
        body = json.load(f)
    for row in body.get('results') or body.get('rows') or []:
        edit(row)
    return body


def test_canary_checks() -> None:
    """HIR-25 (F10.3): a canary source passes only on a fresh Greystar
    leasing post: rows from another LinkedIn page, another Indeed employer,
    or older than the window each fail it."""
    li_key, in_key = hiring.CANARY['linkedin'], hiring.CANARY['indeed_query']
    cases = {
        'linkedin other page': (hiring.JOBS, li_key, 'blitz-jobs-company-greystar.json',
                                lambda r: r.update(company_linkedin_url='https://www.linkedin.com/company/greystar-health'),
                                ('ok', 'failed')),
        'linkedin stale': (hiring.JOBS, li_key, 'blitz-jobs-company-greystar.json',
                           lambda r: r.update(date_posted='2026-01-02 08:00:00+02'), ('ok', 'failed')),
        'indeed other employer': (hiring.INDEED, in_key, 'indeed-search-greystar.json',
                                  lambda r: r.update(company='Greystar Health'), ('failed', 'ok')),
        'indeed stale': (hiring.INDEED, in_key, 'indeed-search-greystar.json',
                         lambda r: r.update(published='2026-01-02T05:00:00Z'), ('failed', 'ok')),
    }
    for label, (endpoint, key, name, edit, want) in cases.items():
        with tempfile.TemporaryDirectory() as tmp:
            client = set_entry(hiring.FixtureTreg(FIX), endpoint, key, {'body': _canary_body(name, edit)})
            code, rep, lines, _ = replay(tmp, client=client)
            canary = rep['report']['canary']
            check(f'HIR-25 {label}', (code, canary['indeed'], canary['linkedin']), (0,) + want)
            check(f'HIR-25 {label} alarm', any(x.startswith('!!! HIRING CANARY FAILED') for x in lines), True)
    with tempfile.TemporaryDirectory() as tmp:
        _, rep, _, _ = replay(tmp)
        canary = rep['report']['canary']
        check('HIR-25 the recorded bodies pass', (canary['indeed'], canary['linkedin']), ('ok', 'ok'))


def test_signal_off_empty_cohort() -> None:
    """HIR-26 (F10.5, the digest re-check): `--cohort /dev/null` with the
    stage 1-2 config (H90/H91 Live, H92 Idea) prints `hiring: off`, reads
    nothing, writes nothing, spends nothing, exit 0. The window is checked
    before the cohort, so an empty or unreadable cohort with the signal off
    is 0 accounts, never an error; with the signal on it still exits 2."""
    from . import __main__ as cli
    with tempfile.TemporaryDirectory() as tmp:
        s12 = config(tmp, builder.test_set_stage_1_2(), 's12.yaml')
        cfg = oc.load(s12)
        check('HIR-26 stage 1-2 config', ({h.id: h.status for h in cfg.hooks.values() if h.id in ('H90', 'H91', 'H92')},
                                          [h.id for h in cfg.hooks.values() if h.live and h.signal == 'hiring']),
              ({'H90': 'live', 'H91': 'live', 'H92': 'idea'}, []))
        saved, report_mod.RUNS_DIR = report_mod.RUNS_DIR, os.path.join(tmp, 'runs')
        class Never:  # building a treg client or an Attio reader fails the test
            def __init__(self, *a, **k):
                raise AssertionError('a reader was built')
            from_env = classmethod(lambda cls, *a, **k: cls())
        saved_treg, saved_attio = hiring.TregClient, hiring.Attio
        hiring.TregClient = hiring.Attio = Never
        try:
            runs = []
            for cohort in (os.devnull, os.path.join(tmp, 'none.txt')):
                out = io.StringIO()
                with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
                    code = cli.main(['hiring', '--cohort', cohort, '--label', 'noop-hiring', '--cap-usd', '0.05',
                                     '--config', s12])
                runs.append((code, out.getvalue().splitlines()))
            out = io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
                on = cli.main(['hiring', '--cohort', os.devnull, '--label', 'noop-hiring', '--config', YAML])
        finally:
            report_mod.RUNS_DIR = saved
            hiring.TregClient, hiring.Attio = saved_treg, saved_attio
        for name, (code, lines) in zip(('/dev/null', 'missing file'), runs):
            check(f'HIR-26 {name} exit 0', code, 0)
            check(f'HIR-26 {name} off line', lines[0].startswith('hiring: off (no Live sales hook has signal hiring')
                  and '; 0 accounts, nothing read, nothing written, $0' in lines[0], True)
            check(f'HIR-26 {name} no estimate, no spend', [x for x in lines if 'estimate' in x or x.startswith('spend')], [])
        check('HIR-26 nothing written', os.path.exists(os.path.join(tmp, 'runs')), False)
        check('HIR-26 signal on: an empty cohort is still bad input', on, 2)
        with contextlib.redirect_stdout(io.StringIO()):
            code, rep = hiring.run_hiring(cohorts=[os.devnull], label='noop-hiring', config_path=s12,
                                          runs_directory=os.path.join(tmp, 'runs'))
        check('HIR-26 ledger balanced with 0 accounts', (code, rep['ledger'].balanced()), (0, True))


TESTS = [test_exact_name_match, test_generic_variants_dropped, test_other_company_rows_dropped,
         test_title_rules, test_stale_only, test_indeed_empty_is_unknown, test_canary_failed,
         test_cap_stops_later_accounts, test_signal_off, test_facts_load_and_stay_consistent,
         test_linkedin_cited_first, test_title_and_city_cleaning, test_existing_facts_file_exits_2,
         test_treg_refused, test_threads_keep_input_order, test_dry_run, test_cli_verify_shape,
         test_fixtures_are_what_they_say, test_pairs_follow_the_facts, test_window_union,
         test_linkedin_flags, test_vocabulary, test_no_usable_account, test_posted_date_stays_on_its_row,
         test_canary_checks, test_signal_off_empty_cohort]


def main() -> int:
    with no_network():
        for fn in TESTS:
            before = len(FAILURES)
            try:
                fn()
            except Exception as e:  # noqa: BLE001 - a crash is a failure, not an abort
                FAILURES.append(f'{fn.__name__} raised {type(e).__name__}: {e}')
            if len(FAILURES) == before:
                PASSED.append(fn.__name__)
    if FAILURES:
        print(f'{len(FAILURES)} FAILED')
        for f in FAILURES:
            print(f'  - {f}')
        return 1
    print(f'all {len(TESTS)} hiring tests passed (HIR-1..{len(TESTS)})')
    return 0


if __name__ == '__main__':
    sys.exit(main())
