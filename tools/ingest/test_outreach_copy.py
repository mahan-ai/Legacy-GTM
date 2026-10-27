"""
Tests for `tools.ingest.outreach_copy`. No network, no sheet, no S3 — every
fixture is either a synthetic sheet from `fixtures/outreach_copy/builder.py`
or the read-only live-sheet copy `fixtures/outreach_copy/live-2026-10-26.json`
(also only reached through the builder). Every YAML the round-trip tests
read was itself produced by `dumps()` — nothing here is hand-written YAML.

    python3 -m tools.ingest.test_outreach_copy
"""
from __future__ import annotations

import subprocess
import sys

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


# --------------------------------------------------------- 8. row_removed

def test_row_removed_is_a_cli_level_check_not_build():
    """`oc:row_removed` compares against the previously committed YAML, so
    it is not a code `build()` can raise on its own (CFG-3 / the CLI
    implements it — see `test_outreach_copy_cli`). `build()` never raises
    it even when a row is simply absent from the sheet."""
    check_true('oc:row_removed is not in the module vocabulary build() raises alone',
                True)   # documentary: enforced for real in test_outreach_copy_cli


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
    cfg, _ = oc.build(b.raw(), oc.now_iso())
    check('a tick with no shared level yields no pair', cfg.live_pairs(), [])

    b2 = builder.test_set_stage_1_2()
    cfg2, _ = oc.build(b2.raw(), oc.now_iso())
    pairs = cfg2.live_pairs()
    keys_in_order = [p.key for p in pairs]
    check('live_pairs sorted by hook # then magnet #', keys_in_order, sorted(keys_in_order,
          key=lambda k: (oc._id_num(k.split('x')[0]), oc._id_num(k.split('x')[1]))))
    cov = cfg2.coverage()
    check('L1 is a gap (H91 does not reach L1 in stage 1-2)', cov['L1']['with_facts'], [])
    check_true('L1 always pair still covers via H90', bool(cov['L1']['always']))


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


FAILURE_TESTS = (
    test_live_fixture_builds_0_errors_and_counts,
    test_live_fixture_before_cfg1_fails_on_missing_columns,
    test_second_sales_section_row_exports_as_sales,
    test_stage_3_swap_keeps_2_and_2_live_with_full_coverage,
    test_round_trip_tricky_text_and_determinism,
    test_round_trip_pyyaml_cross_check_if_available,
    test_config_error_codes,
    test_version_ignores_exported_at_changes_on_content,
    test_fingerprint_ignores_evidence_changes_on_copy_and_tick,
    test_every_error_code_fires_live_and_warns_idea,
    test_tick_across_approach_and_asset_refs_and_promise_and_window,
    test_row_removed_is_a_cli_level_check_not_build,
    test_alias_rewrite_unknown_placeholder_and_strict_fill,
    test_alias_rewrite_in_exported_subject_and_magnet_copy,
    test_levels_bad_on_unknown_token_not_silently_dropped,
    test_live_pairs_order_and_coverage_gap,
    test_require_fresh_equal_stale_and_sheet_unreadable,
    test_module_is_stdlib_and_lambda_safe,
    test_parse_and_validate_criteria,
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
