"""The bake-off referee: checks neither system used to grade itself.

    set -a && . ./.env && set +a
    PYTHONPATH=. python3 -m tools.finder.bakeoff.referee emails   --label L --accounts FILE
    PYTHONPATH=. python3 -m tools.finder.bakeoff.referee linkedin --label L --accounts FILE
    PYTHONPATH=. python3 -m tools.finder.bakeoff.referee packets  --label L --accounts FILE
    PYTHONPATH=. python3 -m tools.finder.bakeoff.referee audit-ingest --label L

- **emails**: every address any lane graded sendable (Verified / Catch-all),
  once, through BounceBan (catch-all resolving, $0.004) and MillionVerifier
  ($0.0018), both via treg. Arm a grades with vulnv, arm b with Kitt: neither
  referee is either arm's own verifier. Plus our free MX probe of three
  garbage addresses per domain (port 25 permitting).
- **linkedin**: every person with a LinkedIn URL, once, through HarvestAPI's
  profile read ($0.004): still at the account? current title -> persona.
  Tilts toward arm a (its people come from LinkedIn), which is why:
- **packets / audit-ingest**: a blind web audit. Every person only one arm
  found, plus every 5th person both found, goes out per account with no lane
  labels; workflow agents check the firm's site, LinkedIn and the web and
  answer real / at the company / which persona, each with an evidence URL.
"""
from __future__ import annotations

import argparse
import csv
import glob
import hashlib
import json
import os
import re
import sys
from concurrent.futures import ThreadPoolExecutor

from ..persona import persona_for_title
from ..treg import TregClient
from . import registry
from .run_arm import BASE, _accounts

_TOKENS = re.compile(r'[a-z0-9]+')
_NOISE = {'inc', 'llc', 'the', 'co', 'company', 'corp', 'corporation', 'group', 'management',
          'properties', 'property', 'realty', 'real', 'estate', 'ltd', 'pm', 'residential'}


def _dir(label: str) -> str:
    return os.path.join(BASE, label)


def _client(label: str, name: str, cap: float) -> TregClient:
    c = TregClient.from_env(log_path=os.path.join(_dir(label), f'referee-{name}-treg-calls.jsonl'),
                            cap_usd=cap)
    if c is None:
        raise SystemExit('TREG_TOKEN not set')
    return c


def _account_info(label: str) -> dict[str, dict]:
    info = {}
    for path in glob.glob(os.path.join(_dir(label), '*-identity.csv')) + \
            glob.glob(os.path.join(BASE, '*', '*-identity.csv')):
        for r in csv.DictReader(open(path)):
            info.setdefault(r['company_domain'], {
                'name': r.get('site_name') or r.get('attio_name'), 'attio_name': r.get('attio_name'),
                'linkedin': r.get('linkedin') or r.get('attio_linkedin')})
    return info


# -------------------------------------------------------------------- emails


def _sendable(label: str) -> dict[str, dict]:
    out: dict[str, dict] = {}
    for lane, res in registry.load_lanes(label).items():
        for p in res['people']:
            if p.get('email') and p.get('grade') in ('Verified', 'Catch-all'):
                e = p['email'].lower()
                out.setdefault(e, {'email': e, 'domain': p['domain'], 'lanes': {}})
                out[e]['lanes'][lane] = p['grade']
    return out


def emails(label: str, cap: float) -> str:
    treg = _client(label, 'emails', cap)
    todo = _sendable(label)
    path = os.path.join(_dir(label), 'referee-emails.json')
    done = (json.load(open(path)).get('emails') or {}) if os.path.exists(path) else {}
    for e, v in done.items():           # never pay twice for one address
        if e in todo and v.get('referee'):
            lanes = {**v.get('lanes', {}), **todo[e]['lanes']}
            todo[e] = {**v, 'lanes': lanes}

    def check(e: str) -> tuple[str, dict]:
        bb = treg.call('bounceban.people.email.verify', query={'email': e}, tag=e.split('@')[1])
        mv = treg.call('millionverifier.people.email.verify', query={'email': e}, tag=e.split('@')[1])
        b = bb.body if isinstance(bb.body, dict) else {}
        m = mv.body if isinstance(mv.body, dict) else {}
        verdict = {
            'bounceban': b.get('result') if bb.ok else f'error_{bb.status}',
            'bounceban_score': b.get('score'), 'accept_all': b.get('is_accept_all'),
            'millionverifier': m.get('result') if mv.ok else f'error_{mv.status}',
        }
        bbr, mvr = verdict['bounceban'], verdict['millionverifier']
        if bbr == 'deliverable':
            verdict['referee'] = 'deliverable'
        elif bbr == 'undeliverable' or mvr == 'invalid':
            verdict['referee'] = 'undeliverable'
        elif bbr == 'risky' or mvr in ('catch_all', 'unknown'):
            verdict['referee'] = 'risky'
        elif mvr == 'ok':
            verdict['referee'] = 'deliverable'
        else:
            verdict['referee'] = 'unknown'
        return e, verdict

    fresh = [e for e, v in todo.items() if not v.get('referee')]
    with ThreadPoolExecutor(max_workers=8) as pool:
        for e, verdict in pool.map(check, fresh):
            todo[e].update(verdict)
    print(f'referee emails: {len(fresh)} checked now, {len(todo) - len(fresh)} already checked')

    # free: does each domain's own MX accept three garbage addresses?
    mx = {}
    try:
        from ..convention import garbage_locals
        from ..mxprobe import probe
        for d in sorted({v['domain'] for v in todo.values()}):
            answers = probe(d, [f'{g}@{d}' for g in garbage_locals()])
            mx[d] = 'accept_all' if answers and all(a == 'accept' for a in answers) else \
                'rejects' if any(a == 'reject' for a in answers) else 'unknown'
    except Exception as error:  # port 25 closed, no MX: the probe has nothing to say
        mx['_error'] = f'{type(error).__name__}: {str(error)[:120]}'
    json.dump({'emails': todo, 'mx': mx, 'treg': treg.summary()}, open(path, 'w'), indent=1)
    return path


