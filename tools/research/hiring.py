"""
tools/research/hiring.py — the hiring signal (SIG-H2, PRD F10): is this firm
hiring a leasing role right now? Code only: no model, no agent.

**Why** (Luka, 2026-10-25). A Live sales hook with signal `hiring` (the TEST
hook H92 in stage 3) needs a fact per account before any pair with it is
offered: a firm posting a leasing agent role is a firm short on leasing
hands. The source ruling: "H2 source: Indeed + LinkedIn via treg,
pay-as-you-go, under $0.05 per batch" (research:
`context/research/pm-job-sources-2026-10-25/`: Indeed 83%, LinkedIn 59%,
both together 98% of hiring firms).

**How**, per account, through `tools/finder/treg.py` `TregClient` (never the
`treg` CLI, never our own LinkedIn seats):

  1. `blitzapi.companies.domain-to-linkedin` (domain -> company page and its
     LinkedIn name). Attio's stored page is the fallback; when both exist
     and differ, the domain's wins (`hiring:linkedin_differs`).
  2. LinkedIn: `blitzapi.jobs.company`, scoped to that company page, titles
     filtered by the hook's `title_has` / `title_not`, `date_posted.last_days`
     = `posted_within_days`. Matched by company page, never by name: a row
     from another page is dropped.
  3. Indeed: `crawl4ai.indeed.search.jobs`, `company:"<name>"` for up to 2
     of the firm's names plus one plain `<name> leasing` search. A row counts
     only on an EXACT normalised employer name (Attio name, the LinkedIn
     name, the LinkedIn rows' employer): 'Atrium Health' never matches
     Atrium Management. A name under 4 characters or made only of generic
     words is dropped (`hiring:name_dropped`). An empty search is retried
     once; still empty, it is unknown, never "not hiring" (Indeed's block
     page reads as 0 rows billed $0, so a block looks exactly like a quiet
     firm). All searches unknown: `hiring:indeed_unknown`.
  4. Titles are checked here, whatever the vendor filtered: one of
     `title_has`, none of `title_not`, never commercial / talent-pool /
     evergreen posts. Freshness is the post's own published date within
     `posted_within_days` (Indeed's "posted X days ago" resets on a repost).
  5. Cited post = the newest kept LinkedIn post (matched by page, the surer
     match), else the newest kept Indeed post. `hiring` when a post is
     cited, else `none` (plus `hiring:stale_only` / `hiring:title_rejected`).

**One canary per run** (Greystar, recorded in PROBE-0 line 3) goes first
through the same three endpoints. A source that shows no Greystar leasing
post inside the window, twice, fails: the `!!!` line comes first in the
output and every account is skipped with `hiring:canary_failed` and no
facts, so no hiring pair is offered this run. The round goes on.

**Facts** (R1, CONTEXT §3.5, scope account, `expires_at` = found_at + 2):
`hiring_category` (hiring / none; derived, so no source_url is required),
`hiring_title` (the role, cut at ' - ' / ' (' ...), `hiring_board`
(LinkedIn / Indeed), `hiring_city` (only when known), `hiring_posted`
(YYYY-MM-DD; never in copy). Yes/no plus the newest post, never job counts.

**Money.** Pay as you go on treg. Dry by default: prints the estimate and
spends nothing. `--apply` spends, and stops at `--cap-usd` (an account
starts only when the cap still covers its worst case: `hiring:cap_reached`).

    python3 -m tools.research hiring --cohort F [--cohort F ...] --label <L>-hiring \\
        [--cap-usd 0.05] [--today YYYY-MM-DD] [--config YAML] [--fixtures DIR] [--apply]

Writes only `tools/research/runs/<T>-<L>-hiring-facts.json`, the run report
`<T>-<L>-hiring.json` and treg's call log `<T>-<L>-hiring-calls.jsonl`.
No Live sales hook with signal hiring: prints `hiring: off`, reads nothing,
writes nothing, exit 0. `--fixtures DIR` replays recorded treg bodies and
an Attio file: zero network, spend $0.0000. Spec: `tools/research/docs/hiring.md`.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import threading
import time
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta

from ..finder.treg import TregClient, TregResponse
from ..ingest import report as report_mod
from ..ingest.attio import Attio
from . import facts as facts_mod
from .reasons import ledger as research_ledger

STAGE = 'hiring'
D2L = 'blitzapi.companies.domain-to-linkedin'
JOBS = 'blitzapi.jobs.company'
INDEED = 'crawl4ai.indeed.search.jobs'

# Prices (treg catalog, research 2026-10-25): Blitz bills per row returned
# ($0 when empty), crawl4ai per search (a block page is $0).
PRICE = {D2L: 0.000495, 'jobs_row': 0.000495, INDEED: 0.00015}
BLITZ_MAX_RESULTS = 3      # we keep only the newest post, so 3 rows is plenty
MAX_VARIANTS = 2           # company:"<name>" searches per firm, plus one plain search
INDEED_LIMIT = {'company': 50, 'plain': 25}
EXPECTED_ROWS = 1.0        # LinkedIn rows billed per account, on average (~25-45% hire)
DEFAULT_CAP_USD = 0.05     # Luka 2026-10-25: under $0.05 per batch
HIRING_TTL_DAYS = facts_mod.LISTING_TTL_DAYS
RETRY_WAIT_S = 2.0         # the second Indeed try on an empty answer
THREADS = 4                # env RESEARCH_HIRING_THREADS overrides; output keeps input order

# The canary: a firm we know is hiring, recorded in PROBE-0 line 3
# (tools/research/fixtures/hiring/live-2026-10-26/). Replaceable config, not a
# rule: if Greystar ever goes quiet, swap in Asset Living or RPM Living.
CANARY = {
    'account_id': 'canary-greystar',
    'name': 'Greystar Real Estate Partners',
    'domain': 'greystar.com',
    'linkedin': 'https://www.linkedin.com/company/greystar',
    'indeed_query': 'Greystar leasing consultant',
    'indeed_names': ('Greystar Real Estate Partners LLC', 'Greystar'),
    'title': 'leasing',
}

_LEGAL = frozenset('inc llc lp llp ltd co corp corporation pllc'.split())
_GENERIC = frozenset("""
the and of a an property properties management mgmt mgt realty real estate group company companies
residential living homes apartments apartment rentals rental leasing partners services pm
""".split())
# Never a residential leasing hire, whatever the hook's title_has says.
_ALWAYS_NOT = ('commercial', 'talent pool', 'talent community', 'future opportunit',
               'general application', 'evergreen', 'retail leasing', 'office leasing', 'industrial')
_ID_RE = re.compile(r'^[A-Za-z0-9][A-Za-z0-9_-]{2,63}$')
_DATE_RE = re.compile(r'^\d{4}-\d{2}-\d{2}$')
_ALARM_REFUSED = ('!!! treg refused ({why}): hiring VENDOR FAILED, no more treg calls this run; '
                  'top up or fix the token, then re-run with a new --label')


class InputError(ValueError):
    """A cohort file is missing, unreadable or empty."""


# ------------------------------------------------------------------ names


def _ascii_words(text: str | None) -> list[str]:
    s = unicodedata.normalize('NFKD', text or '')
    s = ''.join(c for c in s if not unicodedata.combining(c)).casefold().replace('&', ' and ')
    return re.sub(r'[^a-z0-9]+', ' ', s).split()


def norm_employer(name: str | None) -> str:
    """The exact-match key for an employer name: casefold, accents and
    punctuation gone, '&' -> 'and', trailing legal words dropped.
    'Greystar Real Estate Partners LLC' -> 'greystar real estate partners'."""
    words = _ascii_words(name)
    while words and words[-1] in _LEGAL:
        words.pop()
    return ' '.join(words)


def is_generic(name: str | None) -> bool:
    """Too short or too generic to match a firm on Indeed: under 4
    characters ('AFI': 13 different AFIs on Indeed), or only generic words
    ('Property Management')."""
    key = norm_employer(name)
    return len(key.replace(' ', '')) < 4 or all(w in _GENERIC for w in key.split())


def name_variants(attio_name: str | None, linkedin_name: str | None) -> tuple[list[str], list[str]]:
    """(kept, dropped) display names, in order, unique by `norm_employer`:
    the Attio name split on ' | ' and ' / ', then the LinkedIn name."""
    raw = re.split(r'\s+[|/]\s+', attio_name or '') + [linkedin_name or '']
    kept, dropped, seen = [], [], set()
    for v in (x.strip() for x in raw):
        key = norm_employer(v)
        if not v or key in seen:
            continue
        seen.add(key)
        (dropped if is_generic(v) else kept).append(v)
    return kept, dropped


def page_slug(url: str | None) -> str:
    """'https://www.linkedin.com/company/Greystar/?x' -> 'greystar'."""
    text = (url or '').strip().lower().split('?', 1)[0].split('#', 1)[0].rstrip('/')
    return text.split('/company/', 1)[1].split('/', 1)[0] if '/company/' in text else ''


# ----------------------------------------------------------------- titles


def _norm_title(text: str | None) -> str:
    return ' '.join(_ascii_words(text))


def _has(title: str, term: str) -> bool:
    """`term` at a word start: 'leasing agent' is in 'Leasing Agents', never in 'Subleasing Agent'."""
    key = _norm_title(term)
    return bool(key) and re.search(r'(?<![a-z0-9])' + re.escape(key), title) is not None


def title_ok(title: str | None, has, not_=()) -> bool:
    t = _norm_title(title)
    if not t or any(_has(t, x) for x in tuple(not_) + _ALWAYS_NOT):
        return False
    return any(_has(t, x) for x in has)


def clean_title(title: str | None) -> str:
    """The role alone: 'Leasing Consultant (Part-Time) - Overture Kierland' ->
    'Leasing Consultant'. The raw title goes in the evidence."""
    t = re.split(r'\s+[-–—|]\s+|\s*\(', (title or '').strip(), maxsplit=1)[0]
    return t.strip(' ,;:')


def city_of(location) -> str:
    """LinkedIn {'city': ...}, or Indeed 'Beaverton, OR 97006' -> 'Beaverton'.
    A location with no comma ('Remote', 'Texas') is no city."""
    if isinstance(location, dict):
        return str(location.get('city') or '').strip()
    text = str(location or '')
    return text.split(',', 1)[0].strip() if ',' in text else ''


# ----------------------------------------------------------------- window


def window(config_path: str | None = None) -> tuple[dict | None, str]:
    """({days, title_has, title_not}, where) from the Live sales hooks with
    signal hiring that sit in a live pair (`live_signals`): the smallest
    `posted_within_days` (precision over recall), the union of `title_has`,
    the intersection of `title_not`. (None, why) when there is none, or no
    readable config: research never refuses on the config, it stays off."""
    from ..ingest import outreach_copy as oc
    try:
        cfg = oc.load(config_path)
    except Exception as e:  # noqa: BLE001 - config:missing / invalid / tampered: off
        return None, f'outreach copy {getattr(e, "code", type(e).__name__)}'
    paired = {p.hook_id for p in cfg.live_pairs()}
    hooks = [h for h in cfg.hooks.values()
             if h.live and h.approach == 'sales' and h.signal == 'hiring' and h.id in paired]
    if not hooks:
        return None, f'no Live sales hook has signal hiring in {cfg.version}'
    has, nots = [], None
    for h in hooks:
        has += [t for t in h.criteria.get('title_has', []) if t not in has]
        n = set(h.criteria.get('title_not', []))
        nots = n if nots is None else nots & n
    days = min(int(h.criteria.get('posted_within_days', 30)) for h in hooks)
    return ({'days': days, 'title_has': has, 'title_not': sorted(nots or ()),
             'hooks': sorted(h.id for h in hooks), 'config_version': cfg.version},
            f'{cfg.version} Live hiring hooks {sorted(h.id for h in hooks)}')


# ------------------------------------------------------------------ input


def read_cohorts(paths: list[str]) -> list[tuple[str, str, str]]:
    """[(where, record id, domain)] from pick's cohort files
    (`<record_id>\\t<domain>\\t<domain>` per line; a bare id is fine). Blank
    lines and '#' comments are skipped. InputError when a file is missing or
    every file is empty."""
    rows = []
    for path in paths:
        try:
            with open(path) as f:
                lines = f.read().splitlines()
        except OSError as e:
            raise InputError(f'{path}: cannot read ({e.strerror})') from None
        for n, line in enumerate(lines, start=1):
            if not line.strip() or line.lstrip().startswith('#'):
                continue
            parts = [p.strip() for p in line.split('\t')]
            rows.append((f'{os.path.basename(path)}:{n}', parts[0], parts[1] if len(parts) > 1 else ''))
    if not rows:
        raise InputError(f'no accounts in {", ".join(paths)}')
    return rows


# ------------------------------------------------------------------ treg


def request_key(endpoint: str, body: dict) -> str:
    """What a recorded answer is keyed on in a fixtures `calls.json`."""
    field = {D2L: 'domain', JOBS: 'company_linkedin_url', INDEED: 'query'}.get(endpoint, '')
    return str((body or {}).get(field) or '')


def _zero(endpoint: str) -> dict:
    """The empty answer of each endpoint, in the vendor's own shape. Indeed's
    is its block page: 0 rows billed $0, which is why empty means unknown."""
    if endpoint == D2L:
        return {'found': False}
    if endpoint == JOBS:
        return {'total_results': 0, 'results': []}
    return {'meta': {'blocked': [], 'partial': False,
                     'warnings': ['no job-cards data on the page (a block or verification page?)']},
            'rows': []}


def _response_kind(status: int, parsed, treg_error: bool) -> tuple[str, bool]:
    """treg.py `_once`'s refusal kinds, for replayed answers."""
    kind = ''
    if isinstance(parsed, dict):
        if parsed.get('treg_saturated'):
            kind, treg_error = 'saturated', True
        elif parsed.get('error') == 'provider_capacity_unavailable':
            kind, treg_error = 'capacity', True
        elif parsed.get('error') == 'route_max_cost':
            kind, treg_error = 'max_cost', True
        elif status == 402 and 'balance_micro' in parsed:
            kind, treg_error = 'balance', True
    if status == 429 and not kind:
        kind = 'rate_limited'
    return kind, treg_error


