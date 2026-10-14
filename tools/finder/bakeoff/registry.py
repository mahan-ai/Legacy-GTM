"""One id per human across every bake-off lane, so both systems are counted the same way.

Within an account, two found rows are the same person when any of these hold:
the same public LinkedIn slug, the same LinkedIn URN, the same email address
(any lane found it), or names that match at `models.match_name_key`'s tiers
(exact, no-space, same last name + first initial) with the same target level.
Union-find over all rows of lanes a and b (xb / xr re-use a's people).
"""
from __future__ import annotations

import hashlib
import json
import os

from ..models import match_name_key, name_key
from .run_arm import BASE, LANES


def _slug(url: str | None) -> str | None:
    if not url or '/in/' not in url:
        return None
    return url.split('/in/', 1)[1].strip('/').split('/', 1)[0].split('?', 1)[0].lower() or None


def load_lanes(label: str) -> dict[str, dict]:
    out = {}
    for lane in LANES:
        path = os.path.join(BASE, label, lane, 'result.json')
        if os.path.exists(path):
            out[lane] = json.load(open(path))
    return out


def build(label: str) -> tuple[dict[str, dict], dict[tuple[str, str], str]]:
    """(people by uid, {(lane, row id): uid})."""
    lanes = load_lanes(label)
    rows = []
    for lane, res in lanes.items():
        for p in res['people']:
            rows.append((lane, p))
    parent = list(range(len(rows)))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    def union(i, j):
        a, b = find(i), find(j)
        if a != b:
            parent[b] = a

    by_domain: dict[str, list[int]] = {}
    for i, (_, p) in enumerate(rows):
        by_domain.setdefault(p['domain'], []).append(i)
    for idxs in by_domain.values():
        seen: dict[str, int] = {}
        for i in idxs:
            _, p = rows[i]
            for key in filter(None, [('li:' + s) if (s := _slug(p.get('linkedin'))) else None,
                                     ('em:' + p['email'].lower()) if p.get('email') else None,
                                     ('de:' + p['discovery_email'].lower()) if p.get('discovery_email') else None,
                                     ('id:' + p['id'])]):
                if key.startswith('de:'):
                    key = 'em:' + key[3:]
                if key in seen:
                    union(seen[key], i)
                else:
                    seen[key] = i
        # names: link a row to the one earlier row its name matches at a tier, same level
        for pos, i in enumerate(idxs):
            _, p = rows[i]
            k = name_key(p['first_name'], p['last_name'])
            earlier = idxs[:pos]
            keys = [name_key(rows[j][1]['first_name'], rows[j][1]['last_name']) for j in earlier]
            found, _tier = match_name_key(k, keys)
            if found is None:
                continue
            matches = [j for j, kk in zip(earlier, keys) if kk == found
                       and rows[j][1]['level'] == p['level']]
            roots = {find(j) for j in matches}
            if len(roots) == 1:
                union(roots.pop(), i)

    # a stable id per human: from the cluster's own identity (smallest of its
    # LinkedIn slugs and name keys), never from row order, so re-running a
    # lane or adding one keeps every referee verdict attached to its person
    anchors: dict[int, str] = {}
    for i, (_, p) in enumerate(rows):
        root = find(i)
        slug = _slug(p.get('linkedin'))
        keys = (['li:' + slug] if slug else []) + ['nm:' + name_key(p['first_name'], p['last_name'])]
        anchors[root] = min([anchors[root]] + keys) if root in anchors else min(keys)
    people: dict[str, dict] = {}
    index: dict[tuple[str, str], str] = {}
    for i, (lane, p) in enumerate(rows):
        root = find(i)
        uid = f"{p['domain']}#{hashlib.sha1(anchors[root].encode()).hexdigest()[:8]}"
        index[(lane, p['id'])] = uid
        person = people.setdefault(uid, {'uid': uid, 'domain': p['domain'], 'names': [], 'titles': [],
                                         'levels': [], 'linkedin': [], 'lanes': {}})
        person['lanes'].setdefault(lane, []).append(p)
        for field, value in (('names', p['full_name']), ('titles', p['title']), ('levels', p['level'])):
            if value and value not in person[field]:
                person[field].append(value)
        if p.get('linkedin') and p['linkedin'] not in person['linkedin']:
            person['linkedin'].append(p['linkedin'])
    for person in people.values():
        person['found_by'] = sorted({lane for lane in person['lanes'] if lane in ('a', 'b')})
        person['linkedin'].sort(key=lambda u: '/in/ACw' in u)   # public slug first
    return people, index
