"""
Synthetic Outreach Copy sheets for tests, in the exact raw shape
`outreach_copy.read_sheet()` hands to `build()` — `{'hooks','magnets',
'matrix','assets'}`, each a list of rows exactly as `gsheets get` returns
them (ragged, no padding).

Every fixture YAML the tests use is produced by running
`outreach_copy.build()` then `outreach_copy.dumps()` on one of these raw
sheets — never a hand-written YAML file (`loops/sales-hook-magnet/CONTEXT.md`
§7.5). `SheetBuilder` mirrors the live tabs' real headers (same text, same
order, including the columns the code never reads) so header-matching,
section-row and ignored-column behaviour is exercised the same way it is on
the real sheet.

`realistic()` returns the live tabs byte-for-byte: `live-2026-10-26.json`
(FixtureSheet format: `{"<A1 range>": rows}`) is a read-only copy of
today's actual sheet, taken 2026-10-26 from
`/Users/lukaeric/.superset/projects/sheet-samples-1026/` before the Signal
and Link columns existed and before any TEST row was written.
"""
from __future__ import annotations

import json
import os

HOOKS_HEADER = [
    '#', 'Hook', 'Subject (per hook)', 'Approach', 'Status', 'Signal research must find', 'Levels',
    'Criteria (set later)', 'How to write it', 'Example', 'Reply notes (replies that react to the hook)',
    'Evidence', 'Luka call', 'Signal',
]
MAGNETS_HEADER = [
    '#', 'Lead magnet', 'Status', 'What they get', 'Copy (email 1 line)', 'Email 2 (pre-written nudge)',
    'Email 3 (pre-written nudge)',
    'Reply context (how we deliver, what, who, by when, answers to likely questions, next steps)',
    "Who it's for", 'Levels', 'Criteria (set later)',
]
ASSETS_HEADER = [
    '#', 'Follow-up asset', 'What it is', 'When we send it', "Who it's for", 'Status', 'Evidence', 'Source',
    'Luka call', 'Link',
]

_HERE = os.path.dirname(os.path.abspath(__file__))


