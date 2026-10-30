"""First drafts of the 'Email 1 by pair' tab (Luka 2026-10-30: "One email per pair",
"I draft, you edit"). Built from Luka's own blocks (his 10-30 diagram), joined so each
pair reads as one email. Slots are filled by code; nothing else is changed by AI.
    python3 loops/sales-hook-magnet/tools/pair_emails_draft.py [--apply]
Dry run prints the rows. --apply creates the tab if missing and writes the rows
ONLY into an empty tab (never overwrites Luka's edits)."""
import json
import os
import subprocess
import sys

SHEET = '1wXhVf7yY5whP6cWdYVqyMYGA09vVfwzip6xINK9RON8'
TAB = 'Email 1 by pair'
APPLY = '--apply' in sys.argv

H90 = ("Hi {{first_name}},\n\nThis is a cold email, so I'll be direct.\n\n"
       "Most heads of leasing tell me they want to implement AI to lower days on market for their listings.\n\n"
       "But they don't have the time or expertise to work with someone to implement it.")
H92 = "Hi {{first_name}},\n\nI'll be honest, this is a cold email.\n\nI saw {{company}} is hiring a {{hiring_role}}."
H1 = "{{first_name}}, your {{listing_name}} has been up for {{listing_age}} now."
END = '\n\nBest,\nLuka'
VIDEO = 'I can share a video of how it works if you are interested.'

ROWS = [
    ('H90', 'M92', 'cold email', H90 + "\n\nThat's why I take responsibility for leasing your listings with my team of "
     "property managers and our proprietary AI. If we don't make you money, we don't get paid.\n\n" + VIDEO + END,
     'Your words as is (you said this pair reads right). Typo fixed: "for your leasing your listings" -> "for leasing your listings".'),
    ('H90', 'M93', 'cold email', H90 + '\n\nWould you like to lease your listings quicker?' + END,
     'M93 said "this property", but H90 names no property, so: "your listings".'),
    ('H90', '10', 'cold email', H90 + "\n\nSo let me show you instead: I can set our AI up on one of your listings so you "
     "can call it yourself and hear it book a tour. Just say yes and I'll send you the number." + END,
     'H90 leads have no listing found, so no {{listing_name}} here: "one of your listings". Added the bridge "So let me show you instead".'),
    ('H92', 'M92', 'your leasing agent hire', H92 + "\n\nWhile you hire, my team of property managers and our "
     "proprietary AI can pick up the leasing calls nobody gets to. If we don't make you money, we don't get paid.\n\n" + VIDEO + END,
     '"That\'s why" had nothing to point to after H92. Per the H92 rule: we cover calls while they hire, never replace the hire.'),
    ('H92', 'M93', 'your leasing agent hire', H92 + '\n\nWould you like to lease your listings quicker while you hire?' + END,
     '"this property" -> "your listings", plus "while you hire" to tie it to the hook.'),
    ('H1', 'M92', '{{listing_name}}', H1 + "\n\nI take responsibility for leasing listings like that with my team of property "
     "managers and our proprietary AI. If we don't make you money, we don't get paid.\n\n" + VIDEO + END,
     'No "Hi" line: your H1 example opens with the name. "That\'s why" -> "I take responsibility for leasing listings like that".'),
    ('H1', 'M93', '{{listing_name}}', H1 + '\n\nWould you like to lease it quicker?' + END,
     'Your M93 line, with "this property" -> "it" (the listing is named just above).'),
    ('H1', '10', '{{listing_name}}', H1 + "\n\nI can set our AI up on it so you can call it yourself and hear it book a "
     "tour. Just say yes and I'll send you the number." + END,
     'Your M10 line; "{{listing_name}}" -> "it" since the hook already names it.'),
    ('H1', '11', '{{listing_name}}', H1 + "\n\nI can call {{company}}'s leasing line at 8pm as a renter and write down "
     "exactly what happens. Want it? Just say yes and I'll send you what I hear." + END,
     'Your M11 line, unchanged.'),
    ('H1', '19', '{{listing_name}}', H1 + "\n\nNext week I'm calling {{company}} and the 20 PM firms closest to it after "
     "6pm, as a renter, to see who picks up. Want the results? Just say yes and I'll send them over." + END,
     'Your M19 line; "closest to {{listing_name}}" -> "closest to it".'),
]
HEADER = ['Hook', 'Magnet', 'Subject', 'Email 1', 'Notes']


def gs(*a, stdin=None):
    return subprocess.run([os.path.expanduser('~/bin/gsheets'), *a], check=True, capture_output=True,
                          text=True, input=stdin).stdout


for r in ROWS:
    print(f'--- {r[0]} x {r[1]} · subject: {r[2]}\n{r[3]}\n')
if APPLY:
    if TAB not in gs('tabs', SHEET):
        gs('batch', SHEET, stdin=json.dumps([{'addSheet': {'properties': {'title': TAB}}}]))
    have = json.loads(gs('get', SHEET, f"'{TAB}'!A1:E50") or '[]')
    assert not any(any(str(c).strip() for c in row) for row in have), f'{TAB} is not empty: not overwriting Luka\'s edits'
    gs('update', SHEET, f"'{TAB}'!A1:E{len(ROWS) + 1}", json.dumps([HEADER] + [list(r) for r in ROWS]))
    back = json.loads(gs('get', SHEET, f"'{TAB}'!A1:E50"))
    print(f'read back: {len(back) - 1} rows; first {back[1][:2]}, last {back[-1][:2]}')
