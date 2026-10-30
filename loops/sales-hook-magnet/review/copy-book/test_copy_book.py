"""Copy Book tests, offline: build the page from the committed fixture
snapshot and check it holds every launch section, every pair x level card,
and prompts that come from the REAL builders.

The prompt checks are equality checks: the test runs `email1.prepare` and
`magnet_context.block` + `MAGNET_EXTRA` + `magnet_link_rule` ITSELF (not
through build.py's wrappers) and compares the result with the text on the
page, character for character. A hand-written or trimmed prompt fails.

    python3 loops/sales-hook-magnet/review/copy-book/test_copy_book.py
"""
from __future__ import annotations

import html
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from datetime import date, datetime, timezone
from types import SimpleNamespace

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import build  # noqa: E402  (puts the repo root on sys.path)
import fetch  # noqa: E402
from tools.ingest import chase  # noqa: E402
from tools.ingest import magnet_context as mc  # noqa: E402
from tools.ingest import outreach_copy as oc  # noqa: E402
from tools.ingest import reply_agent as ra  # noqa: E402
from tools.research import email1  # noqa: E402

FIXTURE = os.path.join(HERE, 'fixtures', 'snapshot-2026-10-30')
TODAY = date(2026, 10, 30)
MOMENT = datetime(2026, 10, 30, 15, 0, tzinfo=timezone.utc)
WATCH = [os.path.join(build.REPO, 'tools', p, 'runs') for p in ('research', 'ingest')]


def _repo_state():
    """Run listings the build could write into, plus `git status`."""
    listing = [sorted(os.listdir(p)) if os.path.isdir(p) else [] for p in WATCH]
    try:
        git = subprocess.run(['git', 'status', '--porcelain', '--untracked-files=all'], cwd=build.REPO,
                             capture_output=True, text=True, timeout=30).stdout
    except (OSError, subprocess.SubprocessError):
        git = '(git unavailable)'
    return listing, git


_BEFORE = _repo_state()
PAGE, DATA = build.build_page(FIXTURE, TODAY)
_AFTER = _repo_state()

# The preview config, rebuilt here from the same snapshot.
_RAW, _ = build.load_snapshot(FIXTURE)
CFG, _ = build.preview_config(_RAW, {t: build.sheet_rows(_RAW, t) for t in ('hooks', 'magnets', 'assets')})


def blocks(kind: str) -> list[str]:
    """Every <pre data-block="kind"> body, unescaped."""
    pat = re.compile(r'<pre class="prompt" data-block="' + re.escape(kind) + r'">(.*?)</pre>', re.S)
    return [html.unescape(b) for b in pat.findall(PAGE)]


def card_html(card_id: str) -> str:
    m = re.search(r'<article class="box card" id="' + re.escape(card_id) + r'">(.*?)</article>', PAGE, re.S)
    assert m, card_id
    return m.group(1)


_REAL: dict = {}


def real_prepare(hid: str, mid: str, level: str) -> tuple[str, dict]:
    """(prompt, person) straight from `email1.prepare`, run here in a temp
    dir on the sample inputs with only this pair ticked; the temp run path
    is shown as tools/research/runs/ (where a real run lives)."""
    key = (hid, mid, level)
    if key not in _REAL:
        with tempfile.TemporaryDirectory() as tmp:
            yaml_path, facts_path, plan_path = (os.path.join(tmp, n) for n in
                                                ('outreach-copy.yaml', 'facts.json', 'final-plan.json'))
            with open(yaml_path, 'w', encoding='utf-8') as f:
                f.write(oc.dumps(build.with_ticks(CFG, [(hid, mid)])))
            with open(facts_path, 'w', encoding='utf-8') as f:
                json.dump(build.facts_doc(TODAY), f)
            with open(plan_path, 'w', encoding='utf-8') as f:
                json.dump(build.plan_doc(level, facts_path), f)
            runs = os.path.join(tmp, 'runs')
            res = email1.prepare(plan_path, batch='copy-book', config_path=yaml_path, today=TODAY.isoformat(),
                                 label=f'copy-book-{hid}x{mid}-{level}'.lower(), root=runs,
                                 attio=build._StubAttio())
            assert res['prompts'], res.get('error')
            with open(res['prompts'][0], encoding='utf-8') as f:
                prompt = f.read().replace(runs + os.sep, 'tools/research/runs/')
            person = res['run'].load()['people'][build.SAMPLE[level]['record_id']]
        _REAL[key] = (prompt, person)
    return _REAL[key]


