"""One arm of the treg bake-off: our finder + contact step, end to end, isolated.

    set -a && . ./.env && set +a
    PYTHONPATH=. python3 -m tools.finder.bakeoff.run_arm find    --arm a --label L --accounts FILE
    PYTHONPATH=. python3 -m tools.finder.bakeoff.run_arm contact --arm a --label L --accounts FILE
    PYTHONPATH=. python3 -m tools.finder.bakeoff.run_arm result  --arm a --label L

Both arms run the SAME code, the system we use, and differ only where data is
bought (`context/research/treg-bakeoff-plan-2026-10-13.md`):

| Arm | find people source | contact finders | contact verifier |
|---|---|---|---|
| a (ours) | 4 Apify persona pulls | Findymail, Prospeo, Anymailfinder, Icypeas, Enrow | vulnv (Apify) |
| b (treg) | treg vendors (`treg_people.py`) | `treg_finder_order` (`treg_finders.py`) | Kitt (`TregVerifier`) |

Identity, team pages, persona labels, merge, the email convention, the
catch-all control, the second pass and the outcome rules are shared.

Two extra contact lanes run on arm a's people, so email finders are also
compared on identical names: `xb` (the treg arm's waterfall + Kitt verifier)
and `xr` (treg's own routed `treg.people.email.find`, $0.05 ceiling, verify
on, Exa excluded: treg out of the box).

Isolation: everything lands in `tools/finder/runs/bakeoff/<label>/<lane>/`.
`find` reads Attio (as always) and writes CSVs only. `contact` never touches
Attio or the Campaign queue: it reads the people `find` just found from an
in-memory stand-in (the fixture Attio `contact` already has), runs dry (no
writes, no queue POSTs), and its vendor lookups are real and paid. Every
person found is looked up (full depth), not just the planner's one per level.
"""
from __future__ import annotations

import argparse
import csv
import glob
import json
import os
import sys
import time
from datetime import date

from ..config import load as load_config
from ..models import name_key
from ..persona import level_for

BASE = 'tools/finder/runs/bakeoff'
_LEVEL_ORDER = {'L4': 0, 'L3': 1, 'L2': 2, 'L1': 3}


def arm_dir(label: str, arm: str) -> str:
    return os.path.join(BASE, label, arm)


def _latest(pattern: str) -> str | None:
    paths = sorted(glob.glob(pattern))
    return paths[-1] if paths else None


def _accounts(path: str) -> list[tuple[str, str]]:
    out = []
    for line in open(path):
        parts = line.strip().split('\t')
        if parts and parts[0]:
            out.append((parts[0].strip().lower(), parts[1].strip() if len(parts) > 1 else ''))
    return out


def _timing(directory: str, stage: str, started: float, ended: float, **extra) -> None:
    path = os.path.join(directory, 'timing.json')
    data = json.load(open(path)) if os.path.exists(path) else {}
    data[stage] = {'started_epoch': started, 'ended_epoch': ended,
                   'wall_s': round(ended - started, 1), **extra}
    json.dump(data, open(path, 'w'), indent=1)


# --------------------------------------------------------------------- find


def _slug(domain: str) -> str:
    return ''.join(c if c.isalnum() else '-' for c in domain.lower()).strip('-')


def run_find(arm: str, label: str, accounts_file: str, cap_usd: float | None,
             parallel: int = 8) -> int:
    """`find.sh`, exactly: one finder process per account, `parallel` at a
    time, $0.50 cap each, label `<label>-<arm>-find-<slug>`. Arm b adds
    `--source treg`; nothing else differs."""
    import subprocess
    from concurrent.futures import ThreadPoolExecutor
    directory = arm_dir(label, arm)
    os.makedirs(directory, exist_ok=True)
    accounts = _accounts(accounts_file)
    cap = cap_usd if cap_usd is not None else 0.50

    def one(domain: str) -> tuple[str, int, float]:
        cmd = [sys.executable, '-u', '-m', 'tools.finder', 'find', '--account', domain,
               '--label', f'{label}-{arm}-find-{_slug(domain)}', '--cap-usd', str(cap),
               '--runs-dir', directory]
        if arm == 'b':
            cmd += ['--source', 'treg']
        t = time.time()
        with open(os.path.join(directory, f'find-{_slug(domain)}.log'), 'w') as log:
            code = subprocess.run(cmd, stdout=log, stderr=subprocess.STDOUT).returncode
        return domain, code, round(time.time() - t, 1)

    started = time.time()
    with ThreadPoolExecutor(max_workers=parallel) as pool:
        results = list(pool.map(one, [d for d, _ in accounts]))
    reports = _find_reports(arm, label)
    cost = {'total_usd': round(sum((r.get('cost') or {}).get('total_usd') or 0 for r in reports), 4),
            'people': sum((r.get('cost') or {}).get('people') or 0 for r in reports)}
    failed = [d for d, code, _ in results if code != 0]
    _timing(directory, 'find', started, time.time(), exit=1 if failed else 0, cost=cost,
            per_account_s={d: s for d, _, s in results}, failed=failed)
    print(f'finder: {len(results) - len(failed)} ok / {len(failed)} failed {failed}')
    return 1 if failed else 0


