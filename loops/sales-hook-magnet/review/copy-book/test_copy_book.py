"""Copy Book tests, offline: build the page from the committed fixture
snapshot and check it holds every launch section, every pair x level card,
and prompts that come from the REAL builders.

    python3 loops/sales-hook-magnet/review/copy-book/test_copy_book.py
"""
from __future__ import annotations

import html
import json
import os
import re
import sys
import tempfile
import unittest
from datetime import date
from types import SimpleNamespace

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import build  # noqa: E402  (puts the repo root on sys.path)
import fetch  # noqa: E402
from tools.ingest import chase  # noqa: E402
from tools.ingest import magnet_context as mc  # noqa: E402
from tools.research import email1  # noqa: E402

FIXTURE = os.path.join(HERE, 'fixtures', 'snapshot-2026-10-30')
TODAY = date(2026, 10, 30)
RUNS = os.path.join(build.REPO, 'tools', 'research', 'runs')


def _runs_listing():
    return sorted(os.listdir(RUNS)) if os.path.isdir(RUNS) else []


_BEFORE = _runs_listing()
PAGE, DATA = build.build_page(FIXTURE, TODAY)
_AFTER = _runs_listing()


def blocks(kind: str) -> list[str]:
    """Every <pre data-block="kind"> body, unescaped."""
    pat = re.compile(r'<pre class="prompt" data-block="' + re.escape(kind) + r'">(.*?)</pre>', re.S)
    return [html.unescape(b) for b in pat.findall(PAGE)]


def card_html(card_id: str) -> str:
    m = re.search(r'<article class="box card" id="' + re.escape(card_id) + r'">(.*?)</article>', PAGE, re.S)
    assert m, card_id
    return m.group(1)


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

    def test_hook_fields_verbatim(self):
        h1 = next(h for h in DATA['hooks'] if h['id'] == 'H1')
        example = h1['cells']['example']
        self.assertTrue(example)
        self.assertIn(html.escape(example, quote=True), PAGE)


class RealBuilders(unittest.TestCase):
    def test_writer_prompts_come_from_email1(self):
        prompts = blocks('writer-prompt')
        self.assertEqual(len(prompts), 20)
        cards = [(c['hook'], c['magnet'], c['level']) for c in DATA['cards']]
        for (hid, mid, level), p in zip(cards, prompts):
            self.assertTrue(p.strip())
            self.assertIn(email1.SKILLS_LINE, p)            # the real prompt's first line
            self.assertIn(email1.WRITER_TASK, p)            # the real template, whole
            self.assertIn('# Sales email 1 · writer · prompt 1 of 1 · run ', p)
            self.assertIn(f'- hook {hid} · ', p)
            self.assertIn(f'- magnet {mid} · ', p)
            self.assertIn(f'### {build.SAMPLE[level]["record_id"]}', p)
            self.assertIn('> Hi {{first_name}},', p)
            self.assertIn('Write the JSON to: tools/research/runs/', p)

    def test_reply_sections_come_from_magnet_context(self):
        sections = blocks('reply-section')
        self.assertEqual(len(sections), 20)
        for c, s in zip(DATA['cards'], sections):
            self.assertTrue(s.startswith('LEAD MAGNET CAMPAIGN (Outreach Copy, config '))
            self.assertIn(f"Hook {c['hook']} · ", s)
            self.assertIn(f"Lead magnet {c['magnet']} · ", s)
            self.assertIn(f"Their level: {c['level']}.", s)
            self.assertIn(mc.MAGNET_EXTRA, s)
            link = bool(build.ra.magnet_reply_links(SimpleNamespace(
                reply_context=next(m for m in DATA['magnets'] if m['id'] == c['magnet'])['cells']['reply context'])))
            self.assertEqual('LINK MAGNET (Luka 2026-10-28)' in s, link)

    def test_hook_and_magnet_agent_text(self):
        for kind, ids, start in (('hook-writer', build.LAUNCH_HOOKS, '- hook '),
                                 ('magnet-writer', build.LAUNCH_MAGNETS, '- magnet ')):
            got = blocks(kind)
            self.assertEqual(len(got), len(ids))
            for i, text in zip(ids, got):
                self.assertTrue(text.startswith(f'{start}{i} · '), text[:80])
        for hid, text in zip(build.LAUNCH_HOOKS, blocks('hook-reply')):
            self.assertTrue(text.startswith(f'Hook {hid} · '))
            self.assertIn(': why we wrote to them. Reply notes: ', text)
        self.assertEqual(len(blocks('magnet-reply')), 5)

    def test_no_link_magnets_show_the_delivery_path(self):
        no_link = [m['id'] for m in DATA['magnets'] if not m['links']]
        self.assertTrue(no_link)
        deliveries = blocks('delivery')
        self.assertEqual(len(deliveries), len(no_link))
        for d in deliveries:
            self.assertIn('MAGNET DELIVERY (the day-3 draft', d)
            self.assertIn(chase.MAGNET_SLOT, d)
        self.assertEqual(blocks('delivery-instructions'), [chase.MAGNET_DELIVERY_INSTRUCTIONS] * len(no_link))

    def test_emails_filled_by_send_vars(self):
        c = next(c for c in DATA['cards'] if c['id'] == 'card-H1x92-L4')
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
        self.assertIn(mc.MAGNET_EXTRA, sr['user'])


class Safety(unittest.TestCase):
    def test_static_page(self):
        for bad in ('<script src', '<script', 'fetch(', 'eval(', 'new Function'):
            self.assertNotIn(bad, PAGE)
        links = re.findall(r'<link [^>]*href="([^"]+)"', PAGE)
        self.assertEqual(len(links), 1)
        self.assertTrue(links[0].startswith('https://fonts.googleapis.com/'))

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
                                                     'matrix.json', 'meta.json'])
        self.assertEqual(len(calls), 4)
        self.assertTrue(all(a[1] == 'get' and a[2] == fetch.SHEET_ID for a in calls))
        self.assertEqual(meta['rows'], {'hooks': 1, 'magnets': 1, 'matrix': 1, 'assets': 1})


if __name__ == '__main__':
    unittest.main(verbosity=1)