def billed(endpoint: str, status: int, parsed) -> float:
    """What treg charges for one answer (PRICE): a fixture run's `bill` mode."""
    if not 200 <= status < 300 or not isinstance(parsed, dict):
        return 0.0
    if endpoint == D2L:
        return PRICE[D2L] if parsed.get('found') else 0.0
    if endpoint == JOBS:
        return PRICE['jobs_row'] * len(parsed.get('results') or [])
    return PRICE[INDEED] if parsed.get('rows') else 0.0


class FixtureTreg(TregClient):
    """Replays recorded answers from `<dir>/calls.json`: the real
    `TregClient.call` runs (cap check, headers, ledger of calls); only the
    HTTP is replaced. Zero network. Spend is $0 unless `bill` (tests), which
    charges `billed()`. calls.json: {"calls": [{"endpoint", "key", then
    "file" (relative to dir) or "body", optional "status" / "treg_error", or
    "responses": [those, served in order, the last one repeating]}]}. A
    request with no entry gets the endpoint's empty answer (`_zero`)."""

    def __init__(self, directory: str, *, cap_usd: float | None = None, bill: bool = False):
        super().__init__('fixture', None, cap_usd=cap_usd)
        self.directory = directory
        self.bill = bill
        with open(os.path.join(directory, 'calls.json')) as f:
            doc = json.load(f)
        self.entries = {(e['endpoint'], e['key']): e.get('responses') or [e] for e in doc['calls']}
        self.served: dict[tuple, int] = {}
        self.sent: list[tuple[str, dict]] = []

    def _once(self, endpoint, url, method, headers, data) -> TregResponse:
        body = json.loads(data) if data else {}
        key = (endpoint, request_key(endpoint, body))
        with self._lock:
            self.sent.append((endpoint, body))
            n = self.served.get(key, 0)
            self.served[key] = n + 1
        seq = self.entries.get(key)
        spec = seq[min(n, len(seq) - 1)] if seq else {'body': _zero(endpoint)}
        if 'file' in spec:
            with open(os.path.join(self.directory, spec['file'])) as f:
                parsed = json.load(f)
        else:
            parsed = spec.get('body')
        status = int(spec.get('status', 200))
        kind, treg_error = _response_kind(status, parsed, bool(spec.get('treg_error')))
        cost = billed(endpoint, status, parsed) if self.bill and not treg_error else 0.0
        return TregResponse(endpoint, status, parsed, json.dumps(parsed), cost_usd=cost,
                            call_id=f'fx-{len(self.sent)}', treg_error=treg_error, kind=kind)


