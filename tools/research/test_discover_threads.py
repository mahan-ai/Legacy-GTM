"""
Offline tests for discover's people-at-once search and the thread-safe Exa
client (2026-10-16 speed-up: 4 people at once, the client at 2/s per
process). Zero network: a thread-safe in-file fake exposing search() with
delays, and Exa subclasses that override `_search` (never a monkeypatched
urllib, exa.py's rule).

    python3 -m tools.research.test_discover_threads
"""
from __future__ import annotations

import json
import os
import re
import sys
import tempfile
import threading
import time
import zlib

from ..ingest.ledger import Stage
from . import discover as discover_mod
from .exa import Exa, ExaCreditsExhausted, ExaError
from .reasons import FLAGS, REASONS
from .state import Person, RunDir

FAILURES: list[str] = []
REFUSAL = 'You have exceeded your credits limit (NO_MORE_CREDITS)'


def check(label: str, got, want) -> None:
    if got != want:
        FAILURES.append(f"{label}\n     got  {got!r}\n     want {want!r}")


def _person(i: int, **over) -> Person:
    base = dict(key=f'p{i:02d}', name=f'Casey Rivera{i:02d}', company=f'Firm{i:02d}', domain=f'firm{i:02d}.com',
                title='CEO', city='Austin', email=f'c{i}@firm{i:02d}.com', record_id=f'rec_{i}',
                lane='Podcast', hook_status='', target_level='L4')
    base.update(over)
    return Person(**base)


def _num(q: str) -> int:
    """The person number a query names (Rivera07 or X14 -> 7, 14)."""
    return int(re.search(r'(?:Rivera|X)(\d\d)', q).group(1))


class _ThreadFake:
    """Answers by query, never by call order, so threads cannot reshuffle
    who gets what: person i's hits, cost and delay follow from i and the
    query text. Counts how many searches run at once."""

    threadsafe = True

    def __init__(self, refuse: tuple[int, ...] = (), error: tuple[int, ...] = (), cost: float | None = 0.007,
                 delay: float = 0.03) -> None:
        self._lock = threading.Lock()
        self._local = threading.local()
        self.refuse, self.error, self.cost, self.delay = refuse, error, cost, delay
        self.in_flight = self.max_in_flight = 0
        self.calls: list[tuple[str, int | None]] = []

    @property
    def last_cost(self):
        return getattr(self._local, 'cost', None)

    def search(self, query: str, *, num_results: int | None = None) -> list[dict]:
        with self._lock:
            self.in_flight += 1
            self.max_in_flight = max(self.max_in_flight, self.in_flight)
            self.calls.append((query, num_results))
        try:
            i, h = _num(query), zlib.crc32(query.encode())
            if i in self.refuse:
                raise ExaCreditsExhausted(REFUSAL)
            time.sleep(self.delay * (1 + h % 4))       # finishes out of input order
            if i in self.error and 'interview' in query:
                raise ExaError('POST /search -> 500: boom')
            self._local.cost = None if self.cost is None else round(self.cost + (h % 5) / 1000, 4)
            if i % 4 == 0:      # own-domain evidence: the early stop after 2 shapes
                return [{'title': 'T', 'url': f'https://firm{i:02d}.com/{h % 97}', 'publishedDate': '',
                         'author': '', 'text': f'press {query}', 'score': 1.0}]
            if i % 4 == 1:      # nothing: an empty pack
                return []
            return [{'title': 'T', 'url': f'https://other.com/{h}', 'publishedDate': '', 'author': '',
                     'text': f'mention {query}', 'score': (h % 10) / 10}]
        finally:
            with self._lock:
                self.in_flight -= 1


def _run(people, exa, threads, **kw):
    """One discover call in a temp run; everything it decided, comparable."""
    with tempfile.TemporaryDirectory() as tmp:
        run = RunDir(run_id='thr', label='thr', root=tmp)
        run.ensure()
        stage = Stage('discover', REASONS['discover'], FLAGS['discover'])
        state = {'people': {p.key: {'person': p.to_json(), 'status': 'intake'} for p in people},
                 'dig_list': [], 'cost': {'exa_searches': 0, 'exa_usd': 0.0}}
        t0 = time.time()
        packs = discover_mod.discover(people, exa, run, stage, state, discover_threads=threads, **kw)
        took = time.time() - t0
        files = {n: open(os.path.join(tmp, 'packs', n)).read() for n in sorted(os.listdir(os.path.join(tmp, 'packs')))}
        return {'passed': list(stage._passed), 'stopped': [(s.id, s.reason, s.detail) for s in stage._stopped],
                'flags': [(f.id, f.reason) for f in stage._flags], 'state': json.dumps(state, sort_keys=True),
                'packs': json.dumps(packs, sort_keys=True), 'files': files, 'balance': stage.balance(),
                'took': took}