def real_reply(hid: str, mid: str, level: str, rec: dict | None = None) -> str:
    """The magnet section the way `reply_agent._magnet_reply` joins it:
    `mc.block`, `mc.MAGNET_EXTRA`, `magnet_link_rule` (no writer note).
    With `rec` (a registered yes): the block alone."""
    hook, magnet = CFG.hook(hid), CFG.magnet(mid)
    due, by = ra.LeadMagnets._magnet_dates_for(None, MOMENT)
    ref = {'hook_id': hid, 'magnet_id': mid, 'config_version': CFG.version, 'source': 'enrollment'}
    blk = str(mc.block(ref, magnet, hook, level=level, deliver_by=(rec or {}).get('deliver_by') or by,
                       status_line=ra.magnet_status_line(rec), assets=CFG.assets, today=TODAY.isoformat()))
    if rec is not None:
        return blk
    return '\n\n'.join(p for p in (blk, mc.MAGNET_EXTRA, ra.magnet_link_rule(ra.magnet_reply_links(magnet))) if p)


def card_of(card_id: str) -> dict:
    return next(c for c in DATA['cards'] if c['id'] == card_id)


class Sections(unittest.TestCase):
    def test_every_launch_hook_and_magnet_has_a_section(self):
        for hid in build.LAUNCH_HOOKS:
            self.assertIn(f'id="hook-{hid}"', PAGE)
        for mid in build.LAUNCH_MAGNETS:
            self.assertIn(f'id="magnet-{mid}"', PAGE)
        self.assertEqual(len(DATA['hooks']), 3)
        self.assertEqual(len(DATA['magnets']), 5)

    def test_every_pair_x_level_card(self):
        want = [f'card-{h}x{m}-{lv}' for h, m in build.LAUNCH_PAIRS for lv in build.LAUNCH_LEVELS]
        self.assertEqual(len(want), 20)
        for cid in want:
            self.assertIn(f'id="{cid}"', PAGE)
        self.assertEqual(PAGE.count('<article class="box card"'), 20)
        self.assertEqual([c['stop'] for c in DATA['cards']], [None] * 20)

    def test_summary_matrix_and_missing_list(self):
        self.assertIn('id="summary"', PAGE)
        self.assertIn('Missing before go-live', PAGE)
        for h, m in build.LAUNCH_PAIRS:
            self.assertIn(f'href="#card-{h}x{m}-L4"', PAGE)
        # the fixture's H1 has no subject: the validator's error is listed for it
        codes = {p.code for p in DATA['strict']['groups']['H1'] if p.severity == 'error'}
        self.assertIn('oc:subject_missing', codes)
        # its blank Signal must not hide the listing rule behind it (listing_days in Criteria)
        self.assertIn('oc:criteria_bad', codes)
        self.assertIn('listing_days', PAGE)

    def test_hook_fields_verbatim(self):
        h1 = next(h for h in DATA['hooks'] if h['id'] == 'H1')
        example = h1['cells']['example']
        self.assertTrue(example)
        self.assertIn(html.escape(example, quote=True), PAGE)

    def test_config_versions_explained(self):
        self.assertEqual(CFG.version, DATA['version'])
        self.assertIn('config version of its own', PAGE)