class FixtureAttio:
    """`<dir>/attio.json`: {record_id: Attio company record}, read like `by_ids`."""

    def __init__(self, directory: str):
        path = os.path.join(directory, 'attio.json')
        with open(path) as f:
            self.records = json.load(f)

    def by_ids(self, obj: str, ids) -> dict[str, dict]:
        return {i: self.records[i] for i in ids if i in self.records}


class Refused(Exception):
    """No more calls for this account: `code` is hiring:cap_reached or hiring:treg_refused."""

    def __init__(self, code: str, detail: str):
        super().__init__(detail)
        self.code, self.detail = code, detail


class Run:
    """One run's shared state: the client, the window, the cap reservations
    and treg's refusal (after which nobody calls again). Thread-safe."""

    def __init__(self, client, win: dict, today: date, *, cap_usd: float | None, wait_s: float):
        self.client, self.win, self.today = client, win, today
        self.since = (today - timedelta(days=int(win['days']))).isoformat()
        self.cap_usd, self.wait_s = cap_usd, wait_s
        self.lock = threading.Lock()
        self.reserved = 0.0
        self.refused = ''

    def reserve(self, usd: float) -> bool:
        """True when the cap still covers `usd` on top of what is spent and
        what in-flight accounts may still spend."""
        with self.lock:
            if self.cap_usd is not None and self.client.spent_usd + self.reserved + usd > self.cap_usd + 1e-9:
                return False
            self.reserved += usd
            return True

    def release(self, usd: float) -> None:
        with self.lock:
            self.reserved -= usd

    def call(self, endpoint: str, body: dict, tag: str) -> TregResponse:
        if self.refused:
            raise Refused('hiring:treg_refused', self.refused)
        r = self.client.call(endpoint, method='POST', body=body, tag=tag)
        if r.treg_error and r.text == 'run cap reached':
            raise Refused('hiring:cap_reached', f'treg client cap ${self.cap_usd}')
        if r.treg_error and (r.kind == 'balance' or r.status in (401, 403)):
            with self.lock:
                self.refused = self.refused or f'{r.status} {r.kind or "token"}'
            raise Refused('hiring:treg_refused', self.refused)
        return r

    def indeed(self, query: str, limit: int, tag: str) -> tuple[list[dict], dict]:
        """(rows, note) for one Indeed search: an empty or failed answer is
        tried once more; still nothing, the note says unknown."""
        note = {'q': query, 'calls': 0, 'rows': 0, 'status': '', 'warnings': []}
        for attempt in (1, 2):
            if attempt == 2 and self.wait_s:
                time.sleep(self.wait_s)
            r = self.call(INDEED, {'query': query, 'limit': limit}, tag)
            note['calls'] += 1
            body = r.body if isinstance(r.body, dict) else {}
            rows = [x for x in body.get('rows') or [] if isinstance(x, dict)]
            note['warnings'] = list((body.get('meta') or {}).get('warnings') or [])[:3]
            if r.ok and rows:
                note.update(rows=len(rows), status='ok')
                return rows, note
            note['status'] = 'unknown' if r.ok else f'error {r.status}{" " + r.kind if r.kind else ""}'
        return [], note

    def linkedin_jobs(self, page_url: str, has, not_, tag: str) -> TregResponse:
        title = {'include': list(has)}
        if not_:
            title['exclude'] = list(not_)
        return self.call(JOBS, {'company_linkedin_url': page_url, 'max_results': BLITZ_MAX_RESULTS,
                                'job': {'title': title, 'date_posted': {'last_days': int(self.win['days'])}}},
                         tag)


