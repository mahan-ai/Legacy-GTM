"""Build data.json for the Magnet Email Desk. READ-ONLY (Attio and Smartlead GETs).

    python3 loops/sales-hook-magnet/review/desk/extract.py <B> [<B> ...] [--dev]

Run from the repo root with .env sourced, then
`python3 loops/sales-hook-magnet/review/desk/build.py`.

- config: the committed Outreach Copy export (hooks, magnets, live pairs).
- batches: per batch, send_records.build(B): every sales pick with the exact
  text dispatch pushes (subject, emails 1-3), the campaign's sequence, sender
  pool and schedule, and the fingerprint set. Its other-lane picks (podcast,
  advice) keep today's view: email 1 from the person's review_email.
- snapshots/<B>-<set hash>.json: that batch's records, named by the hash the
  page header shows, for `send_records.py <B> --compare` before approval.
  data.json, snapshots/ and the built page hold real prospect names and
  addresses: gitignored here; the coordinator copies the reviewed snapshot
  into loops/sales-hook-magnet/evidence/. Never overwritten: if a file for
  this hash already exists with different content (the hash does not cover
  a campaign's own copy_hash, so this does happen), the write is refused
  and the existing file is left exactly as it was; see write_snapshot().
- dev_threads (only with --dev): what Smartlead actually sent to our own e2e
  inbox from the two dev campaigns.
"""
import sys, json, os, re, dataclasses
import html as _html
from datetime import datetime, timezone
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..', '..', '..', '..'))   # the gtm-hub repo root
for _p in (HERE, ROOT):
    if _p not in sys.path:
        sys.path.insert(0, _p)
from tools.ingest import outreach_copy as oc          # noqa: E402
from tools.ingest import review                       # noqa: E402
from tools.ingest.attio import Attio as A             # noqa: E402
import send_records                                   # noqa: E402
OUT = os.path.join(HERE, 'data.json')
DEV_CAMPAIGNS = (4253789, 4253795)                    # dev-e2e/sales/magnet, dev-e2e/sales/readback-check


def plain(o):
    if dataclasses.is_dataclass(o): return {k: plain(v) for k, v in dataclasses.asdict(o).items()}
    if isinstance(o, dict): return {str(k): plain(v) for k, v in o.items()}
    if isinstance(o, (list, tuple, set, frozenset)): return [plain(v) for v in o]
    return o


def v(rec, slug):
    try: return A.value(rec, slug)
    except Exception: return None


def config_block():
    cfg = oc.load()
    return {
        'version': cfg.version, 'exported_at': cfg.exported_at,
        'email_1_frame': plain(cfg.email_1_frame),
        'hooks': {k: {a: plain(getattr(h, a)) for a in ('id','name','status','signal','signal_text','levels','subject','how_to_write','example','reply_notes','criteria_text')} for k, h in cfg.hooks.items()},
        'magnets': {k: {a: plain(getattr(m, a)) for a in ('id','name','status','what_they_get','copy','email_2','email_3','reply_context','levels','assets','criteria_text')} for k, m in cfg.magnets.items()},
        'assets': plain(cfg.assets),
        'live_pairs': [{'key': p.key, 'hook': p.hook_id, 'magnet': p.magnet_id, 'levels': list(p.levels), 'always': p.always} for p in cfg.live_pairs()],
        'max_drafts': getattr(review, 'MAX_DRAFTS', None),
    }


def other_lanes(others):
    """Podcast / advice picks of the batch: email 1 from review_email, as before."""
    if not others: return []
    a = A(dry_run=True)
    recs = a.by_ids('people', [o['record_id'] for o in others])
    comp = {rid: ((r.get('values') or {}).get('company') or [{}])[0].get('target_record_id') for rid, r in recs.items()}
    crecs = a.by_ids('companies', sorted({c for c in comp.values() if c})) if comp else {}
    out = []
    for o in others:
        rec = recs.get(o['record_id']) or {}
        name = ((rec.get('values') or {}).get('name') or [{}])[0] if rec else {}
        cr = crecs.get(comp.get(o['record_id'])) or {}
        re_ = v(rec, 'review_email') or ''
        head = {}
        for line in re_.splitlines()[:6]:
            m = re.match(r'^(Campaign|Pair|Verifier|Writer|Lane): (.*)$', line)
            if m: head[m.group(1).lower()] = m.group(2)
        out.append({**o, 'first_name': name.get('first_name'), 'last_name': name.get('last_name'),
                    'title': v(rec, 'job_title'), 'level': review.draft_level(o.get('campaign_name')),
                    'company': v(cr, 'name') if cr else None, 'hook_status': v(rec, 'hook_status'),
                    'review_head': head, 'review_email': re_})
    return out


_BLOCK = re.compile(r'(?i)<(p|br|div)\b')


def text_of(h):
    """A sent message's body as the reader sees it, paragraph breaks kept.
    HTML (what Smartlead sends): a </p> is a paragraph break, <br> and </div>
    a line break, and the source's own newlines are formatting only. Plain
    text (no p/br/div tag): its own newlines are the breaks. The quoted
    earlier message (<blockquote> on) is dropped."""
    t = re.sub(r'(?is)<blockquote.*', '', h or '')
    t = re.sub(r'(?is)<head.*?</head>', '', t)
    t = t.replace('\r\n', '\n').replace('\r', '\n')
    if _BLOCK.search(t):
        t = re.sub(r'\n+\s*', ' ', t)                            # source newlines are formatting only
        t = re.sub(r'(?is)</p\s*>', '\n\n', t); t = re.sub(r'(?is)<br\s*/?>', '\n', t); t = re.sub(r'(?is)</div\s*>', '\n', t)
    t = re.sub(r'(?s)<[^>]+>', '', t); t = _html.unescape(t)
    t = '\n'.join(l.strip() for l in t.split('\n'))
    return re.sub(r'\n{3,}', '\n\n', t).strip()