def test_same_results_same_order() -> None:
    """THR-1: 4 at once lands exactly what 1 at a time lands, in input order:
    ledger order, stops with details, flags, state (costs to the cent and
    their per-person split), packs and pack files; never more than 4 in flight."""
    people = [_person(i) for i in range(14)] + [_person(14, name='X14')]   # one word: no last name, no nickname
    one, four = _ThreadFake(error=(3, 6)), _ThreadFake(error=(3, 6))
    a = _run(people, one, 1)
    b = _run(people, four, 4)
    for k in ('passed', 'stopped', 'flags', 'state', 'packs', 'files', 'balance'):
        check(f'THR-1 {k} identical 1 vs 4 at once', b[k], a[k])
    check('THR-1 the same searches, each once', sorted(four.calls), sorted(one.calls))
    check('THR-1 one at a time never overlaps', one.max_in_flight, 1)
    check('THR-1 four at once: really parallel, never more than 4', (four.max_in_flight > 1, four.max_in_flight <= 4),
          (True, True))
    check('THR-1 faster', b['took'] < a['took'] * 0.6, True)
    check('THR-1 the fixture covers passes, empty packs and flags',
          (len(a['passed']) > 3, any(r == 'discover:empty_pack' for _, r, _ in a['stopped']), bool(a['flags'])),
          (True, True, True))


def test_off_switches() -> None:
    """THR-2: discover_threads=1, RESEARCH_DISCOVER_THREADS=1, and a client
    that does not declare threadsafe each search one person at a time."""
    people = [_person(i) for i in range(6)]
    f = _ThreadFake()
    _run(people, f, 1)
    check('THR-2 discover_threads=1', f.max_in_flight, 1)
    old = os.environ.get('RESEARCH_DISCOVER_THREADS')
    os.environ['RESEARCH_DISCOVER_THREADS'] = '1'
    try:
        f = _ThreadFake()
        _run(people, f, None)
        check('THR-2 env RESEARCH_DISCOVER_THREADS=1', f.max_in_flight, 1)
    finally:
        if old is None:
            os.environ.pop('RESEARCH_DISCOVER_THREADS', None)
        else:
            os.environ['RESEARCH_DISCOVER_THREADS'] = old
    f = _ThreadFake()
    _run(people, f, None)
    check('THR-2 the default is 4 at once', (discover_mod.DISCOVER_THREADS, f.max_in_flight > 1), (4, True))
    f = _ThreadFake()
    f.threadsafe = False
    _run(people, f, 8)
    check('THR-2 a client that is not threadsafe: one at a time whatever is asked', f.max_in_flight, 1)


def test_credits_refusal_stops_the_rest() -> None:
    """THR-3: a credits refusal under 4 at once: the refused person and
    everyone not yet sent stop credits_exhausted with the vendor's words and
    no further search; nobody is searched after the refusal except people
    already in flight; the ledger balances."""
    people = [_person(i) for i in range(12)]
    f = _ThreadFake(refuse=(2,))
    r = _run(people, f, 4)
    stops = {i: (reason, detail) for i, reason, detail in r['stopped']}
    check('THR-3 the refused person', stops.get('p02'), ('discover:credits_exhausted', REFUSAL))
    check('THR-3 everyone sent after it: stopped the same way',
          [stops.get(f'p{i:02d}') for i in range(4, 12)], [('discover:credits_exhausted', REFUSAL)] * 8)
    check('THR-3 never searched after the refusal (only people already in flight: 0..3)',
          {_num(q) for q, _ in f.calls} <= {0, 1, 2, 3}, True)
    check('THR-3 ledger balances', r['balance'], None)