def worst_case_usd() -> float:
    """The most one account can cost: the page lookup, a full LinkedIn page
    of rows, and every Indeed search twice."""
    return PRICE[D2L] + BLITZ_MAX_RESULTS * PRICE['jobs_row'] + (MAX_VARIANTS + 1) * 2 * PRICE[INDEED]


def canary_worst_usd() -> float:
    return 2 * (PRICE[D2L] + BLITZ_MAX_RESULTS * PRICE['jobs_row'] + PRICE[INDEED])


def estimate_usd(n_accounts: int) -> float:
    """The price printed before any spend: the canary plus, per account, the
    page lookup, every Indeed search once and EXPECTED_ROWS LinkedIn rows."""
    canary = PRICE[D2L] + BLITZ_MAX_RESULTS * PRICE['jobs_row'] + PRICE[INDEED]
    each = PRICE[D2L] + EXPECTED_ROWS * PRICE['jobs_row'] + (MAX_VARIANTS + 1) * PRICE[INDEED]
    return canary + n_accounts * each


# ----------------------------------------------------------------- canary


def run_canary(run: Run) -> dict:
    """{'linkedin': 'ok'|'failed', 'indeed': ..., 'detail': {...}}. A source
    passes when it shows >= 1 Greystar leasing post inside the window; each
    gets two tries (Indeed's second try is `Run.indeed`'s retry on empty).
    The canary checks the sources, never the hook's titles."""
    out = {'linkedin': 'failed', 'indeed': 'failed', 'detail': {}}
    want = page_slug(CANARY['linkedin'])
    names = {norm_employer(n) for n in CANARY['indeed_names']}
    for attempt in (1, 2):
        if out['linkedin'] == 'ok':
            break
        r = run.call(D2L, {'domain': CANARY['domain']}, 'canary-d2l')
        got = (r.body or {}).get('company_linkedin_url') if isinstance(r.body, dict) else None
        if not (r.ok and page_slug(got) == want):
            out['detail']['linkedin'] = f'domain-to-linkedin {r.status}: page {page_slug(got) or "none"}'
            continue
        r = run.linkedin_jobs(got, [CANARY['title']], (), 'canary-linkedin')
        body = r.body if r.ok and isinstance(r.body, dict) else {}
        rows = [x for x in body.get('results') or [] if isinstance(x, dict)]
        fresh = [x for x in rows if page_slug(x.get('company_linkedin_url')) == want
                 and _has(_norm_title(x.get('title')), CANARY['title'])
                 and str(x.get('date_posted') or '')[:10] >= run.since]
        out['detail']['linkedin'] = f'jobs {r.status}: {len(fresh)} of {len(rows)} rows fresh'
        if fresh:
            out['linkedin'] = 'ok'
    rows, note = run.indeed(CANARY['indeed_query'], INDEED_LIMIT['plain'], 'canary-indeed')
    fresh = [x for x in rows if norm_employer(x.get('company')) in names
             and _has(_norm_title(x.get('title')), CANARY['title'])
             and str(x.get('published') or '')[:10] >= run.since]
    out['detail']['indeed'] = f"{note['status']} after {note['calls']} call(s): {len(fresh)} of {len(rows)} rows fresh"
    if fresh:
        out['indeed'] = 'ok'
    return out