class RealBuilders(unittest.TestCase):
    def test_writer_prompts_equal_email1_prepare(self):
        prompts = blocks('writer-prompt')
        self.assertEqual(len(prompts), 20)
        for c, shown in zip(DATA['cards'], prompts):
            want, person = real_prepare(c['hook'], c['magnet'], c['level'])
            self.assertEqual(shown, want, c['id'])
            # the per-person context is email1's own person_block, whole
            self.assertIn(email1.person_block(person), shown)
            self.assertTrue(shown.startswith(email1.SKILLS_LINE + '\n'))
            self.assertIn(email1.WRITER_TASK, shown)
            self.assertIn(email1.quote(person['hook_example']), shown)
            self.assertIn(email1.quote(person['magnet_copy']), shown)

    def test_signal_facts_reach_the_writer(self):
        for c, shown in zip(DATA['cards'], blocks('writer-prompt')):
            if c['hook'] == 'H1':
                self.assertIn('- signal facts:\n', shown)
                self.assertIn(build.LISTING['name'], shown)
            elif c['hook'] == 'H92':
                self.assertIn('- signal facts:\n', shown)
                self.assertIn(build.HIRING['title'], shown)
            else:  # H90 needs no fact; magnet 10 still gets the listing it names
                self.assertIn('(signal: none)\n', shown)
                if c['magnet'] == '10':
                    self.assertIn(build.LISTING['name'], shown)

    def test_hook_and_magnet_writer_extracts(self):
        for kind, items in (('hook-writer', DATA['hooks']), ('magnet-writer', DATA['magnets'])):
            got = blocks(kind)
            self.assertEqual(len(got), len(items))
            for item, text in zip(items, got):
                c = card_of(item['from_card'])
                prompt, p = real_prepare(c['hook'], c['magnet'], c['level'])
                lines = set(prompt.split('\n'))
                for line in text.split('\n'):
                    if line != '(email subject, from the hook)':
                        self.assertIn(line, lines, f'{kind} {item["id"]}: not a line of the real prompt')
                if kind == 'hook-writer':
                    h = p['hook']
                    self.assertTrue(text.startswith(f"- hook {item['id']} · {h['name']} (signal: {h['signal']})"))
                    self.assertIn(f"  - how to write it: {h['how_to_write']}", text)
                    self.assertIn(email1.quote(p['hook_example']), text)
                    self.assertIn(f"> Subject: {p['subject_1']}", text)
                else:
                    m = p['magnet']
                    self.assertTrue(text.startswith(
                        f"- magnet {item['id']} · {m['name']} · what they get: {m['what_they_get']}"))
                    self.assertIn(email1.quote(p['magnet_copy']), text)

    def test_reply_sections_equal_magnet_context(self):
        sections = blocks('reply-section')
        self.assertEqual(len(sections), 20)
        for c, shown in zip(DATA['cards'], sections):
            self.assertEqual(shown, real_reply(c['hook'], c['magnet'], c['level']), c['id'])
            self.assertIn(mc.MAGNET_EXTRA, shown)
            link = bool(ra.magnet_reply_links(CFG.magnet(c['magnet'])))
            self.assertEqual('LINK MAGNET (Luka 2026-10-28)' in shown, link)

    def test_hook_and_magnet_reply_text(self):
        for h, shown in zip(DATA['hooks'], blocks('hook-reply')):
            c = card_of(h['from_card'])
            line = next(ln for ln in real_reply(c['hook'], c['magnet'], c['level']).split('\n')
                        if ln.startswith(f"Hook {h['id']} "))
            self.assertEqual(shown, line)
            self.assertIn(': why we wrote to them. Reply notes: ', shown)
        got = blocks('magnet-reply')
        self.assertEqual(len(got), 5)
        for m, shown in zip(DATA['magnets'], got):
            c = card_of(m['from_card'])
            self.assertEqual(shown, real_reply(c['hook'], m['id'], c['level']))

    def test_no_link_magnets_show_the_delivery_path(self):
        no_link = [m for m in DATA['magnets'] if not m['links']]
        self.assertTrue(no_link)
        deliveries = blocks('delivery')
        self.assertEqual(len(deliveries), len(no_link))
        due, by = ra.LeadMagnets._magnet_dates_for(None, MOMENT)
        for m, shown in zip(no_link, deliveries):
            c = card_of(m['from_card'])
            rec = {'id': m['id'], 'name': CFG.magnet(m['id']).name, 'status': 'needed',
                   'yes_at': MOMENT.isoformat(), 'draft_due': due, 'deliver_by': by}
            want = '\n\n'.join(p for p in (real_reply(c['hook'], m['id'], 'L4', rec),
                                           ra.magnet_delivery_brief(rec, None)) if p)
            self.assertEqual(shown, want)
            self.assertIn(chase.MAGNET_SLOT, shown)
        self.assertEqual(blocks('delivery-instructions'), [chase.MAGNET_DELIVERY_INSTRUCTIONS] * len(no_link))

    def test_emails_filled_by_send_vars(self):
        c = card_of('card-H1x92-L4')
        day0, day3, day8 = c['sequence']['mails']
        self.assertEqual((day0['day'], day3['day'], day8['day']), (0, 3, 8))
        self.assertTrue(day0['body'].startswith('Hi Jordan,\n\n'))
        self.assertTrue(day0['body'].endswith('\n\nBest,\nLuka'))
        h1 = next(h for h in DATA['hooks'] if h['id'] == 'H1')['cells']['example']
        self.assertIn(h1.strip(), day0['body'])
        self.assertNotIn('{{', day3['body'] + day8['body'])
        self.assertIn('Oakridge', day3['body'] + day8['body'])
        self.assertIn('Day 0 · Email 1', card_html('card-H1x92-L4'))

    def test_full_reply_prompt_sample(self):
        sr = DATA['sample_reply']
        self.assertIn('# Context pack', sr['system'])
        self.assertIn(build.SAMPLE_REPLY, sr['user'])
        self.assertIn(real_reply(*build.SAMPLE_REPLY_PAIR), sr['user'])
        self.assertEqual(blocks('reply-user'), [sr['user']])
        self.assertEqual(blocks('reply-system'), [sr['system']])


