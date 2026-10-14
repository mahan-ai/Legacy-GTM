"""Score the bake-off on every axis, the same way for both systems.

    PYTHONPATH=. python3 -m tools.finder.bakeoff.compare --label L --accounts FILE

Reads the lanes' result.json, the person registry, and whatever referee files
exist (emails, linkedin, audit). Writes `comparison.json` + `comparison.md`
beside them. A person counts once per system however many rows or spellings
it had (`registry.py`).

Confirmed = the blind audit says real, at the account, a target persona; with
no audit verdict, the LinkedIn read says current at the account in a target
role. Rejected = either says not at the account / not a target / not real.
Everything else is unverified and shown as such, never guessed.
Sequence-ready = confirmed + a referee-deliverable email.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from collections import Counter

from . import registry
from .run_arm import BASE, _accounts

TARGETS = {'C-suite', 'Head of leasing', 'Head of operations', 'Leasing manager', 'Leasing agent'}
LEVELS = ('L4', 'L3', 'L2', 'L1')


def _load(label: str, name: str) -> dict:
    path = os.path.join(BASE, label, name)
    return json.load(open(path)) if os.path.exists(path) else {}


def _status(uid: str, audit: dict, li: dict) -> str:
    """The strict LinkedIn read decides wherever it read a profile (it covers
    everyone with a URL since the 2026-10-13 re-read); the blind audit decides
    for the rest (no URL, or an unreadable profile)."""
    lv = (li.get(uid) or {}).get('verdict')
    if lv == 'current_target':
        return 'confirmed'
    if lv in ('not_at_company', 'current_other_role'):
        return 'rejected'
    v = audit.get(uid)
    if v:
        if str(v.get('real')).lower() == 'no' or str(v.get('at_company')).lower() == 'no' \
                or v.get('persona') == 'not_target':
            return 'rejected'
        if str(v.get('real')).lower() == 'yes' and str(v.get('at_company')).lower() == 'yes' \
                and v.get('persona') in TARGETS:
            return 'confirmed'
    lv = (li.get(uid) or {}).get('verdict')
    if lv == 'current_target':
        return 'confirmed'
    if lv in ('not_at_company', 'current_other_role'):
        return 'rejected'
    return 'unverified'


def _best_email(rows: list[dict]) -> dict | None:
    for grade in ('Verified', 'Catch-all'):
        for r in rows:
            if r.get('email') and r.get('grade') == grade and r.get('outcome', '').startswith('found'):
                return r
    return None


def _ratio(n, d):
    return round(n / d, 3) if d else None


def _money(x):
    return round(x, 4) if x is not None else None


def _lane_cost(res: dict, people_lane: bool) -> dict:
    t = res.get('timing') or {}
    find = (t.get('find') or {}).get('cost') or {}
    contact = t.get('contact') or {}
    contact_usd = (contact.get('treg') or {}).get('spent_usd')
    if contact_usd is None:
        contact_usd = (contact.get('cost') or {}).get('total_usd')
    return {'find_usd': find.get('total_usd') if people_lane else 0.0,
            'contact_usd': contact_usd or 0.0,
            'find_s': (t.get('find') or {}).get('wall_s') if people_lane else 0.0,
            'contact_s': contact.get('wall_s')}


def score(label: str, accounts_file: str) -> dict:
    lanes = registry.load_lanes(label)
    people, index = registry.build(label)
    referee_emails = (_load(label, 'referee-emails.json').get('emails') or {})
    li = (_load(label, 'referee-linkedin.json').get('people') or {})
    audit = (_load(label, 'referee-audit.json').get('verdicts') or {})
    n_accounts = len(_accounts(accounts_file))
    status = {uid: _status(uid, audit, li) for uid in people}
    pool_confirmed = {uid for uid, s in status.items() if s == 'confirmed'}

    def email_verdict(row):
        if not row:
            return None
        return (referee_emails.get(row['email'].lower()) or {}).get('referee', 'unchecked')

    out = {'label': label, 'accounts': n_accounts, 'pool': {
        'unique_people': len(people), 'confirmed': len(pool_confirmed),
        'status': dict(Counter(status.values())),
        'found_by': dict(Counter('+'.join(p['found_by']) for p in people.values()))}}

    systems = {}
    for lane in ('a', 'b'):
        if lane not in lanes:
            continue
        res = lanes[lane]
        mine = {uid: p for uid, p in people.items() if lane in p['lanes']}
        rows_by_uid = {uid: p['lanes'][lane] for uid, p in mine.items()}
        level_of = {uid: rows[0]['level'] for uid, rows in rows_by_uid.items()}
        st = Counter(status[uid] for uid in mine)
        conf = {uid for uid in mine if status[uid] == 'confirmed'}
        sendable = {uid: _best_email(rows) for uid, rows in rows_by_uid.items()}
        sendable = {uid: r for uid, r in sendable.items() if r}
        verdicts = {uid: email_verdict(r) for uid, r in sendable.items()}
        deliverable = {uid for uid, v in verdicts.items() if v == 'deliverable'}
        ready = conf & deliverable
        ready_loose = {uid for uid in deliverable if status[uid] != 'rejected'}
        cost = _lane_cost(res, True)
        total = (cost['find_usd'] or 0) + (cost['contact_usd'] or 0)
        any_li = sum(1 for rows in rows_by_uid.values() if any(r.get('linkedin') for r in rows))
        public_li = sum(1 for rows in rows_by_uid.values() if any(r.get('linkedin_public') for r in rows))
        systems[lane] = {
            'volume': {
                'unique_people': len(mine),
                'by_level': {lv: sum(1 for u in mine if level_of[u] == lv) for lv in LEVELS},
                'confirmed': len(conf),
                'confirmed_by_level': {lv: sum(1 for u in conf if level_of[u] == lv) for lv in LEVELS},
                'recall_of_pool': _ratio(len(conf), len(pool_confirmed)),
                'only_this_system': sum(1 for p in mine.values() if p['found_by'] == [lane]),
                'only_this_system_confirmed': sum(1 for u, p in mine.items()
                                                  if p['found_by'] == [lane] and u in conf),
                'accounts_with_L3_L4': len({p['domain'] for u, p in mine.items()
                                            if level_of[u] in ('L3', 'L4') and status[u] != 'rejected'}),
                'accounts_with_nobody': n_accounts - len({p['domain'] for p in mine.values()}),
            },
            'quality': {
                'status': dict(st),
                'precision': _ratio(st['confirmed'], st['confirmed'] + st['rejected']),
                'sendable_emails': len(sendable),
                'referee': dict(Counter(verdicts.values())),
                'deliverable_rate_of_sendable': _ratio(len(deliverable), len(sendable)),
                'self_grade': dict(Counter(r['grade'] for r in sendable.values())),
            },
            'depth': {
                'with_any_linkedin': _ratio(any_li, len(mine)),
                'with_public_linkedin': _ratio(public_li, len(mine)),
                'with_sendable_email': _ratio(len(sendable), len(mine)),
                'with_deliverable_email': _ratio(len(deliverable), len(mine)),
                'extra_fields': dict(Counter(k for rows in rows_by_uid.values()
                                             for k in (rows[0].get('extra') or {}))),
            },
            'outcome': {
                'sequence_ready': len(ready),
                'sequence_ready_by_level': {lv: sum(1 for u in ready if level_of[u] == lv) for lv in LEVELS},
                'sequence_ready_not_rejected': len(ready_loose),
                'per_account': _ratio(len(ready), n_accounts),
            },
            'cost': {**{k: _money(v) for k, v in cost.items() if k.endswith('usd')},
                     'total_usd': _money(total),
                     'per_account': _money(total / n_accounts) if n_accounts else None,
                     'per_confirmed_person': _money(total / len(conf)) if conf else None,
                     'per_deliverable_email': _money(total / len(deliverable)) if deliverable else None,
                     'per_sequence_ready': _money(total / len(ready)) if ready else None},
            'speed': {'find_s': cost['find_s'], 'contact_s': cost['contact_s'],
                      'total_s': round((cost['find_s'] or 0) + (cost['contact_s'] or 0), 1)},
        }
        if lane == 'b':
            vend = Counter()
            vend_only = Counter()
            vend_conf = Counter()
            for uid, rows in rows_by_uid.items():
                vs = set(v for r in rows for v in (r.get('vendors') or []))
                for v in vs:
                    vend[v] += 1
                    vend_conf[v] += uid in conf
                if len(vs) == 1:
                    vend_only[next(iter(vs))] += 1
            systems[lane]['vendors'] = {'people': dict(vend), 'confirmed': dict(vend_conf),
                                        'only_source': dict(vend_only),
                                        'email_source': dict(Counter(r['email_source'] for r in sendable.values())),
                                        'treg_find_calls': res.get('find_treg'),
                                        'treg_contact_calls': ((res.get('timing') or {}).get('contact') or {}).get('treg')}
        else:
            systems[lane]['vendors'] = {'email_source': dict(Counter(r['email_source'] for r in sendable.values()))}
    out['systems'] = systems

    # email head-to-head on arm a's people: a vs xb (treg waterfall) vs xr (treg routed)
    h2h = {}
    a_uids = {uid for uid, p in people.items() if 'a' in p['lanes']}
    for lane in ('a', 'xb', 'xr'):
        if lane not in lanes:
            continue
        best = {uid: _best_email(people[uid]['lanes'].get(lane, [])) for uid in a_uids}
        best = {u: r for u, r in best.items() if r}
        verdicts = {u: email_verdict(r) for u, r in best.items()}
        cost = _lane_cost(lanes[lane], False)
        dl = sum(1 for v in verdicts.values() if v == 'deliverable')
        h2h[lane] = {'people': len(a_uids), 'sendable': len(best), 'referee': dict(Counter(verdicts.values())),
                     'deliverable': dl, 'contact_usd': _money(cost['contact_usd']),
                     'per_deliverable': _money(cost['contact_usd'] / dl) if dl else None,
                     'contact_s': cost['contact_s'],
                     'email_source': dict(Counter(r['email_source'] for r in best.values()))}
    out['email_head_to_head_on_a_people'] = h2h

    # hybrid: what ours + treg together would hold (no extra spend: union of found)
    if 'a' in systems and 'b' in systems:
        union = {uid for uid, p in people.items() if p['found_by']}
        conf_u = union & pool_confirmed
        ready_u = set()
        for uid in conf_u:
            rows = [r for lane in ('a', 'b', 'xb') for r in people[uid]['lanes'].get(lane, [])]
            r = _best_email(rows)
            if r and email_verdict(r) == 'deliverable':
                ready_u.add(uid)
        total = sum((systems[l]['cost']['total_usd'] or 0) for l in ('a', 'b'))
        out['hybrid_a_plus_b'] = {'unique_people': len(union), 'confirmed': len(conf_u),
                                  'sequence_ready': len(ready_u),
                                  'per_account': _ratio(len(ready_u), n_accounts),
                                  'total_usd': _money(total)}
    return out


def to_markdown(s: dict) -> str:
    sa, sb = s['systems'].get('a', {}), s['systems'].get('b', {})

    def row(name, fa, fb):
        return f'| {name} | {fa} | {fb} |'

    def g(d, *path):
        for p in path:
            d = (d or {}).get(p)
        return d
    lines = [f"# treg bake-off — {s['label']} ({s['accounts']} accounts)", '',
             f"Pool: {s['pool']['unique_people']} unique people, {s['pool']['confirmed']} confirmed; "
             f"found by {s['pool']['found_by']}; status {s['pool']['status']}", '',
             '| Metric | A (ours) | B (treg) |', '|---|---|---|']
    metrics = [
        ('Unique target people', ('volume', 'unique_people')),
        ('Confirmed people', ('volume', 'confirmed')),
        ('Confirmed by level', ('volume', 'confirmed_by_level')),
        ('Found only by this system', ('volume', 'only_this_system')),
        ('...and confirmed', ('volume', 'only_this_system_confirmed')),
        ('Recall of confirmed pool', ('volume', 'recall_of_pool')),
        ('Precision', ('quality', 'precision')),
        ('Sendable emails (self-graded)', ('quality', 'sendable_emails')),
        ('Referee verdicts', ('quality', 'referee')),
        ('Deliverable / sendable', ('quality', 'deliverable_rate_of_sendable')),
        ('Public LinkedIn URL', ('depth', 'with_public_linkedin')),
        ('Deliverable email', ('depth', 'with_deliverable_email')),
        ('**Sequence-ready leads**', ('outcome', 'sequence_ready')),
        ('Sequence-ready per account', ('outcome', 'per_account')),
        ('Sequence-ready by level', ('outcome', 'sequence_ready_by_level')),
        ('Total cost $', ('cost', 'total_usd')),
        ('Cost per sequence-ready $', ('cost', 'per_sequence_ready')),
        ('Cost per account $', ('cost', 'per_account')),
        ('Find time s', ('speed', 'find_s')),
        ('Email time s', ('speed', 'contact_s')),
    ]
    for name, path in metrics:
        lines.append(row(name, g(sa, *path), g(sb, *path)))
    if s.get('hybrid_a_plus_b'):
        lines += ['', f"Hybrid A+B: {s['hybrid_a_plus_b']}"]
    lines += ['', '## Email head-to-head on A\'s people', '',
              '| Lane | Sendable | Referee | Deliverable | $ | $/deliverable | s |', '|---|---|---|---|---|---|---|']
    names = {'a': 'ours (a)', 'xb': 'treg waterfall (xb)', 'xr': 'treg routed (xr)'}
    for lane, h in s['email_head_to_head_on_a_people'].items():
        lines.append(f"| {names[lane]} | {h['sendable']} | {h['referee']} | {h['deliverable']} | "
                     f"{h['contact_usd']} | {h['per_deliverable']} | {h['contact_s']} |")
    if sb.get('vendors'):
        lines += ['', '## Treg vendors (B)', '', f"People by vendor: {sb['vendors']['people']}",
                  f"Confirmed by vendor: {sb['vendors']['confirmed']}",
                  f"Only source: {sb['vendors']['only_source']}",
                  f"Email source: {sb['vendors']['email_source']}"]
    return '\n'.join(lines) + '\n'


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog='python3 -m tools.finder.bakeoff.compare')
    ap.add_argument('--label', required=True)
    ap.add_argument('--accounts', required=True)
    a = ap.parse_args(argv)
    s = score(a.label, a.accounts)
    base = os.path.join(BASE, a.label)
    json.dump(s, open(os.path.join(base, 'comparison.json'), 'w'), indent=1)
    md = to_markdown(s)
    open(os.path.join(base, 'comparison.md'), 'w').write(md)
    print(md)
    return 0


if __name__ == '__main__':
    sys.exit(main())