# ---------------------------------------------------------------- account


def _post(board: str, row: dict, title, posted, url, city, employer: str) -> dict:
    return {'board': board, 'raw': str(title or '').strip(), 'posted': str(posted or '')[:10],
            'url': str(url or '').strip(), 'city': city, 'employer': employer, 'row': row}


def classify(run: Run, post: dict) -> str:
    """'kept' | 'title' (fails the title rules) | 'stale' (older than the
    window) | 'undated' (no date or no URL: never citable)."""
    win = run.win
    if not title_ok(post['raw'], win['title_has'], win['title_not']):
        return 'title'
    if not _DATE_RE.match(post['posted']) or not post['url'].startswith(('http://', 'https://')):
        return 'undated'
    return 'stale' if post['posted'] < run.since else 'kept'


def _fact(acc: dict, run: Run, name: str, value: str, url: str, evidence: str) -> dict:
    today = run.today.isoformat()
    return {'scope': 'account', 'account_id': acc['account_id'], 'domain': acc['domain'] or '',
            'name': name, 'value': value, 'source_url': url, 'found_at': today,
            'expires_at': facts_mod.expires_for(today, HIRING_TTL_DAYS), 'evidence': evidence}


def check_account(run: Run, acc: dict) -> dict:
    """One account end to end, never raising for a vendor answer. The result
    carries its category ('hiring' / 'none', None when stopped), the cited
    post, the flags [(code, detail)], the stop (code, detail) or None, and
    the R1 facts to write."""
    res = {'account_id': acc['account_id'], 'domain': acc['domain'], 'name': acc['name'],
           'linkedin_used': '', 'linkedin_source': '', 'variants': [], 'dropped': [],
           'category': None, 'cited': None, 'linkedin': {}, 'indeed_queries': [],
           'flags': [], 'stop': None, 'facts': []}
    worst = worst_case_usd()
    if not run.reserve(worst):
        res['stop'] = ('hiring:cap_reached', f'cap ${run.cap_usd:.2f}: ${run.client.spent_usd:.4f} spent, '
                                             f'this account may cost up to ${worst:.4f}')
        return res
    try:
        _check(run, acc, res)
    except Refused as e:
        res.update(stop=(e.code, e.detail), category=None, cited=None, facts=[])
    finally:
        run.release(worst)
    return res