class Safety(unittest.TestCase):
    def test_static_page(self):
        for bad in ('<script src', '<script', 'fetch(', 'eval(', 'new Function'):
            self.assertNotIn(bad, PAGE)
        links = re.findall(r'<link [^>]*href="([^"]+)"', PAGE)
        self.assertEqual(len(links), 1)
        self.assertTrue(links[0].startswith('https://fonts.googleapis.com/'))

    def test_text_naming_fetch_is_shown_not_refused(self):
        import render
        doc = render.page({**DATA, 'reading': [{'path': 'x.md', 'text': 'call fetch(url) or eval(x); new Function'}]},
                          launch_pairs=build.LAUNCH_PAIRS, hook_spec=build.HOOK_FIELDS,
                          magnet_spec=build.MAGNET_FIELDS, launch_levels=build.LAUNCH_LEVELS)
        for bad in ('fetch(', 'eval(', 'new Function'):
            self.assertNotIn(bad, doc)
        self.assertIn('call fetch(url) or eval(x); new Function', html.unescape(doc))

    def test_build_writes_nothing_in_the_repo(self):
        self.assertEqual(_BEFORE, _AFTER)

    def test_fetch_only_reads(self):
        calls = []

        def runner(argv, **kw):
            calls.append(argv)
            return SimpleNamespace(returncode=0, stdout=json.dumps([['#', 'x']]), stderr='')
        with tempfile.TemporaryDirectory() as d:
            meta = fetch.fetch(d, runner=runner)
            self.assertEqual(sorted(os.listdir(d)), ['assets.json', 'hooks.json', 'magnets.json',
                                                     'matrix.json', 'meta.json', 'pair_emails.json'])
        self.assertEqual(len(calls), 5)
        self.assertTrue(all(a[1] == 'get' and a[2] == fetch.SHEET_ID for a in calls))
        self.assertEqual(meta['rows'], {'hooks': 1, 'magnets': 1, 'matrix': 1, 'assets': 1, 'pair_emails': 1})

    def test_fetch_without_the_pair_tab_records_it_absent(self):
        def runner(argv, **kw):
            if 'Email 1 by pair' in argv[3]:
                return SimpleNamespace(returncode=1, stdout='', stderr='Unable to parse range')
            return SimpleNamespace(returncode=0, stdout=json.dumps([['#', 'x']]), stderr='')
        with tempfile.TemporaryDirectory() as d:
            meta = fetch.fetch(d, runner=runner)
            self.assertNotIn('pair_emails.json', os.listdir(d))
        self.assertIn('pair_emails', meta['absent'])


# Luka's pair emails for the 10 launch pairs, every slot used somewhere.
_PAIR_SUBJECT = '{{company}} leasing'
_PAIR_BODY = ('Hi {{first_name}},\n\nYour {{listing_name}} has been up {{listing_age}}; '
              '{{company}} is hiring a {{hiring_role}}.\n\nBest,\nLuka')
_FILLED = {'L4': ('Oakridge leasing', 'Hi Jordan,\n\nYour 2-bed at 412 Oak St has been up 5 weeks; '
                  'Oakridge is hiring a leasing agent.\n\nBest,\nLuka'),
           'L3': ('Oakridge leasing', 'Hi Sam,\n\nYour 2-bed at 412 Oak St has been up 5 weeks; '
                  'Oakridge is hiring a leasing agent.\n\nBest,\nLuka')}