def dev_threads():
    from tools.ingest.smartlead import SmartleadProvider
    s = SmartleadProvider(dry_run=True)
    threads = []
    for cid in DEV_CAMPAIGNS:
        camp = s._request('GET', f'/campaigns/{cid}')
        r = s._request('GET', f'/campaigns/{cid}/leads', params={'offset': 0, 'limit': 100})
        for x in (r.get('data', r) if isinstance(r, dict) else r):
            em = x.get('lead', {}).get('email', '')
            h = s._request('GET', f"/campaigns/{cid}/leads/{x['lead']['id']}/message-history")
            hist = h.get('history', h) if isinstance(h, dict) else h
            threads.append({'campaign': camp.get('name'), 'campaign_id': cid, 'seed': em.split('+')[1].split('@')[0] if '+' in em else em,
                            'status': x.get('status'),
                            'messages': [{'type': m.get('type'), 'time': m.get('time'), 'seq': m.get('email_seq_number'),
                                          'subject': m.get('subject'), 'from': m.get('from'), 'text': text_of(m.get('email_body'))} for m in hist]})
    return threads


def same_snapshot(old: dict, new: dict) -> bool:
    """True when `old` (already on disk) and `new` (just built) would pass
    the live --compare gate as identical -- the two things that gate itself
    checks: the set hash (record id, campaign id, address and fingerprint of
    every lead) and, per campaign, its own copy_hash (not covered by the set
    hash, which is why this function exists at all). Nothing else is
    compared: a rebuild moves plenty of lifecycle fields on its own --
    campaigns.<id>.status, and per record hold / would_push / hook_status /
    sender_pool / schedule / problems / report_outcome -- none of which
    `send_records.py --compare` treats as a change, so comparing them here
    would refuse an ordinary re-extract and misname the cause."""
    if old.get('set_hash') != new.get('set_hash'):
        return False
    oc, nc = old.get('campaigns') or {}, new.get('campaigns') or {}
    if oc.keys() != nc.keys():
        return False
    return all(oc[c].get('copy_hash') == nc[c].get('copy_hash') for c in oc)


def write_snapshot(batch: str, built: dict, snap_dir: str | None = None) -> tuple[str, str]:
    """Write snapshots/<batch>-<set hash>.json. The set hash covers each
    lead's record id, campaign id, address and fingerprint ONLY (see
    send_records.set_hash) -- never a campaign's own step copy, so two
    builds that differ only in a campaign's copy_hash land on the same
    filename. Overwriting that file would silently swap the snapshot a
    live --compare checks against, so an existing file is read back first:
    identical content (a harmless re-run) is a no-op, different content is
    refused rather than overwritten. Returns (path, status) with status in
    'written' / 'unchanged' / 'refused'; the file on disk is left alone
    unless status is 'written'."""
    snap_dir = snap_dir or os.path.join(HERE, 'snapshots')
    os.makedirs(snap_dir, exist_ok=True)
    path = os.path.join(snap_dir, f"{batch}-{built['set_hash_short']}.json")
    if os.path.exists(path):
        with open(path, encoding='utf-8') as f:
            existing = json.load(f)
        if same_snapshot(existing, built):
            return path, 'unchanged'
        print(f"REFUSED: {path} already exists with different content for the same set hash "
              f"{built['set_hash_short']!r} -- the set hash does not cover a campaign's own "
              "copy_hash, so this is most likely a changed campaign step; the existing file was "
              "NOT overwritten", file=sys.stderr)
        return path, 'refused'
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(built, f, indent=1, default=str, ensure_ascii=False)
    return path, 'written'


def main(argv):
    batches = [a for a in argv if not a.startswith('--')]
    if not batches:
        print(__doc__); return 2
    data = {'config': config_block(), 'batches': [], 'dev_threads': [], 'generated_at': None}
    refused = False
    for b in batches:
        built = send_records.build(b)
        built['others'] = other_lanes(built['others'])
        data['batches'].append(built)
        snap, status = write_snapshot(b, built)
        refused = refused or status == 'refused'
        print(send_records.header(built))
        print(f"  sales {len(built['records'])} · other lanes {len(built['others'])} · campaigns {sorted(c.get('name') or c['id'] for c in built['campaigns'].values())}")
        print(f"  snapshot {os.path.relpath(snap, HERE)} ({status}; compare against this one)")
        print(f"  review report {built['review_report']} · past the {built['review']['cap']}-draft cap: {built['review']['over_cap']}"
              + (' · ARCHIVED' if built['archived'] else ''))
    if '--dev' in argv:
        data['dev_threads'] = dev_threads()
        print('dev threads', len(data['dev_threads']), 'messages', sum(len(t['messages']) for t in data['dev_threads']))
    data['generated_at'] = datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%MZ')
    with open(OUT, 'w', encoding='utf-8') as f:
        json.dump(data, f, indent=1, default=str, ensure_ascii=False)
    print('wrote', OUT)
    return 2 if refused else 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
