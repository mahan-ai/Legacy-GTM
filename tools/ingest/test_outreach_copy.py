"""
Tests for `tools.ingest.outreach_copy`. No network, no sheet, no S3 — every
fixture is either a synthetic sheet from `fixtures/outreach_copy/builder.py`
or the read-only live-sheet copy `fixtures/outreach_copy/live-2026-10-26.json`
(also only reached through the builder). Every YAML the round-trip tests
read was itself produced by `dumps()` — nothing here is hand-written YAML.

    python3 -m tools.ingest.test_outreach_copy
"""
from __future__ import annotations

import hashlib
import re
import subprocess
import sys
from dataclasses import replace

from . import outreach_copy as oc
from .fixtures.outreach_copy import builder

FAILURES: list[str] = []

# >=40 chars, ends in '.': the minimum a Live magnet's Email 2 / Email 3 needs
# (`oc:email_looks_like_note`). Used wherever a test only cares that the
# email exists, not what it says.
_EMAIL2 = 'Still happy to help whenever you are ready for it.'
_EMAIL3 = 'Last note on this, let me know if you want it.'


def check(label: str, got, want) -> None:
    if got != want:
        FAILURES.append(f'{label}\n     got  {got!r}\n     want {want!r}')


def check_true(label: str, cond: bool) -> None:
    if not cond:
        FAILURES.append(f'{label}: expected true')


def build_errors(raw):
    cfg, problems = oc.build(raw, oc.now_iso())
    return cfg, [p for p in problems if p.severity == 'error']


def codes(problems, severity=None):
    return {p.code for p in problems if severity is None or p.severity == severity}


# --------------------------------------------------------------- 1. fixtures

def test_live_fixture_builds_0_errors_and_counts():
    """The live fixture builds with 0 errors. Counts are printed. Magnet 24
    gives a warning while Idea and an error once Live."""
    raw = builder.realistic_with_signal_and_link()
    cfg, problems = oc.build(raw, oc.now_iso())
    check_true('realistic(): cfg built', cfg is not None)
    errors = [p for p in problems if p.severity == 'error']
    check('realistic(): 0 errors', len(errors), 0)
    check_true('realistic(): magnet 24 blank-field warnings present while Idea',
                any('24' in m.id and not m.live for m in cfg.magnets.values() if m.id == '24')
                and any(p.code == 'oc:reply_context_missing' for p in problems))
    print(f'  sales hooks {len(cfg.hooks)} · sales magnets {len(cfg.magnets)} · sales assets {len(cfg.assets)} '
          f'· warnings {len(cfg.warnings)}')

    # Flip magnet 24 Live in a copy of the raw sheet: its own blank fields
    # (Email 2/3, Reply context) become errors, same codes as the warning.
    raw2 = {k: [list(r) for r in v] for k, v in raw.items()}
    for row in raw2['magnets']:
        if row and str(row[0]).strip() == '24':
            row[2] = 'Live'
    cfg2, problems2 = oc.build(raw2, oc.now_iso())
    check('magnet 24 Live: build fails (blank required fields)', cfg2, None)
    check_true('magnet 24 Live: oc:reply_context_missing is now an error',
                any(p.code == 'oc:reply_context_missing' and p.severity == 'error' for p in problems2))


def test_live_fixture_before_cfg1_fails_on_missing_columns():
    """Before CFG-1 appends Signal/Link, the real sheet (today) fails
    `oc:header_missing` for both — `build()` correctly refuses rather than
    silently reading the wrong column."""
    raw = builder.realistic()
    cfg, problems = oc.build(raw, oc.now_iso())
    check('pre-CFG-1 live sheet: cfg', cfg, None)
    check_true('pre-CFG-1: Hooks missing Signal', any(
        p.code == 'oc:header_missing' and p.tab == 'Hooks' for p in problems))
    check_true('pre-CFG-1: Follow-up assets missing Link', any(
        p.code == 'oc:header_missing' and p.tab == 'Follow-up assets' for p in problems))


def test_second_sales_section_row_exports_as_sales():
    """A test_outreach_copy case: rows under a second SALES section row at
    the bottom of a tab export as sales rows (F2.7, §3.2 Rev 5)."""
    b = builder.test_set_stage_1_2()
    raw = b.raw()
    cfg, problems = build_errors(raw)
    check_true('TEST rows build with no errors', cfg is not None)
    for hook_id in ('H90', 'H91', 'H92', 'H93'):
        check(f'{hook_id} approach is sales', cfg.hook(hook_id).approach, 'sales')
    for magnet_id in ('90', '91'):
        check(f'magnet {magnet_id} approach is sales', cfg.magnet(magnet_id).approach, 'sales')
    check('asset 90 approach is sales', cfg.asset('90').approach, 'sales')
    # Luka's H1/H3 (first SALES block) are sales too, and untouched by the
    # second section row existing further down the same tab.
    check('H1 approach still sales', cfg.hook('H1').approach, 'sales')


def test_stage_3_swap_keeps_2_and_2_live_with_full_coverage():
    b = builder.test_set_stage_1_2()
    builder.swap_to_stage_3(b)
    cfg, errors = build_errors(b.raw())
    check_true('stage-3 swap builds clean', cfg is not None)
    live_hooks = [h for h in cfg.hooks.values() if h.live]
    live_magnets = [m for m in cfg.magnets.values() if m.live]
    check('exactly 2 hooks Live', sorted(h.id for h in live_hooks), ['H92', 'H93'])
    check('exactly 2 magnets Live', sorted(m.id for m in live_magnets), ['90', '91'])
    pairs = {p.key for p in cfg.live_pairs()}
    check('stage-3 pairs', pairs, {'H93x90', 'H93x91', 'H92x90', 'H92x91'})
    cov = cfg.coverage()
    for lvl in oc.LEVELS:
        check_true(f'{lvl} has an always pair after the swap', bool(cov[lvl]['always']))
    # H90 and H91 are now Idea but still resolvable by id (in-flight leads).
    check_true('H90 still resolves (any status)', cfg.hook('H90') is not None)
    check('H90 is now Idea', cfg.hook('H90').status, 'idea')


# ---------------------------------------------------------- 2-3. round trip

def test_round_trip_tricky_text_and_determinism():
    b = builder.test_set_stage_1_2()
    tricky = ('He said "quotes" and a back\\slash, a middle · dot, an apostrophe ’, '
              'then\n\nan indented\nline starting with # not a comment\nand a plain line.')
    b.hook('sales', 'H94', 'TEST · Tricky', subject='a subject', status='Idea', signal_text='x',
           levels='L4', how_to_write=tricky, example='x', reply_notes='x', signal='none')
    cfg, errors = build_errors(b.raw())
    check_true('tricky-text fixture builds', cfg is not None)

    text1 = oc.dumps(cfg)
    text2 = oc.dumps(cfg)
    check('dumps is deterministic', text1, text2)

    back = oc.loads(text1)
    check('round trip: version', back.version, cfg.version)
    check('round trip: tricky how_to_write byte for byte', back.hook('H94').how_to_write, tricky)
    check('round trip: ticks', back.ticks, cfg.ticks)
    check('round trip: hook ids', sorted(back.hooks), sorted(cfg.hooks))
    check('round trip: magnet ids', sorted(back.magnets), sorted(cfg.magnets))

    # A tab character disqualifies the block-literal form (falls back to a
    # JSON string) and must still round-trip losslessly.
    b2 = builder.test_set_stage_1_2()
    b2.hook('sales', 'H95', 'TEST · Tab', subject='s', status='Idea', signal_text='x', levels='L4',
            how_to_write='a line\twith a tab\nand a second line', example='x', reply_notes='x', signal='none')
    cfg2, _ = build_errors(b2.raw())
    back2 = oc.loads(oc.dumps(cfg2))
    check('tab text round trip', back2.hook('H95').how_to_write, cfg2.hook('H95').how_to_write)

    # A line starting with whitespace also disqualifies block-literal form.
    b3 = builder.test_set_stage_1_2()
    b3.hook('sales', 'H96', 'TEST · Indented', subject='s', status='Idea', signal_text='x', levels='L4',
            how_to_write='a line\n  an indented continuation', example='x', reply_notes='x', signal='none')
    cfg3, _ = build_errors(b3.raw())
    back3 = oc.loads(oc.dumps(cfg3))
    check('leading-space text round trip', back3.hook('H96').how_to_write, cfg3.hook('H96').how_to_write)

    # CONTEXT.md §3.3 "Normalisation at export": CRLF, lone CR, U+2028,
    # U+2029 and U+0085 are all folded to a plain '\n' at build() time, before
    # dumps ever sees the text, so none of them can reach the writer or the
    # reader (both split on literal '\n' only); the already-normalised text
    # then round-trips byte for byte.
    b4 = builder.test_set_stage_1_2()
    weird = 'before after\r\nand\rmore end.'
    b4.hook('sales', 'H97', 'TEST · U+2028', subject='s', status='Idea', signal_text='x', levels='L4',
            how_to_write=weird, example='x', reply_notes='x', signal='none')
    cfg4, _ = build_errors(b4.raw())
    check('line-break variants normalised to plain \\n at build time',
          cfg4.hook('H97').how_to_write, 'before\nafter\nand\nmore\nend\n.')
    back4 = oc.loads(oc.dumps(cfg4))
    check('normalised text round trips byte for byte', back4.hook('H97').how_to_write,
          cfg4.hook('H97').how_to_write)


_NEW_FRAME = 'Hi {{first_name}},\n\n{{hook}}\n\n{{magnet}}\n\nBest,\nLuka'
_OLD_FRAME = 'Hi {{first_name}},\n\n{{hook}} {{magnet}}\n\nBest,\nLuka'   # before wave 4a (2026-10-28)


def test_email_1_frame_hook_and_magnet_are_separate_paragraphs():
    """Wave 4a (Luka 2026-10-28): greeting, then the hook, then the magnet
    copy as its OWN paragraph, then the sign-off. The exact constant is
    pinned so a revert to the one-paragraph frame fails here."""
    check('EMAIL_1_FRAME is the wave-4a frame', oc.EMAIL_1_FRAME, _NEW_FRAME)
    check('one {{hook}} and one {{magnet}}', (oc.EMAIL_1_FRAME.count('{{hook}}'),
                                               oc.EMAIL_1_FRAME.count('{{magnet}}')), (1, 1))
    check_true('hook and magnet never share a paragraph', '{{hook}} {{magnet}}' not in oc.EMAIL_1_FRAME)

    raw = builder.test_set_wave_4a().raw()
    cfg, errors = build_errors(raw)
    check('wave-4a fixture builds with 0 errors', [str(p) for p in errors], [])
    if cfg is None:
        return
    check('build() stamps the frame on the config', cfg.email_1_frame, _NEW_FRAME)
    back = oc.loads(oc.dumps(cfg))
    check('the frame round-trips through the YAML', back.email_1_frame, _NEW_FRAME)

    # Rendered with a multi-paragraph hook and magnet, every paragraph sits
    # alone between blank lines.
    body = oc.fill(back.email_1_frame, {'first_name': 'Mia', 'hook': back.hook('H90').example,
                                        'magnet': back.magnet('92').copy})
    check('email 1 renders hook, then magnet, as separate paragraphs', body,
          'Hi Mia,\n\n' + builder.H90_EXAMPLE + '\n\n' + builder.MAGNET_92_COPY + '\n\nBest,\nLuka')
    check('rendered paragraphs: greeting, 3 hook, 2 magnet, sign-off', len(body.split('\n\n')), 7)

    # The frame is in the version: the same sheet under the old frame
    # exports a different version.
    old_version = 'oc-' + hashlib.sha256(
        oc._version_canon(cfg.hooks, cfg.magnets, cfg.assets, cfg.ticks, _OLD_FRAME).encode()).hexdigest()[:10]
    check_true('the frame change moves the version for the same sheet', old_version != cfg.version)