def _check(run: Run, acc: dict, res: dict) -> None:
    flags, win, tag = res['flags'], run.win, acc['account_id'][:8]
    # 1. the company page: the domain's, else Attio's
    li_url, li_name = '', ''
    if acc['domain']:
        r = run.call(D2L, {'domain': acc['domain']}, f'{tag}-d2l')
        body = r.body if isinstance(r.body, dict) else {}
        if r.ok and body.get('found') and page_slug(body.get('company_linkedin_url')):
            li_url, li_name = str(body['company_linkedin_url']), str(body.get('company_name') or '')
    stored = acc['linkedin'] if page_slug(acc['linkedin']) else ''
    if li_url and stored and page_slug(li_url) != page_slug(stored):
        flags.append(('hiring:linkedin_differs', f'Attio {page_slug(stored)}, domain {page_slug(li_url)}: '
                                                 "the domain's page is used"))
    used = li_url or stored
    res['linkedin_used'], res['linkedin_source'] = used, ('domain' if li_url else 'attio' if stored else '')
    # 2. the names Indeed may match, exactly
    kept, dropped = name_variants(acc['name'], li_name)
    res['variants'], res['dropped'] = kept, dropped
    if dropped:
        flags.append(('hiring:name_dropped', ', '.join(dropped)))
    match = {norm_employer(v) for v in kept}
    posts: dict[str, list[dict]] = {'LinkedIn': [], 'Indeed': []}
    seen = {'title': 0, 'stale': 0}
    # 3. LinkedIn, by company page
    if not used:
        flags.append(('hiring:no_linkedin', 'no company page from the domain or Attio'))
    else:
        r = run.linkedin_jobs(used, win['title_has'], win['title_not'], f'{tag}-linkedin')
        rows = [x for x in ((r.body or {}).get('results') or []) if isinstance(x, dict)] \
            if r.ok and isinstance(r.body, dict) else []
        other = n_kept = 0
        for x in rows:
            if page_slug(x.get('company_linkedin_url')) != page_slug(used):
                other += 1
                continue
            if x.get('company_name') and not is_generic(x['company_name']):
                match.add(norm_employer(x['company_name']))
            post = _post('LinkedIn', x, x.get('title'), x.get('date_posted'), x.get('url'),
                         city_of(x.get('location')), str(x.get('company_name') or ''))
            verdict = classify(run, post)
            if verdict == 'kept':
                posts['LinkedIn'].append(post)
                n_kept += 1
            elif verdict in seen:
                seen[verdict] += 1
        res['linkedin'] = {'page': page_slug(used), 'status': 'ok' if r.ok else f'error {r.status}',
                           'rows': len(rows), 'other_company': other, 'kept': n_kept}
        if not r.ok:
            flags.append(('hiring:linkedin_unknown', f'jobs read {r.status} {r.kind}'.strip()))
    # 4. Indeed, by exact employer name
    if not kept:
        flags.append(('hiring:indeed_unknown', 'no usable name to search Indeed with'))
    else:
        queries = [('company', f'company:"{v}"') for v in kept[:MAX_VARIANTS]] + [('plain', f'{kept[0]} leasing')]
        answered = False
        for kind, q in queries:
            rows, note = run.indeed(q, INDEED_LIMIT[kind], f'{tag}-indeed')
            answered |= bool(rows)
            note['kept'] = note['other_employer'] = 0
            for x in rows:
                if norm_employer(x.get('company')) not in match:
                    note['other_employer'] += 1
                    continue
                post = _post('Indeed', x, x.get('title'), x.get('published'), x.get('url'),
                             city_of(x.get('location')), str(x.get('company') or ''))
                verdict = classify(run, post)
                if verdict == 'kept':
                    posts['Indeed'].append(post)
                    note['kept'] += 1
                elif verdict in seen:
                    seen[verdict] += 1
            res['indeed_queries'].append(note)
        if not answered:
            flags.append(('hiring:indeed_unknown', f'{len(queries)} searches empty after a retry '
                                                   '(a block page reads the same as no posts)'))
    # 5. the cited post: the newest LinkedIn one (the surer firm match), else Indeed's
    for board in posts:
        posts[board].sort(key=lambda p: p['posted'], reverse=True)
    cited = (posts['LinkedIn'] or posts['Indeed'] or [None])[0]
    facts = []
    if cited is not None:
        where = (f"company page {page_slug(used)}" if cited['board'] == 'LinkedIn'
                 else f"employer '{cited['employer']}'")
        # The posting date rides only on hiring_posted (§3.5: it never appears
        # in copy). email1 hides that one row from the writer, but prints every
        # other row's evidence and lets its digits through the number check,
        # so the date must not be in any other row's evidence.
        ev = (f"{cited['board']} post '{cited['raw']}'" + (f", {cited['city']}" if cited['city'] else '')
              + f" ({where})")
        ev_posted = f"{ev}, posted {cited['posted']}"
        res['category'] = 'hiring'
        res['cited'] = {k: cited[k] for k in ('board', 'raw', 'city', 'posted', 'url', 'employer')}
        facts.append(_fact(acc, run, facts_mod.HIRING_CATEGORY, 'hiring', cited['url'], ev))
        facts.append(_fact(acc, run, 'hiring_title', clean_title(cited['raw']) or cited['raw'], cited['url'], ev))
        facts.append(_fact(acc, run, 'hiring_board', cited['board'], cited['url'], ev))
        if cited['city']:
            facts.append(_fact(acc, run, 'hiring_city', cited['city'], cited['url'], ev))
        facts.append(_fact(acc, run, 'hiring_posted', cited['posted'], cited['url'], ev_posted))
    else:
        res['category'] = 'none'
        li = f"company page {page_slug(used)}" if used else 'no company page'
        ev = (f"no post matching {', '.join(win['title_has'])} since {run.since} found on LinkedIn ({li}) "
              f"or Indeed (names: {', '.join(kept) or 'none usable'})")
        if seen['stale']:
            flags.append(('hiring:stale_only', f"{seen['stale']} matching post(s) older than {run.since}"))
        if seen['title']:
            flags.append(('hiring:title_rejected', f"{seen['title']} post(s) at the firm failed the title rules"))
        facts.append(_fact(acc, run, facts_mod.HIRING_CATEGORY, 'none', '', ev))
    res['facts'] = facts


# -------------------------------------------------------------------- run


def run_label(label: str) -> str:
    """The run's label always ends '-hiring' once: `<L>-hiring` (round.py's
    form) stays, `fx-verify` becomes `fx-verify-hiring`."""
    return label if label.endswith('-hiring') else f'{label}-hiring'


def facts_path_for(directory: str, today: str, label: str) -> str:
    return os.path.join(directory, f'{today}-{run_label(label)}-facts.json')


def _domain_of(record: dict) -> str:
    for entry in (record.get('values') or {}).get('domains') or []:
        d = (entry.get('domain') if isinstance(entry, dict) else '') or ''
        if d.strip():
            return d.strip().lower()
    return ''


def _rel(path: str | None) -> str:
    if not path:
        return '(not written)'
    try:
        rel = os.path.relpath(path)
    except ValueError:
        return path
    return path if rel.startswith('..') else rel