def test_downshift_lag_bounded() -> None:
    """THR-4: the downshift latch trips at the same person count; under 4 at
    once it reaches at most 3 (threads - 1) people later than 1 at a time."""
    people = [_person(i) for i in range(2, 30, 4)] + [_person(i) for i in range(3, 12, 4)]   # never early-stopped
    out = {}
    for n in (1, 4):
        f = _ThreadFake(cost=0.10, delay=0.01)
        r = _run(people, f, n, max_searches_per_person=3, exa_target_usd_per_person=0.20)
        st = json.loads(r['state'])['cost']
        per = [sum(1 for q, _ in f.calls if _num(q) == _num(p.name)) for p in people]
        out[n] = (st['exa_adapted'], st['exa_adapted_at_person'], per)
    check('THR-4 one at a time: latch at person 5, everyone after on 2 searches',
          out[1], (True, 5, [3] * 5 + [2] * (len(people) - 5)))
    a4, at4, per4 = out[4]
    first2 = per4.index(2) if 2 in per4 else len(per4)
    check('THR-4 four at once: latch at person 5 too', (a4, at4), (True, 5))
    check('THR-4 four at once: the people sent before it trips keep 3, at most 3 of them late',
          (per4[:5], 5 <= first2 <= 8, set(per4[first2:])), ([3] * 5, True, {2}))


class _SlowExa(Exa):
    """The real client's budget, counters and limiter; `_search` stands in
    for the HTTP call (exa.py: never monkeypatch urllib)."""

    def _search(self, query, num_results):
        self._limiter.wait()
        time.sleep(0.02)
        self.last_cost = float(len(query))
        self._bump('searches')
        return [{'title': '', 'url': query, 'publishedDate': '', 'author': '', 'text': '', 'score': 0}]


def test_exa_client_shared_by_threads() -> None:
    """THR-5: the Exa client defaults to 2/s; its budget holds under 8
    threads (no overshoot); last_cost is each thread's own; the limiter
    spaces calls from every thread."""
    check('THR-5 default 2 searches/s per process', (Exa(offline=True)._limiter._interval, Exa.threadsafe), (0.5, True))
    exa = _SlowExa(api_key='k', max_searches=5, qps=1000)
    ok, refused, mine = [], [], []

    def worker(n):
        for j in range(3):
            q = 'x' * (n * 3 + j + 1)
            try:
                exa.search(q)
                ok.append(q)
                mine.append(exa.last_cost == float(len(q)))
            except ExaError as e:
                refused.append(str(e))
    ts = [threading.Thread(target=worker, args=(n,)) for n in range(8)]
    for t in ts:
        t.start()
    for t in ts:
        t.join()
    check('THR-5 budget 5 holds under 8 threads', (len(ok), exa.searches, len(refused)), (5, 5, 19))
    check('THR-5 the refusals are the budget', set(refused), {'budget exhausted: max_searches=5'})
    check("THR-5 each thread reads its own call's cost", all(mine), True)
    exa.last_cost = 1.5
    seen = []
    t = threading.Thread(target=lambda: seen.append(exa.last_cost))
    t.start()
    t.join()
    check('THR-5 last_cost is per thread', (seen, exa.last_cost), ([None], 1.5))
    exa = _SlowExa(api_key='k', qps=20)          # 0.05 s apart
    t0 = time.time()
    ts = [threading.Thread(target=exa.search, args=(f'q{n}',)) for n in range(6)]
    for t in ts:
        t.start()
    for t in ts:
        t.join()
    check('THR-5 the limiter spaces 6 calls from 6 threads (>= 5 intervals)', time.time() - t0 >= 0.24, True)
    off = Exa(offline=True)
    ts = [threading.Thread(target=lambda: [off.search('q') for _ in range(50)]) for _ in range(8)]
    for t in ts:
        t.start()
    for t in ts:
        t.join()
    check('THR-5 offline count exact under threads', off.searches_skipped, 400)


TESTS = (test_same_results_same_order, test_off_switches, test_credits_refusal_stops_the_rest,
         test_downshift_lag_bounded, test_exa_client_shared_by_threads)


def main() -> int:
    for t in TESTS:
        t()
    if FAILURES:
        print(f'{len(FAILURES)} FAILED')
        for f in FAILURES:
            print('  -', f)
        return 1
    print('all discover-threads tests passed (THR-1..5)')
    return 0


if __name__ == '__main__':
    sys.exit(main())
