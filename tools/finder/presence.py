"""
tools/finder/presence.py — the strong-presence check for LinkedIn picks.

**Why** (Luka, 2026-10-08). Email and LinkedIn run in parallel on different
people, and LinkedIn is worth a seat's invite only for someone who is
actually there to read it. The bar: the person is still at the account
AND (500+ connections OR posted or commented in the last 90 days). The
planner (`tools/planner/fill.py`) sends a person to LinkedIn only with an
unexpired `strong` verdict; `weak` goes to email; `left` stops on both
channels (`fill:left_company`).

**How.** The planner writes `<date>-<label>-presence-needed.json`: the
LinkedIn-capable people (L4/L3, a URL, a LinkedIn row that fits) it is
about to pick and has no verdict for, capped at 3x the day's LinkedIn
remaining. This command reads them through Apify, never through our own
Unipile seats (a seat read is a profile view the prospect sees, and it
spends the seat's daily view budget):

  1. `harvestapi~linkedin-profile-scraper`, one read per person
     (~$0.004): `currentPosition` (still at the account? when it is empty,
     the `experience` entries with no end date) and `connectionsCount`.
     A URL goes to the actor exactly as stored: a member id
     (`/in/ACwAA...`) is case-sensitive. The scraper answers an id it
     cannot read with an error item, which grades weak as
     `presence:profile_missing` (or `presence:bad_linkedin_id` when the
     stored id was lowercased), never as "no current position".
  2. Only for people still there with under 500 connections:
     `harvestapi~linkedin-profile-posts` (newest post since 90 days ago,
     reposts included; $0.00175 a post, $0.001 a profile with none, $0.00005
     a run), then `harvestapi~linkedin-profile-comments` (newest comment,
     $0.002 each) for anyone with no post (prices read off the runs'
     `pricingInfo`, 2026-10-14).

The verdicts go to `tools/finder/runs/<date>-<label>-presence-facts.json`
in the R1 facts shape (scope `person`, name `linkedin_presence`, value
strong / weak / left, `expires_at` = the read date + 30 days), which the
planner reads with `--facts`. **Only the verdict is stored** (PRD 12
§9.6): connection counts and post dates are used to decide and then
dropped; the report says why in words ("connections 500+", "posted in the
last 90 days"), never the numbers.

**The 30-day cache.** Before paying, every `*-presence-facts.json` already
in the runs directory is read; a person with an unexpired verdict there is
copied into this run's file as it was (same `found_at` / `expires_at`,
flag `presence:cached`), so a re-plan never pays twice. The Attio field
that would hold this on the person is a proposal waiting on Luka (see
`tools/finder/docs/presence.md`); until it exists, the facts files are the cache.

    python3 -m tools.finder presence --needed tools/planner/runs/<D>-<label>-presence-needed.json \\
        --label L [--cap-usd 0.25] [--fixtures DIR] [--today YYYY-MM-DD] [--no-report]

Nothing is written anywhere but `tools/finder/runs/` (no Attio, no sheet,
no engine). Not free: the reads are paid; `--fixtures DIR` is zero-network.
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import re
import sys
import unicodedata
from datetime import date, datetime, timedelta, timezone

from ..ingest import report as report_mod
from ..ingest.ledger import Ledger
from .apify import charge_ceiling
from .budget import Budget
from .config import load as load_config
from .models import ApifyRun
from .rank import _company_key
from .reasons import PRESENCE_FLAGS, PRESENCE_REASONS, PRESENCE_STAGES

FACT_NAME = 'linkedin_presence'
STRONG, WEAK, LEFT = 'strong', 'weak', 'left'
CONNECTIONS_MIN = 500     # Luka: "500+ connections"
ACTIVE_DAYS = 90          # Luka: "posted/commented in the last 90 days"
VALID_DAYS = 30           # Luka: re-checked after 30 days
NAME_PREFIX_MIN = 6       # a company-name prefix match needs this many characters
_URN = re.compile(r'^ac[wo]aa', re.IGNORECASE)


class NeededError(ValueError):
    """The presence-needed file is missing, not JSON, or not a list."""


# ---------------------------------------------------------------- inputs


def load_needed(path: str) -> list[dict]:
    try:
        with open(path) as f:
            doc = json.load(f)
    except OSError as e:
        raise NeededError(f'{path}: cannot read ({e.strerror})') from None
    except json.JSONDecodeError as e:
        raise NeededError(f'{path}: not JSON ({e})') from None
    if not isinstance(doc, list):
        raise NeededError(f'{path}: not a JSON list (the planner writes a list)')
    return [row if isinstance(row, dict) else {} for row in doc]


def norm_url(url: str | None) -> str:
    """`https://www.LinkedIn.com/in/Jane-Doe/?x=1` -> `linkedin.com/in/jane-doe`."""
    text = (url or '').strip().lower().split('?', 1)[0].split('#', 1)[0].rstrip('/')
    text = re.sub(r'^https?://', '', text)
    return text[4:] if text.startswith('www.') else text


def profile_key(url: str | None) -> tuple[str, str]:
    """`('id', 'ACwAA...')` for a URN profile URL (the finder's Short mode
    returns those), else `('url', <the URL as given>)`. The profile scraper
    takes the first as `profileIds`, the second as `urls`."""
    path = norm_url(url)
    slug = path.rsplit('/in/', 1)[-1] if '/in/' in path else ''
    if slug and _URN.match(slug):
        original = (url or '').strip().split('?', 1)[0].rstrip('/')
        return 'id', original.rsplit('/', 1)[-1]
    return 'url', (url or '').strip()


def _slug(url: str | None, kind: str) -> str:
    path = norm_url(url)
    marker = f'/{kind}/'
    return path.split(marker, 1)[1].split('/', 1)[0] if marker in path else ''


def load_cache(directory: str, when: datetime) -> dict[str, dict]:
    """`{record_id: fact row}` from every `*-presence-facts.json` in
    `directory`: unexpired `linkedin_presence` rows, the latest `found_at`
    winning. An unreadable file is skipped (it is a cache, never a gate)."""
    out: dict[str, dict] = {}
    for path in sorted(glob.glob(os.path.join(directory, '*-presence-facts.json'))):
        try:
            with open(path) as f:
                rows = json.load(f).get('facts') or []
        except (OSError, ValueError, AttributeError):
            continue
        for row in rows:
            if not isinstance(row, dict) or row.get('name') != FACT_NAME:
                continue
            rid, expires = row.get('record_id'), _expiry(row.get('expires_at'))
            if not rid or row.get('value') not in (STRONG, WEAK, LEFT) or not expires:
                continue
            if when >= expires:
                continue
            prev = out.get(rid)
            if prev is None or str(row.get('found_at') or '') >= str(prev.get('found_at') or ''):
                out[rid] = row
    return out


def _expiry(text) -> datetime | None:
    if not isinstance(text, str) or len(text.strip()) != 10:
        return None
    try:
        d = date.fromisoformat(text.strip())
    except ValueError:
        return None
    return datetime(d.year, d.month, d.day, tzinfo=timezone.utc)


# --------------------------------------------------------------- verdicts



# Words that say nothing about WHICH firm it is; what is left is the name.
_GENERIC_WORDS = frozenset("""
the a an of and at on in by for
property properties management managment mgmt mgt pm group company companies co corp
corporation inc llc ltd lp llp pllc real estate realty realtors residential rental rentals
home homes apartment apartments enterprise enterprises partners associates services
holdings investments investment capital development developers living communities
""".split())


def _words(name: str | None) -> list[str]:
    s = unicodedata.normalize('NFKD', name or '')
    s = ''.join(c for c in s if not unicodedata.combining(c))
    return re.sub(r'[^a-z0-9 ]', ' ', s.casefold()).split()


def _distinct_words(name: str | None) -> set[str]:
    return {w for w in _words(name) if w not in _GENERIC_WORDS and len(w) >= 3}


def _initials(name: str | None) -> str:
    """"Professional Real Estate Appraisal Services" -> "preas"."""
    words = [w for w in _words(name) if w not in ('the', 'of', 'and', 'llc', 'inc')]
    return ''.join(w[0] for w in words) if len(words) >= 3 else ''


def same_company(position: dict, need: dict) -> bool:
    """Is this current position at the account? Any one piece of evidence
    is enough (a false `left` would also stop the person's email): the
    company LinkedIn page (slug or universal name), the company name read
    the way `rank._company_matches` reads it, or one name key starting
    with the other (at least `NAME_PREFIX_MIN` characters), against the
    Attio name or the account's company page name (its slug, hyphens as
    spaces). A position with no company name is no evidence of leaving,
    so it reads as still there (2026-10-09, bug 12: Preas Inc's page is
    professional-real-estate-appraisal-services, RealWise's imperium-llc,
    and RST & Associates' owner had a blank company; all three read
    `left`)."""
    account_slug = _slug(need.get('company_linkedin'), 'company')
    if account_slug and account_slug in (
            _slug(position.get('companyLinkedinUrl'), 'company'),
            (position.get('companyUniversalName') or '').strip().lower()):
        return True
    if not (position.get('companyName') or '').strip():
        return True
    page_name = '' if account_slug.replace('-', '').isdigit() else account_slug.replace('-', ' ')
    return any(_same_name(position.get('companyName'), want)
               for want in (need.get('company_name'), page_name))


def _same_name(position_name: str | None, account_name: str | None) -> bool:
    """The position's company name and one account name are one firm."""
    have = _company_key(position_name)
    want = _company_key(account_name)
    if not have or not want:
        return False
    if have == want:
        return True
    short, long_ = sorted((have, want), key=len)
    if len(short) >= NAME_PREFIX_MIN and long_.startswith(short):
        return True
    # The same firm under another trading name (2026-10-09: half of 30
    # `left` verdicts were "The Hamilton Companies" for The Hamilton
    # Company, "Bay Management" for Bay Property Management Group Austin,
    # "domino realty managment", "Professional Real Estate Appraisal
    # Services" for Preas Inc.): one shared distinctive word, or one name
    # is the other's initials.
    if _distinct_words(position_name) & _distinct_words(account_name):
        return True
    return have == _initials(account_name) or want == _initials(position_name)


