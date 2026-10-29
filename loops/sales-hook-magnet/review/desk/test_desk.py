"""Offline test of the Magnet Email Desk. No network, no .env, writes only to a
temp dir.

    python3 loops/sales-hook-magnet/review/desk/test_desk.py

Fixture: fixtures/published-v4.html, the exact page Luka reviewed for
sm-s2-b1 on 2026-10-28 (its inline data = the 5 sequences, fingerprint set
5d05be33abfa). Cross-checked against evidence/DS7/desk-snapshot-*.json when
that file is present.

1. fingerprints: the stored ones reproduce; each of the 4 pushed fields moves it.
2. build.py: rebuilds the reviewed page byte for byte; no external script,
   no fetch/eval; refuses a page that would hold one.
3. the page, run in node with a tiny DOM stand-in: header line, 3 mail cards
   per lead, subjects, and every email body exactly, paragraph breaks kept.
4. send_records --compare (build stubbed with fixture data), each of
   compare()'s branches pinned on its own so disabling any one of them
   fails this test: identical set exit 0; a 1-character text change, an
   address change, a campaign change, an added lead, a removed lead and a
   campaign's own copy_hash change each exit 1 and name the lead/campaign;
   a hand-edited (tampered) snapshot file exit 1; a file for another batch
   exit 2; an AttioError/SmartleadError raised while building exit 2, one
   line, no traceback. The fingerprint-only fallback (a moved UNPARSED
   review_email with no PUSHED field literally different) is isolated on
   its own, and so is the real missing-campaign path (campaign() -> None,
   e.g. no SMARTLEAD_API_KEY): build() raises CannotRun instead of letting
   compare() crash with a KeyError.
5. extract.text_of keeps paragraph breaks (HTML and plain text).
6. extract.write_snapshot never overwrites an existing snapshot with
   different content under the same set hash, and is a no-op across the
   lifecycle fields a rebuild moves on its own (status, hold, would_push,
   hook_status, ...) that --compare itself does not treat as a change.
7. extract.main()'s exit code follows write_snapshot's status (2 if any
   batch's snapshot write was refused, 0 otherwise).
"""
from __future__ import annotations

import contextlib
import copy
import html
import io
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..', '..', '..', '..'))
for _p in (HERE, ROOT):
    if _p not in sys.path:
        sys.path.insert(0, _p)


def _no_network(*a, **k):
    raise AssertionError('test_desk.py is offline: a network call was attempted')


socket.socket.connect = _no_network
socket.create_connection = _no_network

import build                 # noqa: E402
import extract               # noqa: E402
import send_records as srm   # noqa: E402

FIXTURE = os.path.join(HERE, 'fixtures', 'published-v4.html')
EVIDENCE = os.path.join(ROOT, 'loops', 'sales-hook-magnet', 'evidence', 'DS7',
                        'desk-snapshot-sm-s2-b1-5d05be33abfa.json')
B, SET = 'sm-s2-b1', '5d05be33abfa'
DATA_OPEN = '<script id="data" type="application/json">'
RESULTS: list[tuple[str, bool]] = []


def check(name, ok):
    RESULTS.append((name, bool(ok)))
    print('PASS' if ok else 'FAIL', name)


def inline_data(page: str) -> dict:
    i = page.index(DATA_OPEN) + len(DATA_OPEN)
    return json.loads(page[i:page.index('</script>', i)])   # JSON reads '<\/' as '</'


def fp_of(r: dict) -> str:
    return srm.fingerprint({'subject_1': r['subject'], 'email_1': r['email_1'],
                            'email_2': r['email_2'], 'email_3': r['email_3']})


def one_char(s: str) -> str:
    i = len(s) // 2
    return s[:i] + ('x' if s[i] != 'x' else 'y') + s[i + 1:]


