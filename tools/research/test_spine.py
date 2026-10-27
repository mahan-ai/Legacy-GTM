"""
Fixture tests for tools/research's non-model spine: reasons.py, state.py,
intake.py, exa.py, discover.py, and the pieces of __main__.py that don't
need identify/write/judge/stamp to exist yet.

    python3 -m tools.research.test_spine

Same `check(label, got, want)` / `FAILURES` idiom as tools/ingest/test_ledger.py.
Zero network: every discover-stage test uses either `Exa(offline=True)` or
the tiny in-file `_FakeExa` below, never a monkeypatched `urllib`. Every
write happens inside a `tempfile.TemporaryDirectory()`.

Groups, matching the plan's fixture list:
  INT-1..INT-10  intake's precedence chain and its two flags
  EXA-1..EXA-3   exa.py's own pure credits-refusal classification (402,
                 NO_MORE_CREDITS/"credits limit" bodies, and the negative
                 case) — tested directly, never via urllib or the network
  DIS-1..DIS-16  discover's stops, its one flag, two "don't miscode this"
                 cases (a query that returns nothing isn't an error; a
                 mid-person budget death isn't a first-query one), the
                 vendor-message detail on api_error/credits_exhausted, the
                 cross-person short-circuit once credits are exhausted, the
                 per-person search cap, the two-shapes-of-strong-evidence
                 early-stop rule (own domain / named article), and exact
                 vs. estimated per-search cost accounting
  VOC-1..VOC-3   the closed vocabulary itself: ledger(), the stage-key
                 shape, and the exact codes
  REP-1..REP-2   the run directory / state.json contract and a real,
                 persisted run report
plus a parse_source/detect_shape sweep across all three source shapes, the
pure discover helpers (nickname, queries_for, build_pack), and the mandatory
answer-key hygiene test against the real batch 4 file.
"""
from __future__ import annotations

import argparse
import contextlib
import io
import json
import os
import sys
import tempfile

from ..ingest.ledger import LedgerError, Stage
from ..ingest.report import now_iso, write_report
from . import __main__ as cli
from . import discover as discover_mod
from . import exa as exa_mod
from . import state as state_mod
from .exa import Exa, ExaCreditsExhausted, ExaError
from .intake import detect_shape, enrich_from_attio, intake, parse_source
from .reasons import FLAGS, REASONS, RESEARCH_STAGES
from .reasons import ledger as build_ledger
from .state import Person, RunDir, find_run, open_run, slug, stop_row

FAILURES: list[str] = []


def check(label: str, got, want) -> None:
    if got != want:
        FAILURES.append(f"{label}\n     got  {got!r}\n     want {want!r}")


def raises(fn) -> str | None:
    """Runs fn(); returns the LedgerError message, or None if it didn't raise."""
    try:
        fn()
    except LedgerError as e:
        return str(e)
    return None


def raises_value_error(fn) -> bool:
    try:
        fn()
    except ValueError:
        return True
    return False


def raises_file_not_found(fn) -> bool:
    try:
        fn()
    except FileNotFoundError:
        return True
    return False


def _repo_root() -> str:
    # tools/research/test_spine.py -> tools/research -> tools -> repo root,
    # the same three-dirnames-up rule state.py and report.py both use.
    return os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def _mk_person(key: str, **over) -> Person:
    base = dict(key=key, name='Jane Doe', company='Acme LLC', domain='acme.com',
                title='CEO', city='Austin', email='jane@acme.com', record_id='rec_1',
                lane='Podcast', hook_status='', target_level='L4')
    base.update(over)
    return Person(**base)


def _fresh_state() -> dict:
    return {'people': {}, 'dig_list': [], 'cost': {'exa_searches': 0, 'exa_usd': 0.0}}


def _hit(text: str = 'some evidence text', url: str = 'https://example.com/a',
         score: float = 1.0) -> dict:
    return {'title': 'T', 'url': url, 'publishedDate': '', 'author': '',
            'text': text, 'score': score}


class _FakeExa:
    """A tiny in-file fake exposing search(), per the unit spec — never a
    monkeypatched urllib. Each call consumes the next item of `steps`: a
    list of hit dicts is a normal answer, an Exception instance is raised
    (an ExaError, typically) exactly as the real client would raise it.

    `costs` optionally supplies the real `Exa.last_cost` a matching real
    call would have set — `costs[i]` (or None) for the i-th successful
    call, `None` for every call past the end of the list. This mirrors the
    real client's public `last_cost` attribute so discover.py's
    `getattr(exa, 'last_cost', None)` read exercises the same code path a
    real Exa instance would hit; a caller that never passes `costs` gets
    `last_cost` always None, i.e. discover.py always falls back to the
    flat per-search estimate — the pre-existing behaviour every fixture
    above this one already assumes."""

    def __init__(self, steps: list, costs: list | None = None) -> None:
        self._steps = list(steps)
        self._costs = list(costs) if costs is not None else None
        self._i = 0
        self.calls: list[str] = []
        # One entry per successful (non-raising) call, the `num_results`
        # discover.py actually passed through -- `None` means "use the
        # client's own configured default", `2` means the adaptive
        # downshift (DIS-15/16) overrode it for that call.
        self.num_results_calls: list[int | None] = []
        self.last_cost: float | None = None

    def search(self, query: str, *, num_results: int | None = None) -> list[dict]:
        self.calls.append(query)
        self.num_results_calls.append(num_results)
        idx = self._i
        step = self._steps[idx] if idx < len(self._steps) else []
        self._i += 1
        if isinstance(step, Exception):
            raise step
        self.last_cost = (self._costs[idx]
                           if self._costs is not None and idx < len(self._costs) else None)
        return step


# ------------------------------------------------------------- intake shapes

def test_parse_source_shapes() -> None:
    hook_snapshot = {
        'a@b.com': {
            'name': 'A B', 'title': 'CEO', 'target_level': 'L4',
            # the answer-key fields: parse_source must never read these.
            'hook': 'leaked', 'angle': 'leaked', 'topic': 'leaked', 'evidence': 'leaked',
        }
    }
    check('detect_shape: email-keyed dict is hook_snapshot',
          detect_shape(hook_snapshot), 'hook_snapshot')
    people = parse_source(hook_snapshot)
    check('parse_source hook_snapshot: one person out', len(people), 1)
    p = people[0]
    check('parse_source hook_snapshot: name/title/target_level/email kept',
          (p.name, p.title, p.target_level, p.email), ('A B', 'CEO', 'L4', 'a@b.com'))
    check('parse_source hook_snapshot: domain comes from the email key', p.domain, 'b.com')
    for leaked_field in ('hook', 'angle', 'topic', 'evidence'):
        check(f'parse_source hook_snapshot: Person has no {leaked_field} field at all',
              hasattr(p, leaked_field), False)

    person_list = [{'name': 'C D', 'email': 'c@d.com', 'company': 'D Inc', 'title': 'COO',
                    'city': 'Boise', 'lane': 'Podcast', 'target_level': 'L3'}]
    check('detect_shape: list of dicts is person_list', detect_shape(person_list), 'person_list')
    p2 = parse_source(person_list)[0]
    check('parse_source person_list: fields carried through',
          (p2.name, p2.company, p2.city, p2.lane), ('C D', 'D Inc', 'Boise', 'Podcast'))

    id_list = ['e@f.com']
    check('detect_shape: list of strings is id_list', detect_shape(id_list), 'id_list')
    p3 = parse_source(id_list)[0]
    check('parse_source id_list: keyed and domained by the email',
          (p3.key, p3.email, p3.domain), ('e@f.com', 'e@f.com', 'f.com'))

    check('detect_shape: a dict without "name" in its values raises',
          raises_value_error(lambda: detect_shape({'x@y.com': {'title': 'CEO'}})), True)
    check('detect_shape: a mixed list raises',
          raises_value_error(lambda: detect_shape([{'a': 1}, 'b'])), True)

    same = enrich_from_attio(list(people), None)
    check('enrich_from_attio(None) is a pass-through, not a crash', same, people)