def _find_reports(arm: str, label: str) -> list[dict]:
    """Every finder run report in the arm's folder (one per account)."""
    out = []
    for path in sorted(glob.glob(os.path.join(arm_dir(label, arm), '*.json'))):
        try:
            doc = json.load(open(path))
        except ValueError:
            continue
        if isinstance(doc, dict) and doc.get('tool') == 'finder' \
                and not str(doc.get('label') or '').endswith('-contact'):
            out.append(doc)
    return out


# ------------------------------------------------------------------ contact


def _company(rid: str, domain: str, name: str, linkedin: str | None) -> dict:
    values = {'domains': [{'domain': domain}], 'name': [{'value': name or domain}]}
    if linkedin:
        values['linkedin'] = [{'value': linkedin}]
    return {'id': {'record_id': rid}, 'values': values}


def _person(pid: str, row: dict, company_rid: str, email: str | None) -> dict:
    values = {
        'name': [{'first_name': row['first_name'], 'last_name': row['last_name'],
                  'full_name': row['full_name']}],
        'company': [{'target_record_id': company_rid}],
        'job_title': [{'value': row['job_title']}],
    }
    if row.get('linkedin'):
        values['linkedin'] = [{'value': row['linkedin']}]
    if email:
        values['email_addresses'] = [{'email_address': email}]
    return {'id': {'record_id': pid}, 'values': values}


LANES = {   # lane -> (whose find outputs, which vendors, finder_order override)
    'a': ('a', 'ours', None),
    'b': ('b', 'treg', None),
    'xb': ('a', 'treg', None),
    'xr': ('a', 'treg', ['treg_routed']),
}


def build_stand_in(arm: str, label: str, accounts_file: str) -> tuple[dict, list[dict], dict]:
    """(attio data, picks, people by id) from this arm's find outputs."""
    from ...ingest.site_emails import facts_path as _facts_path
    directory = arm_dir(label, arm)
    people_csvs = sorted(glob.glob(os.path.join(directory, f'*-{label}-{arm}*-people.csv')))
    if not people_csvs:
        raise SystemExit(f'no people CSV in {directory}: run find first')
    order = _accounts(accounts_file)
    rid_by_domain = {d: rid or f'co:{d}' for d, rid in order}
    li_by_domain = {}
    for accounts_csv in glob.glob(os.path.join(directory, f'*-{label}-{arm}*-accounts.csv')):
        for r in csv.DictReader(open(accounts_csv)):
            li_by_domain[r['company_domain']] = r.get('linkedin') or r.get('attio_linkedin')
    site_email = {}
    rows = []
    for people_csv in people_csvs:
        rows += list(csv.DictReader(open(people_csv)))
        facts_path = _facts_path(people_csv)
        if os.path.exists(facts_path):
            for f in json.load(open(facts_path)).get('facts') or []:
                site_email[(f['domain'], f['full_name'].strip().lower())] = (f['value'], f.get('source_url'))
    domain_rank = {d: i for i, (d, _) in enumerate(order)}
    rows.sort(key=lambda r: (domain_rank.get(r['company_domain'], 999),
                             _LEVEL_ORDER.get(r['target_level'], 9)))
    companies = {}
    people, picks, by_id = [], [], {}
    for i, r in enumerate(rows):
        d = r['company_domain']
        rid = rid_by_domain.get(d, f'co:{d}')
        if rid not in companies:
            companies[rid] = _company(rid, d, r.get('company_name') or d, li_by_domain.get(d))
        pid = f'bake-{arm}-{i:04d}'
        email, src = site_email.get((d, r['full_name'].strip().lower()), (None, None))
        people.append(_person(pid, r, rid, email))
        picks.append({'record_id': pid, 'account_id': rid, 'level': r['target_level'],
                      'persona': r['persona'], 'campaign_ids': ['bakeoff']})
        by_id[pid] = {**r, 'discovery_email': email, 'discovery_email_source': src}
    return {'people': people, 'companies': list(companies.values())}, picks, by_id