class SheetBuilder:
    """Add exactly the rows and ticks a test needs, nothing else. `section`
    is 'sales', 'podcast', 'content' or 'advice' (lowercase; written to the
    sheet as the uppercase section-row label). Passing the SAME section
    label again after a different one starts a new section row — the way
    the real sheet's TEST block under a second `SALES` row works."""

    def __init__(self) -> None:
        self._hooks: list = []       # [('row', section, row) | ('break', section)]
        self._magnets: list = []
        self._assets: list = []
        self._matrix_cols: list = []  # [(approach, magnet_id, name)]
        self._matrix_hooks: list = []  # [(section, hook_id, name, {magnet_id: 'TRUE'|'FALSE'})]
        self._guidance_hook = None
        self._guidance_magnet = None

    def hook(self, section, id, name, *, subject='', approach=None, status='Idea', signal_text='', levels='',
             criteria='', how_to_write='', example='', reply_notes='', signal=''):
        row = [id, name, subject, section.upper() if approach is None else approach, status, signal_text, levels,
               criteria, how_to_write, example, reply_notes, '', '', signal]
        self._hooks.append(('row', section, row))
        return self

    def magnet(self, section, id, name, *, status='Idea', what_they_get='', copy='', email_2='', email_3='',
               reply_context='', who_its_for='', levels='', criteria=''):
        row = [id, name, status, what_they_get, copy, email_2, email_3, reply_context, who_its_for, levels, criteria]
        self._magnets.append(('row', section, row))
        return self

    def asset(self, section, id, name, *, what='', when='', who='', status='Idea', link=''):
        row = [id, name, what, when, who, status, '', '', '', link]
        self._assets.append(('row', section, row))
        return self

    def new_section(self, which, section) -> 'SheetBuilder':
        """Forces a FRESH section row even when `section` repeats the
        previous one — the real sheet's TEST block under a second `SALES`
        row (CONTEXT.md §2.4, §3.2 Rev 5). `which` is 'hooks', 'magnets' or
        'assets'."""
        getattr(self, f'_{which}').append(('break', section))
        return self

    def guidance_hook_row(self, row) -> 'SheetBuilder':
        self._guidance_hook = list(row)
        return self

    def guidance_magnet_row(self, row) -> 'SheetBuilder':
        self._guidance_magnet = list(row)
        return self

    def matrix_column(self, approach, magnet_id, name) -> 'SheetBuilder':
        self._matrix_cols.append((approach, magnet_id, name))
        return self

    def matrix_row(self, section, hook_id, name, ticks=None) -> 'SheetBuilder':
        self._matrix_hooks.append(('row', section, hook_id, name, dict(ticks or {})))
        return self

    def matrix_new_section(self, section) -> 'SheetBuilder':
        self._matrix_hooks.append(('break', section))
        return self

    @staticmethod
    def _sectioned(header, entries, guidance_row=None):
        out = [list(header)]
        if guidance_row is not None:
            out.append(list(guidance_row))
        current = None
        for entry in entries:
            if entry[0] == 'break':
                _, section = entry
                out.append(['', section.upper()])
                current = section
                continue
            _, section, row = entry
            if section != current:
                out.append(['', section.upper()])
                current = section
            out.append(list(row))
        return out

    def _matrix(self):
        id_row = ['#', 'Hook']
        approach_row = ['', '']
        for approach, mid, name in self._matrix_cols:
            id_row.append(f'{mid} · {name}')
            approach_row.append(approach.upper())
        out = [approach_row, id_row]
        current = None
        for entry in self._matrix_hooks:
            if entry[0] == 'break':
                _, section = entry
                out.append(['', section.upper()])
                current = section
                continue
            _, section, hook_id, name, ticks = entry
            if section != current:
                out.append(['', section.upper()])
                current = section
            row = [hook_id, name] + [ticks.get(mid, '') for _, mid, _ in self._matrix_cols]
            out.append(row)
        return out

    def raw(self) -> dict:
        return {
            'hooks': self._sectioned(HOOKS_HEADER, self._hooks, self._guidance_hook),
            'magnets': self._sectioned(MAGNETS_HEADER, self._magnets, self._guidance_magnet),
            'matrix': self._matrix(),
            'assets': self._sectioned(ASSETS_HEADER, self._assets),
        }


def realistic() -> dict:
    """Today's live tabs, read-only, before CFG-1 and before any TEST row:
    every SALES hook/magnet is Idea or Dropped, so 0 Live rows, 0 live
    pairs — a close-to-production smoke test that the parser handles real
    sheet content (extra analytics columns included) without error."""
    with open(os.path.join(_HERE, 'live-2026-10-26.json'), encoding='utf-8') as f:
        doc = json.load(f)
    from ... import outreach_copy as oc  # tools.ingest.fixtures.outreach_copy -> tools.ingest
    return {name: doc[a1] for name, a1 in oc.RANGES.items()}


def realistic_with_signal_and_link() -> dict:
    """`realistic()`, with the Signal and Link columns CFG-1 appends
    (present but blank on every one of Luka's rows, since Signal is
    required only on a Live row and none of his sales rows are Live yet) —
    the sheet shape the export actually runs against once Step 1's column
    edits land, still with 0 TEST rows."""
    raw = realistic()
    hooks = [list(row) for row in raw['hooks']]
    hooks[0] = hooks[0] + ['Signal']
    for row in hooks[1:]:
        row.append('')
    assets = [list(row) for row in raw['assets']]
    assets[0] = assets[0] + ['Link']
    for row in assets[1:]:
        row.append('')
    return {'hooks': hooks, 'magnets': raw['magnets'], 'matrix': raw['matrix'], 'assets': assets}