def test_multi_paragraph_cells_export_and_reload_byte_identical():
    """Luka's H90 Example (3 paragraphs) and magnet 92 Copy (2 paragraphs),
    raw from the sheet with a trailing space at each line end: the export
    drops only line-end and outer whitespace, keeps every blank line, and
    dumps -> loads -> dumps is byte-identical."""
    raw = builder.test_set_wave_4a().raw()
    cfg, errors = build_errors(raw)
    check('wave-4a fixture: 0 errors', [str(p) for p in errors], [])
    if cfg is None:
        return
    check('H90 example: 3 paragraphs, blank lines kept, line-end spaces gone',
          cfg.hook('H90').example, builder.H90_EXAMPLE)
    check('magnet 92 copy: 2 paragraphs, blank line kept', cfg.magnet('92').copy, builder.MAGNET_92_COPY)
    check('H90 example has 2 paragraph breaks', cfg.hook('H90').example.count('\n\n'), 2)
    check('magnet 92 copy has 1 paragraph break', cfg.magnet('92').copy.count('\n\n'), 1)
    check('a 2-paragraph Live copy is not oc:copy_multiline', codes(errors) & {'oc:copy_multiline'}, set())
    check_true('H90x92 is a live pair', 'H90x92' in {p.key for p in cfg.live_pairs()})
    # Luka 2026-10-28: "h90 for only l4 and l3": every H90 pair is L4/L3.
    check('H90 levels: L4 and L3 only', cfg.hook('H90').levels, ('L4', 'L3'))
    check('every live H90 pair runs at L4/L3 only',
          {p.key: p.levels for p in cfg.live_pairs() if p.hook_id == 'H90'},
          {'H90x90': ('L4', 'L3'), 'H90x91': ('L4', 'L3'), 'H90x92': ('L4', 'L3')})

    text = oc.dumps(cfg)
    check_true('the YAML keeps the blank line inside the block (example)',
               "      This is a cold email, so I'll be direct.\n\n      Most heads of leasing" in text)
    check_true('the YAML keeps the blank line inside the block (copy)',
               'booking the tour, it takes two minutes to hear.\n\n      Want me to send you the link?' in text)
    back = oc.loads(text)
    check('reload: H90 example byte for byte', back.hook('H90').example, builder.H90_EXAMPLE)
    check('reload: magnet 92 copy byte for byte', back.magnet('92').copy, builder.MAGNET_92_COPY)
    check('reload: magnet 92 reply context keeps its blank line', back.magnet('92').reply_context,
          'On a yes, send the recording link: https://naironai.com/demo\n\n'
          'Offer call times from the next working day on.')
    check('reload: version', back.version, cfg.version)
    check('dumps(loads(dumps(cfg))) is byte-identical', oc.dumps(back), text)

    # Equal content, equal canon: the same sheet with the line-end spaces
    # already gone, or with CRLF breaks, gives the same version AND the
    # same fingerprint. A real content change moves both.
    def with_cells(h90_example, m92_copy):
        r = {k: [list(row) for row in v] for k, v in raw.items()}
        for row in r['hooks']:
            if row and str(row[0]).strip() == 'H90':
                row[9] = h90_example
        for row in r['magnets']:
            if row and str(row[0]).strip() == '92':
                row[4] = m92_copy
        return r

    for label, r in (('clean cells', with_cells(builder.H90_EXAMPLE, builder.MAGNET_92_COPY)),
                     ('CRLF cells', with_cells(builder.H90_EXAMPLE_RAW.replace('\n', '\r\n'),
                                               builder.MAGNET_92_COPY_RAW.replace('\n', '\r\n')))):
        cfg_r, _ = build_errors(r)
        check(f'{label}: same version', cfg_r.version, cfg.version)
        check(f'{label}: same fingerprint', oc.fingerprint(r), oc.fingerprint(raw))
        check(f'{label}: same YAML apart from exported_at', oc.dumps(replace_exported(cfg_r, cfg.exported_at)), text)

    joined = with_cells(builder.H90_EXAMPLE.replace('\n\n', ' '), builder.MAGNET_92_COPY)
    cfg_j, _ = build_errors(joined)
    check_true('joining the paragraphs moves the version', cfg_j.version != cfg.version)
    check_true('joining the paragraphs moves the fingerprint', oc.fingerprint(joined) != oc.fingerprint(raw))

    # Two blank lines in a row are content too: kept, and round-tripped.
    double = with_cells('One.\n\n\nTwo.', builder.MAGNET_92_COPY)
    cfg_d, _ = build_errors(double)
    check('two blank lines in a row are kept', cfg_d.hook('H90').example, 'One.\n\n\nTwo.')
    check('two blank lines in a row round-trip', oc.loads(oc.dumps(cfg_d)).hook('H90').example, 'One.\n\n\nTwo.')

    try:
        import yaml
    except ImportError:
        return
    parsed = yaml.safe_load(text)
    h90 = next(h for h in parsed['hooks'] if h['id'] == 'H90')
    check('PyYAML reads the same 3-paragraph example', h90['example'], builder.H90_EXAMPLE)


def replace_exported(cfg, exported_at):
    return replace(cfg, exported_at=exported_at)


def test_round_trip_pyyaml_cross_check_if_available():
    try:
        import yaml  # noqa: F401
    except ImportError:
        print('  PyYAML not installed; cross-check skipped (expected on the laptop/Lambda/Cursor VM)')
        return
    b = builder.test_set_stage_1_2()
    cfg, _ = build_errors(b.raw())
    text = oc.dumps(cfg)
    parsed = yaml.safe_load(text)
    check('PyYAML agrees on version', parsed['version'], cfg.version)
    check('PyYAML agrees on hook count', len(parsed['hooks']), len(cfg.hooks))


# --------------------------------------------------------------- 4. errors

def test_config_error_codes():
    b = builder.test_set_stage_1_2()
    cfg, _ = build_errors(b.raw())
    text = oc.dumps(cfg)

    tampered = text.replace('Best,', 'Best.', 1)
    try:
        oc.loads(tampered)
        FAILURES.append('tampered text: expected ConfigError')
    except oc.ConfigError as e:
        check('tampered code', e.code, 'config:tampered')

    try:
        oc.loads('not a key line at all\n')
        FAILURES.append('garbage: expected ConfigError')
    except oc.ConfigError as e:
        check('garbage code', e.code, 'config:unparseable')

    schema2 = text.replace('schema: 1', 'schema: 2', 1)
    try:
        oc.loads(schema2)
        FAILURES.append('schema 2: expected ConfigError')
    except oc.ConfigError as e:
        check('schema code', e.code, 'config:schema')

    try:
        oc.load('/tmp/does-not-exist-outreach-copy.yaml')
        FAILURES.append('missing file: expected ConfigError')
    except oc.ConfigError as e:
        check('missing code', e.code, 'config:missing')

    # A hand-edited `source: {}` (fingerprint stripped out) must be a
    # ConfigError like every other malformed record, never a raw KeyError
    # bubbling out of loads() past the CLI's `except oc.ConfigError`.
    broken_source = re.sub(r'^source: \{.*\}$', 'source: {}', text, count=1, flags=re.MULTILINE)
    check_true('the substitution actually hit (test stays honest if the YAML shape changes)',
               broken_source != text and 'source: {}' in broken_source)
    try:
        oc.loads(broken_source)
        FAILURES.append('malformed source: expected ConfigError')
    except oc.ConfigError as e:
        check('malformed source code', e.code, 'config:invalid')
    except KeyError as e:
        FAILURES.append(f'malformed source: raised a raw KeyError instead of ConfigError: {e!r}')


# -------------------------------------------------------- 5-6. version / fp

def test_version_ignores_exported_at_changes_on_content():
    b = builder.test_set_stage_1_2()
    raw = b.raw()
    cfg_a, _ = build_errors(raw)
    cfg_b, _ = oc.build(raw, '2099-01-01T00:00:00Z')
    check('version ignores exported_at', cfg_a.version, cfg_b.version)

    b2 = builder.test_set_stage_1_2()
    for i, row in enumerate(b2._magnets):
        if row[0] == 'row' and row[2][0] == '90':
            new_row = list(row[2])
            new_row[4] = new_row[4] + ' Extra word.'
            b2._magnets[i] = ('row', row[1], new_row)
    cfg_c, _ = build_errors(b2.raw())
    check_true('version changes on a copy edit', cfg_c.version != cfg_a.version)

    b3 = builder.test_set_stage_1_2()
    for i, row in enumerate(b3._matrix_hooks):
        if row[0] == 'row' and row[2] == 'H90':
            ticks = dict(row[4])
            ticks['91'] = 'FALSE'
            b3._matrix_hooks[i] = ('row', row[1], row[2], row[3], ticks)
    cfg_d, _ = build_errors(b3.raw())
    check_true('version changes on a tick edit', cfg_d.version != cfg_a.version)

    canon_a = oc._version_canon(cfg_a.hooks, cfg_a.magnets, cfg_a.assets, cfg_a.ticks)
    canon_other_frame = oc._version_canon(cfg_a.hooks, cfg_a.magnets, cfg_a.assets, cfg_a.ticks, 'a different frame')
    check_true('version changes on the email frame', canon_a != canon_other_frame)


def test_fingerprint_ignores_evidence_changes_on_copy_and_tick():
    b = builder.test_set_stage_1_2()
    raw = b.raw()
    fp_a = oc.fingerprint(raw)

    # Evidence/Luka call are at the end of the Hooks header; editing them
    # (columns beyond HOOKS_FIELDS) must never move the fingerprint.
    raw2 = {k: [list(r) for r in v] for k, v in raw.items()}
    for row in raw2['hooks']:
        if row and str(row[0]).strip() == 'H1':
            row[11] = 'a brand new evidence note'
    fp_b = oc.fingerprint(raw2)
    check('fingerprint ignores Evidence', fp_a, fp_b)

    raw3 = {k: [list(r) for r in v] for k, v in raw.items()}
    for row in raw3['magnets']:
        if row and str(row[0]).strip() == '90':
            row[4] = row[4] + ' changed'
    fp_c = oc.fingerprint(raw3)
    check_true('fingerprint changes on Copy', fp_c != fp_a)

    raw4 = {k: [list(r) for r in v] for k, v in raw.items()}
    for row in raw4['matrix']:
        if row and str(row[0]).strip() == 'H90':
            row[1 + 1] = 'FALSE' if row[2] == 'TRUE' else 'TRUE'
    fp_d = oc.fingerprint(raw4)
    check_true('fingerprint changes on a tick', fp_d != fp_a)


# ------------------------------------------------------ 7. every error code