# Fields only a real profile item carries. The scraper answers an id it
# cannot read with an error item in the profile's place (2026-10-09, 94 of
# them: `{"status": 400, "error": "You need to provide at least one valid
# argument...", "originalQuery": {...}, "free": true, ...}`), which has none.
_PROFILE_FIELDS = ('currentPosition', 'experience', 'connectionsCount', 'publicIdentifier',
                   'linkedinUrl', 'firstName', 'lastName', 'headline')


def scraper_error(item) -> bool:
    """Is this not a profile? No item, an `error` / `status` item, or one
    with none of the profile fields."""
    if not isinstance(item, dict) or not item:
        return True
    if 'error' in item or 'status' in item:
        return True
    return not any(k in item for k in _PROFILE_FIELDS)


def lowercased_member_id(url: str | None) -> bool:
    """A member-id URL (`/in/acwaa...`, `/in/acoaa...`) with no uppercase
    left in the id: it was lowercased somewhere upstream, and LinkedIn ids
    are case-sensitive, so no scraper can read it."""
    kind, value = profile_key(url)
    return kind == 'id' and value == value.lower()


def _undated_end(end) -> bool:
    """An `experience` endDate that means "still there": none at all, or
    the scraper's `{"text": "Present"}` (no year)."""
    if not end:
        return True
    return (isinstance(end, dict) and not end.get('year')
            and str(end.get('text') or '').strip().lower() in ('', 'present'))