# ------------------------------------------------------------- INT-1..INT-10

def test_intake_fixtures() -> None:
    # INT-1 duplicate: two rows sharing a key in the same call.
    stage = Stage('intake', REASONS['intake'], FLAGS['intake'])
    state = _fresh_state()
    a = _mk_person('dup-key')
    b = _mk_person('dup-key', email='other@acme.com')
    passed = intake([a, b], stage, state)
    check('INT-1 duplicate: first of a repeated key passes', a in passed, True)
    dup_stops = [s for s in stage._stopped if s.reason == 'intake:duplicate']
    check('INT-1 duplicate: exactly one duplicate stop', len(dup_stops), 1)
    check('INT-1 duplicate: detail names the repeated key', dup_stops[0].detail, 'dup-key')
    check('INT-1 duplicate: only one row (the first) actually passed', len(passed), 1)
    check('INT-1 duplicate: ledger balances', stage.balance(), None)

    # INT-2 no usable name.
    stage = Stage('intake', REASONS['intake'], FLAGS['intake'])
    state = _fresh_state()
    passed = intake([_mk_person('int-2', name='')], stage, state)
    check('INT-2 no_name: nobody passes', passed, [])
    check('INT-2 no_name: reason', stage._stopped[0].reason, 'intake:no_name')

    # INT-3 hook already approved.
    stage = Stage('intake', REASONS['intake'], FLAGS['intake'])
    state = _fresh_state()
    passed = intake([_mk_person('int-3', hook_status='approved')], stage, state)
    check('INT-3 hook_approved: nobody passes', passed, [])
    check('INT-3 hook_approved: reason', stage._stopped[0].reason, 'intake:hook_approved')

    # INT-4 another lane.
    stage = Stage('intake', REASONS['intake'], FLAGS['intake'])
    state = _fresh_state()
    passed = intake([_mk_person('int-4', lane='Direct Sale')], stage, state)
    check('INT-4 other_lane: nobody passes', passed, [])
    check('INT-4 other_lane: reason', stage._stopped[0].reason, 'intake:other_lane')
    check('INT-4 other_lane: detail carries the lane', stage._stopped[0].detail, 'Direct Sale')

    # INT-5 target_level set, but not L3/L4.
    stage = Stage('intake', REASONS['intake'], FLAGS['intake'])
    state = _fresh_state()
    passed = intake([_mk_person('int-5', target_level='L2')], stage, state)
    check('INT-5 not_target_level: nobody passes', passed, [])
    check('INT-5 not_target_level: reason', stage._stopped[0].reason, 'intake:not_target_level')
    check('INT-5 not_target_level: detail carries the level', stage._stopped[0].detail, 'L2')

    # INT-6 no company and no domain.
    stage = Stage('intake', REASONS['intake'], FLAGS['intake'])
    state = _fresh_state()
    passed = intake([_mk_person('int-6', company='', domain='')], stage, state)
    check('INT-6 no_company: nobody passes', passed, [])
    check('INT-6 no_company: reason', stage._stopped[0].reason, 'intake:no_company')

    # INT-7 passes with no city -> flagged, never stopped.
    stage = Stage('intake', REASONS['intake'], FLAGS['intake'])
    state = _fresh_state()
    p7 = _mk_person('int-7', city='')
    passed = intake([p7], stage, state)
    check('INT-7 no_city still passes', passed, [p7])
    check('INT-7 flagged intake:no_city',
          [f.reason for f in stage._flags if f.id == 'int-7'], ['intake:no_city'])
    check('INT-7 written into state', 'int-7' in state['people'], True)

    # INT-8 passes with no record_id -> flagged.
    stage = Stage('intake', REASONS['intake'], FLAGS['intake'])
    state = _fresh_state()
    p8 = _mk_person('int-8', record_id='')
    passed = intake([p8], stage, state)
    check('INT-8 no_record still passes', passed, [p8])
    check('INT-8 flagged intake:no_record',
          [f.reason for f in stage._flags if f.id == 'int-8'], ['intake:no_record'])

    # INT-9 a fully clean row: '' lane is allowed, no flags at all.
    stage = Stage('intake', REASONS['intake'], FLAGS['intake'])
    state = _fresh_state()
    p9 = _mk_person('int-9', lane='')
    passed = intake([p9], stage, state)
    check('INT-9 passes cleanly', passed, [p9])
    check('INT-9 carries no flags', stage._flags, [])
    check('INT-9 lands in state at status intake', state['people']['int-9']['status'], 'intake')
    check('INT-9 ledger balances', stage.balance(), None)

    # INT-10 precedence: every later check would also fail, but
    # intake:hook_approved is checked first, so it's the only reason given.
    stage = Stage('intake', REASONS['intake'], FLAGS['intake'])
    state = _fresh_state()
    p10 = _mk_person('int-10', hook_status='approved', lane='Direct Sale',
                      target_level='L1', company='', domain='')
    intake([p10], stage, state)
    check('INT-10 precedence: hook_approved wins over lane/level/company',
          stage._stopped[0].reason, 'intake:hook_approved')

    # plan-spec INT-7: clean L4, outreach_track blank, hook_status literally
    # 'none' (not just '') -> passes. 'none' is a real Attio option value,
    # not a Python falsy sentinel, so this has to be checked against the
    # literal string, not just an empty hook_status.
    stage = Stage('intake', REASONS['intake'], FLAGS['intake'])
    state = _fresh_state()
    p_spec7 = _mk_person('int-spec-7', lane='', hook_status='none', target_level='L4')
    passed = intake([p_spec7], stage, state)
    check('plan INT-7: hook_status "none" (literal) passes', passed, [p_spec7])
    check('plan INT-7: no stops', stage._stopped, [])

    # plan-spec INT-8: clean L4, outreach_track 'Podcast', hook_status
    # 'draft' -> passes (same lane, a redraft is allowed — only an already
    # 'approved' hook stops the row).
    stage = Stage('intake', REASONS['intake'], FLAGS['intake'])
    state = _fresh_state()
    p_spec8 = _mk_person('int-spec-8', lane='Podcast', hook_status='draft', target_level='L4')
    passed = intake([p_spec8], stage, state)
    check('plan INT-8: same-lane redraft (hook_status draft) passes', passed, [p_spec8])
    check('plan INT-8: no stops', stage._stopped, [])

    # plan-spec INT-9: outreach_track 'Advisor' -> stop intake:other_lane.
    # Documents the "Advisor is not Mentorship" decision
    # (tools/research/docs/known-issues.md, "things that will bite you again" — this
    # tool never writes 'Advisor' until Luka rules on it, and intake must
    # not silently treat an Advisor-lane person as ours either).
    stage = Stage('intake', REASONS['intake'], FLAGS['intake'])
    state = _fresh_state()
    p_spec9 = _mk_person('int-spec-9', lane='Advisor')
    passed = intake([p_spec9], stage, state)
    check('plan INT-9: Advisor lane stops', passed, [])
    check('plan INT-9: reason is intake:other_lane', stage._stopped[0].reason, 'intake:other_lane')
    check('plan INT-9: detail carries "Advisor"', stage._stopped[0].detail, 'Advisor')