def test_set_stage_1_2() -> SheetBuilder:
    """The phase-1 TEST set (`CONTEXT.md` §2.4) at its Step-1 shape: H90
    `TEST · Direct` and H91 `TEST · Slow listing` Live, H92 `TEST · Hiring
    leasing agents` and H93 `TEST · Who I am` created but Idea, magnets 90
    and 91 Live, asset 90 Live, every stage-1/2 tick in place. Also carries
    Luka's H1-H8 / magnets 1,7,8 / asset 1 rows (Idea or Live, matching
    their real tab) so cross-approach and id-collision checks have real
    neighbours to collide with, and the guidance row above the first
    section (today: magnet 15 'HOW WE ASK')."""
    b = SheetBuilder()
    b.guidance_magnet_row(['15', 'HOW WE ASK (applies to every magnet here)', 'Idea', 'guidance only', '', '', '',
                            '', '', '', ''])
    # Luka's own SALES rows (Idea; never edited by the loop)
    b.hook('sales', 'H1', 'Slow listing', subject='', status='Idea', signal_text='a slow listing', levels='L4, L3, L2',
           how_to_write='Name the listing and how long.', example='Your 2-bed has been up 5 weeks.', signal='listing',
           criteria='listing_days: 30-69')
    b.hook('sales', 'H3', 'Direct: this is a cold email', subject='cold email', status='Idea', signal_text='None',
           levels='L4, L3, L2, L1', how_to_write='Say it is a cold email.', example='This is a cold email.',
           signal='none')
    b.magnet('sales', '24', 'Get your listings leased quicker', status='Idea',
              what_they_get='Nothing up front.', copy='Would you be interested in getting your listings leased quicker?')
    # the TEST rows, under a SECOND 'sales' section row at the bottom
    # (CONTEXT.md §2.4, §3.2 Rev 5: "a section row may appear twice in a
    # tab"). `new_section` forces this even though the label repeats.
    b.new_section('hooks', 'sales')
    b.hook('sales', 'H90', 'TEST · Direct', subject='quick question', status='Live', signal_text='None',
           levels='L4, L3, L2, L1', how_to_write='Be direct that this is a cold email.',
           example='This is a cold email, so I will be direct.', signal='none', reply_notes='If they ask who this is, say Nairon.')
    b.hook('sales', 'H91', 'TEST · Slow listing', subject='leasing calls', status='Live',
           signal_text='A listing on the market 30-69 days', levels='L4, L3, L2', criteria='listing_days: 30-69',
           how_to_write='Name the listing and how long it has been up, plainly.',
           example='Your listing on Oak St has been up 36 days.', signal='listing',
           reply_notes='If they say it is not their listing, apologize and drop it.')
    b.hook('sales', 'H92', 'TEST · Hiring leasing agents', subject='leasing agent role', status='Idea',
           signal_text='An open leasing agent role posted recently', levels='L4, L3, L2',
           criteria='posted_within_days: 30\ntitle_has: leasing agent, leasing consultant',
           how_to_write='Name the role and where it is posted.', example='You have a leasing agent role up on Indeed.',
           signal='hiring', reply_notes='If they ask how we found it, say we saw the job post.')
    b.hook('sales', 'H93', 'TEST · Who I am', subject='leasing calls', status='Idea', signal_text='None',
           levels='L4, L3, L2, L1',
           how_to_write='One clause on who Luka is and why he is writing.',
           example=('I run a small property management company for my family’s units, and a company that '
                     'answers leasing calls and books tours for other property managers.'),
           signal='none', reply_notes='If they ask who this is, say Nairon.')

    b.new_section('magnets', 'sales')
    b.magnet('sales', '90', 'TEST · Walkthrough link', status='Live',
              what_they_get='A link to a live demo walkthrough.',
              copy='I can send you a short walkthrough of how it works. Just say yes and I will send the link.',
              email_2='{{first_name}}, still happy to send that walkthrough over whenever you want it.',
              email_3='Last note, the walkthrough link is ready whenever you want to take a look.',
              reply_context='Send [asset 90]. Offer call times from the deliver-by date on.', levels='L4, L3, L2, L1')
    b.magnet('sales', '91', 'TEST · Custom after-hours check', status='Live',
              what_they_get='A written check of their after-hours line, delivered as a link within 5 days.',
              copy='I can check {{company}}’s after-hours line and send you a short write-up within 5 days. Just say yes and I will send it over.',
              email_2='{{first_name}}, I am still happy to run that after-hours check whenever you want it.',
              email_3='Last note on this, happy to run the after-hours check whenever works for you.',
              reply_context='Deliver as a link within 5 days, see [asset 90] for the demo. Offer call times from the deliver-by date on.',
              levels='L4, L3, L2, L1')

    b.asset('sales', '1', 'Tour video', status='Idea', what='A short video.', when='On ask', who='L4, L3')
    b.new_section('assets', 'sales')
    b.asset('sales', '90', 'TEST · Demo walkthrough', status='Live', what='A recorded demo walkthrough.',
            when='Any magnet that names it', who='Everyone', link='https://naironai.com/demo')

    # a non-sales section, for cross-approach checks
    b.hook('podcast', 'H6', 'Researched hook (podcast)', subject='guest on my podcast?', status='Live',
           signal_text='Personal first', levels='L4, L3', how_to_write='Where we found it, then the invite.',
           example='a profile had you founding the shop.', signal='none')
    b.magnet('podcast', '1', 'Podcast guest spot + media pack', status='Live',
              what_they_get='25 min on the show.', copy='Would you be on our first season?',
              email_2='Following up on the podcast invite, still love to have you.',
              email_3='Last note on the podcast invite, let me know if you want to join.',
              reply_context='Offer times for an intro call.', levels='L4')

    b.matrix_column('sales', '90', 'TEST · Walkthrough link')
    b.matrix_column('sales', '91', 'TEST · Custom after-hours check')
    b.matrix_column('sales', '24', 'Get your listings leased quicker')
    b.matrix_column('podcast', '1', 'Podcast guest spot + media pack')
    b.matrix_row('sales', 'H1', 'Slow listing', {})
    b.matrix_row('sales', 'H3', 'Direct: this is a cold email', {})
    b.matrix_new_section('sales')   # the TEST hook rows sit under a second SALES section row
    b.matrix_row('sales', 'H90', 'TEST · Direct', {'90': 'TRUE', '91': 'TRUE'})
    b.matrix_row('sales', 'H91', 'TEST · Slow listing', {'90': 'TRUE', '91': 'TRUE'})
    b.matrix_row('sales', 'H92', 'TEST · Hiring leasing agents', {'90': 'TRUE', '91': 'TRUE'})
    b.matrix_row('sales', 'H93', 'TEST · Who I am', {'90': 'TRUE', '91': 'TRUE'})
    b.matrix_row('podcast', 'H6', 'Researched hook (podcast)', {'1': 'TRUE'})
    return b