def run_hiring(*, cohorts: list[str], label: str, cap_usd: float = DEFAULT_CAP_USD,
               today: str | None = None, apply: bool = False, config_path: str | None = None,
               fixtures_dir: str | None = None, client=None, attio=None,
               runs_directory: str | None = None, threads: int | None = None) -> tuple[int, dict]:
    """The hiring step end to end; prints as it goes and returns
    (exit code, result). Exit 0 when it ran (off, a failed canary and the cap
    included), 2 on bad input or an existing facts file, 1 when the ledger
    does not balance or a file could not be written."""
    started = report_mod.now_iso()
    today_d = date.fromisoformat(today) if today else date.today()
    directory = runs_directory if runs_directory is not None else report_mod.runs_dir('research')
    label = run_label(label)
    facts_path = facts_path_for(directory, today_d.isoformat(), label)
    if os.path.exists(facts_path):
        print(f'[hiring] {_rel(facts_path)} exists: one label, one run (pick a new --label)', file=sys.stderr)
        return 2, {'error': 'facts file exists'}
    try:
        rows = read_cohorts(cohorts)
    except InputError as e:
        print(f'[hiring] {e}', file=sys.stderr)
        return 2, {'error': str(e)}
    if config_path is None and fixtures_dir and os.path.isfile(os.path.join(fixtures_dir, 'outreach-copy.yaml')):
        config_path = os.path.join(fixtures_dir, 'outreach-copy.yaml')
    win, why = window(config_path)

    ledger = research_ledger()
    stage = ledger.stage(STAGE)
    accounts, seen = [], set()
    for where, rid, domain in rows:
        if not _ID_RE.match(rid):
            lid = f'line-{where}'
            stage.arrive(lid)
            stage.stop(lid, 'hiring:bad_input', f'{where}: no usable record id {rid!r}')
        elif rid in seen:
            lid = f'{rid}@{where}'
            stage.arrive(lid)
            stage.stop(lid, 'hiring:duplicate', f'{where}: record id already listed')
        else:
            seen.add(rid)
            stage.arrive(rid)
            accounts.append({'account_id': rid, 'domain': domain.lower(), 'name': '', 'linkedin': '',
                             'where': where})
    if win is None:
        for a in accounts:
            stage.stop(a['account_id'], 'hiring:signal_off', why)
        print(f'hiring: off ({why}); {len(accounts)} accounts, nothing read, nothing written, $0')
        print(ledger.render())
        return (0 if ledger.balanced() else 1), {'off': why, 'ledger': ledger}

    print(f'hiring: {len(accounts)} accounts, estimate ${estimate_usd(len(accounts)):.4f}, '
          f'cap ${cap_usd:.2f} (treg PAYG)')
    since = (today_d - timedelta(days=int(win['days']))).isoformat()
    window_line = (f"window: posted since {since} ({win['days']} days), title has "
                   f"{', '.join(win['title_has'])}" + (f"; not {', '.join(win['title_not'])}" if win['title_not'] else '')
                   + f'; {why}')
    if not apply:
        print(window_line)
        print(f'DRY RUN: nothing read, nothing spent, nothing written. --apply checks the canary then '
              f'{len(accounts)} accounts and writes {_rel(facts_path)}')
        return 0, {'dry_run': True, 'accounts': len(accounts)}

    # ---- identity: Attio, read once
    notes = []
    try:
        reader = attio if attio is not None else (FixtureAttio(fixtures_dir) if fixtures_dir else Attio(dry_run=True))
        records = reader.by_ids('companies', [a['account_id'] for a in accounts]) if accounts else {}
    except Exception as e:  # noqa: BLE001 - no names: the cohort's domains still search
        records = {}
        notes.append(f'WARNING Attio unreadable ({type(e).__name__}): names and pages from the domains only')
    for a in accounts:
        rec = records.get(a['account_id'])
        if rec:
            a['name'] = str(Attio.value(rec, 'name') or '').strip()
            a['linkedin'] = str(Attio.value(rec, 'linkedin') or '').strip()
            a['domain'] = a['domain'] or _domain_of(rec)

    # ---- the client, then the canary
    alarms = []
    if client is None:
        if fixtures_dir:
            client = FixtureTreg(fixtures_dir, cap_usd=cap_usd)
        else:
            client = TregClient.from_env(cap_usd=cap_usd, max_cost_usd=0.005, timeout_s=60,
                                         log_path=os.path.join(directory, f'{today_d.isoformat()}-{label}-calls.jsonl'))
    replayed = isinstance(client, FixtureTreg)
    run = Run(client, win, today_d, cap_usd=cap_usd, wait_s=0 if replayed else RETRY_WAIT_S) if client else None
    canary = {'linkedin': 'skipped', 'indeed': 'skipped', 'detail': {}}
    blocked = None                        # (stop code, detail) for every account, or None
    if run is None:
        blocked = ('hiring:treg_refused', 'no TREG_TOKEN')
        alarms.append('!!! treg: TREG_TOKEN MISSING (a hiring hook is Live): hiring VENDOR FAILED, '
                      'no account read; add TREG_TOKEN and TREG_ORG, then re-run with a new --label')
    elif not accounts:
        pass                              # nobody to check: the canary would spend for nothing
    elif not run.reserve(canary_worst_usd()):
        blocked = ('hiring:cap_reached', f'cap ${cap_usd:.2f} does not cover the canary (${canary_worst_usd():.4f})')
    else:
        try:
            canary = run_canary(run)
        except Refused as e:
            canary['detail']['refused'] = e.detail
        finally:
            run.release(canary_worst_usd())
        if run.refused:
            blocked = ('hiring:treg_refused', run.refused)
    canary_ok = canary['linkedin'] == 'ok' and canary['indeed'] == 'ok'

    # ---- the accounts, in input order
    results: list = []
    todo = []
    canary_note = 'canary: ' + ', '.join(f'{s} {canary[s]}' for s in ('indeed', 'linkedin'))
    for a in accounts:
        base = {'account_id': a['account_id'], 'stop': None, 'category': None, 'flags': [], 'facts': []}
        if not (a['domain'] or a['name'] or page_slug(a['linkedin'])):
            results.append({**base, 'stop': ('hiring:no_identity', f"{a['where']}: no domain, Attio name or company page")})
        elif blocked is not None:
            results.append({**base, 'stop': blocked})
        elif not canary_ok:
            results.append({**base, 'flags': [('hiring:canary_failed', canary_note)]})
        else:
            results.append(None)
            todo.append((len(results) - 1, a))
    if todo:
        n = threads or int(os.environ.get('RESEARCH_HIRING_THREADS') or THREADS)
        with ThreadPoolExecutor(max_workers=max(1, n)) as pool:
            for (i, _a), res in zip(todo, pool.map(lambda t: check_account(run, t[1]), todo)):
                results[i] = res
    if blocked is None and accounts and not canary_ok:
        failed = [s for s in ('indeed', 'linkedin') if canary[s] != 'ok']
        skipped = sum(1 for r in results if r['flags'] and r['flags'][0][0] == 'hiring:canary_failed')
        alarms.append(f"!!! HIRING CANARY FAILED: {', '.join(failed)} · hiring VENDOR FAILED: no hiring pair "
                      f"is offered this run ({skipped} accounts skipped, no facts); the round goes on. "
                      f"{'; '.join(f'{k}: {v}' for k, v in canary['detail'].items())}")
    if run is not None and run.refused and not any('treg refused' in x for x in alarms):
        alarms.insert(0, _ALARM_REFUSED.format(why=run.refused))
    for res in results:
        rid = res['account_id']
        for code, detail in res.get('flags') or []:
            stage.flag(rid, code, detail)
        if res.get('stop'):
            stage.stop(rid, *res['stop'])
        else:
            stage.pass_on(rid)
    return _finish(ledger=ledger, results=results, canary=canary, alarms=alarms, notes=notes, client=client,
                   cap_usd=cap_usd, label=label, today=today_d.isoformat(), facts_path=facts_path,
                   directory=directory, started=started, win={**win, 'since': since}, why=why,
                   window_line=window_line)