# ------------------------------------------------------------------ linkedin


def _company_tokens(name: str | None) -> set[str]:
    return {t for t in _TOKENS.findall((name or '').lower()) if t not in _NOISE}


def _company_slug(url: str | None) -> str | None:
    m = re.search(r'/company/([^/?#]+)', url or '')
    return m.group(1).lower() if m else None


def linkedin(label: str, cap: float, everyone: bool = False) -> str:
    treg = _client(label, 'linkedin', cap)
    people, _ = registry.build(label)
    info = _account_info(label)
    # people only one system found, plus every 5th person both found (Luka
    # 2026-10-13: keep the test inside the $10 loaded); --all reads everyone
    todo = [p for p in people.values() if p['linkedin']
            and (everyone or len(p['found_by']) == 1 or _h(p['uid']) % 5 == 0)]
    path = os.path.join(_dir(label), 'referee-linkedin.json')
    done = (json.load(open(path)).get('people') or {}) if os.path.exists(path) else {}
    todo = [p for p in todo if p['uid'] not in done or done[p['uid']].get('verdict') == 'unknown']

    def check(person: dict) -> tuple[str, dict]:
        url = person['linkedin'][0]
        ident = url.split('/in/', 1)[1].strip('/')
        query = {'main': 'true', **({'profileId': ident} if ident.startswith('ACw') else {'url': url})}
        r = treg.call('harvestapi.linkedin.user.profile.main', query=query, tag=person['domain'])
        el = (r.body or {}).get('element') if r.ok and isinstance(r.body, dict) else None
        if not isinstance(el, dict):
            return person['uid'], {'verdict': 'unknown', 'detail': f'http_{r.status}'}
        current = el.get('currentPosition') or []
        if isinstance(current, dict):
            current = [current]
        if not current:
            current = [x for x in (el.get('experience') or [])
                       if 'present' in str((x.get('endDate') or {}).get('text', '')).lower()]
        acct = info.get(person['domain'], {})
        a_slug = _company_slug(acct.get('linkedin'))
        a_tokens = _company_tokens(acct.get('name')) | _company_tokens(acct.get('attio_name')) \
            | _company_tokens(person['domain'].split('.')[0])
        at, title = None, None
        for pos in current:
            slug = _company_slug(pos.get('companyLinkedinUrl')) or (pos.get('companyUniversalName') or '').lower()
            toks = _company_tokens(pos.get('companyName'))
            if (a_slug and slug == a_slug) or (toks and toks & a_tokens):
                at, title = pos, pos.get('position') or pos.get('title')
                break
        if at is None:
            return person['uid'], {'verdict': 'not_at_company', 'current': [
                (p.get('companyName'), p.get('position')) for p in current][:3],
                'connections': el.get('connectionsCount')}
        persona, _ = persona_for_title(title or '')
        return person['uid'], {'verdict': 'current_target' if persona else 'current_other_role',
                               'title': title, 'persona': persona,
                               'connections': el.get('connectionsCount'),
                               'public_url': el.get('linkedinUrl')}

    with ThreadPoolExecutor(max_workers=8) as pool:
        results = {**done, **dict(pool.map(check, todo))}
    print(f'referee linkedin: {len(todo)} read now, {len(results)} on file')
    json.dump({'people': results, 'treg': treg.summary()}, open(path, 'w'), indent=1)
    return path


_LEGAL = re.compile(r'\b(llc|l l c|inc|incorporated|co|corp|corporation|company|ltd|lp|llp|pllc|the)\b')