def current_positions(item: dict) -> list[dict]:
    """`currentPosition`, else the `experience` entries with no end date.
    The scraper leaves `currentPosition: []` when the current role has no
    dates at all (2026-10-09: 8 of 20 profiles, each with an `experience`
    entry whose start and end dates are both null)."""
    positions = [p for p in (item.get('currentPosition') or []) if isinstance(p, dict)]
    if positions:
        return positions
    return [e for e in (item.get('experience') or [])
            if isinstance(e, dict) and _undated_end(e.get('endDate'))]


def judge_profile(item: dict | None, need: dict) -> tuple[str | None, str, str]:
    """`(verdict, why, flag)` from one profile item; verdict None means
    "still there, under 500 connections: read their activity". `flag` is
    a presence flag code or ''. A scraper error item is never read as a
    profile: it is the profile missing, not a profile with no position."""
    if scraper_error(item):
        if lowercased_member_id(need.get('linkedin')):
            return (WEAK, 'LinkedIn member id is stored lowercase; the id is case-sensitive, '
                          'so the scraper cannot read it', 'presence:bad_linkedin_id')
        return WEAK, 'profile not returned by the scraper', 'presence:profile_missing'
    positions = current_positions(item)
    if not positions:
        return WEAK, 'no current position on the profile', 'presence:no_current_position'
    if not any(same_company(p, need) for p in positions):
        names = ', '.join(sorted({(p.get('companyName') or '?').strip() for p in positions}))
        return LEFT, f'current company: {names}', ''
    connections = item.get('connectionsCount')
    if isinstance(connections, (int, float)) and connections >= CONNECTIONS_MIN:
        return STRONG, f'still at the account, connections {CONNECTIONS_MIN}+', ''
    return None, '', ''