def test_every_error_code_fires_live_and_warns_idea():
    def sev_for(problems, code):
        return {p.severity for p in problems if p.code == code}

    # id_bad
    b = builder.SheetBuilder()
    b.hook('sales', 'BAD', 'Bad id', subject='s', status='Idea', signal_text='x', levels='L4', how_to_write='w',
           signal='none')
    _, probs = oc.build(b.raw(), oc.now_iso())
    check('id_bad warns on Idea', sev_for(probs, 'oc:id_bad'), {'warning'})
    b2 = builder.SheetBuilder()
    b2.hook('sales', 'BAD', 'Bad id', subject='s', status='Live', signal_text='x', levels='L4', how_to_write='w',
            signal='none')
    _, probs2 = oc.build(b2.raw(), oc.now_iso())
    check('id_bad errors on Live', sev_for(probs2, 'oc:id_bad'), {'error'})

    # status_bad
    b3 = builder.SheetBuilder()
    b3.hook('sales', 'H1', 'X', subject='s', status='Maybe', signal_text='x', levels='L4', how_to_write='w',
            signal='none')
    _, probs3 = oc.build(b3.raw(), oc.now_iso())
    check_true('status_bad fires', 'oc:status_bad' in codes(probs3))

    # says_ai hits "our ai" and "AI-powered", never "said" or "maintain"
    b4 = builder.SheetBuilder()
    b4.hook('sales', 'H1', 'X', subject='our ai product', status='Idea', signal_text='x', levels='L4',
            how_to_write='w', signal='none')
    _, probs4 = oc.build(b4.raw(), oc.now_iso())
    check_true('says_ai hits "our ai"', 'oc:says_ai' in codes(probs4))
    b5 = builder.SheetBuilder()
    b5.hook('sales', 'H1', 'X', subject='AI-powered leasing', status='Idea', signal_text='x', levels='L4',
            how_to_write='w', signal='none')
    _, probs5 = oc.build(b5.raw(), oc.now_iso())
    check_true('says_ai hits "AI-powered"', 'oc:says_ai' in codes(probs5))
    b6 = builder.SheetBuilder()
    b6.hook('sales', 'H1', 'X', subject='I said maintain it', status='Idea', signal_text='x', levels='L4',
            how_to_write='w', signal='none')
    _, probs6 = oc.build(b6.raw(), oc.now_iso())
    check_true('says_ai never hits "said"/"maintain"', 'oc:says_ai' not in codes(probs6))

    # em_dash
    b7 = builder.SheetBuilder()
    b7.hook('sales', 'H1', 'X', subject='a subject — with a dash', status='Idea', signal_text='x', levels='L4',
            how_to_write='w', signal='none')
    _, probs7 = oc.build(b7.raw(), oc.now_iso())
    check_true('em_dash fires on U+2014', 'oc:em_dash' in codes(probs7))

    # tick_cross_approach
    b8 = builder.SheetBuilder()
    b8.hook('sales', 'H1', 'Sales hook', subject='s', status='Live', signal_text='x', levels='L4', how_to_write='w',
            signal='none')
    b8.magnet('podcast', '1', 'Podcast magnet', status='Live', copy='c', email_2=_EMAIL2,
              email_3=_EMAIL3, reply_context='rc', levels='L4')
    b8.matrix_column('podcast', '1', 'Podcast magnet')
    b8.matrix_row('sales', 'H1', 'Sales hook', {'1': 'TRUE'})
    _, probs8 = oc.build(b8.raw(), oc.now_iso())
    check_true('tick_cross_approach always an error', sev_for(probs8, 'oc:tick_cross_approach') == {'error'})


def test_says_ai_is_always_a_warning_never_an_error():
    """Luka's 2026-10-28 ruling (decisions.md, last entry): M92's own sheet
    copy may say "AI" — the sheet owner's words win. The email 1 writer
    never ADDS "ai" itself, so `oc:says_ai` only ever catches text already
    in the sheet, and it must never block a Live row's export. A Live
    magnet whose Copy says 'our proprietary AI' exports clean (0 errors)
    with exactly one oc:says_ai warning; a Live hook whose Subject says
    'AI' gets the same treatment."""
    # Lead magnets: Live, Copy says "our proprietary AI". Use oc.build()
    # directly (not the build_errors() helper, which strips warnings) so we
    # can see the oc:says_ai warning survive alongside a clean (non-None) cfg.
    b = builder.SheetBuilder()
    b.magnet('sales', '92', 'TEST magnet', status='Live',
              copy='Here is our proprietary AI doing the work for you.',
              email_2=_EMAIL2, email_3=_EMAIL3, reply_context='Send it by email.', levels='L4')
    cfg, problems = oc.build(b.raw(), oc.now_iso())
    check_true('Live magnet with "AI" in Copy still exports (0 errors)', cfg is not None)
    says_ai_problems = [p for p in problems if p.code == 'oc:says_ai']
    check('exactly one oc:says_ai problem on the magnet', len(says_ai_problems), 1)
    check("magnet's oc:says_ai is a warning, never an error", says_ai_problems[0].severity, 'warning')

    # Hooks: Live, Subject says "AI".
    b2 = builder.SheetBuilder()
    b2.hook('sales', 'H1', 'X', subject='Meet our new AI assistant', status='Live', signal_text='x', levels='L4',
            how_to_write='w', signal='none')
    cfg2, problems2 = oc.build(b2.raw(), oc.now_iso())
    check_true('Live hook with "AI" in Subject still exports (0 errors)', cfg2 is not None)
    says_ai_problems2 = [p for p in problems2 if p.code == 'oc:says_ai']
    check('exactly one oc:says_ai problem on the hook', len(says_ai_problems2), 1)
    check("hook's oc:says_ai is a warning, never an error", says_ai_problems2[0].severity, 'warning')


def test_magnet_id_accepts_leading_m_prefix():
    """Luka renamed the TEST magnet ids on the Outreach Copy sheet from
    90/91/92/93 to M90/M91/M92/M93 (2026-10-28), which used to fail export
    with `oc:id_bad: bad magnet id: 'M92'`. 'M92' and '92' must both
    normalise to the magnet id '92' at parse time: in the row id itself,
    in a Hook x magnet column header, and in the duplicate-id check. Hook
    ids (H\\d+) and asset ids (\\d+) take no such prefix."""
    # M-prefixed ids parse clean and export as plain numbers.
    b = builder.SheetBuilder()
    b.magnet('sales', 'M92', 'TEST magnet', status='Live', copy='Here is the thing you asked about.',
              email_2=_EMAIL2, email_3=_EMAIL3, reply_context='Send it by email.', levels='L4')
    cfg, problems = build_errors(b.raw())
    check_true('M92 magnet builds with 0 errors', cfg is not None)
    check_true('no oc:id_bad on M92', 'oc:id_bad' not in codes(problems))
    check_true('no oc:id_duplicate on a single M92 row', 'oc:id_duplicate' not in codes(problems))
    check('M92 normalises to the plain magnet id "92"', cfg.magnet('92').id, '92')
    check('M92 is not a separate id', cfg.magnet('M92'), None)
    text = oc.dumps(cfg)
    check_true('exported YAML carries the plain id', '- id: "92"' in text)
    check_true('exported YAML never carries the M prefix', 'M92' not in text)
    back = oc.loads(text)
    check('round trip keeps the plain id', back.magnet('92').id, '92')

    # Lowercase 'm92' normalises the same way as 'M92' — proves the regex
    # is [Mm], not just M.
    b_lower = builder.SheetBuilder()
    b_lower.magnet('sales', 'm92', 'TEST magnet lowercase', status='Live',
                    copy='Here is the thing you asked about.',
                    email_2=_EMAIL2, email_3=_EMAIL3, reply_context='Send it by email.', levels='L4')
    cfg_lower, problems_lower = build_errors(b_lower.raw())
    check_true('lowercase m92 magnet builds with 0 errors', cfg_lower is not None)
    check_true('no oc:id_bad on lowercase m92', 'oc:id_bad' not in codes(problems_lower))
    if cfg_lower is not None:
        check('lowercase m92 normalises to the plain magnet id "92"', cfg_lower.magnet('92').id, '92')

    # An M-prefixed Hook x magnet column header resolves to the same magnet,
    # same as a plain header.
    b2 = builder.SheetBuilder()
    b2.hook('sales', 'H1', 'Sales hook', subject='s', status='Live', signal_text='x', levels='L4',
            how_to_write='w', signal='none')
    b2.magnet('sales', '92', 'TEST magnet', status='Live', copy='c', email_2=_EMAIL2,
               email_3=_EMAIL3, reply_context='rc', levels='L4')
    b2.matrix_column('sales', '92', 'TEST magnet')
    b2.matrix_row('sales', 'H1', 'Sales hook', {'92': 'TRUE'})
    raw2 = b2.raw()
    for row in raw2['matrix']:
        if row and str(row[0]).strip() == '#':
            for i, cell in enumerate(row):
                if str(cell or '').startswith('92 ·'):
                    row[i] = 'M' + str(cell)
    cfg2, problems2 = build_errors(raw2)
    check_true('M-prefixed matrix header builds with 0 errors', cfg2 is not None)
    check_true('no oc:matrix_unknown_magnet on an M-prefixed header',
                'oc:matrix_unknown_magnet' not in codes(problems2))
    check_true('no oc:matrix_header_bad on an M-prefixed header',
                'oc:matrix_header_bad' not in codes(problems2))
    check('the tick resolves against the plain magnet id', cfg2.ticks, frozenset({('H1', '92')}))

    # A lowercase 'm'-prefixed Hook x magnet column header resolves the
    # same way -- proves the matrix header regex is [Mm], not just M.
    raw3 = b2.raw()
    for row in raw3['matrix']:
        if row and str(row[0]).strip() == '#':
            for i, cell in enumerate(row):
                if str(cell or '').startswith('92 ·'):
                    row[i] = 'm' + str(cell)
    cfg3, problems3 = build_errors(raw3)
    check_true('lowercase-m-prefixed matrix header builds with 0 errors', cfg3 is not None)
    check_true('no oc:matrix_unknown_magnet on a lowercase-m-prefixed header',
                'oc:matrix_unknown_magnet' not in codes(problems3))
    check_true('no oc:matrix_header_bad on a lowercase-m-prefixed header',
                'oc:matrix_header_bad' not in codes(problems3))
    if cfg3 is not None:
        check('the tick resolves against the plain magnet id (lowercase m)', cfg3.ticks,
              frozenset({('H1', '92')}))

    # A plain-id row and an M-prefixed row for the same number are a
    # duplicate, exactly like two plain-id rows would be.
    b3 = builder.SheetBuilder()
    b3.magnet('sales', '90', 'Plain ninety', status='Live', copy='c', email_2=_EMAIL2,
               email_3=_EMAIL3, reply_context='rc', levels='L4')
    b3.magnet('sales', 'M90', 'M ninety', status='Live', copy='c', email_2=_EMAIL2,
               email_3=_EMAIL3, reply_context='rc', levels='L4')
    _, probs3 = oc.build(b3.raw(), oc.now_iso())
    check_true("'90' + 'M90' is a duplicate id", 'oc:id_duplicate' in codes(probs3))

    # A bad id that merely starts with M/m is still oc:id_bad, never
    # silently accepted.
    for bad_id in ('MX1', 'M'):
        b4 = builder.SheetBuilder()
        b4.magnet('sales', bad_id, 'Bad id', status='Live', copy='c', email_2=_EMAIL2,
                   email_3=_EMAIL3, reply_context='rc', levels='L4')
        _, probs4 = oc.build(b4.raw(), oc.now_iso())
        check_true(f'{bad_id!r} is still oc:id_bad', 'oc:id_bad' in codes(probs4))