# --------------------------------------------------------------- EXA-1..EXA-3

def test_exa_credits_classification() -> None:
    """`_is_credits_refusal` is exa.py's own pure classification of a
    vendor credits refusal — called directly here, never through urllib or
    the network (exa.py's rule), so the exact defect that slipped through
    on 2026-09-14 (a 402 body carrying NO_MORE_CREDITS) is pinned down at
    the source, not just at whatever discover.py happens to do with it."""
    check('EXA-1 HTTP 402 is always a credits refusal, any body',
          exa_mod._is_credits_refusal(402, 'anything, even unrelated text'), True)
    check('EXA-2 a NO_MORE_CREDITS tag in the body is a credits refusal '
          'even on a non-402 status',
          exa_mod._is_credits_refusal(400, '{"tag":"NO_MORE_CREDITS"}'), True)
    check('EXA-2 "credits limit" phrasing is a credits refusal too',
          exa_mod._is_credits_refusal(429, 'You have exceeded your credits limit.'), True)
    check('EXA-3 a genuine 500 with an unrelated body is not a credits refusal',
          exa_mod._is_credits_refusal(500, 'Internal Server Error'), False)
    check('EXA-3 a genuine 404 with an unrelated body is not a credits refusal',
          exa_mod._is_credits_refusal(404, 'Not Found'), False)


# ------------------------------------------------------- discover: pure helpers

def test_discover_helpers() -> None:
    check('nickname: thomas -> Tom', discover_mod.nickname('Thomas'), 'Tom')
    check('nickname: no mapping returns the name unchanged',
          discover_mod.nickname('Xavier'), 'Xavier')
    check('nickname: strips whitespace before mapping',
          discover_mod.nickname('  Michael  '), 'Mike')

    p = _mk_person('q-1', name='Xavier Diaz', company='Acme LLC', domain='acme.com',
                    city='Austin')
    qs = discover_mod.queries_for(p)
    check('queries_for: exactly six pairs', len(qs), 6)
    check('queries_for: shapes in QUERY_SHAPES order',
          [shape for shape, _ in qs], list(discover_mod.QUERY_SHAPES))
    check('queries_for: name_company', qs[0][1], '"Xavier Diaz" Acme LLC')
    check('queries_for: interview', qs[1][1], '"Xavier Diaz" Acme LLC interview')
    check('queries_for: podcast', qs[2][1], '"Xavier Diaz" Acme LLC podcast episode')
    check('queries_for: linkedin', qs[3][1], '"Xavier Diaz" Acme LLC site:linkedin.com')
    check('queries_for: news_award prefers city over anchor',
          qs[4][1], '"Xavier Diaz" Austin award OR news')
    check('queries_for: no known nickname -> empty query, never sent',
          qs[5], ('nickname', ''))

    p2 = _mk_person('q-2', name='Thomas Reilly', company='Acme LLC', domain='acme.com')
    qs2 = discover_mod.queries_for(p2)
    check('queries_for: a real nickname produces a real sixth query',
          qs2[5], ('nickname', '"Tom Reilly" Acme LLC'))

    p3 = _mk_person('q-3')
    hits = {
        'name_company': [
            {'title': 'A', 'url': 'https://Example.com/a/', 'text': 'x' * 20, 'score': 1},
            {'title': 'B', 'url': '', 'text': '', 'score': 5},  # empty text: dropped
        ],
        'interview': [
            {'title': 'C', 'url': 'http://www.example.com/a', 'text': 'dup of a', 'score': 9},
            {'title': 'D', 'url': 'https://example.com/d', 'text': 'y' * 20, 'score': 2},
        ],
    }
    pack = discover_mod.build_pack(p3, hits, budget_chars=100000, per_hit_chars=10)
    urls = [h['url'] for h in pack['hits']]
    check('build_pack: dedupes scheme/www/trailing-slash variants of the same url',
          'http://www.example.com/a' in urls, False)
    check('build_pack: keeps the first shape to find a url',
          urls[0], 'https://Example.com/a/')
    check('build_pack: drops empty-text hits', len(pack['hits']), 2)
    check('build_pack: truncates text to per_hit_chars', pack['hits'][0]['text'], 'x' * 10)
    check('build_pack: shapes_with_hits records both shapes that answered',
          pack['shapes_with_hits'], ['name_company', 'interview'])

    check('build_pack: searched lists only the shapes that actually ran (2026-10-23)',
          [shape for shape, _ in pack['searched']], ['name_company', 'interview'])

    # identify prompt shows the searched queries and the Exa budget (19-exa-cost-trim.md)
    from . import identify as identify_mod
    with tempfile.TemporaryDirectory() as tmp:
        run = RunDir(run_id='t', label='t', root=tmp)
        run.ensure()
        with open(run.pack_path('q-3'), 'w') as f:
            json.dump(pack, f)
        st = {'people': {'q-3': {'status': 'researched', 'person': {'name': 'Q Three', 'company': 'Example'}}}}
        prompt = open(identify_mod.prepare(run, st)[0]).read()
        check('identify prompt: lists already-searched queries',
              "Already searched (don't run these again):" in prompt and pack['searched'][0][1] in prompt, True)
        check('identify prompt: carries the 4-call budget', 'At most 4 Exa calls per person' in prompt, True)
        legacy = dict(pack)
        legacy.pop('searched')
        with open(run.pack_path('q-3'), 'w') as f:
            json.dump(legacy, f)
        prompt = open(identify_mod.prepare(run, st)[0]).read()
        check('identify prompt: a pre-2026-10-23 pack lists no searched queries',
              "Already searched (don't run these again):" in prompt, False)

    tight = discover_mod.build_pack(p3, hits, budget_chars=1, per_hit_chars=10)
    check('build_pack: an impossible budget empties the pack rather than crash',
          tight['hits'], [])


# ------------------------------------------------------------- DIS-1..DIS-7