# Wave 4a (Luka 2026-10-28): his new TEST copy is multi-paragraph. The raw
# cells are what `gsheets get` hands back for an Alt+Enter paragraph break
# typed after a space: a trailing space at each line end, blank lines
# between paragraphs, and a trailing space at the very end. The `*_RAW`
# strings are the sheet cells; the bare names are what the export must hold
# (line-end and outer whitespace gone, every blank line kept).
H90_EXAMPLE_RAW = (
    "This is a cold email, so I'll be direct. \n\n"
    "Most heads of leasing tell me their team can't pick up every call, so renters who ring after hours "
    "end up leasing someone else's listings. \n\n"
    "But they don't have the time to find a fix and implement it. ")
H90_EXAMPLE = (
    "This is a cold email, so I'll be direct.\n\n"
    "Most heads of leasing tell me their team can't pick up every call, so renters who ring after hours "
    "end up leasing someone else's listings.\n\n"
    "But they don't have the time to find a fix and implement it.")
MAGNET_92_COPY_RAW = (
    "I recorded our leasing assistant answering a renter's call at 9pm and booking the tour, "
    "it takes two minutes to hear. \n\n"
    "Want me to send you the link? ")
MAGNET_92_COPY = (
    "I recorded our leasing assistant answering a renter's call at 9pm and booking the tour, "
    "it takes two minutes to hear.\n\n"
    "Want me to send you the link?")