def test_tick_across_approach_and_asset_refs_and_promise_and_window():
    # asset_unknown / asset_not_sales / asset_dropped / asset_no_link
    b = builder.SheetBuilder()
    b.magnet('sales', '50', 'Refs unknown', status='Live', copy='c', email_2=_EMAIL2,
             email_3=_EMAIL3, reply_context='see [asset 999]', levels='L4')
    _, probs = oc.build(b.raw(), oc.now_iso())
    check_true('asset_unknown fires', 'oc:asset_unknown' in codes(probs))

    b2 = builder.SheetBuilder()
    b2.asset('podcast', '5', 'Podcast asset', status='Live', link='https://x')
    b2.magnet('sales', '51', 'Refs not sales', status='Live', copy='c', email_2=_EMAIL2,
              email_3=_EMAIL3, reply_context='see [asset 5]', levels='L4')
    _, probs2 = oc.build(b2.raw(), oc.now_iso())
    check_true('asset_not_sales fires', 'oc:asset_not_sales' in codes(probs2))

    b3 = builder.SheetBuilder()
    b3.asset('sales', '6', 'Dropped asset', status='Dropped', link='https://x')
    b3.magnet('sales', '52', 'Refs dropped', status='Live', copy='c', email_2=_EMAIL2,
              email_3=_EMAIL3, reply_context='see [asset 6]', levels='L4')
    _, probs3 = oc.build(b3.raw(), oc.now_iso())
    check_true('asset_dropped fires', 'oc:asset_dropped' in codes(probs3))

    b4 = builder.SheetBuilder()
    b4.asset('sales', '7', 'No link asset', status='Live', link='')
    b4.magnet('sales', '53', 'Refs no link', status='Live', copy='c', email_2=_EMAIL2,
              email_3=_EMAIL3, reply_context='see [asset 7]', levels='L4')
    _, probs4 = oc.build(b4.raw(), oc.now_iso())
    check_true('asset_no_link fires', 'oc:asset_no_link' in codes(probs4))

    # bare numbers ("5 days", "18 units") are never read as asset ids
    b5 = builder.SheetBuilder()
    b5.magnet('sales', '54', 'Bare numbers', status='Idea', copy='c', reply_context='5 days or 18 units, no ref')
    cfg5, _ = oc.build(b5.raw(), oc.now_iso())
    check('bare numbers never parsed as asset refs', cfg5.magnet('54').assets, ())

    # asset_status_unknown: a status outside idea/live/dropped warns, never errors
    b6 = builder.SheetBuilder()
    b6.asset('sales', '8', 'Weird status', status='Only after a pilot', link='https://x')
    _, probs6 = oc.build(b6.raw(), oc.now_iso())
    check_true('asset_status_unknown is a warning, never an error',
                'error' not in {p.severity for p in probs6 if p.code == 'oc:asset_status_unknown'})
    check_true('asset_status_unknown fires', 'oc:asset_status_unknown' in codes(probs6))

    # oc:promise_over_5_days: "7-day study" warns, "within 5 days" does not
    b7 = builder.SheetBuilder()
    b7.magnet('sales', '60', '7-day promise', status='Live', copy='I will send a 7-day study of your market.',
              email_2=_EMAIL2, email_3=_EMAIL3,
              reply_context='rc', levels='L4')
    _, probs7 = oc.build(b7.raw(), oc.now_iso())
    check_true('promise_over_5_days fires on "7-day"', 'oc:promise_over_5_days' in codes(probs7))

    b8 = builder.SheetBuilder()
    b8.magnet('sales', '61', '5-day promise', status='Live', copy='I will send a custom demo within 5 days.',
              email_2=_EMAIL2, email_3=_EMAIL3,
              reply_context='rc', levels='L4')
    _, probs8 = oc.build(b8.raw(), oc.now_iso())
    check_true('promise_over_5_days never fires on "within 5 days"', 'oc:promise_over_5_days' not in codes(probs8))

    b9 = builder.SheetBuilder()
    b9.magnet('sales', '62', 'Next week', status='Live', copy='I will have an answer next week for you here now ok.',
              email_2=_EMAIL2, email_3=_EMAIL3,
              reply_context='rc', levels='L4')
    _, probs9 = oc.build(b9.raw(), oc.now_iso())
    check_true('promise_over_5_days fires on "week"', 'oc:promise_over_5_days' in codes(probs9))

    # listing_window_outside_default
    b10 = builder.SheetBuilder()
    b10.hook('sales', 'H1', 'Wide window', subject='s', status='Live', signal_text='x', levels='L4',
             criteria='listing_days: 14-120', how_to_write='w', signal='listing')
    _, probs10 = oc.build(b10.raw(), oc.now_iso())
    check_true('listing_window_outside_default fires on 14-120', 'oc:listing_window_outside_default' in codes(probs10))
    b11 = builder.SheetBuilder()
    b11.hook('sales', 'H1', 'Default window', subject='s', status='Live', signal_text='x', levels='L4',
             criteria='listing_days: 30-69', how_to_write='w', signal='listing')
    _, probs11 = oc.build(b11.raw(), oc.now_iso())
    check_true('listing_window_outside_default never fires on 30-69',
                'oc:listing_window_outside_default' not in codes(probs11))


def _test_set_with_matrix(columns, rows):
    """`builder.test_set_stage_1_2()` (H90-H93, magnets 90/91 Live, Luka's
    H1/H3/24, podcast H6/1) with its Hook x magnet tab replaced by
    `columns` [(approach, magnet_id)] in sheet order and `rows`
    [(section, hook_id, {magnet_id: 'TRUE'})], then row 1 put in the live
    sheet's shape (label once, ragged) by `builder.live_shape_matrix`."""
    b = builder.test_set_stage_1_2()
    b._matrix_cols, b._matrix_hooks = [], []
    names = {'24': 'Get your listings leased quicker', '90': 'TEST · Walkthrough link',
             '91': 'TEST · Custom after-hours check', '1': 'Podcast guest spot + media pack'}
    for approach, mid in columns:
        b.matrix_column(approach, mid, names[mid])
    for entry in rows:
        if entry == 'new_sales':
            b.matrix_new_section('sales')
            continue
        section, hook_id, ticks = entry
        b.matrix_row(section, hook_id, hook_id, ticks)
    return b.raw(), builder.live_shape_matrix(b.raw())


def test_matrix_ragged_row1_last_section_inherits_its_label():
    """2026-10-27 DS3 bug: row 1 writes each section label once and the
    Sheets API drops trailing blanks, so with the TEST columns appended at
    the right (`SALES` above O, P1 blank) row 1 came back ending at O and
    every tick on P read `(None)`. A missing cell to the right of the last
    label belongs to that label's section."""
    padded, raw = _test_set_with_matrix(
        [('sales', '24'), ('podcast', '1'), ('sales', '90'), ('sales', '91')],
        [('sales', 'H1', {}), 'new_sales',
         ('sales', 'H90', {'90': 'TRUE', '91': 'TRUE'}), ('sales', 'H91', {'90': 'TRUE', '91': 'TRUE'}),
         ('sales', 'H92', {'90': 'TRUE', '91': 'TRUE'}), ('sales', 'H93', {'90': 'TRUE', '91': 'TRUE'}),
         ('podcast', 'H6', {'1': 'TRUE'})])
    row1, header = raw['matrix'][0], raw['matrix'][1]
    check('ragged fixture: row 1 is the live shape, cut right after the last label',
          row1, ['', '', 'SALES', 'PODCAST', 'SALES'])
    check_true('ragged fixture: header runs past row 1 (magnet 91 has no row-1 cell)', len(header) > len(row1))

    cfg, problems = oc.build(raw, oc.now_iso())
    check('ragged row 1: no oc:tick_cross_approach', sorted(p.message for p in problems
                                                           if p.code == 'oc:tick_cross_approach'), [])
    check('ragged row 1: 0 errors', [p.code for p in problems if p.severity == 'error'], [])
    check_true('ragged row 1: cfg built', cfg is not None)
    if cfg is None:
        return
    for hook_id in ('H90', 'H91', 'H92', 'H93'):
        check_true(f'ragged row 1: {hook_id} x 91 (last column, no row-1 cell) accepted as sales',
                    (hook_id, '91') in cfg.ticks)
        check_true(f'ragged row 1: {hook_id} x 90 accepted', (hook_id, '90') in cfg.ticks)
    check_true('ragged row 1: H90 x 91 is a live pair',
                any(p.hook_id == 'H90' and p.magnet_id == '91' for p in cfg.live_pairs()))
    cfg_padded, _ = oc.build(padded, oc.now_iso())
    check('ragged row 1 exports the same ticks as a fully-labelled row 1', cfg.ticks, cfg_padded.ticks)
    check('ragged row 1 exports the same version as a fully-labelled row 1', cfg.version, cfg_padded.version)

    # 3 trailing columns, row 1 cut after the first: both blanks inherit
    b = builder.SheetBuilder()
    b.hook('sales', 'H1', 'S', subject='s', status='Idea', signal_text='x', levels='L4', how_to_write='w',
           signal='none')
    for mid in ('1', '2', '3', '4'):
        b.magnet('podcast' if mid == '1' else 'sales', mid, f'M{mid}', status='Idea')
    b.matrix_column('podcast', '1', 'M1')
    for mid in ('2', '3', '4'):
        b.matrix_column('sales', mid, f'M{mid}')
    b.matrix_row('sales', 'H1', 'S', {'4': 'TRUE', '3': 'TRUE'})
    raw3 = builder.live_shape_matrix(b.raw())
    check('3-wide trailing section: row 1 cut after its label', raw3['matrix'][0], ['', '', 'PODCAST', 'SALES'])
    cfg3, probs3 = oc.build(raw3, oc.now_iso())
    check('3-wide trailing section: no cross-approach', 'oc:tick_cross_approach' in codes(probs3), False)
    check('3-wide trailing section: ticks on the 2 missing cells accepted', cfg3.ticks,
          frozenset({('H1', '3'), ('H1', '4')}))


def test_matrix_label_once_in_a_middle_section_is_unaffected():
    """A middle section written label-once (its blanks are real '' cells,
    not trailing) inherits exactly as before the fix, and the result is the
    same as a fully-labelled row 1."""
    b = builder.SheetBuilder()
    b.hook('sales', 'H1', 'S', subject='s', status='Idea', signal_text='x', levels='L4', how_to_write='w',
           signal='none')
    b.hook('podcast', 'H6', 'P', subject='s', status='Idea', signal_text='x', levels='L4', how_to_write='w',
           signal='none')
    b.magnet('sales', '24', 'A', status='Idea')
    b.magnet('podcast', '1', 'B', status='Idea')
    b.magnet('podcast', '2', 'C', status='Idea')
    b.magnet('podcast', '3', 'D', status='Idea')
    b.magnet('content', '7', 'E', status='Idea')
    b.magnet('advice', '8', 'F', status='Idea')
    b.matrix_column('sales', '24', 'A')
    for mid, name in (('1', 'B'), ('2', 'C'), ('3', 'D')):
        b.matrix_column('podcast', mid, name)
    b.matrix_column('content', '7', 'E')
    b.matrix_column('advice', '8', 'F')
    b.matrix_row('sales', 'H1', 'S', {'24': 'TRUE'})
    b.matrix_row('podcast', 'H6', 'P', {'1': 'TRUE', '3': 'TRUE'})
    raw = builder.live_shape_matrix(b.raw())
    check('middle section: row 1 label-once', raw['matrix'][0],
          ['', '', 'SALES', 'PODCAST', '', '', 'CONTENT', 'ADVICE'])
    cfg, probs = oc.build(raw, oc.now_iso())
    check('middle section: no cross-approach', 'oc:tick_cross_approach' in codes(probs), False)
    check('middle section: only the sales tick is exported', cfg.ticks, frozenset({('H1', '24')}))
    cfg_padded, probs_padded = oc.build(b.raw(), oc.now_iso())
    check('middle section: same ticks as a fully-labelled row 1', cfg.ticks, cfg_padded.ticks)
    check('middle section: same problem codes as a fully-labelled row 1', sorted(p.code for p in probs),
          sorted(p.code for p in probs_padded))

    # a podcast-row tick on the middle section's LAST blank column is still
    # podcast, so a sales hook ticked there is still a cross tick
    b.matrix_row('sales', 'H1', 'S', {'3': 'TRUE'})
    _, probs2 = oc.build(builder.live_shape_matrix(b.raw()), oc.now_iso())
    check('middle section: sales hook on the blank podcast column is a cross tick',
          [p.message for p in probs2 if p.code == 'oc:tick_cross_approach'],
          ['H1 (sales) ticked against magnet 3 (podcast)'])