NODE = r"""
const fs = require('fs'), vm = require('vm');
const page = fs.readFileSync(process.argv[2], 'utf8');
const dataTxt = page.split('<script id="data" type="application/json">')[1].split('</script>')[0];
const app = page.split('<script>\n')[1].split('</script>')[0];
const els = {};
const el = s => els[s] || (els[s] = { innerHTML: '', textContent: '', addEventListener(){}, querySelector(){ return null },
  querySelectorAll(){ return [] }, scrollIntoView(){} });
const document = { getElementById: id => id === 'data' ? { textContent: dataTxt } : el('#' + id),
  querySelector: s => el(s), addEventListener(){} };
const ctx = { document, localStorage: { getItem(){ return null }, setItem(){} }, location: { hash: '' },
  window: { innerWidth: 1200 }, CSS: { escape: s => s }, navigator: {}, setTimeout(){} };
vm.createContext(ctx);
vm.runInContext(app + `
;globalThis.__run = () => {
  const out = { top: $('#top').innerHTML, recs: [] };
  for (const it of items.filter(i => i.kind === 'rec')) {
    state.sel = it.id; state.step = 'all';
    state.parts = false; renderDetail(); const clean = $('#detail').innerHTML;
    state.parts = true; renderDetail(); const marked = $('#detail').innerHTML;
    out.recs.push({ batch: it.batch.batch, id: it.rec.record_id, clean, marked });
  }
  return JSON.stringify(out);
};`, ctx);
process.stdout.write(vm.runInContext('__run()', ctx));
"""


def strip_tags(s: str) -> str:
    return html.unescape(re.sub(r'<[^>]+>', '', s))


def mails(detail: str) -> list[tuple[str, str]]:
    """(subject row, body) per mail card, both as the reader sees the text."""
    out = []
    for m in re.finditer(r'<article class="mail[ "].*?</article>', detail, re.S):
        a = m.group(0)
        rows = re.findall(r'<span class="row">(.*?)</span>', a, re.S)
        body = re.search(r'<div class="mail-body">(.*)</div></article>$', a, re.S).group(1)
        out.append((strip_tags(rows[1]) if len(rows) > 1 else '', strip_tags(body)))
    return out