def _compact(name: str | None) -> str:
    """'Eaglerock Management, LLC' -> 'eaglerockmanagement'."""
    text = _LEGAL.sub(' ', (name or '').lower().replace('&', ' and '))
    return re.sub(r'[^a-z0-9]', '', text)


_GENERIC = set('''property properties management mgmt mgt real estate realty group residential rentals rental
homes home services service company co inc llc ltd limited corp corporation the and of a an pm
partners holdings llp lp pllc'''.split())


def _distinct(name: str | None) -> str:
    """The words that make a firm name its own: 'Rise Real Estate Group' -> 'rise',
    'Torrey Hills Properties LLC' -> 'torreyhills', 'J&M Realty corp' -> 'jm'."""
    words = re.findall(r'[a-z0-9]+', (name or '').lower().replace('&', ' '))
    return ''.join(w for w in words if w not in _GENERIC)


def strict_same_company(position: dict, acct: dict, domain: str) -> bool:
    """Is this current position at the account?
    - The position links a LinkedIn company page: it must be the account's
      own page (slug equal, or equal but for a trailing number), or carry
      exactly one of the account's names. Catches '... Hills Properties' and
      'Boyle Investment Management Limited' look-alikes.
    - Only a typed company name, no page: its distinctive words (generic
      ones like real / estate / property / management dropped) must equal
      the account's ('Rise Real Estate' = RISE; 'Torrey Hills' != 'Hills').
    2026-10-13: word overlap let 13 owners of other 'Hills' firms through;
    exact names alone then rejected RISE's own owners."""
    want = {_compact(_company_slug(acct.get('linkedin')) or ''), _compact(acct.get('name')),
            _compact(acct.get('attio_name')), _compact(domain.split('.')[0])} - {''}
    want_d = {_distinct(acct.get('name')), _distinct(acct.get('attio_name')),
              _distinct((_company_slug(acct.get('linkedin')) or '').replace('-', ' ')),
              _distinct(domain.split('.')[0])} - {''}

    def same(x: str, y: str) -> bool:
        if not x or not y:
            return False
        if x == y:
            return True
        long_, short = (x, y) if len(x) > len(y) else (y, x)
        return len(short) >= 6 and long_.startswith(short) and long_[len(short):].isdigit()
    page = _company_slug(position.get('companyLinkedinUrl'))
    if page:
        got = {_compact(page), _compact(position.get('companyUniversalName')),
               _compact(position.get('companyName'))} - {''}
        return any(same(g, w) for g in got for w in want)
    name = position.get('companyName')
    if not (name or '').strip():
        return False
    return _distinct(name) in want_d or _compact(name) in want


def linkedin_apify(label: str, everyone: bool = False, force: bool = False) -> str:
    """The same LinkedIn read through our own Apify account (HarvestAPI's
    profile scraper, $0.004 a profile, the presence step's actor and parser),
    for when the treg balance is spent. Same verdicts as `linkedin`."""
    from ..apify import ApifyClient
    from ..config import load as load_config
    from ..presence import current_positions, norm_url, profile_key, scraper_error
    pcfg = load_config()['presence']
    apify = ApifyClient()
    people, _ = registry.build(label)
    info = _account_info(label)
    path = os.path.join(_dir(label), 'referee-linkedin.json')
    done = {} if force else ((json.load(open(path)).get('people') or {}) if os.path.exists(path) else {})
    todo = [p for p in people.values() if p['linkedin']
            and (everyone or len(p['found_by']) == 1 or _h(p['uid']) % 5 == 0)
            and (p['uid'] not in done or done[p['uid']].get('verdict') == 'unknown')]
    by_query, urls, ids = {}, [], []
    for p in todo:
        kind, value = profile_key(p['linkedin'][0])
        (ids if kind == 'id' else urls).append(value)
        by_query[value.lower() if kind == 'id' else norm_url(value)] = p['uid']
    items: dict[str, dict] = {}
    usd = 0.0
    for kind, values in (('urls', urls), ('profileIds', ids)):
        if not values:
            continue
        run = apify.run_actor(pcfg['profile_actor'], {kind: values, 'profileScraperMode': pcfg['profile_mode']},
                              timeout_s=1500)
        usd += run.usd or 0.0
        for item in run.items:
            q = item.get('originalQuery') or {}
            key = str(q.get('profileId') or '').lower() if 'profileId' in q else norm_url(q.get('url'))
            uid = by_query.get(key)
            if uid and (uid not in items or scraper_error(items[uid])):
                items[uid] = item
    results = dict(done)
    for p in todo:
        item = items.get(p['uid'])
        if not item or scraper_error(item):
            results[p['uid']] = {'verdict': 'unknown', 'detail': 'no profile read'}
            continue
        acct = info.get(p['domain'], {})
        current = current_positions(item)
        at = next((pos for pos in current if strict_same_company(pos, acct, p['domain'])), None)
        raw = [{'company': x.get('companyName'), 'url': x.get('companyLinkedinUrl'),
                'universal': x.get('companyUniversalName'), 'title': x.get('position') or x.get('title')}
               for x in current][:4]
        if at is None:
            results[p['uid']] = {'verdict': 'not_at_company', 'connections': item.get('connectionsCount'),
                                 'current': raw}
            continue
        title = at.get('position') or at.get('title')
        persona, _ = persona_for_title(title or '')
        results[p['uid']] = {'verdict': 'current_target' if persona else 'current_other_role',
                             'title': title, 'persona': persona, 'company': at.get('companyName'),
                             'company_url': at.get('companyLinkedinUrl'), 'current': raw,
                             'connections': item.get('connectionsCount')}
    print(f'referee linkedin (apify): {len(todo)} read now (${usd:.3f}), {len(results)} on file')
    json.dump({'people': results, 'apify_usd': round(usd, 4)}, open(path, 'w'), indent=1)
    return path