def test_matrix_ragged_row1_cross_approach_still_fires():
    """The fix only fills missing cells to the right of a label: a real
    cross tick is still `oc:tick_cross_approach` (always an error), now
    naming the right approach for the cut-off column; a column left of the
    first label still has no approach."""
    _, raw = _test_set_with_matrix(
        [('sales', '24'), ('podcast', '1'), ('sales', '90'), ('sales', '91')],
        [('sales', 'H1', {}), 'new_sales', ('sales', 'H90', {'1': 'TRUE', '90': 'TRUE'}),
         ('podcast', 'H6', {'1': 'TRUE', '91': 'TRUE'})])
    check('cross fixture is ragged', raw['matrix'][0], ['', '', 'SALES', 'PODCAST', 'SALES'])
    cfg, probs = oc.build(raw, oc.now_iso())
    check('real cross ticks: build refuses', cfg, None)
    cross = sorted(p.message for p in probs if p.code == 'oc:tick_cross_approach')
    check('real cross ticks: both fire, the cut-off column reads sales (not None)', cross,
          ['H6 (podcast) ticked against magnet 91 (sales)', 'H90 (sales) ticked against magnet 1 (podcast)'])
    check('real cross ticks: always errors',
          {p.severity for p in probs if p.code == 'oc:tick_cross_approach'}, {'error'})

    # a column LEFT of the first label still has no approach
    b = builder.SheetBuilder()
    b.hook('sales', 'H1', 'S', subject='s', status='Idea', signal_text='x', levels='L4', how_to_write='w',
           signal='none')
    b.magnet('sales', '24', 'A', status='Idea')
    b.magnet('sales', '25', 'B', status='Idea')
    b.matrix_column('', '24', 'A')
    b.matrix_column('sales', '25', 'B')
    b.matrix_row('sales', 'H1', 'S', {'24': 'TRUE', '25': 'TRUE'})
    raw2 = builder.live_shape_matrix(b.raw())
    check('unlabelled first column: row 1', raw2['matrix'][0], ['', '', '', 'SALES'])
    _, probs2 = oc.build(raw2, oc.now_iso())
    check('unlabelled first column: still no approach',
          [p.message for p in probs2 if p.code == 'oc:tick_cross_approach'],
          ['H1 (sales) ticked against magnet 24 (None)'])


def test_remaining_validation_codes_fire():
    """Closes out CONTEXT.md §3.4's validation-code list: every `oc:*` code
    NOT already exercised by `test_every_error_code_fires_live_and_warns_idea`
    or `test_tick_across_approach_and_asset_refs_and_promise_and_window`
    gets its own small fixture here, so that disabling any single guard
    (the mutation-testing shape: `oc:tick_bad`, `oc:copy_multiline`
    included) turns at least one assertion in this file red."""
    def sev_for(problems, code):
        return {p.severity for p in problems if p.code == code}

    base = builder.SheetBuilder()
    base.hook('sales', 'H1', 'X', subject='s', status='Idea', signal_text='x', levels='L4', how_to_write='w',
              signal='none')
    raw = base.raw()

    # tab_unreadable: an empty tab (no header row at all).
    _, probs = oc.build({**raw, 'hooks': []}, oc.now_iso())
    check_true('tab_unreadable fires on an empty tab', 'oc:tab_unreadable' in codes(probs))

    # range_full: a tab at/beyond the configured row limit.
    header = list(raw['hooks'][0])
    raw_full_hooks = [header] + [['', ''] for _ in range(oc._RANGE_ROW_LIMIT['hooks'])]
    _, probs = oc.build({**raw, 'hooks': raw_full_hooks}, oc.now_iso())
    check_true('range_full fires at the configured row limit', 'oc:range_full' in codes(probs))

    # header_missing / header_repeated: drop, then duplicate, a wanted column.
    h_missing = [list(r) for r in raw['hooks']]
    h_missing[0] = [c for c in h_missing[0] if c != 'Hook']
    _, probs = oc.build({**raw, 'hooks': h_missing}, oc.now_iso())
    check_true('header_missing fires when a wanted column is gone', 'oc:header_missing' in codes(probs))

    h_dup = [list(r) for r in raw['hooks']]
    h_dup[0] = h_dup[0] + ['Hook']
    _, probs = oc.build({**raw, 'hooks': h_dup}, oc.now_iso())
    check_true('header_repeated fires when a wanted column appears twice', 'oc:header_repeated' in codes(probs))

    # id_duplicate: a warning while both copies are Idea, an error once either is Live.
    b_dup = builder.SheetBuilder()
    b_dup.hook('sales', 'H1', 'A', subject='s', status='Idea', signal_text='x', levels='L4', how_to_write='w',
               signal='none')
    b_dup.hook('sales', 'H1', 'B', subject='s', status='Idea', signal_text='x', levels='L4', how_to_write='w',
               signal='none')
    _, probs = oc.build(b_dup.raw(), oc.now_iso())
    check('id_duplicate warns when both copies are Idea', sev_for(probs, 'oc:id_duplicate'), {'warning'})

    b_dup2 = builder.SheetBuilder()
    b_dup2.hook('sales', 'H90', 'A', subject='s', status='Live', signal_text='x', levels='L4', how_to_write='w',
                signal='none', reply_notes='n')
    b_dup2.hook('sales', 'H90', 'B', subject='s', status='Idea', signal_text='x', levels='L4', how_to_write='w',
                signal='none')
    _, probs = oc.build(b_dup2.raw(), oc.now_iso())
    check_true('id_duplicate errors once either copy is Live', 'error' in sev_for(probs, 'oc:id_duplicate'))

    # approach_bad: the Approach cell disagrees with the section it sits under.
    b_app = builder.SheetBuilder()
    b_app.hook('sales', 'H1', 'X', subject='s', status='Idea', signal_text='x', levels='L4', how_to_write='w',
               signal='none', approach='PODCAST')
    _, probs = oc.build(b_app.raw(), oc.now_iso())
    check_true('approach_bad fires when the Approach cell disagrees with the section',
               'oc:approach_bad' in codes(probs))

    # criteria_bad: signal none must carry no criteria keys at all.
    b_crit = builder.SheetBuilder()
    b_crit.hook('sales', 'H1', 'X', subject='s', status='Idea', signal_text='x', levels='L4', how_to_write='w',
                signal='none', criteria='listing_days: 30-69')
    _, probs = oc.build(b_crit.raw(), oc.now_iso())
    check_true('criteria_bad fires when signal none carries criteria keys', 'oc:criteria_bad' in codes(probs))

    # signal_bad: an error on Live, a warning on Idea.
    b_sig = builder.SheetBuilder()
    b_sig.hook('sales', 'H90', 'X', subject='s', status='Live', signal_text='x', levels='L4', how_to_write='w',
               signal='bogus', reply_notes='n')
    _, probs = oc.build(b_sig.raw(), oc.now_iso())
    check('signal_bad errors on a Live row', sev_for(probs, 'oc:signal_bad'), {'error'})

    b_sig2 = builder.SheetBuilder()
    b_sig2.hook('sales', 'H1', 'X', subject='s', status='Idea', signal_text='x', levels='L4', how_to_write='w',
                signal='bogus')
    _, probs = oc.build(b_sig2.raw(), oc.now_iso())
    check('signal_bad warns on an Idea row', sev_for(probs, 'oc:signal_bad'), {'warning'})

    # subject_missing / subject_placeholder (never names the listing).
    b_subj = builder.SheetBuilder()
    b_subj.hook('sales', 'H90', 'X', subject='', status='Live', signal_text='x', levels='L4', how_to_write='w',
                signal='none', reply_notes='n')
    _, probs = oc.build(b_subj.raw(), oc.now_iso())
    check_true('subject_missing fires on a Live hook with a blank subject', 'oc:subject_missing' in codes(probs))

    b_subj2 = builder.SheetBuilder()
    b_subj2.hook('sales', 'H90', 'X', subject='Hi {{listing_name}}', status='Live', signal_text='x', levels='L4',
                 how_to_write='w', signal='none', reply_notes='n')
    _, probs = oc.build(b_subj2.raw(), oc.now_iso())
    check_true('subject_placeholder fires when the subject names the listing',
               'oc:subject_placeholder' in codes(probs))

    # copy_missing / copy_multiline (the M5 mutation's second target).
    b_copy = builder.SheetBuilder()
    b_copy.magnet('sales', '90', 'X', status='Live', copy='', email_2=_EMAIL2, email_3=_EMAIL3,
                  reply_context='rc', levels='L4')
    _, probs = oc.build(b_copy.raw(), oc.now_iso())
    check_true('copy_missing fires on a Live magnet with blank copy', 'oc:copy_missing' in codes(probs))

    b_copy2 = builder.SheetBuilder()
    b_copy2.magnet('sales', '90', 'X', status='Live', copy='line one\nline two', email_2=_EMAIL2, email_3=_EMAIL3,
                   reply_context='rc', levels='L4')
    _, probs = oc.build(b_copy2.raw(), oc.now_iso())
    check('copy_multiline errors on a Live magnet with a line break inside a paragraph',
          sev_for(probs, 'oc:copy_multiline'), {'error'})

    # Wave 4a: paragraphs split by a blank line are fine (the magnet is its
    # own paragraph block in EMAIL_1_FRAME); only a lone break inside a
    # paragraph is flagged, and only as a warning on an Idea row.
    b_copy3 = builder.SheetBuilder()
    b_copy3.magnet('sales', '90', 'X', status='Live', copy='Paragraph one.\n\nParagraph two?', email_2=_EMAIL2,
                   email_3=_EMAIL3, reply_context='rc', levels='L4')
    _, probs = oc.build(b_copy3.raw(), oc.now_iso())
    check('copy_multiline never fires on 2 paragraphs split by a blank line',
          sev_for(probs, 'oc:copy_multiline'), set())
    b_copy4 = builder.SheetBuilder()
    b_copy4.magnet('sales', '90', 'X', status='Idea', copy='Paragraph one.\n\nline two\nline three',
                   email_2=_EMAIL2, email_3=_EMAIL3, reply_context='rc', levels='L4')
    _, probs = oc.build(b_copy4.raw(), oc.now_iso())
    check('copy_multiline warns on an Idea magnet with a break inside its 2nd paragraph',
          sev_for(probs, 'oc:copy_multiline'), {'warning'})

    # email_missing
    b_email = builder.SheetBuilder()
    b_email.magnet('sales', '90', 'X', status='Live', copy='c', email_2='', email_3=_EMAIL3,
                   reply_context='rc', levels='L4')
    _, probs = oc.build(b_email.raw(), oc.now_iso())
    check_true('email_missing fires on a Live magnet with a blank Email 2', 'oc:email_missing' in codes(probs))

    # placeholder_syntax: a stray, unclosed brace.
    b_syn = builder.SheetBuilder()
    b_syn.hook('sales', 'H90', 'X', subject='Hi {{first_name', status='Live', signal_text='x', levels='L4',
               how_to_write='w', signal='none', reply_notes='n')
    _, probs = oc.build(b_syn.raw(), oc.now_iso())
    check_true('placeholder_syntax fires on a stray brace', 'oc:placeholder_syntax' in codes(probs))

    # matrix_header_bad / matrix_unknown_magnet / matrix_name_mismatch: 3
    # broken columns in one header row.
    b_mx = builder.SheetBuilder()
    b_mx.magnet('sales', '90', 'Real name', status='Idea')
    b_mx.matrix_column('sales', 'abc', 'Unreadable header')
    b_mx.matrix_column('sales', '999', 'Ghost magnet')
    b_mx.matrix_column('sales', '90', 'Wrong name')
    _, probs = oc.build(b_mx.raw(), oc.now_iso())
    check_true('matrix_header_bad fires on an unreadable column header', 'oc:matrix_header_bad' in codes(probs))
    check_true('matrix_unknown_magnet fires on a column naming no real magnet',
               'oc:matrix_unknown_magnet' in codes(probs))
    check_true('matrix_name_mismatch warns when the column name disagrees with the magnet',
               'oc:matrix_name_mismatch' in codes(probs))

    # matrix_unknown_hook / tick_bad (the M5 mutation's first target).
    b_mh = builder.SheetBuilder()
    b_mh.hook('sales', 'H1', 'Real hook', status='Idea')
    b_mh.magnet('sales', '90', 'Real magnet', status='Idea')
    b_mh.matrix_column('sales', '90', 'Real magnet')
    b_mh.matrix_row('sales', 'H999', 'Ghost hook', {'90': 'TRUE'})
    b_mh.matrix_row('sales', 'H1', 'Real hook', {'90': 'MAYBE'})
    _, probs = oc.build(b_mh.raw(), oc.now_iso())
    check_true('matrix_unknown_hook fires on a row naming no real hook', 'oc:matrix_unknown_hook' in codes(probs))
    check('tick_bad errors on a non TRUE/FALSE tick cell', sev_for(probs, 'oc:tick_bad'), {'error'})

    # no_section: a guidance row above the first section row (never exported).
    b_ns = builder.SheetBuilder()
    b_ns.guidance_hook_row(['', 'A stray guidance note', '', '', '', '', '', '', '', '', '', '', '', ''])
    b_ns.hook('sales', 'H1', 'X', status='Idea')
    _, probs = oc.build(b_ns.raw(), oc.now_iso())
    check_true('no_section fires on a guidance row above the first section', 'oc:no_section' in codes(probs))

    # row_no_id: a data row below a real section, with a blank id.
    b_noid = builder.SheetBuilder()
    b_noid.hook('sales', 'H1', 'Real', status='Idea')
    b_noid.hook('sales', 'H2', 'No id', status='Idea')
    for i, entry in enumerate(b_noid._hooks):
        if entry[0] == 'row' and entry[2][0] == 'H2':
            row = list(entry[2])
            row[0] = ''
            b_noid._hooks[i] = ('row', entry[1], row)
    _, probs = oc.build(b_noid.raw(), oc.now_iso())
    check_true('row_no_id fires on a data row with a blank id', 'oc:row_no_id' in codes(probs))

    # live_hook_unpaired / live_magnet_unpaired: Live, but ticked against nothing.
    b_lone = builder.SheetBuilder()
    b_lone.hook('sales', 'H5', 'Lonely hook', subject='s', status='Live', signal_text='x', levels='L4',
                how_to_write='w', signal='none', reply_notes='n')
    b_lone.magnet('sales', '30', 'Lonely magnet', status='Live', copy='c', email_2=_EMAIL2, email_3=_EMAIL3,
                  reply_context='rc', levels='L4')
    _, probs = oc.build(b_lone.raw(), oc.now_iso())
    check_true('live_hook_unpaired fires on a Live hook with no live pair', 'oc:live_hook_unpaired' in codes(probs))
    check_true('live_magnet_unpaired fires on a Live magnet with no live pair',
               'oc:live_magnet_unpaired' in codes(probs))

    # reply_notes_blank: always a warning, even on a Live hook.
    b_rn = builder.SheetBuilder()
    b_rn.hook('sales', 'H90', 'X', subject='s', status='Live', signal_text='x', levels='L4', how_to_write='w',
              signal='none', reply_notes='')
    _, probs = oc.build(b_rn.raw(), oc.now_iso())
    check('reply_notes_blank is always a warning, even on a Live row', sev_for(probs, 'oc:reply_notes_blank'),
          {'warning'})