def _with_pair_tab(rows):
    d = tempfile.mkdtemp(prefix='copy-book-pairs-')
    for name in os.listdir(FIXTURE):
        with open(os.path.join(FIXTURE, name), encoding='utf-8') as f, \
                open(os.path.join(d, name), 'w', encoding='utf-8') as g:
            g.write(f.read())
    with open(os.path.join(d, 'pair_emails.json'), 'w', encoding='utf-8') as f:
        json.dump(rows, f)
    return d


class PairEmails(unittest.TestCase):
    def test_no_tab_lists_all_ten_pairs_missing(self):
        self.assertEqual(DATA['strict']['pair_missing'], [f'{h}xM{m}' for h, m in build.LAUNCH_PAIRS])
        self.assertTrue(all(c['pair_missing'] and c['pair'] is None for c in DATA['cards']))
        self.assertIn('id="pair-emails"', PAGE)
        for h, m in build.LAUNCH_PAIRS:
            self.assertIn(f'{h}xM{m}: no row with a Subject and an Email 1', html.unescape(PAGE))

    def test_tab_rows_show_verbatim_and_filled_for_the_sample(self):
        rows = [['Hook', 'Magnet', 'Subject', 'Email 1', 'Notes']]
        rows += [[h, f'M{m}', _PAIR_SUBJECT, _PAIR_BODY, 'note'] for h, m in build.LAUNCH_PAIRS]
        snap = _with_pair_tab(rows)
        try:
            data = build.collect(snap, TODAY)
            import library
            import render
            lib = library.page(data, library.load_pairs(snap))
            book = render.page(data, launch_pairs=build.LAUNCH_PAIRS, hook_spec=build.HOOK_FIELDS,
                               magnet_spec=build.MAGNET_FIELDS, launch_levels=build.LAUNCH_LEVELS)
        finally:
            import shutil
            shutil.rmtree(snap, ignore_errors=True)
        self.assertEqual(data['strict']['pair_missing'], [])
        self.assertEqual([c['stop'] for c in data['cards']], [None] * 20)
        for c in data['cards']:
            self.assertEqual((c['pair']['sheet_subject'], c['pair']['sheet_body']), (_PAIR_SUBJECT, _PAIR_BODY))
            first = c['sequence']['mails'][0]
            self.assertEqual((first['subject'], first['body']), _FILLED[c['level']], c['id'])
            self.assertEqual(c['pair']['slots']['listing_age'], '5 weeks')
        # library: one thread per pair; the raw text (slots kept) rides in the page data for the
        # editor, email 1 shows filled for the L4 sample lead
        raw = json.loads(html.unescape(lib).split('id="data">', 1)[1].split('</script>', 1)[0].replace('<\\/', '</'))['raw']
        self.assertEqual(sorted(k for k in raw if k.startswith('e1:')), sorted(f'e1:{h}x{m}' for h, m in build.LAUNCH_PAIRS))
        self.assertTrue(all(raw[f'e1:{h}x{m}']['body'] == _PAIR_BODY for h, m in build.LAUNCH_PAIRS))
        self.assertEqual(html.unescape(lib).count(_FILLED['L4'][1]), 10)
        self.assertIn(_FILLED['L3'][1], html.unescape(book))
        self.assertIn('every launch pair written', book)

    def test_one_missing_row_is_named(self):
        rows = [['Hook', 'Magnet', 'Subject', 'Email 1', 'Notes']]
        rows += [[h, f'M{m}', _PAIR_SUBJECT, _PAIR_BODY, ''] for h, m in build.LAUNCH_PAIRS[1:]]
        snap = _with_pair_tab(rows)
        try:
            data = build.collect(snap, TODAY)
        finally:
            import shutil
            shutil.rmtree(snap, ignore_errors=True)
        h, m = build.LAUNCH_PAIRS[0]
        self.assertEqual(data['strict']['pair_missing'], [f'{h}xM{m}'])
        self.assertEqual([c['id'] for c in data['cards'] if c['pair_missing']], [f'card-{h}x{m}-L4', f'card-{h}x{m}-L3'])


if __name__ == '__main__':
    unittest.main(verbosity=1)