def test_discover_stage_fixtures() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        run = RunDir(run_id='dis-test', label='dis-test', root=tmp)
        run.ensure()

        def _seed(state: dict, p: Person) -> None:
            state['people'][p.key] = {'person': p.to_json(), 'status': 'intake'}

        # DIS-1: no non-empty query was even produced for this person.
        stage = Stage('discover', REASONS['discover'], FLAGS['discover'])
        state = _fresh_state()
        p = _mk_person('dis-1', name='Jordan Vasquez')
        _seed(state, p)
        original = discover_mod.queries_for
        discover_mod.queries_for = lambda person: [(s, '') for s in discover_mod.QUERY_SHAPES]
        try:
            discover_mod.discover([p], _FakeExa([]), run, stage, state)
        finally:
            discover_mod.queries_for = original
        check('DIS-1 no_query stops', stage._stopped[0].reason, 'discover:no_query')
        check('DIS-1 ledger balances', stage.balance(), None)

        # DIS-2: every query for this person raises.
        stage = Stage('discover', REASONS['discover'], FLAGS['discover'])
        state = _fresh_state()
        p = _mk_person('dis-2', name='Jordan Vasquez')
        _seed(state, p)
        discover_mod.discover([p], _FakeExa([ExaError('boom')] * 5), run, stage, state)
        check('DIS-2 api_error stops', stage._stopped[0].reason, 'discover:api_error')

        # DIS-3: the budget is already gone at this person's very first query.
        stage = Stage('discover', REASONS['discover'], FLAGS['discover'])
        state = _fresh_state()
        p = _mk_person('dis-3', name='Jordan Vasquez')
        _seed(state, p)
        exa = _FakeExa([ExaError('budget exhausted: max_searches=5')] * 5)
        discover_mod.discover([p], exa, run, stage, state)
        check('DIS-3 budget_exhausted stops',
              stage._stopped[0].reason, 'discover:budget_exhausted')

        # DIS-4: every query answers, but nothing usable comes back.
        stage = Stage('discover', REASONS['discover'], FLAGS['discover'])
        state = _fresh_state()
        p = _mk_person('dis-4', name='Jordan Vasquez')
        _seed(state, p)
        discover_mod.discover([p], _FakeExa([[], [], [], [], []]), run, stage, state)
        check('DIS-4 empty_pack stops', stage._stopped[0].reason, 'discover:empty_pack')
        check('DIS-4 the key joins the dig list', p.key in state['dig_list'], True)

        # DIS-5: fewer than three shapes answer -> passes, flagged.
        stage = Stage('discover', REASONS['discover'], FLAGS['discover'])
        state = _fresh_state()
        p = _mk_person('dis-5', name='Jordan Vasquez')
        _seed(state, p)
        exa = _FakeExa([[_hit(url='https://a.com/1')], [_hit(url='https://a.com/2')],
                        [], [], []])
        discover_mod.discover([p], exa, run, stage, state)
        check('DIS-5 passes despite thin coverage', p.key in stage._passed, True)
        check('DIS-5 flagged discover:partial_shapes',
              [f.reason for f in stage._flags if f.id == p.key], ['discover:partial_shapes'])

        # DIS-6: a normal pass, three-plus shapes answer, no flag, pack on disk.
        stage = Stage('discover', REASONS['discover'], FLAGS['discover'])
        state = _fresh_state()
        p = _mk_person('dis-6', name='Jordan Vasquez')
        _seed(state, p)
        exa = _FakeExa([[_hit(url='https://a.com/1')], [_hit(url='https://a.com/2')],
                        [_hit(url='https://a.com/3')], [], []])
        packs = discover_mod.discover([p], exa, run, stage, state)
        check('DIS-6 passes cleanly', p.key in stage._passed, True)
        check('DIS-6 no partial_shapes flag when 3+ shapes answer', stage._flags, [])
        check('DIS-6 status advances to researched',
              state['people'][p.key]['status'], 'researched')
        check('DIS-6 pack written to disk', os.path.exists(run.pack_path(p.key)), True)
        check('DIS-6 state records the pack path relative to the run root',
              state['people'][p.key]['pack'], os.path.join('packs', f'{slug(p.key)}.json'))
        check('DIS-6 discover() returns this person\'s pack', p.key in packs, True)

        # plan-spec DIS-1: all six shapes return hits -> pack written to
        # run.pack_path(key), the row passes, and pack['chars'] <= 12000
        # (build_pack's default budget_chars). The per-person cap defaults
        # to 3 now (see DIS-11 below), so this fixture — whose whole point
        # is proving all six shapes CAN land in one pack — explicitly asks
        # for all six.
        stage = Stage('discover', REASONS['discover'], FLAGS['discover'])
        state = _fresh_state()
        # 'Thomas' has a known nickname ('Tom'), so all six queries_for()
        # pairs are non-empty and all six shapes actually get searched.
        p = _mk_person('dis-spec-1', name='Thomas Reilly')
        _seed(state, p)
        exa = _FakeExa([[_hit(url=f'https://a.com/{i}')] for i in range(6)])
        discover_mod.discover([p], exa, run, stage, state, max_searches_per_person=6)
        check('plan DIS-1: passes with all six shapes answering',
              p.key in stage._passed, True)
        check('plan DIS-1: pack file exists on disk',
              os.path.exists(run.pack_path(p.key)), True)
        with open(run.pack_path(p.key)) as f:
            on_disk = json.load(f)
        check('plan DIS-1: pack chars <= 12000', on_disk['chars'] <= 12000, True)
        check('plan DIS-1: all six shapes recorded as answering',
              len(on_disk['shapes_with_hits']), 6)

        # plan-spec DIS-7: a single 60,000-character hit is truncated to
        # per_hit_chars and the serialised pack still fits budget_chars —
        # exercised through discover() end to end, not just build_pack().
        stage = Stage('discover', REASONS['discover'], FLAGS['discover'])
        state = _fresh_state()
        p = _mk_person('dis-spec-7', name='Jordan Vasquez')
        _seed(state, p)
        huge_hit = _hit(text='z' * 60000, url='https://big.com/piece')
        exa = _FakeExa([[huge_hit], [], [], [], []])
        discover_mod.discover([p], exa, run, stage, state)
        with open(run.pack_path(p.key)) as f:
            huge_pack = json.load(f)
        check('plan DIS-7: pack chars stay within the 12000 budget',
              huge_pack['chars'] <= 12000, True)
        check('plan DIS-7: the one hit is truncated to at most per_hit_chars (1200)',
              len(huge_pack['hits'][0]['text']) <= 1200, True)

        # DIS-7 (this file's own numbering): the budget dies partway through,
        # never at query zero - must not be miscoded as discover:budget_exhausted.
        stage = Stage('discover', REASONS['discover'], FLAGS['discover'])
        state = _fresh_state()
        p = _mk_person('dis-7', name='Jordan Vasquez')
        _seed(state, p)
        exa = _FakeExa([
            [_hit(url='https://a.com/1')], [_hit(url='https://a.com/2')],
            [_hit(url='https://a.com/3')],
            ExaError('budget exhausted: max_searches=3'),
            ExaError('budget exhausted: max_searches=3'),
        ])
        discover_mod.discover([p], exa, run, stage, state)
        check('DIS-7 not miscoded as budget_exhausted', p.key in stage._stopped_ids, False)
        check('DIS-7 passes on the hits it did collect', p.key in stage._passed, True)

        # DIS-8: Exa refuses this person's very first query for lack of
        # credits (the 2026-09-14 defect: a 402 body carrying NO_MORE_CREDITS)
        # -> a distinct stop, never discover:api_error, and the vendor's own
        # message travels through as the stop's detail rather than an empty
        # string. Also proves the within-person short-circuit: a credits
        # refusal on query 1 must not spend the remaining four shapes.
        stage = Stage('discover', REASONS['discover'], FLAGS['discover'])
        state = _fresh_state()
        p = _mk_person('dis-8', name='Jordan Vasquez')
        _seed(state, p)
        vendor_msg = ('{"error":"You have exceeded your credits limit...",'
                       '"tag":"NO_MORE_CREDITS"}')
        exa = _FakeExa([ExaCreditsExhausted(vendor_msg)])
        discover_mod.discover([p], exa, run, stage, state)
        check('DIS-8 credits_exhausted stops, not api_error',
              stage._stopped[0].reason, 'discover:credits_exhausted')
        check('DIS-8 detail carries the vendor message verbatim',
              stage._stopped[0].detail, vendor_msg)
        check('DIS-8 stops after the first query - no hammering this '
              "person's own remaining shapes", len(exa.calls), 1)

        # DIS-9: every query raises a generic (non-credits) ExaError, as a
        # 500 would -> discover:api_error same as DIS-2, but now also
        # proving the vendor's error text travels through as the stop's
        # detail instead of being dropped on the floor.
        stage = Stage('discover', REASONS['discover'], FLAGS['discover'])
        state = _fresh_state()
        p = _mk_person('dis-9', name='Jordan Vasquez')
        _seed(state, p)
        server_msg = 'POST /search -> 500: Internal Server Error'
        exa = _FakeExa([ExaError(server_msg)] * 5)
        discover_mod.discover([p], exa, run, stage, state)
        check('DIS-9 api_error stops', stage._stopped[0].reason, 'discover:api_error')
        check('DIS-9 detail carries str(e)', stage._stopped[0].detail, server_msg)

        # DIS-10: once one person's call comes back credits-exhausted, every
        # later person in the SAME discover() call is stopped the same way
        # without one further call to Exa - tools/CLAUDE.md's "instead of
        # hammering the API" for the credits case. Only one step is queued
        # in the fake, so if the short-circuit ever regressed, _FakeExa
        # would fall back to returning [] for people 2 and 3 (its documented
        # past-the-end behaviour) rather than raising again — which would
        # silently miscode them as discover:empty_pack instead. Checking
        # both the reasons AND the call count catches that regression
        # either way.
        stage = Stage('discover', REASONS['discover'], FLAGS['discover'])
        state = _fresh_state()
        p1 = _mk_person('dis-10-a', name='Jordan Vasquez')
        p2 = _mk_person('dis-10-b', name='Alex Rivera')
        p3 = _mk_person('dis-10-c', name='Sam Okafor')
        for person in (p1, p2, p3):
            _seed(state, person)
        vendor_msg2 = 'You have exceeded your credits limit...'
        exa = _FakeExa([ExaCreditsExhausted(vendor_msg2)])
        discover_mod.discover([p1, p2, p3], exa, run, stage, state)
        reasons = {s.id: s.reason for s in stage._stopped}
        details = {s.id: s.detail for s in stage._stopped}
        check('DIS-10 all three stopped credits_exhausted', reasons, {
            p1.key: 'discover:credits_exhausted',
            p2.key: 'discover:credits_exhausted',
            p3.key: 'discover:credits_exhausted',
        })
        check('DIS-10 all three carry the same vendor detail', details, {
            p1.key: vendor_msg2, p2.key: vendor_msg2, p3.key: vendor_msg2,
        })
        check('DIS-10 Exa was called exactly once total across all three '
              'people - no hammering', len(exa.calls), 1)
        check('DIS-10 ledger still balances', stage.balance(), None)

        # DIS-11: the per-person search cap stops a person's own shapes
        # even though none of them ever produces "strong evidence" (weak,
        # off-domain, un-named hits) — the cap is a hard ceiling on spend,
        # independent of the early-stop rule below.
        stage = Stage('discover', REASONS['discover'], FLAGS['discover'])
        state = _fresh_state()
        p = _mk_person('dis-11', name='Morgan Lee', domain='acme.com')
        _seed(state, p)
        exa = _FakeExa([[_hit(url=f'https://other.com/{i}')] for i in range(5)])
        discover_mod.discover([p], exa, run, stage, state, max_searches_per_person=2)
        check('DIS-11 cap stops Exa calls at the cap, not at 5 possible shapes',
              len(exa.calls), 2)
        with open(run.pack_path(p.key)) as f:
            capped_pack = json.load(f)
        check('DIS-11 pack has hits from exactly the 2 attempted shapes',
              len(capped_pack['shapes_with_hits']), 2)
        check('DIS-11 fewer than 3 shapes answered -> flagged partial_shapes',
              [f.reason for f in stage._flags if f.id == p.key], ['discover:partial_shapes'])

        # DIS-12: the early-stop rule fires on its own — two shapes each
        # returning a hit on the person's own domain stop the loop before
        # the per-person cap (6, effectively no cap here) is ever reached.
        stage = Stage('discover', REASONS['discover'], FLAGS['discover'])
        state = _fresh_state()
        p = _mk_person('dis-12', name='Priya Shah', domain='acme.com')
        _seed(state, p)
        exa = _FakeExa([
            [_hit(url='https://acme.com/press/1')],   # own-domain hit #1
            [_hit(url='https://acme.com/blog/2')],    # own-domain hit #2 -> stop here
            [_hit(url='https://other.com/3')],        # must never be attempted
            [], [], [],
        ])
        discover_mod.discover([p], exa, run, stage, state, max_searches_per_person=6)
        check('DIS-12 early-stop on own-domain evidence: only 2 shapes searched',
              len(exa.calls), 2)
        check('DIS-12 the third (unreached) shape never entered hits_by_shape / the pack',
              exa.calls, [dict(discover_mod.queries_for(p))['name_company'],
                          dict(discover_mod.queries_for(p))['interview']])

        # DIS-13: the early-stop rule's other trigger — a hit whose TITLE
        # names the person directly (a named article about them), not a
        # domain match. Two of those are enough too.
        def _titled_hit(title: str, url: str) -> dict:
            return {'title': title, 'url': url, 'publishedDate': '', 'author': '',
                    'text': 'some evidence text', 'score': 1.0}

        stage = Stage('discover', REASONS['discover'], FLAGS['discover'])
        state = _fresh_state()
        p = _mk_person('dis-13', name='Devon Clarke', domain='acme.com')
        _seed(state, p)
        exa = _FakeExa([
            [_titled_hit('Devon Clarke wins industry award', 'https://other.com/1')],
            [_titled_hit('Devon Clarke featured in trade magazine', 'https://other.com/2')],
            [_hit(url='https://other.com/3')],  # must never be attempted
            [], [], [],
        ])
        discover_mod.discover([p], exa, run, stage, state, max_searches_per_person=6)
        check('DIS-13 early-stop on named-article evidence: only 2 shapes searched',
              len(exa.calls), 2)

        # DIS-14: cost accounting sums Exa's own costDollars.total per
        # search, exactly, and falls back to the flat per-search estimate
        # only for the calls where the vendor didn't report one — both per
        # person and across the whole run.
        stage = Stage('discover', REASONS['discover'], FLAGS['discover'])
        state = _fresh_state()
        p1 = _mk_person('dis-14-a', name='Alex Nunez', domain='acme.com')
        p2 = _mk_person('dis-14-b', name='Blair Osei', domain='other.org')
        _seed(state, p1)
        _seed(state, p2)
        # p1's two calls both report an exact cost; p2's first call reports
        # none (-> falls back to _COST_PER_SEARCH) and its second does.
        exa = _FakeExa(
            steps=[[_hit(url='https://x.com/1')], [_hit(url='https://x.com/2')],
                   [_hit(url='https://x.com/3')], [_hit(url='https://x.com/4')]],
            costs=[0.007, 0.009, None, 0.011],
        )
        discover_mod.discover([p1, p2], exa, run, stage, state, max_searches_per_person=2)
        check('DIS-14 exa_searches counts all 4 successful calls',
              state['cost']['exa_searches'], 4)
        check('DIS-14 exa_usd sums exact costs plus the one estimate fallback',
              state['cost']['exa_usd'], round(0.007 + 0.009 + discover_mod._COST_PER_SEARCH + 0.011, 4))
        check('DIS-14 per-person cost for p1 (both exact)',
              state['cost']['exa_usd_by_person'][p1.key], round(0.007 + 0.009, 4))
        check('DIS-14 per-person cost for p2 (one estimate, one exact)',
              state['cost']['exa_usd_by_person'][p2.key],
              round(discover_mod._COST_PER_SEARCH + 0.011, 4))

        # DIS-15: the adaptive downshift (decisions.md 2026-09-15 21:13,
        # --exa-target-usd-per-person, default 0.20) fires once at least 5
        # people are done and the running average tops the target --
        # every person after that point is searched with numResults=2 and
        # a 2-search cap, never more, and the report records exactly when
        # and what the average was on both sides of the switch.
        stage = Stage('discover', REASONS['discover'], FLAGS['discover'])
        state = _fresh_state()
        people15 = [_mk_person(f'dis-15-{i}', name=f'Casey Rivera {i}', domain='acme.com')
                    for i in range(6)]
        for p in people15:
            _seed(state, p)
        # Every hit is weak, off-domain and unnamed -- never trips the
        # two-shapes-of-strong-evidence early stop, so every person makes
        # exactly `max_searches_per_person` (3) calls unless adapted.
        # Every search costs exactly $0.10: 3 calls/person = $0.30/person,
        # well over the $0.20 target.
        exa15 = _FakeExa([[_hit(url=f'https://other.com/{i}')] for i in range(30)],
                          costs=[0.10] * 30)
        discover_mod.discover(people15, exa15, run, stage, state,
                               max_searches_per_person=3, exa_target_usd_per_person=0.20)
        check('DIS-15 exa_adapted recorded true', state['cost']['exa_adapted'], True)
        check('DIS-15 fired once person 5 is done '
              '(5 people * 3 calls * $0.10 = $0.30/person avg)',
              state['cost']['exa_adapted_at_person'], 5)
        check('DIS-15 avg before adapt is $0.30',
              state['cost']['exa_avg_usd_before_adapt'], 0.30)
        check('DIS-15 the first 5 people made 3 calls each (15 total), unadapted',
              exa15.num_results_calls[:15], [None] * 15)
        check("DIS-15 the 6th (post-adapt) person made only 2 calls, not 3",
              len(exa15.calls) - 15, 2)
        check('DIS-15 the 6th person\'s calls used the adapted numResults=2',
              exa15.num_results_calls[15:], [2, 2])
        check('DIS-15 avg after adapt reflects the cheaper tail (18 calls, $1.70 total)',
              (state['cost']['exa_usd'], state['cost']['exa_avg_usd_after_adapt']),
              (1.70, round(1.70 / 6, 4)))

        # DIS-16: same shape, but every search is cheap enough that the
        # running average never tops the target -- the rule only ever
        # ratchets down, it never fires speculatively just because 5
        # people have gone by.
        stage = Stage('discover', REASONS['discover'], FLAGS['discover'])
        state = _fresh_state()
        people16 = [_mk_person(f'dis-16-{i}', name=f'Drew Malone {i}', domain='acme.com')
                    for i in range(6)]
        for p in people16:
            _seed(state, p)
        exa16 = _FakeExa([[_hit(url=f'https://other.com/{i}')] for i in range(30)],
                          costs=[0.01] * 30)
        discover_mod.discover(people16, exa16, run, stage, state,
                               max_searches_per_person=3, exa_target_usd_per_person=0.20)
        check('DIS-16 exa_adapted stays false when under target',
              state['cost']['exa_adapted'], False)
        check('DIS-16 no adapted_at_person key when it never adapted',
              'exa_adapted_at_person' in state['cost'], False)
        check('DIS-16 every one of the 6 people still made all 3 calls (cap never dropped)',
              len(exa16.calls), 18)
        check('DIS-16 no call ever received the adapted numResults=2 override',
              any(n == 2 for n in exa16.num_results_calls), False)