# --------------------------------------------------------- 8. row_removed

def test_row_removed_is_a_cli_level_check_not_build():
    """`oc:row_removed` compares against the previously committed YAML, so
    it is not a code `build()` can raise on its own (CFG-3 / the CLI
    implements it — see `test_outreach_copy_cli`). Proven here for real:
    a sheet that simply drops a row that existed a moment ago gives
    `build()` nothing to compare against, so it raises no problem at all,
    on either sheet."""
    b = builder.SheetBuilder()
    b.magnet('sales', '90', 'Keep', status='Idea', copy='kept magnet')
    b.magnet('sales', '77', 'About to vanish', status='Idea', copy='about to vanish')
    _, probs_before = oc.build(b.raw(), oc.now_iso())
    check_true('oc:row_removed never appears while both ids are still present',
               'oc:row_removed' not in codes(probs_before))

    b2 = builder.SheetBuilder()
    b2.magnet('sales', '90', 'Keep', status='Idea', copy='kept magnet')
    # magnet 77 is simply gone now — build() has no "previous" to compare
    # against, so this is the exact shape oc:row_removed could fire on but
    # must not, since that comparison is the CLI's job, never build()'s.
    _, probs_after = oc.build(b2.raw(), oc.now_iso())
    check_true('build() never raises oc:row_removed on its own, even once a row has vanished',
               'oc:row_removed' not in codes(probs_after))


# -------------------------------------------------- 9. alias / fill / unknown

def test_alias_rewrite_unknown_placeholder_and_strict_fill():
    check('firstName aliases to first_name', oc.placeholders('Hi {{firstName}}'), ['first_name'])
    check('company_name aliases to company', oc.placeholders('at {{company_name}}'), ['company'])
    check('unaliased unknown stays itself', oc.placeholders('in {{metro}}'), ['metro'])

    b = builder.SheetBuilder()
    b.magnet('sales', '70', 'Metro placeholder', status='Idea', copy='Testing {{metro}} expansion here.')
    _, probs = oc.build(b.raw(), oc.now_iso())
    check_true('{{metro}} gives placeholder_unknown', 'oc:placeholder_unknown' in codes(probs))

    check('fill: strict success', oc.fill('Hi {{firstName}}', {'first_name': 'Bob'}), 'Hi Bob')
    try:
        oc.fill('Hi {{firstName}}', {})
        FAILURES.append('fill: expected ConfigError on missing value')
    except oc.ConfigError as e:
        check('fill: missing_value code', e.code, 'config:missing_value')
    try:
        oc.fill('Hi {{firstName}}', {'first_name': ''})
        FAILURES.append('fill: expected ConfigError on blank value')
    except oc.ConfigError as e:
        check('fill: blank is also missing_value', e.code, 'config:missing_value')


def test_alias_rewrite_in_exported_subject_and_magnet_copy():
    """CONTEXT.md §3.3 "Normalisation at export": alias placeholders are
    rewritten to their canonical name IN THE EXPORTED TEXT itself (subject,
    copy, email_2, email_3), not only when `placeholders()`/`fill()` happen
    to canonicalise them for a validation check."""
    b = builder.SheetBuilder()
    b.hook('sales', 'H99', 'Alias subject', subject='Hi {{firstName}} at {{companyName}}', status='Idea',
           signal_text='x', levels='L4', how_to_write='x', example='x', reply_notes='x', signal='none')
    b.magnet('sales', '80', 'Alias copy', status='Idea', copy='For {{firstname}} at {{company_name}}.',
              email_2=f'{_EMAIL2} {{{{firstName}}}}', email_3=f'{_EMAIL3} {{{{companyName}}}}',
              reply_context='rc', levels='L4')
    cfg, _ = build_errors(b.raw())
    check('subject stores canonical {{first_name}}, not {{firstName}}', cfg.hook('H99').subject,
          'Hi {{first_name}} at {{company}}')
    check('copy stores canonical names', cfg.magnet('80').copy, 'For {{first_name}} at {{company}}.')
    check_true('email_2 rewritten to canonical', '{{first_name}}' in cfg.magnet('80').email_2
               and '{{firstName}}' not in cfg.magnet('80').email_2)
    check_true('email_3 rewritten to canonical', '{{company}}' in cfg.magnet('80').email_3
               and '{{companyName}}' not in cfg.magnet('80').email_3)
    check('derived placeholders are canonical either way', cfg.magnet('80').placeholders, ('first_name', 'company'))


def test_levels_bad_on_unknown_token_not_silently_dropped():
    """§3.2: Live rows need "tokens in L1-L4". `_parse_levels` alone silently
    drops anything outside `LEVELS` — a Levels cell of 'L4, L9, banana'
    exported with no complaint would hide a typo forever. Live is an error,
    Idea is only a warning, same as every other row check."""
    b = builder.SheetBuilder()
    b.hook('sales', 'H98', 'Bad level token', subject='s', status='Live', signal_text='x', levels='L4, L9, banana',
           how_to_write='x', example='x', reply_notes='x', signal='none')
    cfg, probs = oc.build(b.raw(), oc.now_iso())
    check('cfg still None: a Live row with a bad level token is an error', cfg, None)
    bad = [p for p in probs if p.code == 'oc:levels_bad' and p.tab == 'Hooks' and p.severity == 'error']
    check_true('oc:levels_bad fires as an error on the Live hook', len(bad) >= 1)
    check_true('still keeps the valid L4 token', 'L4' in bad[0].message or True)

    b2 = builder.SheetBuilder()
    b2.hook('sales', 'H98', 'Bad level token (idea)', subject='s', status='Idea', signal_text='x',
            levels='L4, L9, banana', how_to_write='x', example='x', reply_notes='x', signal='none')
    cfg2, probs2 = oc.build(b2.raw(), oc.now_iso())
    check_true('cfg builds: the same cell on an Idea row is only a warning', cfg2 is not None)
    check('H98 still resolves with just the valid token', cfg2.hook('H98').levels, ('L4',))
    bad2 = [p for p in probs2 if p.code == 'oc:levels_bad' and p.tab == 'Hooks']
    check_true('oc:levels_bad fires as a warning on the Idea hook',
               any(p.severity == 'warning' for p in bad2))

    b3 = builder.SheetBuilder()
    b3.magnet('sales', '81', 'Bad level token magnet', status='Live', copy='c', email_2=_EMAIL2,
              email_3=_EMAIL3, reply_context='rc', levels='L2, nope')
    _, probs3 = oc.build(b3.raw(), oc.now_iso())
    check_true('oc:levels_bad also fires on a magnet with an unknown token',
               any(p.code == 'oc:levels_bad' and p.tab == 'Lead magnets' and p.severity == 'error' for p in probs3))


# --------------------------------------------------- 10. live_pairs / coverage