def _report_row(res: dict) -> dict:
    keep = ('account_id', 'domain', 'name', 'variants', 'dropped', 'linkedin_used', 'linkedin_source',
            'category', 'cited', 'linkedin', 'indeed_queries')
    row = {k: res[k] for k in keep if k in res}
    row['flags'] = [code for code, _ in res.get('flags') or []]
    row['stop'] = res['stop'][0] if res.get('stop') else None
    return row


def _finish(*, ledger, results, canary, alarms, notes, client, cap_usd, label, today, facts_path,
            directory, started, win, why, window_line) -> tuple[int, dict]:
    """Writes the facts file and the report, then prints: the alarms first,
    then the summary, spend, facts path, ledger and report path."""
    facts = [f for r in results for f in (r.get('facts') or [])]
    written = None
    try:
        written = facts_mod.write_facts(facts_path, f'{today}-{label}', facts)
    except (OSError, ValueError) as e:
        notes.append(f'ERROR facts file not written: {e}')
    checked = [r for r in results if r.get('category')]
    hired = sum(1 for r in checked if r['category'] == 'hiring')
    unknown = sum(1 for r in checked if any(c == 'hiring:indeed_unknown' for c, _ in r['flags']))
    stops: dict[str, int] = {}            # every stop the ledger holds, bad input and duplicates too
    for s in ledger.stage(STAGE).to_dict()['stopped']:
        code = s['reason'].split(':', 1)[1]
        stops[code] = stops.get(code, 0) + 1
    skipped = sum(1 for r in results if not r.get('stop') and not r.get('category'))
    extra = ''
    if stops:
        extra += f", stopped {sum(stops.values())} ({', '.join(f'{k} {v}' for k, v in sorted(stops.items()))})"
    if skipped:
        extra += f', skipped {skipped} (canary failed)'
    summary = client.summary() if client is not None else {'spent_usd': 0.0, 'calls': 0, 'by_endpoint': {}}
    spent = client.spent_usd if client is not None else 0.0
    counts = {'checked': len(checked), 'hiring': hired, 'none': len(checked) - hired,
              'indeed_unknown': unknown, 'stopped': stops, 'skipped_canary_failed': skipped}
    extra_doc = {'today': today, 'window': win, 'config': why, 'canary': canary, 'counts': counts,
                 'facts_path': written, 'alarms': alarms, 'notes': notes,
                 'accounts': [_report_row(r) for r in results]}
    path, rep = report_mod.write_report(tool='research', label=label, ledger=ledger, started=started,
                                        ended=report_mod.now_iso(),
                                        cost={**summary, 'total_usd': round(spent, 6), 'cap_usd': cap_usd},
                                        applied=True, extra=extra_doc, directory=directory)
    for line in alarms:
        print(line)
    print(f'hiring: {len(checked)} checked -> hiring {hired}, none {len(checked) - hired} '
          f'(indeed unknown {unknown}){extra}; canary indeed {canary["indeed"]}, linkedin {canary["linkedin"]}')
    print(window_line)
    for line in notes:
        print(line)
    print(f'spend ${spent:.4f} over {summary.get("calls", 0)} calls (cap ${cap_usd:.2f})')
    print(f'facts {_rel(written)}')
    print(ledger.render())
    print(f'report {_rel(path)}')
    ok = ledger.balanced() and written is not None and path is not None
    return (0 if ok else 1), rep


def main(argv: list[str] | None = None) -> int:
    """`python3 -m tools.research hiring` (the `hiring` subparser in
    __main__.py hands its args here)."""
    parser = argparse.ArgumentParser(prog='python3 -m tools.research hiring')
    add_arguments(parser)
    return cmd(parser.parse_args(argv))


def add_arguments(p: argparse.ArgumentParser) -> None:
    p.add_argument('--cohort', action='append', required=True,
                   help="pick's cohort file(s): <record_id>\\t<domain>... per line (repeatable)")
    p.add_argument('--label', required=True, help='run label, e.g. <round label>-hiring')
    p.add_argument('--cap-usd', type=float, default=DEFAULT_CAP_USD, dest='cap_usd',
                   help=f'hard spend cap for this run (default ${DEFAULT_CAP_USD}, the per-batch price)')
    p.add_argument('--today', default=None, help='YYYY-MM-DD (rehearsals and fixture replays)')
    p.add_argument('--config', default=None,
                   help='outreach copy YAML (default: --fixtures DIR/outreach-copy.yaml, else the committed one)')
    p.add_argument('--fixtures', default=None, help='replay recorded treg and Attio answers: zero network')
    p.add_argument('--apply', action='store_true', help='spend: without it nothing is read or written')


def cmd(args) -> int:
    if args.today:
        try:
            date.fromisoformat(args.today)
        except ValueError:
            print(f'[hiring] --today must be YYYY-MM-DD, got {args.today!r}', file=sys.stderr)
            return 2
    if args.cap_usd is None or args.cap_usd < 0:
        print('[hiring] --cap-usd must be 0 or more', file=sys.stderr)
        return 2
    code, _ = run_hiring(cohorts=args.cohort, label=args.label, cap_usd=args.cap_usd, today=args.today,
                         apply=args.apply, config_path=args.config, fixtures_dir=args.fixtures)
    return code


if __name__ == '__main__':
    sys.exit(main())