# ------------------------------------------------------------- VOC-1..VOC-3

def test_vocabulary_shape() -> None:
    lg = build_ledger()
    check('VOC-1 ledger() names the tool "research"', lg.tool, 'research')
    for name in RESEARCH_STAGES:
        lg.stage(name)  # must not raise
    check('VOC-1 an unknown stage name raises',
          raises(lambda: lg.stage('bogus')) is not None, True)
    st = lg.stage('intake')
    check('VOC-1 an unknown reason code raises',
          raises(lambda: st.stop('x', 'intake:not_a_real_code')) is not None, True)

    check('VOC-2 REASONS has exactly the research stage keys',
          set(REASONS.keys()), set(RESEARCH_STAGES))
    check('VOC-2 FLAGS has exactly the research stage keys',
          set(FLAGS.keys()), set(RESEARCH_STAGES))
    check('VOC-2 tier never stops a row', REASONS['tier'], frozenset())

    expected_reasons = {
        'intake': {'intake:hook_approved', 'intake:other_lane', 'intake:not_target_level',
                   'intake:duplicate', 'intake:no_name', 'intake:no_company'},
        'discover': {'discover:empty_pack', 'discover:api_error',
                     'discover:budget_exhausted', 'discover:no_query',
                     'discover:credits_exhausted'},
        'identify': {'identify:no_match', 'identify:collision',
                     'identify:unparseable_response', 'identify:not_in_response'},
        'tier': set(),
        'write': {'write:no_angle', 'write:refused', 'write:unparseable_response',
                  'write:not_in_response'},
        'judge': {'judge:rewrite_failed', 'judge:unparseable_response',
                  'judge:not_in_response',
                  'judge:hold'},  # bug sweep 2026-10-09, bug 2: the judge's hold verdict
        'stamp': {'stamp:no_person_record', 'stamp:hook_missing', 'stamp:write_failed',
                  'stamp:not_email'},  # 2026-10-12: openers stamp never writes a LinkedIn pick
    }
    for stage_name, codes in expected_reasons.items():
        check(f'VOC-3 REASONS[{stage_name}] matches the plan exactly',
              set(REASONS[stage_name]), codes)

    expected_flags = {
        'intake': {'intake:no_city', 'intake:no_record'},
        'discover': {'discover:partial_shapes'},
        'identify': {'identify:stale_title', 'identify:no_artifact'},
        'tier': {'tier:moved_to_mentorship'},
        'write': set(),
        'judge': {'judge:em_dash', 'judge:company_named', 'judge:capitalised_opener',
                  'judge:too_long', 'judge:banned_tell', 'judge:discovery_verb',
                  'judge:duplicate_opener', 'judge:no_invite', 'judge:wrong_lane_invite',
                  'judge:sales_ask', 'judge:sales_pitch',
                  'judge:model_reject', 'judge:rewritten', 'judge:dropped_to_mentorship'},
        'stamp': {'stamp:dry_run'},
    }
    for stage_name, codes in expected_flags.items():
        check(f'VOC-3 FLAGS[{stage_name}] matches the plan exactly',
              set(FLAGS[stage_name]), codes)