def _recent(text, since: date) -> bool:
    if not isinstance(text, str) or len(text) < 10:
        return False
    try:
        return date.fromisoformat(text[:10]) >= since
    except ValueError:
        return False


def posted_since(items: list[dict], since: date) -> bool:
    return any(_recent((it.get('postedAt') or {}).get('date'), since)
               for it in items if isinstance(it, dict))


def commented_since(items: list[dict], since: date) -> bool:
    return any(_recent(it.get('createdAt'), since) for it in items if isinstance(it, dict))


# --------------------------------------------------------------- fixtures


class FixtureApify:
    """The three actors answered from `DIR/profiles.json` (`{url or URN id:
    item}`), `posts.json` and `comments.json` (`{url: [items]}`), keyed by
    the normalised URL; a key missing is an item never returned. An actor
    named in `DIR/failed.json` (a list) fails its run."""

    def __init__(self, directory: str, config: dict) -> None:
        def load(name: str, default):
            path = os.path.join(directory, name)
            if not os.path.exists(path):
                return default
            with open(path) as f:
                return json.load(f)
        self._profiles = {self._k(k): v for k, v in load('profiles.json', {}).items()}
        self._posts = {self._k(k): v for k, v in load('posts.json', {}).items()}
        self._comments = {self._k(k): v for k, v in load('comments.json', {}).items()}
        self._failed = set(load('failed.json', []))
        self._cfg = config['presence']
        self.calls: list[tuple[str, dict]] = []

    @staticmethod
    def _k(key: str) -> str:
        return key.lower() if _URN.match(key or '') else norm_url(key)

    def run_actor(self, actor: str, input: dict, *, timeout_s: int | None = None) -> ApifyRun:
        self.calls.append((actor, json.loads(json.dumps(input))))
        if actor in self._failed:
            return ApifyRun(actor=actor, status='FAILED', items=[], usd=0.0, error='fixture: failed')
        items: list[dict] = []
        if actor == self._cfg['profile_actor']:
            for url in input.get('urls') or []:
                if self._k(url) in self._profiles:
                    items.append({**self._profiles[self._k(url)], 'originalQuery': {'url': url}})
            for pid in input.get('profileIds') or []:
                if pid.lower() in self._profiles:
                    items.append({**self._profiles[pid.lower()], 'originalQuery': {'profileId': pid}})
            return ApifyRun(actor=actor, status='SUCCEEDED', items=items, usd=0.004 * len(items))
        posts = actor == self._cfg['posts_actor']
        table, field, query = ((self._posts, 'targetUrls', 'targetUrl') if posts
                               else (self._comments, 'profiles', 'profile'))
        targets = input.get(field) or []
        for url in targets:
            for it in (table.get(self._k(url)) or [])[:1]:
                items.append({**it, 'query': {query: url}})
        # billed like the live actors (2026-10-14): posts $0.00005 a run,
        # $0.00175 a post, $0.001 a profile with none; comments $0.002 each
        usd = (0.00005 + 0.00175 * len(items) + 0.001 * (len(targets) - len(items)) if posts
               else 0.002 * len(items))
        return ApifyRun(actor=actor, status='SUCCEEDED', items=items, usd=round(usd, 6))


# -------------------------------------------------------------------- run