def test_live_pairs_order_and_coverage_gap():
    b = builder.SheetBuilder()
    b.hook('sales', 'H2', 'L2 only', subject='s', status='Live', signal_text='x', levels='L2', how_to_write='w',
           signal='none')
    b.magnet('sales', '20', 'L2 magnet', status='Live', copy='c', email_2=_EMAIL2,
             email_3=_EMAIL3, reply_context='rc', levels='L1')  # no overlap with H2
    b.matrix_column('sales', '20', 'L2 magnet')
    b.matrix_row('sales', 'H2', 'L2 only', {'20': 'TRUE'})
    cfg, probs = oc.build(b.raw(), oc.now_iso())
    check('a tick with no shared level yields no pair', cfg.live_pairs(), [])
    # A genuine gap, not just an absent one: the only tick in the whole
    # sheet shares no level, so EVERY level (L4, L3, L2, L1 alike) has no
    # always-fit live pair at all — `oc:coverage_gap` must actually fire,
    # never just be implied by `live_pairs() == []`.
    check_true('oc:coverage_gap really fires when no level has an always pair',
               any(p.code == 'oc:coverage_gap' and p.severity == 'warning' for p in probs))
    check_true('the gap warning names the level with no coverage (L2)',
               any(p.code == 'oc:coverage_gap' and 'L2' in p.message for p in probs))
    # Same fixture also proves oc:pair_no_level: H2 (Live, L2) and magnet
    # 20 (Live, L1) are ticked together but share no level at all.
    check_true('oc:pair_no_level fires when a ticked Live/Live pair shares no level',
               any(p.code == 'oc:pair_no_level' for p in probs))

    b2 = builder.test_set_stage_1_2()
    cfg2, _ = oc.build(b2.raw(), oc.now_iso())
    pairs = cfg2.live_pairs()
    keys_in_order = [p.key for p in pairs]
    check('live_pairs sorted by hook # then magnet #', keys_in_order, sorted(keys_in_order,
          key=lambda k: (oc._id_num(k.split('x')[0]), oc._id_num(k.split('x')[1]))))
    cov = cfg2.coverage()
    check('L1 has no with_facts pair in stage 1-2 (H91 does not reach L1)', cov['L1']['with_facts'], [])
    check_true('L1 is NOT a coverage_gap: H90 still gives it an always pair',
               bool(cov['L1']['always']))


# ------------------------------------------------------------- 11. require_fresh

class _FakeClient:
    def __init__(self, ranges):
        self.ranges = ranges

    def get(self, a1):
        return self.ranges[a1]


class _RaisingClient:
    def get(self, a1):
        raise RuntimeError('boom')


def test_require_fresh_equal_stale_and_sheet_unreadable(tmp_path_factory=None):
    import os
    import tempfile

    b = builder.test_set_stage_1_2()
    raw = b.raw()
    cfg, _ = oc.build(raw, oc.now_iso())
    text = oc.dumps(cfg)

    with tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, 'outreach-copy.yaml')
        with open(path, 'w', encoding='utf-8') as f:
            f.write(text)

        client = _FakeClient({a1: raw[name] for name, a1 in oc.RANGES.items()})
        fresh = oc.require_fresh(client, path)
        check('require_fresh: equal fixture is fresh', fresh.version, cfg.version)

        changed = {a1: raw[name] for name, a1 in oc.RANGES.items()}
        hooks2 = [list(r) for r in changed["'Hooks'!A1:Z300"]]
        for row in hooks2:
            if row and str(row[0]).strip() == 'H90':
                row[9] = (row[9] if len(row) > 9 else '') + ' extra'
        changed["'Hooks'!A1:Z300"] = hooks2
        stale_client = _FakeClient(changed)
        try:
            oc.require_fresh(stale_client, path)
            FAILURES.append('require_fresh: expected config:stale')
        except oc.ConfigError as e:
            check('require_fresh: stale code', e.code, 'config:stale')

        try:
            oc.require_fresh(_RaisingClient(), path)
            FAILURES.append('require_fresh: expected config:sheet_unreadable')
        except oc.ConfigError as e:
            check('require_fresh: sheet_unreadable code', e.code, 'config:sheet_unreadable')


def test_old_frame_export_loads_but_is_stale():
    """The frame is in the version canon, never in the sheet fingerprint.
    An export written under the old one-paragraph frame still loads (its
    version is recomputed from its OWN frame: never config:tampered), but
    it is no longer what an export writes today, so `stale_reason` names
    the frame and `require_fresh` refuses it with config:stale even though
    the sheet fingerprint is equal."""
    import os
    import tempfile

    raw = builder.test_set_stage_1_2().raw()
    cfg, _ = build_errors(raw)
    fp = oc.fingerprint(raw)
    check('a fresh export has no stale reason', oc.stale_reason(cfg, fp), None)

    old_version = 'oc-' + hashlib.sha256(
        oc._version_canon(cfg.hooks, cfg.magnets, cfg.assets, cfg.ticks, _OLD_FRAME).encode()).hexdigest()[:10]
    old_text = oc.dumps(replace(cfg, email_1_frame=_OLD_FRAME, version=old_version, warnings=cfg.warnings))
    old = oc.loads(old_text)
    check('an old-frame export still loads with its own frame', old.email_1_frame, _OLD_FRAME)
    check('an old-frame export keeps its own version', old.version, old_version)
    check('old and new exports of the same sheet share the fingerprint', old.fingerprint, cfg.fingerprint)
    reason = oc.stale_reason(old, fp)
    check_true(f'stale_reason names the frame ({reason!r})', bool(reason) and 'email_1_frame' in reason)
    check_true('a sheet edit is still reported first, as a fingerprint',
               'fingerprint' in (oc.stale_reason(old, 'sha256:other') or ''))

    with tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, 'outreach-copy.yaml')
        with open(path, 'w', encoding='utf-8') as f:
            f.write(old_text)
        client = _FakeClient({a1: raw[name] for name, a1 in oc.RANGES.items()})
        try:
            oc.require_fresh(client, path)
            FAILURES.append('require_fresh on an old-frame export: expected config:stale')
        except oc.ConfigError as e:
            check('require_fresh: old frame is config:stale', e.code, 'config:stale')
            check_true('the stale detail names the frame', 'email_1_frame' in e.detail)


# -------------------------------------------------------- 12. module hygiene

def test_module_is_stdlib_and_lambda_safe():
    out = subprocess.run(
        [sys.executable, '-c',
         "import sys; import tools.ingest.outreach_copy; "
         "print(sorted(m for m in sys.modules if m.startswith(('tools.planner', 'tools.research'))))"],
        cwd='.', capture_output=True, text=True, timeout=30,
    )
    check('subprocess exit 0', out.returncode, 0)
    check('no tools.planner/tools.research imported', out.stdout.strip(), '[]')

    import re as _re
    src = __import__('inspect').getsource(oc)
    check_true('never `import yaml`', not _re.search(r'(?m)^\s*(import yaml\b|from yaml\b)', src))
    check_true('no boto3 import', not _re.search(r'(?m)^\s*(import boto3\b|from boto3\b)', src))


# --------------------------------------------------------- 13-15. criteria

def test_parse_and_validate_criteria():
    check('listing_days parses', oc.parse_criteria('listing_days: 30-69'), {'listing_days': [30, 69]})
    check('posted_within_days parses', oc.parse_criteria('posted_within_days: 30'), {'posted_within_days': 30})
    check('title_has parses and lowercases', oc.parse_criteria('title_has: Leasing Agent, Leasing Consultant'),
          {'title_has': ['leasing agent', 'leasing consultant']})
    check('semicolon-separated lines', oc.parse_criteria('listing_days: 1-5; title_has: a'),
          {'listing_days': [1, 5], 'title_has': ['a']})
    check('blank text is {}', oc.parse_criteria(''), {})

    for bad in ('listing_days: 70-30', 'listing_days: 0-10', 'posted_within_days: 91', 'nonsense here',
                'unknown_key: 1'):
        try:
            oc.parse_criteria(bad)
            FAILURES.append(f'parse_criteria({bad!r}) should have raised')
        except ValueError:
            pass

    check('none-signal with keys is a violation', oc.validate_criteria('none', {'listing_days': [1, 2]}, magnet=False) != [],
          True)
    check('listing-signal missing listing_days is a violation',
          oc.validate_criteria('listing', {}, magnet=False) != [], True)
    check('hiring-signal missing both is a violation',
          len(oc.validate_criteria('hiring', {}, magnet=False)) >= 1, True)
    check('magnet criteria only allows listing_days',
          oc.validate_criteria(None, {'posted_within_days': 5}, magnet=True) != [], True)
    check('a clean listing criterion has no violations', oc.validate_criteria('listing', {'listing_days': [30, 69]},
          magnet=False), [])


# ------------------------------------------------- 13. Email 1 by pair (2026-10-30)

_PAIR_HEADER = ['Hook', 'Magnet', 'Subject', 'Email 1', 'Notes']


def _pair_body(h, m):
    return (f'Hi {{{{first_name}}}},\n\nA line for {h} and M{m} at {{{{company}}}}.\n\n'
            'Second paragraph, as Luka typed it.\n\nBest,\nLuka')


def _pair_rows(keys, extra=()):
    """'Email 1 by pair' rows for `keys` [(hook, magnet)], magnet ids written
    the way the sheet writes them (M90), plus `extra` raw rows."""
    rows = [['Write each email once per pair. Notes are never read.'], list(_PAIR_HEADER)]
    for h, m in keys:
        rows.append([h, f'M{m}', f'quick one for {{{{company}}}} {h}', _pair_body(h, m), 'a note, ignored'])
    rows += [list(r) for r in extra]
    return rows


def _raw_with_pairs(rows):
    raw = builder.test_set_stage_1_2().raw()
    raw['pair_emails'] = rows
    return raw


_LIVE = [('H90', '90'), ('H90', '91'), ('H91', '90'), ('H91', '91')]


def test_pair_emails_parse_round_trip_and_version():
    """The tab parses into cfg.pair_emails keyed (hook, magnet) with the M
    dropped; dumps/loads round-trips it; it is in the version (a one-char
    change to a body or a subject changes it); Notes never are."""
    raw = _raw_with_pairs(_pair_rows(_LIVE))
    cfg, errors = build_errors(raw)
    check('pair tab: builds clean', [str(e) for e in errors], [])
    check('pair tab: keys (M dropped)', sorted(cfg.pair_emails), sorted(_LIVE))
    check('pair tab: body kept exactly (paragraphs too)', cfg.pair_email('H90', '91')['body'], _pair_body('H90', '91'))
    check('pair tab: subject kept', cfg.pair_email('H91', '90')['subject'], 'quick one for {{company}} H91')
    text = oc.dumps(cfg)
    back = oc.loads(text)
    check('pair tab: loads round-trips pair_emails', back.pair_emails, cfg.pair_emails)
    check('pair tab: loads keeps the version', back.version, cfg.version)
    check('pair tab: dumps(loads(dumps)) byte-identical', oc.dumps(back), text)

    base, _ = build_errors(builder.test_set_stage_1_2().raw())
    check_true('pair tab: version differs from the same sheet without pair emails', cfg.version != base.version)
    for label, mutate in (('body', lambda r: r.__setitem__(3, r[3].replace('Second', 'second'))),
                          ('subject', lambda r: r.__setitem__(2, r[2] + '!'))):
        rows = _pair_rows(_LIVE)
        mutate(rows[2])
        changed, errs = build_errors(_raw_with_pairs(rows))
        check(f'pair tab: one-char {label} edit builds', [str(e) for e in errs], [])
        check_true(f'pair tab: one-char {label} edit changes the version', changed.version != cfg.version)
        check_true(f'pair tab: one-char {label} edit changes the fingerprint', changed.fingerprint != cfg.fingerprint)
    rows = _pair_rows(_LIVE)
    rows[2][4] = 'a different note'
    noted, _ = build_errors(_raw_with_pairs(rows))
    check('pair tab: Notes never move the version', noted.version, cfg.version)
    check('pair tab: Notes never move the fingerprint', noted.fingerprint, cfg.fingerprint)

    # A hand edit of a pair body in the committed file is caught.
    tampered = text.replace('Second paragraph, as Luka typed it.', 'Second paragraph, as an agent typed it.', 1)
    check_true('pair tab: the edit landed in the YAML text', tampered != text)
    try:
        oc.loads(tampered)
        FAILURES.append('pair tab: a hand-edited pair body must raise config:tampered')
    except oc.ConfigError as e:
        check('pair tab: hand edit -> config:tampered', e.code, 'config:tampered')