# ------------------------------------------------------------- REP-1..REP-2

def test_state_and_report_fixtures() -> None:
    # REP-1: the run directory, state.json round-trip, and stop_row.
    with tempfile.TemporaryDirectory() as tmp:
        run = open_run('Batch Four!!', root=tmp)
        check('REP-1 run_id is <date>-<slug(label)>', run.run_id.endswith('-batch-four'), True)
        check('REP-1 ensure() makes root + packs + prompts + responses',
              all(os.path.isdir(os.path.join(run.root, d))
                  for d in ('', 'packs', 'prompts', 'responses')), True)
        check('REP-1 pack_path lands under packs/', run.pack_path('a b'),
              os.path.join(run.root, 'packs', f'{slug("a b")}.json'))
        check('REP-1 prompt_path zero-pads the sequence number',
              os.path.basename(run.prompt_path('write', 3)), 'write-03.md')
        check('REP-1 response_path zero-pads the sequence number',
              os.path.basename(run.response_path('judge', 11)), 'judge-11.json')

        fresh = run.load()
        check('REP-1 a fresh load is exactly the state skeleton', set(fresh.keys()),
              {'run_id', 'label', 'started', 'source', 'people', 'batches', 'dig_list', 'cost'})
        fresh['source'] = 'context/strategy/data-hook-drafts-batch-4.json'
        fresh['people']['k1'] = {'status': 'intake'}
        run.save(fresh)
        reloaded = run.load()
        check('REP-1 save() then load() round-trips exactly', reloaded, fresh)

        again = open_run('Batch Four!!', root=tmp)
        check('REP-1 resume=True (default) reopens the same run_id',
              again.run_id, run.run_id)

        second = open_run('Batch Four!!', root=tmp, resume=False)
        check('REP-1 resume=False collides to -2', second.run_id, f'{run.run_id}-2')

        found = find_run(run.run_id, root=tmp)
        # find_run has only the run_id to work from, so its `label` is the
        # slug embedded in the id, not the original raw label open_run got.
        check('REP-1 find_run recovers the slugged label', found.label, slug(run.label))
        check('REP-1 find_run on a missing id raises, never fabricates a run',
              raises_file_not_found(lambda: find_run('2099-01-01-nope', root=tmp)), True)

        state = _fresh_state()
        state['people']['k2'] = {'person': {'name': 'X'}, 'status': 'intake'}
        stop_row(state, 'k2', 'write', 'write:no_angle', detail='no angle left')
        check('REP-1 stop_row sets status to stopped',
              state['people']['k2']['status'], 'stopped')
        check('REP-1 stop_row records stage/reason/detail', state['people']['k2']['stop'],
              {'stage': 'write', 'reason': 'write:no_angle', 'detail': 'no angle left'})
        check('REP-1 stop_row leaves the rest of the entry alone',
              state['people']['k2']['person'], {'name': 'X'})

    # REP-2: a real run — intake then discover, offline — persists a
    # balanced report even though every row stops before identify.
    with tempfile.TemporaryDirectory() as tmp:
        reports_dir = os.path.join(tmp, 'reports')
        run = open_run('rep-2', root=tmp)
        state = run.load()

        people = [
            _mk_person('rep-2-a', name='Jordan Vasquez'),
            _mk_person('rep-2-b', name=''),  # stops at intake
        ]
        lg = build_ledger()
        passed = intake(people, lg.stage('intake'), state)
        check('REP-2 intake balances (1 passed, 1 stopped)',
              lg.stage('intake').balance(), None)

        exa = Exa(offline=True)
        discover_mod.discover(passed, exa, run, lg.stage('discover'), state)
        check('REP-2 discover balances', lg.stage('discover').balance(), None)
        check('REP-2 offline Exa never actually searches', exa.searches, 0)
        check('REP-2 offline Exa counts every skipped search',
              exa.searches_skipped > 0, True)

        run.save(state)
        path, report = write_report(
            tool='research', label=f'{run.label}-prepare', ledger=lg,
            started=now_iso(), ended=now_iso(), cost=state['cost'],
            directory=reports_dir,
        )
        check('REP-2 write_report returns a path', path is not None, True)
        check('REP-2 the run report says balanced', report['balanced'], True)
        with open(path) as f:
            on_disk = json.load(f)
        check('REP-2 the persisted file matches the returned report', on_disk, report)