def _known_misses(directory: str) -> set[tuple[str, str]]:
    """(person id, vendor) pairs a vendor already answered 'no match' for
    today, from every earlier contact report of this lane (attempts cut short
    by a network drop included): a re-run never asks again. Finds are
    already read back by the contact step itself (`_saved_finds`)."""
    misses = set()
    for path in glob.glob(os.path.join(directory, '**', '*-contact.json'), recursive=True):
        for row in ((json.load(open(path)).get('report') or {}).get('rows') or []):
            for call in row.get('vendor_calls') or []:
                if call.get('verdict') == 'not_found' and call.get('http_status') in (200, 400):
                    misses.add((row['record_id'], call.get('vendor')))
    return misses


class _SkipKnownMisses:
    """A finder that answers a known miss from the cache and asks the vendor
    only about everyone else (bake-off re-runs after a network drop)."""

    def __init__(self, inner, misses: set[tuple[str, str]]) -> None:
        self.inner, self.misses, self.name = inner, misses, inner.name

    def find(self, people, on_found):
        from ..models import Find
        known = [p for p in people if (p.ledger_id, self.name) in self.misses]
        rest = [p for p in people if (p.ledger_id, self.name) not in self.misses]
        out = [Find(person_id=p.ledger_id, vendor=self.name, verdict='not_found',
                    detail='no match earlier today (re-run)', http_status=200) for p in known]
        return out + (self.inner.find(rest, on_found) if rest else [])

    def __getattr__(self, attr):
        return getattr(self.inner, attr)


def run_contact(lane: str, label: str, accounts_file: str, cap_usd: float | None) -> int:
    from ..contact import FixtureContactAttio, FixtureQueue, run_contact as contact
    from ..http import urllib_transport
    people_arm, vendors, order = LANES[lane]
    directory = arm_dir(label, lane)
    os.makedirs(directory, exist_ok=True)
    data, picks, by_id = build_stand_in(people_arm, label, accounts_file)
    json.dump(by_id, open(os.path.join(directory, 'stand-in-people.json'), 'w'), indent=1)
    cfg = load_config()
    cap = cap_usd if cap_usd is not None else round(0.10 * len(picks) + 0.005, 2)
    treg = None
    arm = lane
    if vendors == 'treg':
        from ..treg import TregClient
        from .. import treg_finders
        cfg['finder_order'] = list(order or cfg['treg_finder_order'])
        cfg['unit_cost_usd'] = {**cfg['unit_cost_usd'], **cfg['treg_unit_cost_usd']}
        treg = TregClient.from_env(
            log_path=os.path.join(directory, f'{date.today().isoformat()}-{label}-{arm}-contact-treg-calls.jsonl'),
            cap_usd=cap)
        if treg is None:
            raise SystemExit('TREG_TOKEN not set')
        treg_finders.set_client(treg)
        apify = treg_finders.TregVerifier(treg)
        vendor_env = {'TREG_TOKEN': treg.token}
    else:
        from ..apify import ApifyClient
        apify = ApifyClient()
        vendor_env = dict(os.environ)
    from .. import finders as finders_mod
    misses = _known_misses(directory)
    real_build = finders_mod.build_vendors
    if misses:
        print(f'[bakeoff {lane}] {len(misses)} known vendor misses from earlier attempts: not asked again')
        finders_mod.build_vendors = lambda *a, **k: [_SkipKnownMisses(v, misses) for v in real_build(*a, **k)]
    started = time.time()
    try:
        code, report = contact(picks=picks, apply=False, label=f'{label}-{arm}', cap_usd=cap,
                               attio=FixtureContactAttio(data), apify=apify, vendor_env=vendor_env,
                               transport=urllib_transport, queue=FixtureQueue(dry_run=True),
                               runs_directory=directory, config=cfg)
    finally:
        finders_mod.build_vendors = real_build
    extra = {'exit': code, 'picks': len(picks), 'cap_usd': cap, 'cost': (report or {}).get('cost')}
    if treg is not None:
        extra['treg'] = treg.summary()
        if isinstance(apify, object) and hasattr(apify, 'raw'):
            json.dump(apify.raw, open(os.path.join(directory, 'kitt-verify-raw.json'), 'w'), indent=1)
    _timing(directory, 'contact', started, time.time(), **extra)
    return code


# ------------------------------------------------------------------- result