# -------------------------------------------------------------------- audit


def _h(s: str) -> int:
    return int(hashlib.sha1(s.encode()).hexdigest()[:8], 16)


def packets(label: str, accounts_file: str) -> str:
    people, _ = registry.build(label)
    info = _account_info(label)
    out_dir = os.path.join(_dir(label), 'audit', 'packets')
    os.makedirs(out_dir, exist_ok=True)
    os.makedirs(os.path.join(_dir(label), 'audit', 'verdicts'), exist_ok=True)
    total = 0
    # who goes to the auditors (~80 people, 2026-10-13): every person only
    # arm a found, every one-system person with no LinkedIn URL (the LinkedIn
    # read can't judge them), a fixed random 40 of arm b's extras with a URL
    # (to cross-check that read), and 12 people both arms found
    ordered = sorted(people.values(), key=lambda p: _h('pick' + p['uid']))
    b_only = [p for p in ordered if p['found_by'] == ['b'] and p['linkedin']][:40]
    both = [p for p in ordered if len(p['found_by']) == 2][:12]
    pick = {p['uid'] for p in ordered if p['found_by'] == ['a']
            or (len(p['found_by']) == 1 and not p['linkedin'])} | {p['uid'] for p in b_only + both}
    for domain, _rid in _accounts(accounts_file):
        mine = [p for p in people.values() if p['domain'] == domain]
        chosen = [p for p in mine if p['uid'] in pick]
        chosen.sort(key=lambda p: _h('order' + p['uid']))
        acct = info.get(domain, {})
        packet = {'account': {'domain': domain, 'name': acct.get('name'), 'website': f'https://{domain}',
                              'linkedin': acct.get('linkedin')},
                  'people': [{'uid': p['uid'], 'names': p['names'], 'titles': p['titles'],
                              'linkedin': p['linkedin'][:2]} for p in chosen]}
        json.dump(packet, open(os.path.join(out_dir, f'{domain}.json'), 'w'), indent=1)
        total += len(chosen)
    print(f'{total} people in {len(_accounts(accounts_file))} packets -> {out_dir}')
    return out_dir


def audit_ingest(label: str) -> str:
    verdicts = {}
    for path in glob.glob(os.path.join(_dir(label), 'audit', 'verdicts', '*.json')):
        for v in json.load(open(path)).get('verdicts') or []:
            verdicts[v['uid']] = v
    path = os.path.join(_dir(label), 'referee-audit.json')
    json.dump({'verdicts': verdicts}, open(path, 'w'), indent=1)
    return path


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog='python3 -m tools.finder.bakeoff.referee')
    ap.add_argument('stage', choices=('emails', 'linkedin', 'linkedin-apify', 'packets', 'audit-ingest'))
    ap.add_argument('--label', required=True)
    ap.add_argument('--accounts')
    ap.add_argument('--cap-usd', type=float, default=5.0, dest='cap_usd')
    ap.add_argument('--all', action='store_true', help='linkedin: read every person, not the sample')
    ap.add_argument('--force', action='store_true', help='linkedin-apify: re-read people already on file')
    a = ap.parse_args(argv)
    if a.stage == 'emails':
        print(emails(a.label, a.cap_usd))
    elif a.stage == 'linkedin':
        print(linkedin(a.label, a.cap_usd, a.all))
    elif a.stage == 'linkedin-apify':
        print(linkedin_apify(a.label, a.all, a.force))
    elif a.stage == 'packets':
        print(packets(a.label, a.accounts))
    else:
        print(audit_ingest(a.label))
    return 0


if __name__ == '__main__':
    sys.exit(main())