# ------------------------------------------------------- answer-key hygiene

def test_answer_key_hygiene() -> None:
    path = os.path.join(_repo_root(), 'context', 'strategy', 'data-hook-drafts-batch-4.json')
    with open(path) as f:
        raw = json.load(f)

    check('answer-key: batch 4 is the hook_snapshot shape',
          detect_shape(raw), 'hook_snapshot')

    people = parse_source(raw)
    check('answer-key: batch 4 parses to exactly 10 people', len(people), 10)

    banned = ('chatgpt', 'condo owners who bought a business', 'boston globe')
    for p in people:
        blob = json.dumps(p.to_json()).lower()
        for phrase in banned:
            check(f'answer-key: Person {p.key} carries no "{phrase}"',
                  phrase in blob, False)

    stage = Stage('intake', REASONS['intake'], FLAGS['intake'])
    state = _fresh_state()
    passed = intake(people, stage, state)
    check('answer-key: all 10 clear intake (no dupes, lane, or wrong level)',
          len(passed), 10)
    check('answer-key: intake stage balances', stage.balance(), None)

    for key, entry in state['people'].items():
        blob = json.dumps(entry).lower()
        for phrase in banned:
            check(f'answer-key: state entry {key} carries no "{phrase}"',
                  phrase in blob, False)


# -------------------------------------------------- CLI wiring: identify -> tier -> write

def _cli_person(key: str, *, status: str) -> dict:
    """Matches `intake._fresh_person_entry`'s exact shape (see
    test_judgment.py's `_entry`) — person facts nested under `entry['person']`,
    pipeline fields at the top level."""
    return {
        'person': {
            'key': key, 'name': f'Person {key}', 'company': 'Acme Co',
            'domain': 'acme.com', 'title': 'CEO', 'city': 'Austin',
            'email': f'{key}@acme.com', 'record_id': f'rec-{key}',
            'lane': '', 'hook_status': '', 'target_level': 'L4',
        },
        'status': status,
        'stop': {'stage': '', 'reason': '', 'detail': ''},
        'pack': '', 'identity': '',
        'artifact': {'url': '', 'kind': '', 'title': '', 'published': '',
                     'what': '', 'theme': '', 'provenance': ''},
        'tier': '', 'angle': '', 'hook': '', 'evidence': '', 'topic': '',
        'judge': {'findings': [], 'verdict': '', 'rewritten': False},
    }