def run_presence(*, needed, label: str, cap_usd: float | None = None, apify=None,
                 today: str | None = None, fixtures_dir: str | None = None,
                 cache_dir: str | None = None, runs_directory: str | None = None,
                 no_report: bool = False, config: dict | None = None) -> tuple[int, dict]:
    """The presence step end to end; returns `(exit_code, report)`. `needed`
    is a path to the planner's presence-needed file or an in-memory list.
    Exit 0 only when the stage balances and both files are written."""
    started = report_mod.now_iso()
    cfg = config or load_config()
    pcfg = cfg['presence']
    today_d = date.fromisoformat(today) if today else date.today()
    since = today_d - timedelta(days=ACTIVE_DAYS)
    expires_at = (today_d + timedelta(days=VALID_DAYS)).isoformat()
    when = datetime(today_d.year, today_d.month, today_d.day, tzinfo=timezone.utc)
    budget = Budget(pcfg['usd_per_run'] if cap_usd is None else cap_usd, cfg['unit_cost_usd'])
    ledger = Ledger('finder-presence', PRESENCE_REASONS, PRESENCE_FLAGS)
    stage = ledger.stage(PRESENCE_STAGES[0])
    directory = runs_directory if runs_directory is not None else report_mod.runs_dir('finder')
    facts_path = os.path.join(directory, f'{today_d.isoformat()}-{label}-presence-facts.json')
    rows: list[dict] = needed if isinstance(needed, list) else load_needed(needed)
    if apify is None:
        if fixtures_dir:
            apify = FixtureApify(fixtures_dir, cfg)
        else:
            from .apify import ApifyClient
            apify = ApifyClient(timeout_s=pcfg.get('timeout_s', 600))
    cache = load_cache(cache_dir if cache_dir is not None else directory, when)

    facts: list[dict] = []
    outcome: dict[str, dict] = {}

    def decide(rid: str, need: dict, verdict: str, why: str, flag: str = '') -> None:
        stage.pass_on(rid)
        if flag:
            stage.flag(rid, flag, why)
        outcome[rid] = {'record_id': rid, 'verdict': verdict, 'why': why}
        facts.append({'scope': 'person', 'record_id': rid,
                      'account_id': need.get('account_id') or '', 'name': FACT_NAME,
                      'value': verdict, 'found_at': today_d.isoformat(),
                      'expires_at': expires_at, 'reason': why,
                      'source': 'apify:harvestapi'})

    def stop(rid: str, reason: str, detail: str) -> None:
        stage.stop(rid, reason, detail)
        outcome[rid] = {'record_id': rid, 'verdict': None, 'stop': reason, 'why': detail}

    # ---- 1. arrive everyone, reuse the cache, keep who needs a read
    to_read: dict[str, dict] = {}
    for n, need in enumerate(rows, start=1):
        rid = str(need.get('record_id') or '').strip()
        if not rid:
            stage.arrive(f'row-{n}')
            stop(f'row-{n}', 'presence:bad_input', f'row {n}: no record_id')
            continue
        if rid in outcome or rid in to_read:
            stage.arrive(f'{rid}@row-{n}')
            stop(f'{rid}@row-{n}', 'presence:duplicate', f'row {n}: record_id already listed')
            continue
        stage.arrive(rid)
        if rid in cache:
            stage.pass_on(rid)
            stage.flag(rid, 'presence:cached', f"found_at {cache[rid].get('found_at')}")
            outcome[rid] = {'record_id': rid, 'verdict': cache[rid]['value'], 'cached': True,
                            'why': cache[rid].get('reason') or ''}
            facts.append(dict(cache[rid]))
            continue
        if not (need.get('linkedin') or '').strip():
            stop(rid, 'presence:no_url', 'no LinkedIn URL on record')
            continue
        to_read[rid] = need

    # ---- 2. one profile read per person (as many as the budget allows)
    afford = len(to_read)
    unit = budget.estimate('presence_profile')
    if unit > 0:
        afford = max(0, min(afford, int((budget.cap_usd - budget.spent_usd) / unit + 1e-9)))
    reading = dict(list(to_read.items())[:afford])
    for rid in list(to_read)[afford:]:
        stop(rid, 'presence:budget_exceeded', f'profile read: cap ${budget.cap_usd:.2f}')
    by_query: dict[str, str] = {}
    urls, ids = [], []
    for rid, need in reading.items():
        kind, value = profile_key(need['linkedin'])
        (ids if kind == 'id' else urls).append(value)
        by_query[value.lower() if kind == 'id' else norm_url(value)] = rid
    profiles: dict[str, dict] = {}
    failed_profile = False
    for kind, values in (('urls', urls), ('profileIds', ids)):
        if not values:
            continue
        # The values go as given: a member id is case-sensitive, and the
        # lowercased ones are exactly what the scraper cannot read.
        run = apify.run_actor(pcfg['profile_actor'],
                              {kind: values, 'profileScraperMode': pcfg['profile_mode']},
                              **charge_ceiling(apify, budget))
        # What Apify billed; the floor (only when it reported nothing) is the
        # profiles read. An error item is free (`"free": true`), so a batch of
        # unreadable ids does not eat the activity reads' budget.
        read = sum(1 for item in run.items if not scraper_error(item))
        budget.charge('presence_profile', n=read,
                      usd=run.billed_or(budget.estimate('presence_profile', read)))
        if run.status != 'SUCCEEDED':
            failed_profile = True
            for v in values:
                rid = by_query[v.lower() if kind == 'profileIds' else norm_url(v)]
                stop(rid, 'presence:actor_failed', f'profile read: {run.error or run.status}')
            continue
        for item in run.items:
            q = item.get('originalQuery') or {}
            key = (str(q.get('profileId') or '').lower() if 'profileId' in q
                   else norm_url(q.get('url')))
            rid = by_query.get(key)
            if rid is None:   # fall back to the public slug
                slug = (item.get('publicIdentifier') or '').lower()
                rid = next((r for k, r in by_query.items() if slug and k.endswith(f'/in/{slug}')),
                           None)
            # A real profile beats an error item for the same person.
            if rid is not None and (rid not in profiles or scraper_error(profiles[rid])):
                profiles[rid] = item

    # ---- 3. verdict from the profile, or read the activity
    activity: dict[str, str] = {}      # rid -> the URL the activity actors read
    for rid, need in reading.items():
        if rid in outcome:
            continue
        verdict, why, flag = judge_profile(profiles.get(rid), need)
        if verdict is not None:
            decide(rid, need, verdict, why, flag)
        else:
            activity[rid] = profiles[rid].get('linkedinUrl') or need['linkedin']

    def read_activity(actor: str, field: str, query_key: str, kind: str, rids: list[str],
                      extra: dict) -> dict[str, list[dict]] | None:
        """{rid: items} for `rids`, or None when the run failed; people the
        budget cannot cover stop `presence:budget_exceeded`."""
        if not rids:
            return {}
        if budget.would_exceed(kind, len(rids)):
            for rid in rids:
                stop(rid, 'presence:budget_exceeded', f'{field}: cap ${budget.cap_usd:.2f}')
            return None
        targets = {norm_url(activity[rid]): rid for rid in rids}
        run = apify.run_actor(actor, {field: [activity[r] for r in rids], **extra},
                              **charge_ceiling(apify, budget))
        # What Apify billed; the floor (only when it reported nothing) at the
        # actor's prices: each item, plus for posts a profile with no post
        # (`presence_post_none`) and the run start (`presence_post_run`).
        unanswered = max(0, len(rids) - len(run.items))
        floor = (budget.estimate(kind, len(run.items)) + budget.estimate(f'{kind}_none', unanswered)
                 + budget.estimate(f'{kind}_run'))
        budget.charge(kind, n=len(run.items), usd=run.billed_or(floor))
        if run.status != 'SUCCEEDED':
            for rid in rids:
                stop(rid, 'presence:actor_failed', f'{field}: {run.error or run.status}')
            return None
        got: dict[str, list[dict]] = {rid: [] for rid in rids}
        for item in run.items:
            rid = targets.get(norm_url((item.get('query') or {}).get(query_key)))
            if rid is not None:
                got[rid].append(item)
        return got

    # posts first, comments only for whoever has no recent post
    posts = read_activity(pcfg['posts_actor'], 'targetUrls', 'targetUrl', 'presence_post',
                          list(activity), {'maxPosts': 1, 'postedLimitDate': since.isoformat(),
                                           'includeQuotePosts': True, 'includeReposts': True,
                                           'scrapeReactions': False, 'scrapeComments': False})
    quiet = []
    for rid in activity:
        if rid in outcome:
            continue
        if posts is not None and posted_since(posts.get(rid) or [], since):
            decide(rid, reading[rid], STRONG, f'still at the account, posted in the last '
                   f'{ACTIVE_DAYS} days')
        else:
            quiet.append(rid)
    comments = read_activity(pcfg['comments_actor'], 'profiles', 'profile', 'presence_comment',
                             quiet, {'maxItems': 1})
    for rid in quiet:
        if rid in outcome:
            continue
        if comments is not None and commented_since(comments.get(rid) or [], since):
            decide(rid, reading[rid], STRONG, f'still at the account, commented in the last '
                   f'{ACTIVE_DAYS} days')
        else:
            decide(rid, reading[rid], WEAK, f'under {CONNECTIONS_MIN} connections, no post or '
                   f'comment in {ACTIVE_DAYS} days')

    # ---- 4. persist: the facts file (the planner's --facts) and the report
    verdicts = {v: sum(1 for o in outcome.values() if o.get('verdict') == v)
                for v in (STRONG, WEAK, LEFT)}
    os.makedirs(directory, exist_ok=True)
    doc = {'run_id': f'{today_d.isoformat()}-{label}-presence', 'generated_at': report_mod.now_iso(),
           'kind': 'presence', 'facts': facts}
    facts_written = None
    try:
        with open(facts_path, 'w') as f:
            f.write(json.dumps(doc, indent=1))
            f.write('\n')
        facts_written = facts_path
    except OSError as e:
        print(f'[presence] facts file not written: {e}', file=sys.stderr)
    extra = {'needed_file': needed if isinstance(needed, str) else None,
             'today': today_d.isoformat(), 'facts_path': facts_written,
             'verdicts': verdicts, 'cached': sum(1 for o in outcome.values() if o.get('cached')),
             'read': len(reading), 'activity_read': len(activity),
             'rows': [outcome[k] for k in outcome], 'failed_profile_run': failed_profile}
    args = dict(tool='finder', label=f'{label}-presence', ledger=ledger, started=started,
                ended=report_mod.now_iso(), cost={**budget.to_dict(),
                                                  'total_usd': round(budget.spent_usd, 4)},
                applied=False, extra=extra)
    path, rep = None, report_mod.build_report(**args)
    if not no_report:
        path, rep = report_mod.write_report(directory=directory, **args)
    print(ledger.render())
    ok = ledger.balanced() and facts_written is not None and (no_report or path is not None)
    return (0 if ok else 1), rep


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog='python3 -m tools.finder presence')
    parser.add_argument('--needed', required=True,
                        help="the planner's <date>-<label>-presence-needed.json")
    parser.add_argument('--label', required=True)
    parser.add_argument('--cap-usd', type=float, default=None, dest='cap_usd',
                        help='soft spend cap for this run (default config presence.usd_per_run)')
    parser.add_argument('--fixtures', default=None, help='zero-network replay directory')
    parser.add_argument('--today', default=None, help='YYYY-MM-DD (tests, replays)')
    parser.add_argument('--no-report', action='store_true', dest='no_report')
    args = parser.parse_args(argv)
    today = args.today or date.today().isoformat()
    out = os.path.join(report_mod.runs_dir('finder'), f'{today}-{args.label}-presence-facts.json')
    if os.path.exists(out):
        print(f'[presence] {out} exists: one label, one run (pick a new --label)', file=sys.stderr)
        return 2
    try:
        load_needed(args.needed)
    except NeededError as e:
        print(f'[presence] {e}', file=sys.stderr)
        return 2
    code, rep = run_presence(needed=args.needed, label=args.label, cap_usd=args.cap_usd,
                             today=today, fixtures_dir=args.fixtures, no_report=args.no_report)
    r = rep.get('report') or {}
    print(f"presence: {r.get('verdicts')} (cached {r.get('cached')}, read {r.get('read')}, "
          f"activity {r.get('activity_read')}); spend ${(rep.get('cost') or {}).get('total_usd', 0)}")
    print(f"facts: {r.get('facts_path')}")
    return code


if __name__ == '__main__':
    sys.exit(main())