def write_result(arm: str, label: str) -> str:
    """One normalised file per lane for the referee and the comparison."""
    people_arm = LANES[arm][0]
    directory = arm_dir(label, arm)
    by_id = json.load(open(os.path.join(directory, 'stand-in-people.json')))
    contact_report = _latest(os.path.join(directory, f'*-{label}-{arm}-contact.json'))
    find_reports = _find_reports(people_arm, label)
    rows = {}
    contact_cost = {}
    if contact_report:
        rep = json.load(open(contact_report))
        rows = {r['record_id']: r for r in (rep.get('report') or {}).get('rows') or []}
        contact_cost = rep.get('cost') or {}
    treg_accounts: dict = {}
    for doc in find_reports:
        treg_accounts.update((doc.get('report') or {}).get('treg_accounts') or {})
    vendors_by: dict = {}
    for domain, acct in treg_accounts.items():
        for p in acct.get('people') or []:
            slot = vendors_by.setdefault((domain, p['key']), {'vendors': [], 'extra': {}})
            slot['vendors'] += [v for v in p.get('vendors') or [] if v not in slot['vendors']]
            for k, v in (p.get('extra') or {}).items():
                slot['extra'].setdefault(k, v)
    people = []
    for pid, p in by_id.items():
        r = rows.get(pid, {})
        key = name_key(p['first_name'], p['last_name'])
        treg_info = vendors_by.get((p['company_domain'], key)) or {}
        li = p.get('linkedin') or ''
        people.append({
            'arm': arm, 'id': pid, 'domain': p['company_domain'], 'first_name': p['first_name'],
            'last_name': p['last_name'], 'full_name': p['full_name'], 'title': p['job_title'],
            'persona': p['persona'], 'level': p['target_level'], 'linkedin': li or None,
            'linkedin_public': bool(li) and '/in/ACw' not in li, 'found_via': p['found_via'],
            'vendors': treg_info.get('vendors') or ([] if people_arm == 'b' else p['found_via'].split(', ')),
            'extra': treg_info.get('extra') or {},
            'discovery_email': p.get('discovery_email'),
            'outcome': r.get('outcome'), 'email': r.get('email'),
            'grade': r.get('email_verification'), 'email_source': r.get('email_source'),
            'cost_usd_est': r.get('cost_usd_est'),
        })
    timing = {}
    for d in dict.fromkeys([arm_dir(label, people_arm), directory]):
        if os.path.exists(os.path.join(d, 'timing.json')):
            timing.update(json.load(open(os.path.join(d, 'timing.json'))))
    find_treg: dict = {}
    for doc in find_reports:
        calls = (doc.get('report') or {}).get('treg_calls') or {}
        for ep, st in (calls.get('by_endpoint') or {}).items():
            agg = find_treg.setdefault(ep, {'calls': 0, 'usd': 0.0, 'ok': 0, 'errors': 0, 'treg_errors': 0})
            for k in agg:
                agg[k] = round(agg[k] + (st.get(k) or 0), 6)
    out = {'arm': arm, 'label': label, 'people': people,
           'find_cost': {'total_usd': round(sum((d.get('cost') or {}).get('total_usd') or 0
                                                for d in find_reports), 4),
                         'reports': len(find_reports)},
           'contact_cost': contact_cost, 'timing': timing,
           'find_treg': find_treg or None,
           'treg_accounts': {d: {k: v for k, v in a.items() if k != 'people'}
                             for d, a in treg_accounts.items()},
           'outcome_counts': (json.load(open(contact_report)).get('report') or {}).get('outcome_counts')
           if contact_report else None}
    path = os.path.join(directory, 'result.json')
    json.dump(out, open(path, 'w'), indent=1)
    return path


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog='python3 -m tools.finder.bakeoff.run_arm')
    ap.add_argument('stage', choices=('find', 'contact', 'result', 'all'))
    ap.add_argument('--arm', choices=tuple(LANES), required=True,
                    help='a / b: a whole system; xb / xr: a contact lane on arm a\'s people')
    ap.add_argument('--label', required=True)
    ap.add_argument('--accounts', help='the accounts file pick_accounts wrote')
    ap.add_argument('--cap-usd', type=float, default=None, dest='cap_usd',
                    help='find: per-account cap (default $0.50, as find.sh); contact: run cap')
    ap.add_argument('--parallel', type=int, default=8)
    a = ap.parse_args(argv)
    code = 0
    if a.stage in ('find', 'all') and a.arm not in ('a', 'b'):
        ap.error('find runs for arm a or b only; xb / xr are contact lanes')
    if a.stage in ('find', 'all'):
        code = run_find(a.arm, a.label, a.accounts, a.cap_usd, a.parallel)
        print(f'[bakeoff {a.arm}] find exit {code}')
    if a.stage in ('contact', 'all'):
        code = max(code, run_contact(a.arm, a.label, a.accounts,
                                     a.cap_usd if a.stage == 'contact' else None))
        print(f'[bakeoff {a.arm}] contact exit {code}')
    if a.stage in ('result', 'contact', 'all'):
        print(f'[bakeoff {a.arm}] result {write_result(a.arm, a.label)}')
    return code


if __name__ == '__main__':
    sys.exit(main())