def test_set_wave_4a() -> SheetBuilder:
    """`test_set_stage_1_2()` with Luka's 2026-10-28 multi-paragraph TEST
    copy: H90's Example is 3 paragraphs and H90 runs at L4 and L3 only
    (Luka 2026-10-28: "h90 for only l4 and l3"), and a new Live magnet 92
    (L4, L3, ticked with H90) has 2-paragraph Copy and the link in its
    Reply context. Every other row is unchanged."""
    b = test_set_stage_1_2()
    for i, entry in enumerate(b._hooks):
        if entry[0] == 'row' and entry[2][0] == 'H90':
            row = list(entry[2])
            row[6] = 'L4, L3'
            row[9] = H90_EXAMPLE_RAW
            b._hooks[i] = ('row', entry[1], row)
    m92 = ['92', 'TEST · After-hours call recording', 'Live',
           'A link to a 2-minute recording of a renter calling after hours and getting the tour booked.',
           MAGNET_92_COPY_RAW,
           '{{first_name}}, happy to send that recording over whenever you want to hear it.',
           'Last note on this, the recording is ready whenever you want the link.',
           'On a yes, send the recording link: https://naironai.com/demo \n\n'
           'Offer call times from the next working day on. ',
           '', 'L4, L3', '']
    at = next(i for i, e in enumerate(b._magnets) if e[0] == 'row' and e[2][0] == '91')
    b._magnets.insert(at + 1, ('row', 'sales', m92))
    col = next(i for i, c in enumerate(b._matrix_cols) if c[1] == '91')
    b._matrix_cols.insert(col + 1, ('sales', '92', 'TEST · After-hours call recording'))
    for i, entry in enumerate(b._matrix_hooks):
        if entry[0] == 'row' and entry[2] == 'H90':
            ticks = dict(entry[4])
            ticks['92'] = 'TRUE'
            b._matrix_hooks[i] = ('row', entry[1], entry[2], entry[3], ticks)
    return b


def swap_to_stage_3(b: SheetBuilder) -> SheetBuilder:
    """Flips H90/H91 to Idea and H92/H93 to Live in place, mutating the
    already-built rows (the F2.6 swap: never more than 2 hooks Live)."""
    def _flip(hook_id, new_status):
        for i, entry in enumerate(b._hooks):
            if entry[0] == 'row' and entry[2][0] == hook_id:
                _, section, row = entry
                row = list(row)
                row[4] = new_status
                b._hooks[i] = ('row', section, row)
    _flip('H90', 'Idea')
    _flip('H91', 'Idea')
    _flip('H92', 'Live')
    _flip('H93', 'Live')
    return b


def live_shape_matrix(raw: dict) -> dict:
    """`raw` with the Hook x magnet tab's row 1 in the LIVE sheet's shape.

    `SheetBuilder` writes the section label above every column. The real
    tab writes each label ONCE, above the first column of its run, blank
    to the right (row 1 of `live-2026-10-26.json`:
    `['', '', 'SALES', '', ..., 'PODCAST', 'CONTENT', 'ADVICE']`), and the
    Sheets API / `gsheets get` drops trailing empty cells, so row 1 comes
    back RAGGED: it ends at the last label even when that label's section
    runs on for more columns. That ragged row is what broke the TEST
    columns O/P (2026-10-27, DS3: `P1` blank, row 1 returned ending at O).

    Every other tab and every other matrix row is returned unchanged."""
    out = {k: [list(r) for r in v] for k, v in raw.items()}
    matrix = out['matrix']
    if not matrix:
        return out
    full = matrix[0]
    row1, prev = [], None
    for cell in full:
        label = str(cell or '').strip()
        if label and label.upper() != prev:
            row1.append(label.upper())
            prev = label.upper()
        else:
            row1.append('')
    while row1 and row1[-1] == '':
        row1.pop()
    matrix[0] = row1
    return out