def main() -> int:
    page = open(FIXTURE, encoding='utf-8').read()
    data = inline_data(page)
    snap = data['batches'][0]
    recs = snap['records']
    if os.path.exists(EVIDENCE):
        check('fixture batch == evidence/DS7 snapshot', json.load(open(EVIDENCE, encoding='utf-8')) == snap)

    # 1. fingerprints
    check('5 records, batch sm-s2-b1', snap['batch'] == B and len(recs) == 5)
    check('stored fingerprints reproduce from subject + email_1..3', all(fp_of(r) == r['fingerprint'] for r in recs))
    check(f'set hash reproduces {SET}', srm.set_hash(recs)[:12] == SET == snap['set_hash_short'])
    for k in ('subject', 'email_1', 'email_2', 'email_3'):
        moved = all(fp_of({**r, k: one_char(r[k])}) != fp_of(r) for r in recs)
        check(f'a 1-character change to {k} moves the fingerprint', moved)

    tmp = tempfile.mkdtemp(prefix='desk-test-')
    try:
        # 2. build.py
        dpath, out = os.path.join(tmp, 'data.json'), os.path.join(tmp, 'desk.html')
        json.dump(data, open(dpath, 'w', encoding='utf-8'), indent=1, ensure_ascii=False)
        with contextlib.redirect_stdout(io.StringIO()) as so:
            code = build.main(['--data', dpath, '--out', out])
        built = open(out, encoding='utf-8').read() if os.path.exists(out) else ''
        check('build.py exit 0', code == 0)
        check('build.py prints the header line', f'Batch {B} · 5 leads · built {snap["built_at"]} · fingerprint set {SET}' in so.getvalue())
        check('build rebuilds the reviewed page byte for byte', built == page)
        scripts = re.findall(r'<script\b[^>]*>', built)
        check('two inline scripts (data + app), none external', len(scripts) == 2 and not any('src=' in s for s in scripts))
        check('no fetch( / eval( / new Function / <script src', not any(b in built for b in build.FORBIDDEN))
        check('inline data parses back to the fixture data', inline_data(built) == data)
        check('mail body keeps line breaks (white-space:pre-wrap)', re.search(r'\.mail-body\{[^}]*white-space:pre-wrap', built))
        check('light theme', '<body class="light">' in built and 'prefers-color-scheme' not in built)
        bad = copy.deepcopy(data)
        bad['batches'][0]['records'][0]['email_2'] += ' fetch(x)'
        try:
            build.render(open(os.path.join(HERE, 'template.html')).read(), open(os.path.join(HERE, 'app.js')).read(), bad)
            refused = False
        except ValueError:
            refused = True
        check('build refuses a page holding fetch(', refused)
        esc = copy.deepcopy(data)
        esc['batches'][0]['records'][0]['email_3'] += ' </script><script>alert(1)</script>'
        doc = build.render(open(os.path.join(HERE, 'template.html')).read(), open(os.path.join(HERE, 'app.js')).read(), esc)
        check("a '</script>' inside an email cannot end the data block", inline_data(doc) == esc and doc.count('</script>') == 2)

        # 3. the page as rendered by its own app.js
        node = shutil.which('node')
        check('node is available to run the page', node)
        if node:
            js = os.path.join(tmp, 'render.js')
            open(js, 'w').write(NODE)
            res = subprocess.run([node, js, out], capture_output=True, text=True, timeout=60)
            check('page script runs without error', res.returncode == 0)
            r = json.loads(res.stdout or '{}')
            top = strip_tags(r.get('top', ''))
            check('header: Batch <B> · <n> leads · built <UTC> · fingerprint set <12hex>',
                  f'Batch {B} · 5 leads · built {snap["built_at"]} · fingerprint set {SET}' in top)
            shown = {x['id']: x for x in r.get('recs', [])}
            check('one detail view per lead', sorted(shown) == sorted(x['record_id'] for x in recs))
            for rec in recs:
                v = shown.get(rec['record_id']) or {'clean': '', 'marked': ''}
                clean, marked = mails(v['clean']), mails(v['marked'])
                who = rec['name']
                check(f'{who}: 3 mail cards', len(clean) == 3 and len(marked) == 3)
                check(f'{who}: email 1..3 shown exactly as pushed',
                      [b for _, b in clean] == [rec['email_1'], rec['email_2'], rec['email_3']])
                check(f'{who}: marked view keeps the same text', len(marked) == 3 and [b for _, b in marked] == [b for _, b in clean])
                check(f'{who}: paragraph breaks kept in all 3', len(clean) == 3 and all('\n\n' in b for _, b in clean))
                s = rec['subject']
                check(f'{who}: subjects {s!r}, RE: x2', [h for h, _ in clean] == [f'Subject: {s}', f'Subject: RE: {s}', f'Subject: RE: {s}'])
                check(f'{who}: first name filled, no merge field left',
                      len(clean) == 3 and all(rec['first_name'] in b for _, b in clean) and '{{' not in ''.join(b for _, b in clean))

        # 4. send_records --compare, live build stubbed with fixture data
        spath = os.path.join(tmp, f'{B}-{SET}.json')
        json.dump(snap, open(spath, 'w', encoding='utf-8'), indent=1, ensure_ascii=False)
        real_build = srm.build

        def run(new, batch=B, path=spath):
            srm.build = lambda b, **k: copy.deepcopy(new)
            try:
                with contextlib.redirect_stdout(io.StringIO()) as o, contextlib.redirect_stderr(io.StringIO()) as e:
                    c = srm.main([batch, '--compare', path])
            finally:
                srm.build = real_build
            return c, o.getvalue() + e.getvalue()

        code, txt = run(snap)
        check('compare identical set: exit 0', code == 0)
        check("compare prints 'fingerprints: 5 same · 0 changed · 0 added · 0 removed'",
              'fingerprints: 5 same · 0 changed · 0 added · 0 removed' in txt)
        moved = copy.deepcopy(snap)
        r2 = moved['records'][2]
        r2['email_3'] = one_char(r2['email_3'])
        r2['fingerprint'] = fp_of(r2)
        moved['set_hash'] = srm.set_hash(moved['records'])
        moved['set_hash_short'] = moved['set_hash'][:12]
        code, txt = run(moved)
        check('compare a 1-character change: exit 1', code == 1)
        check("compare prints 'fingerprints: 4 same · 1 changed · 0 added · 0 removed' and names the lead",
              'fingerprints: 4 same · 1 changed · 0 added · 0 removed' in txt and f"changed: {r2['name']}" in txt)
        fewer = copy.deepcopy(snap)
        gone = fewer['records'].pop()
        code, txt = run(fewer)
        check('compare a removed lead: exit 1', code == 1 and f"removed: {gone['name']}" in txt)

        # each remaining compare() branch, isolated so disabling just it fails this test
        added = copy.deepcopy(snap)
        extra = copy.deepcopy(added['records'][0])
        extra['record_id'] = 'zz-added-unreviewed-001'
        extra['name'] = 'Added Lead'
        added['records'].append(extra)
        code, txt = run(added)
        check('compare an added (unreviewed) lead: exit 1', code == 1)
        check("compare prints '... 0 changed · 1 added · 0 removed' and names the lead",
              'fingerprints: 5 same · 0 changed · 1 added · 0 removed' in txt and f"added:   {extra['name']}" in txt)

        addr = copy.deepcopy(snap)
        r3 = addr['records'][1]
        r3['email'] = 'changed-' + (r3['email'] or '')
        code, txt = run(addr)
        check('compare an address change for a lead: exit 1', code == 1)
        check("compare names the lead and calls out 'email address', fingerprint untouched",
              f"changed: {r3['name']}" in txt and 'email address' in txt)

        campmove = copy.deepcopy(snap)
        r4 = campmove['records'][3]
        old_cname = r4['campaign_name']
        r4['campaign_id'], r4['campaign_name'] = '9999999', 'sales/Other/campaign'
        code, txt = run(campmove)
        check('compare a campaign change for a lead: exit 1', code == 1)
        check('compare names the lead and shows old campaign -> new campaign',
              f"changed: {r4['name']}" in txt and f"campaign {old_cname} -> {r4['campaign_name']}" in txt)

        copyhash = copy.deepcopy(snap)
        cid = next(iter(copyhash['campaigns']))
        cname = copyhash['campaigns'][cid]['name']
        copyhash['campaigns'][cid]['copy_hash'] = 'deadbeef' + copyhash['campaigns'][cid]['copy_hash'][8:]
        code, txt = run(copyhash)
        check("compare a campaign copy change (copy_hash, no lead field moved): exit 1", code == 1)
        check('compare names the campaign whose own step copy changed',
              'campaign copy changed' in txt and cname in txt)

        # the fingerprint-only fallback, isolated: an UNPARSED review_email
        # (parse failed, cv is None) where the raw text moved but none of
        # the 4 literal record fields did -- subject/email_1 are None either
        # way, email_2/3 come from send_vars and are untouched. Only
        # srm.fingerprint's 'UNPARSED' branch sees the move. If `if
        # a['fingerprint'] != b['fingerprint'] and not what: what = ['text']`
        # were ever switched off, this is the one case with nothing else to
        # catch it.
        base = {'record_id': 'u1', 'name': 'Static Lead', 'firm': 'Acme', 'level': 'L3',
                'campaign_id': 'c-unparsed', 'campaign_name': 'sales/x/y', 'email': 'static@acme.co',
                'subject': None, 'email_1': None, 'email_2': 'e2 text', 'email_3': 'e3 text'}
        sv_fixed = {'email_2': 'e2 text', 'email_3': 'e3 text'}
        unparsed_old = {**base, 'fingerprint': srm.fingerprint(None, 'Subject: x\n\nOld body', sv_fixed)}
        unparsed_new = {**base, 'fingerprint': srm.fingerprint(None, 'Subject: x\n\nNew body', sv_fixed)}
        check('setup: the UNPARSED fingerprint moves while subject/email_1/2/3 do not',
              unparsed_old['fingerprint'] != unparsed_new['fingerprint'] and
              unparsed_old['subject'] == unparsed_new['subject'] is None and
              all(unparsed_old[k] == unparsed_new[k] for k in ('email_1', 'email_2', 'email_3')))
        old_u = {'records': [unparsed_old], 'campaigns': {}, 'set_hash': srm.set_hash([unparsed_old])}
        new_u = {'records': [unparsed_new], 'campaigns': {}, 'set_hash_short': srm.set_hash([unparsed_new])[:12]}
        code_u, lines_u = srm.compare(old_u, new_u)
        check('compare: an UNPARSED review_email move with no PUSHED field literally changed is still caught (fallback)',
              code_u == 1 and any(f"changed: {unparsed_new['name']} ({unparsed_new['firm']}, {unparsed_new['level']}): text" in l
                                   for l in lines_u))

        tampered = copy.deepcopy(snap)
        tampered['set_hash'] = 'f' * 64     # hand-edited: no longer matches its own records
        tpath = os.path.join(tmp, f'{B}-tampered.json')
        json.dump(tampered, open(tpath, 'w', encoding='utf-8'), indent=1, ensure_ascii=False)
        code, txt = run(snap, path=tpath)   # the live build is identical; only the file was tampered
        check('compare a hand-edited (tampered) snapshot file: exit 1', code == 1 and 'was edited' in txt)

        code, txt = run(snap, batch='sm-s9-b9')
        check('compare against a file for another batch: exit 2', code == 2 and 'CANNOT RUN' in txt)

        # an Attio/Smartlead client error while building: exit 2, one line, never a traceback/exit 1
        import tools.ingest.attio as _attio_mod
        import tools.ingest.smartlead as _smartlead_mod

        def _raiser(e):
            def _fn(b, **k):
                raise e
            return _fn

        for err in (_attio_mod.AttioError('ATTIO_API_KEY is not set'),
                    _smartlead_mod.SmartleadError('smartlead GET /campaigns/1 -> 500: boom')):
            srm.build = _raiser(err)
            try:
                with contextlib.redirect_stdout(io.StringIO()) as o, contextlib.redirect_stderr(io.StringIO()) as e:
                    c = srm.main([B])
                crashed = False
            except Exception:
                c, crashed = None, True
            finally:
                srm.build = real_build
            name = type(err).__name__
            check(f'{name} from build(): caught, exit 2, never a traceback', not crashed and c == 2)
            check(f'{name}: one-line cause on stderr naming it', not crashed and
                  e.getvalue().strip().count('\n') == 0 and str(err) in e.getvalue())

        # the real missing-campaign path, through the real build() (not
        # stubbed): a provider whose campaign() returns None for every id,
        # exactly what SmartleadProvider.campaign() does with no
        # SMARTLEAD_API_KEY (tools/ingest/smartlead.py) or on a 404. Before
        # this fix, `info` had no 'name'/'copy_hash', build() built records
        # anyway, and compare() crashed later indexing ['name'] -- a bare
        # KeyError traceback, exit 1, misdiagnosing "could not even look"
        # as "the reviewed set moved".
        import tools.ingest.sales_send as _ss_mod

        class _NoKeyProvider:
            def campaign(self, cid):
                return None            # real SmartleadProvider.campaign() with no api_key

        class _EmptyAttio:
            def by_ids(self, obj_type, ids):
                return {}

        def _fake_review_report(b):
            rep = {'report': {'review': {
                'renders': [{'record_id': 'u1', 'campaign_name': 'sales/Fake/magnet',
                             'campaign_id': '999999', 'outcome': 'ok'}],
                'by_reason': {}, 'picks': 1, 'rendered': 1, 'written': 1}},
                'started': '2026-10-29T00:00Z'}
            return 'fake/review-report.json', rep, None

        _orig_rr, _orig_im, _orig_ri = _ss_mod.review_report, _ss_mod.is_magnet_campaign, _ss_mod.rendered_ids
        _ss_mod.review_report = _fake_review_report
        _ss_mod.is_magnet_campaign = lambda name: True
        _ss_mod.rendered_ids = lambda rep: set()
        try:
            try:
                srm.build('fake-batch', provider=_NoKeyProvider(), attio=_EmptyAttio())
                missing_err = None
            except Exception as e:
                missing_err = e
        finally:
            _ss_mod.review_report, _ss_mod.is_magnet_campaign, _ss_mod.rendered_ids = _orig_rr, _orig_im, _orig_ri
        check('build(): a campaign missing from the provider (e.g. no SMARTLEAD_API_KEY) raises CannotRun, not KeyError',
              isinstance(missing_err, srm.CannotRun) and '999999' in str(missing_err))

        # ... and main() turns that CannotRun into the documented exit 2, one line, no traceback
        def _missing_build(b, **k):
            raise srm.CannotRun(f'{b}: campaign 999999 not found in Smartlead (deleted, wrong id, or SMARTLEAD_API_KEY not set)')
        srm.build = _missing_build
        try:
            with contextlib.redirect_stdout(io.StringIO()) as o, contextlib.redirect_stderr(io.StringIO()) as e:
                c = srm.main([B])
            crashed = False
        except Exception:
            c, crashed = None, True
        finally:
            srm.build = real_build
        check('main(): the missing-campaign CannotRun is caught, exit 2, never a traceback/exit 1',
              not crashed and c == 2 and e.getvalue().strip().count('\n') == 0 and 'CANNOT RUN' in e.getvalue())

        # 5. dev-thread text keeps paragraph breaks
        h = '<html><head><style>p{}</style></head><body><p>Hi John,</p>\n<p>Line one\n continues.</p><p>Best,<br>Luka</p><blockquote>old</blockquote>'
        check('text_of: HTML paragraphs kept, source newlines ignored', extract.text_of(h) == 'Hi John,\n\nLine one continues.\n\nBest,\nLuka')
        check('text_of: plain-text breaks kept', extract.text_of('Hi John,\r\n\r\nBody.\n\n\nBest,\nLuka') == 'Hi John,\n\nBody.\n\nBest,\nLuka')

        # 6. extract.write_snapshot never overwrites an existing snapshot with different content
        snaps_tmp = os.path.join(tmp, 'snapshots')
        built_a = copy.deepcopy(snap)
        p1, s1 = extract.write_snapshot(B, built_a, snaps_tmp)
        check('write_snapshot: first write for a hash succeeds', s1 == 'written' and os.path.exists(p1))
        p2, s2 = extract.write_snapshot(B, copy.deepcopy(built_a), snaps_tmp)
        check('write_snapshot: an identical re-run (only built_at could differ) is a no-op',
              s2 == 'unchanged' and p2 == p1)
        built_b = copy.deepcopy(built_a)
        bcid = next(iter(built_b['campaigns']))
        built_b['campaigns'][bcid]['copy_hash'] = 'changed-' + built_b['campaigns'][bcid]['copy_hash']
        check('same set hash, different campaign copy_hash (the hash does not cover it)',
              built_b['set_hash_short'] == built_a['set_hash_short'])
        with contextlib.redirect_stderr(io.StringIO()) as e3:
            p3, s3 = extract.write_snapshot(B, built_b, snaps_tmp)
        check('write_snapshot: refuses to overwrite a different build under the same hash',
              s3 == 'refused' and p3 == p1 and 'REFUSED' in e3.getvalue())
        check('write_snapshot: the file already on disk is untouched by the refusal',
              json.load(open(p3, encoding='utf-8')) == built_a)

        # a genuine re-extract of the SAME reviewed set moves lifecycle
        # fields on their own -- campaign status, each record's hold /
        # would_push / hook_status / sender_pool -- none of which
        # send_records.py --compare treats as a change, so write_snapshot
        # must stay 'unchanged' too. same_snapshot's full-equality mutation
        # (ignore = {'built_at'} -> set(), i.e. "compare everything") is
        # killed by THIS case specifically, since the first "identical
        # re-run" case above never varies anything but built_at.
        built_c = copy.deepcopy(built_a)
        built_c['built_at'] = '2099-01-01T00:00Z'
        lcid = next(iter(built_c['campaigns']))
        built_c['campaigns'][lcid]['status'] = 'PAUSED' if built_c['campaigns'][lcid].get('status') != 'PAUSED' else 'ACTIVE'
        for rec in built_c['records']:
            rec['hold'] = ['approved', 'ready to push']
            rec['would_push'] = not rec.get('would_push')
            rec['hook_status'] = 'Sent' if rec.get('hook_status') != 'Sent' else 'Queued'
        check('setup: lifecycle-only build still has the same set_hash and campaign copy_hash',
              built_c['set_hash'] == built_a['set_hash'] and
              all(built_c['campaigns'][c]['copy_hash'] == built_a['campaigns'][c]['copy_hash'] for c in built_a['campaigns']))
        p4, s4 = extract.write_snapshot(B, built_c, snaps_tmp)
        check("write_snapshot: a rebuild that only moved lifecycle fields (status/hold/would_push/hook_status) is 'unchanged', not refused",
              s4 == 'unchanged' and p4 == p1)
        check('write_snapshot: the file on disk still holds the originally-written content',
              json.load(open(p4, encoding='utf-8')) == built_a)

        # 7. extract.main()'s exit code follows write_snapshot's status
        orig_build, orig_other, orig_write, orig_out = (
            extract.send_records.build, extract.other_lanes, extract.write_snapshot, extract.OUT)
        extract.send_records.build = lambda b, **k: copy.deepcopy(snap)
        extract.other_lanes = lambda others: []
        extract.OUT = os.path.join(tmp, 'extract-data.json')
        try:
            extract.write_snapshot = lambda b, built, *a, **k: (p1, 'refused')
            with contextlib.redirect_stdout(io.StringIO()):
                rc_refused = extract.main([B])
            extract.write_snapshot = lambda b, built, *a, **k: (p1, 'unchanged')
            with contextlib.redirect_stdout(io.StringIO()):
                rc_ok = extract.main([B])
        finally:
            (extract.send_records.build, extract.other_lanes,
             extract.write_snapshot, extract.OUT) = orig_build, orig_other, orig_write, orig_out
        check('extract.main(): a refused snapshot write is reported as exit 2', rc_refused == 2)
        check("extract.main(): an 'unchanged'/'written' snapshot write is exit 0", rc_ok == 0)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    failed = [n for n, ok in RESULTS if not ok]
    print(f'\n{len(RESULTS) - len(failed)} passed · {len(failed)} failed')
    return 1 if failed else 0


if __name__ == '__main__':
    sys.exit(main())