def test_identify_ingest_wires_tier_into_write_prepare() -> None:
    """The 2026-09-15 rehearsal defect, reproduced and then proven fixed
    through the REAL CLI commands (`cli.cmd_prepare` / `cli.cmd_ingest`),
    never the bare stage modules: after `ingest identify` balanced 3/3,
    every person in state.json was stuck at status 'identified' with
    tier == '' and angle == '', because nothing ever called `tier.tier()` —
    `prepare write` (eligible: status 'tiered') found nobody and printed
    NOTHING while still exiting 0.

    Walks identify-ingest -> tier -> angles -> write-prepare end to end, and
    separately proves a stage prepare with nobody eligible now explains
    itself (a printed stop table) and exits 1 instead of going silent."""
    with tempfile.TemporaryDirectory() as tmp:
        original_root = state_mod._default_root
        state_mod._default_root = lambda: tmp
        from ..ingest import report as report_mod
        original_runs_dir = report_mod.RUNS_DIR
        report_mod.RUNS_DIR = tmp  # run reports go to the temp dir, never tools/research/runs
        try:
            run = open_run('wiring-test', root=tmp)
            state = run.load()
            state['label'] = run.label
            state['run_id'] = run.run_id
            keys = ['pw-1', 'pw-2', 'pw-3']
            for key in keys:
                state['people'][key] = _cli_person(key, status='researched')
            run.save(state)

            common = dict(from_=None, label=None, run=run.run_id,
                          batch_size=10, max_searches=200,
                          max_searches_per_person=3, max_chars=900, contents_top_n=3,
                          exa_target_usd_per_person=0.20,
                          offline=False, no_attio=False)

            # prepare identify: one batch of three, prompt path printed.
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = cli.cmd_prepare(argparse.Namespace(stage='identify', **common))
            check('CLI-1 prepare identify exits 0', rc, 0)
            check('CLI-1 prepare identify prints its prompt path',
                  'identify-01.md' in buf.getvalue(), True)

            # Hand-write the identify response the way a model subagent would
            # — all three confirmed, artifact kind 'podcast'.
            response = {
                'stage': 'identify', 'batch': 1,
                'people': [
                    {'key': key, 'identity': 'confirmed', 'company_matches': True,
                     'city_matches': True, 'title_matches': True,
                     'artifact': {'url': f'https://acme.com/{key}', 'kind': 'podcast',
                                  'title': 'T', 'published': '2026-01-01',
                                  'what': 'w', 'theme': 'a theme', 'provenance': 'p'},
                     'notes': ''}
                    for key in keys
                ],
            }
            with open(run.response_path('identify', 1), 'w') as f:
                json.dump(response, f)

            # ingest identify: must ALSO advance every row past 'identified'
            # to 'tiered' with a real tier — the fix under test.
            buf2 = io.StringIO()
            with contextlib.redirect_stdout(buf2):
                rc2 = cli.cmd_ingest(argparse.Namespace(
                    stage='identify', responses=[run.response_path('identify', 1)],
                    run=run.run_id))
            check('CLI-2 ingest identify exits 0', rc2, 0)
            check('CLI-2 ingest identify\'s ledger shows BOTH identify and tier',
                  ('identify  arrived' in buf2.getvalue()
                   and 'tier  arrived' in buf2.getvalue()), True)

            state_after = run.load()
            for key in keys:
                entry = state_after['people'][key]
                check(f'CLI-2 {key} left status "identified" for "tiered"',
                      entry['status'], 'tiered')
                check(f'CLI-2 {key} got a real tier, not blank',
                      entry['tier'] in ('podcast', 'mentorship'), True)

            # prepare write: now finds the three tiered people and assigns
            # each a distinct angle (angles.assign_angles, inside
            # write.prepare() itself — there is no separate CLI angle stage).
            buf3 = io.StringIO()
            with contextlib.redirect_stdout(buf3):
                rc3 = cli.cmd_prepare(argparse.Namespace(stage='write', **common))
            check('CLI-3 prepare write exits 0 now that people are tiered', rc3, 0)
            check('CLI-3 prepare write prints its prompt path',
                  'write-01.md' in buf3.getvalue(), True)
            check('CLI-3 prepare write actually wrote the prompt file to disk',
                  os.path.exists(run.prompt_path('write', 1)), True)

            state_after2 = run.load()
            angles_assigned = [state_after2['people'][k]['angle'] for k in keys]
            check('CLI-3 every person got a non-empty angle',
                  '' in angles_assigned, False)
            check('CLI-3 the three angles are distinct',
                  len(set(angles_assigned)), 3)

            # prepare judge: nobody is 'written' yet -> must not go silent.
            buf4 = io.StringIO()
            with contextlib.redirect_stdout(buf4):
                rc4 = cli.cmd_prepare(argparse.Namespace(stage='judge', **common))
            out4 = buf4.getvalue()
            check('CLI-4 prepare judge with nobody eligible exits 1 (never 0)', rc4, 1)
            check('CLI-4 prepare judge prints WHY, not nothing',
                  out4.strip() != '', True)
            check('CLI-4 stop table names judge\'s own eligible status',
                  "eligible status is 'written'" in out4, True)
            check('CLI-4 stop table shows where the three people actually are',
                  'tiered: 3' in out4, True)
        finally:
            state_mod._default_root = original_root
            report_mod.RUNS_DIR = original_runs_dir


def test_sales_lane_intake_and_tier() -> None:
    """2026-10-09: the planner sends LinkedIn SALES picks here with lane
    'sales' (tools/planner/research.py). They pass intake, store 'Sales',
    and tier to 'sales'; an Attio outreach_track never overrides the lane
    the planner chose."""
    from . import tier as tier_mod

    class _LaneAttio:
        """by_ids() only; every record carries outreach_track 'Podcast'."""

        def by_ids(self, obj, ids):
            return {rid: {'id': {'record_id': rid},
                          'values': {'outreach_track': [{'option': {'title': 'Podcast'}}]}}
                    for rid in ids}

    # The exact entry shape tools.planner.research._person_list_entry writes.
    planner_entry = {
        'record_id': 'rec-sales', 'name': 'Sam Seller', 'email': '',
        'company': 'Acme LLC', 'domain': 'acme.com', 'title': 'CEO',
        'city': 'Denver', 'lane': 'sales', 'hook_status': '', 'target_level': 'L4',
        'channel': 'LinkedIn', 'linkedin': 'https://www.linkedin.com/in/sam',
    }
    people = enrich_from_attio(parse_source([planner_entry]), _LaneAttio())
    check('SAL-1 the planner lane wins over Attio outreach_track', people[0].lane, 'sales')

    stage = Stage('intake', REASONS['intake'], FLAGS['intake'])
    state = _fresh_state()
    passed = intake(people, stage, state)
    check('SAL-1 a LinkedIn sales pick passes intake', [p.key for p in passed], ['rec-sales'])
    check('SAL-1 no stops', stage._stopped, [])
    check('SAL-1 the lane is stored as Sales',
          state['people']['rec-sales']['person']['lane'], 'Sales')

    entry = state['people']['rec-sales']
    entry['status'] = 'identified'
    entry['identity'] = 'confirmed'
    entry['artifact']['kind'] = 'none'
    check('SAL-2 tier_for maps the Sales lane to sales', tier_mod.tier_for(entry), 'sales')
    tier_stage = Stage('tier', REASONS['tier'], FLAGS['tier'])
    tiers = tier_mod.tier(state, tier_stage)
    check('SAL-2 the tier stage keeps sales', tiers, {'rec-sales': 'sales'})
    check('SAL-2 never moved to mentorship', tier_stage._flags, [])

    # Title case passes too; Attio's own 'Direct Sale' still stops (INT-4).
    stage = Stage('intake', REASONS['intake'], FLAGS['intake'])
    passed = intake([_mk_person('sal-3', lane='Sales', channel='LinkedIn')], stage, _fresh_state())
    check('SAL-3 "Sales" passes intake', len(passed), 1)

    # No lane in the source: Attio's outreach_track still fills it.
    blank = parse_source([dict(planner_entry, lane='')])
    check('SAL-4 a blank source lane is filled from Attio',
          enrich_from_attio(blank, _LaneAttio())[0].lane, 'Podcast')

    # An email sales pick gets an opener, never a hook: a 'sales' row whose
    # channel is Email, or not given at all, stops at intake whatever list
    # it arrived in.
    off = parse_source([dict(planner_entry, record_id='rec-email', channel='Email'),
                        dict(planner_entry, record_id='rec-nochan', channel='')])
    stage = Stage('intake', REASONS['intake'], FLAGS['intake'])
    state5 = _fresh_state()
    passed = intake(off, stage, state5)
    check('SAL-5 email and channel-less sales rows never pass', passed, [])
    check('SAL-5 both stop at intake:other_lane',
          [s.reason for s in stage._stopped], ['intake:other_lane', 'intake:other_lane'])
    check('SAL-5 nothing written to state', state5['people'], {})
    stage.balance()


TESTS = (
    test_parse_source_shapes,
    test_intake_fixtures,
    test_sales_lane_intake_and_tier,
    test_exa_credits_classification,
    test_discover_helpers,
    test_discover_stage_fixtures,
    test_vocabulary_shape,
    test_state_and_report_fixtures,
    test_answer_key_hygiene,
    test_identify_ingest_wires_tier_into_write_prepare,
)


def main() -> int:
    for fn in TESTS:
        fn()
    if FAILURES:
        print(f"{len(FAILURES)} FAILED\n")
        for f in FAILURES:
            print(f"  - {f}\n")
        return 1
    print("all research spine tests passed "
          "(INT-1..10, SAL-1..5, EXA-1..3, DIS-1..16, VOC-1..3, REP-1..2, answer-key, CLI-1..4)")
    return 0


if __name__ == '__main__':
    sys.exit(main())