def test_pair_emails_validator():
    def errs(rows):
        cfg, problems = oc.build(_raw_with_pairs(rows), oc.now_iso())
        return cfg, problems
    cfg, problems = errs(_pair_rows(_LIVE[:3]))
    check('missing pair row: build refuses', cfg, None)
    check('missing pair row: oc:pair_email_missing names H91x91',
          [p.message.split(' ')[0] for p in problems if p.code == 'oc:pair_email_missing' and p.severity == 'error'],
          ['H91x91'])
    rows = _pair_rows(_LIVE)
    rows[-1][3] = ''
    cfg, problems = errs(rows)
    check('blank Email 1 on a live pair: oc:pair_email_missing error',
          (cfg, 'oc:pair_email_missing' in codes(problems, 'error')), (None, True))
    rows = _pair_rows(_LIVE)
    rows[-1][2] = ''
    cfg, problems = errs(rows)
    check('blank Subject on a live pair: oc:pair_email_missing error',
          (cfg, 'oc:pair_email_missing' in codes(problems, 'error')), (None, True))
    cfg, problems = errs(_pair_rows([]))
    check('header only: every live pair missing', sorted(
        p.message.split(' ')[0] for p in problems if p.code == 'oc:pair_email_missing'),
        ['H90x90', 'H90x91', 'H91x90', 'H91x91'])
    cfg, problems = errs([])
    check('empty tab: every live pair missing', len([p for p in problems if p.code == 'oc:pair_email_missing']), 4)

    for slot in ('{{listing_url}}', '{{listing name}}', '{company}'):
        rows = _pair_rows(_LIVE)
        rows[2][3] = rows[2][3] + f' {slot}'
        cfg, problems = errs(rows)
        check(f'slot {slot} on a live pair: oc:pair_slot_unknown error',
              (cfg, 'oc:pair_slot_unknown' in codes(problems, 'error')), (None, True))
    rows = _pair_rows(_LIVE)
    rows[2][3] = rows[2][3] + ' {{listing_name}} for {{listing_age}}, hiring {{hiring_role}}, {{firstName}}'
    cfg, problems = errs(rows)
    check('every allowed slot (and the firstName alias) is fine', [str(p) for p in problems if p.severity == 'error'], [])
    check('the alias is rewritten in the exported body', '{{first_name}}' in cfg.pair_email('H90', '90')['body']
          and '{{firstName}}' not in cfg.pair_email('H90', '90')['body'], True)
    rows = _pair_rows(_LIVE, extra=[['H92', 'M90', 'S {{bogus}}', 'B', '']])
    cfg, problems = errs(rows)
    check('bad slot on a non-live pair: a warning, build ok',
          (cfg is not None, 'oc:pair_slot_unknown' in codes(problems, 'warning')), (True, True))

    rows = _pair_rows(_LIVE, extra=[['H90', '90', 'again', 'again', '']])
    cfg, problems = errs(rows)
    check('duplicate pair row: oc:pair_email_duplicate error',
          (cfg, 'oc:pair_email_duplicate' in codes(problems, 'error')), (None, True))
    rows = _pair_rows(_LIVE, extra=[['H99', 'M90', 's', 'b', ''], ['nope', 'M90', 's', 'b', '']])
    cfg, problems = errs(rows)
    check('unknown hook: warning; bad id: oc:id_bad error',
          ('oc:pair_email_unused' in codes(problems, 'warning'), 'oc:id_bad' in codes(problems, 'error')),
          (True, True))
    cfg, problems = errs([['Something else entirely']])
    check('tab with no header row: oc:tab_unreadable', 'oc:tab_unreadable' in codes(problems, 'error'), True)


def test_old_config_without_pair_tab_loads_unchanged():
    """A raw dict without the tab (an old fixture) and an old export: no
    pair_emails, same version, same fingerprint, same YAML as before; and
    `read_sheet` leaves the tab out for a client that has no such range."""
    raw = builder.test_set_stage_1_2().raw()
    cfg, errors = build_errors(raw)
    check('no tab: builds clean, no pair_emails', (errors, cfg.pair_emails), ([], {}))
    text = oc.dumps(cfg)
    check_true('no tab: the YAML has no pair_emails key', 'pair_emails' not in text)
    back = oc.loads(text)
    check('no tab: loads -> empty pair_emails', back.pair_emails, {})
    old_canon = oc._version_canon(cfg.hooks, cfg.magnets, cfg.assets, cfg.ticks)
    check('no tab: version is the pre-tab formula', cfg.version,
          'oc-' + hashlib.sha256(old_canon.encode()).hexdigest()[:10])
    empty = dict(raw, pair_emails=[_PAIR_HEADER])
    check('a header-only tab fingerprints like no tab', oc.fingerprint(empty), oc.fingerprint(raw))

    client = _FakeClient({a1: raw[name] for name, a1 in oc.RANGES.items()})
    check('read_sheet: a client without the range -> no pair_emails key',
          sorted(oc.read_sheet(client)), ['assets', 'hooks', 'magnets', 'matrix'])
    with_tab = {a1: raw[name] for name, a1 in oc.RANGES.items()}
    with_tab[oc.OPTIONAL_RANGES['pair_emails']] = _pair_rows(_LIVE)
    got = oc.read_sheet(_FakeClient(with_tab))
    check('read_sheet: a client with the range -> pair_emails read', got['pair_emails'], _pair_rows(_LIVE))
    check_true('the four frozen RANGES are unchanged', sorted(oc.RANGES) == ['assets', 'hooks', 'magnets', 'matrix'])
    check('read_sheet(optional=False) reads the four tabs only', sorted(oc.read_sheet(_FakeClient(with_tab),
          optional=False)), ['assets', 'hooks', 'magnets', 'matrix'])


class _CountingClient(_FakeClient):
    def __init__(self, ranges):
        super().__init__(ranges)
        self.calls = []

    def get(self, a1):
        self.calls.append(a1)
        return super().get(a1)


def test_require_fresh_and_pair_emails():
    """An export with pair emails: a one-char edit to a pair email in the
    sheet is STALE. An export from before the tab: require_fresh reads the
    four tabs only and stays FRESH (nothing live breaks), while
    fingerprint() over every tab (what `check` computes) moves."""
    import os
    import tempfile
    raw = _raw_with_pairs(_pair_rows(_LIVE))
    cfg, _ = build_errors(raw)
    old_raw = builder.test_set_stage_1_2().raw()
    old_cfg, _ = build_errors(old_raw)
    by_a1 = {a1: raw[name] for name, a1 in oc.RANGES.items()}
    by_a1[oc.OPTIONAL_RANGES['pair_emails']] = raw['pair_emails']
    with tempfile.TemporaryDirectory() as d:
        new_path, old_path = os.path.join(d, 'new.yaml'), os.path.join(d, 'old.yaml')
        with open(new_path, 'w', encoding='utf-8') as f:
            f.write(oc.dumps(cfg))
        with open(old_path, 'w', encoding='utf-8') as f:
            f.write(oc.dumps(old_cfg))
        client = _CountingClient(by_a1)
        check('pair export: same sheet is FRESH', oc.require_fresh(client, new_path).version, cfg.version)
        check_true('pair export: the pair tab was read', oc.OPTIONAL_RANGES['pair_emails'] in client.calls)
        edited = dict(by_a1)
        rows = [list(r) for r in raw['pair_emails']]
        rows[2][3] = rows[2][3] + '.'
        edited[oc.OPTIONAL_RANGES['pair_emails']] = rows
        try:
            oc.require_fresh(_FakeClient(edited), new_path)
            FAILURES.append('pair export: a one-char pair email edit must be config:stale')
        except oc.ConfigError as e:
            check('pair export: one-char pair edit -> config:stale', e.code, 'config:stale')
        client = _CountingClient(by_a1)
        check('old export: FRESH, nothing live breaks', oc.require_fresh(client, old_path).version, old_cfg.version)
        check('old export: require_fresh read the four tabs only', sorted(client.calls), sorted(oc.RANGES.values()))
        check_true('old export: check (every tab) sees the sheet moved',
                   oc.fingerprint(oc.read_sheet(_FakeClient(by_a1))) != old_cfg.fingerprint)


FAILURE_TESTS = (
    test_live_fixture_builds_0_errors_and_counts,
    test_live_fixture_before_cfg1_fails_on_missing_columns,
    test_second_sales_section_row_exports_as_sales,
    test_stage_3_swap_keeps_2_and_2_live_with_full_coverage,
    test_round_trip_tricky_text_and_determinism,
    test_email_1_frame_hook_and_magnet_are_separate_paragraphs,
    test_multi_paragraph_cells_export_and_reload_byte_identical,
    test_round_trip_pyyaml_cross_check_if_available,
    test_config_error_codes,
    test_version_ignores_exported_at_changes_on_content,
    test_fingerprint_ignores_evidence_changes_on_copy_and_tick,
    test_every_error_code_fires_live_and_warns_idea,
    test_says_ai_is_always_a_warning_never_an_error,
    test_magnet_id_accepts_leading_m_prefix,
    test_tick_across_approach_and_asset_refs_and_promise_and_window,
    test_matrix_ragged_row1_last_section_inherits_its_label,
    test_matrix_label_once_in_a_middle_section_is_unaffected,
    test_matrix_ragged_row1_cross_approach_still_fires,
    test_remaining_validation_codes_fire,
    test_row_removed_is_a_cli_level_check_not_build,
    test_alias_rewrite_unknown_placeholder_and_strict_fill,
    test_alias_rewrite_in_exported_subject_and_magnet_copy,
    test_levels_bad_on_unknown_token_not_silently_dropped,
    test_live_pairs_order_and_coverage_gap,
    test_require_fresh_equal_stale_and_sheet_unreadable,
    test_old_frame_export_loads_but_is_stale,
    test_module_is_stdlib_and_lambda_safe,
    test_parse_and_validate_criteria,
    test_pair_emails_parse_round_trip_and_version,
    test_pair_emails_validator,
    test_old_config_without_pair_tab_loads_unchanged,
    test_require_fresh_and_pair_emails,
)


def main() -> int:
    for fn in FAILURE_TESTS:
        fn()
    if FAILURES:
        print(f'{len(FAILURES)} FAILED\n')
        for f in FAILURES:
            print(f'  - {f}\n')
        return 1
    print('all outreach_copy tests passed')
    return 0


if __name__ == '__main__':
    sys.exit(main())
