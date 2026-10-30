"""Copy Book, quick version (2026-10-30): Luka's phase-2 launch set as one page.
Read-only: reads the live Outreach Copy sheet, builds the config in memory with
outreach_copy.build (no export), and renders, per hook / magnet / pair x level:
  - every sheet field, verbatim;
  - the reply agent's real magnet context (magnet_context.block + MAGNET_EXTRA,
    plus reply_agent.magnet_link_rule when the Reply context holds a link);
  - the email-1 writer's real prompt: the shared instructions and the per-person
    block, copied from the prompts the writer actually received on 10-29
    (Grok round cursor-oct29a) for the pairs that ran; new pairs are marked;
  - email 1 as the sheet assembles it (before the writer's word fixes) and
    emails 2-3 as code fills them, for a fake sample lead.
    python3 loops/sales-hook-magnet/review/copy-book-quick/build_quick.py OUT.html
The full version (loops/sales-hook-magnet/review/copy-book/, wave W0m) generates
the writer prompt for every pair with the real `email1 prepare` code."""
import html, json, os, re, subprocess, sys

sys.path.insert(0, '.')
from tools.ingest import outreach_copy as oc, magnet_context as mc, reply_agent as ra  # noqa: E402

SHEET = '1wXhVf7yY5whP6cWdYVqyMYGA09vVfwzip6xINK9RON8'
HOOKS = ['H90', 'H92', 'H1']
MAGNETS = ['92', '93', '10', '11', '19']
PAIRS = {'H90': ['92', '93', '10'], 'H92': ['92', '93'], 'H1': ['92', '93', '10', '11', '19']}
SAMPLE = {'L4': ('Jordan', 'Jordan Reyes, CEO'), 'L3': ('Sam', 'Sam Patel, Head of Leasing')}
FIRM = 'Oakridge'
REAL_PROMPT = 'tools/research/runs/2026-10-29-cursor-oct29a-b1-email1/prompts/email1-01.md'


def gs(rng):
    out = subprocess.run([os.path.expanduser('~/bin/gsheets'), 'get', SHEET, rng], check=True,
                         capture_output=True, text=True).stdout
    return json.loads(out)


raw = {'hooks': gs("'Hooks'!A1:Z300"), 'magnets': gs("'Lead magnets'!A1:Z300"),
       'assets': gs("'Follow-up assets'!A1:Z100"), 'matrix': gs("'Hook x magnet'!A1:AZ300")}
cfg, problems = oc.build(raw, 'copy-book-quick')
if cfg is None:
    print('build refused:', [str(p) for p in problems][:5]); sys.exit(1)

prompt_text = open(REAL_PROMPT).read()
head = prompt_text.split('\n## The people', 1)[0]
blocks = {}
for blk in prompt_text.split('\n### ')[1:]:
    m = re.search(r'- hook (H\d+) .*?\n.*?- magnet (\d+) ', blk, re.S)
    if m and (m.group(1), m.group(2)) not in blocks:
        blocks[(m.group(1), m.group(2))] = '### ' + blk.split('\nThis prompt has')[0].strip()

esc = lambda s: html.escape(str(s or ''))
HOOK_FIELDS = [('name', 'Hook'), ('subject', 'Subject'), ('status', 'Status'), ('signal_text', 'Signal research must find'),
               ('levels', 'Levels'), ('criteria_text', 'Criteria'), ('how_to_write', 'How to write it'),
               ('example', 'Example'), ('reply_notes', 'Reply notes')]
MAG_FIELDS = [('name', 'Lead magnet'), ('status', 'Status'), ('what_they_get', 'What they get'), ('copy', 'Copy (email 1 line)'),
              ('email_2', 'Email 2'), ('email_3', 'Email 3'), ('reply_context', 'Reply context'),
              ('who_for', "Who it's for"), ('levels', 'Levels'), ('effort', 'Their effort')]


def field(obj, attr):
    v = getattr(obj, attr, '')
    if isinstance(v, (list, tuple)):
        v = ', '.join(v)
    return v


def table(obj, fields):
    rows = ''.join(f'<tr><th>{esc(label)}</th><td>'
                   + (f'<pre>{esc(field(obj, a))}</pre>' if str(field(obj, a)).strip() else '<span class="new">(empty: to fill before this goes Live)</span>')
                   + '</td></tr>' for a, label in fields if hasattr(obj, a))
    return f'<table class="kv">{rows}</table>'


def fill(t, first):
    return (t or '').replace('{{first_name}}', first).replace('{{company}}', FIRM)


def card(title, subject, body):
    return (f'<div class="mail"><div class="mh"><b>{esc(title)}</b>'
            + (f' · Subject: {esc(subject)}' if subject else '') + f'</div><pre class="mb">{esc(body)}</pre></div>')


out = ['<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">',
       '<title>Copy Book</title><style>',
       'body{font:15px/1.5 -apple-system,system-ui,sans-serif;background:#f6f6f3;color:#1b1f1d;margin:0;padding:16px}',
       'main{max-width:1100px;margin:0 auto}h1{font-size:24px}h2{margin-top:36px;border-bottom:2px solid #ddd;padding-bottom:4px}',
       'h3{margin-top:24px}.kv{border-collapse:collapse;width:100%;background:#fff}.kv th{text-align:left;vertical-align:top;width:190px;padding:6px 10px;color:#555;font-weight:600;border-bottom:1px solid #eee}',
       '.kv td{padding:6px 10px;border-bottom:1px solid #eee}pre{white-space:pre-wrap;margin:0;font:13.5px/1.5 ui-monospace,Menlo,monospace}',
       '.mail{background:#fff;border:1px solid #ddd;border-radius:8px;margin:10px 0;max-width:680px}.mh{background:#f3f4f1;padding:8px 12px;font-size:13px;border-bottom:1px solid #e6e6e6}',
       '.mb{font:15px/1.6 Arial,sans-serif;padding:14px}.note{color:#666;font-size:13px}details{background:#fff;border:1px solid #ddd;border-radius:8px;padding:8px 12px;margin:10px 0}',
       'summary{cursor:pointer;font-weight:600}.grid{border-collapse:collapse;background:#fff}.grid td,.grid th{border:1px solid #ddd;padding:6px 10px;text-align:center}',
       '.new{color:#9a5b00;font-weight:600}</style></head><body><main>',
       '<h1>Copy Book · sales launch set</h1>',
       f'<p class="note">Read live from the Outreach Copy sheet (built in memory, nothing exported). Quick version: the writer prompts shown are the real ones from the 10-29 Grok round; pairs that have not run yet are marked. Sample lead (fake): L4 Jordan Reyes, CEO / L3 Sam Patel, Head of Leasing, at {FIRM}.</p>']

# launch matrix
out.append('<h2>Launch matrix (your diagram)</h2><table class="grid"><tr><th></th>'
           + ''.join(f'<th>M{m} · {esc(getattr(cfg.magnets.get(m), "name", "?"))}</th>' for m in MAGNETS) + '</tr>')
for h in HOOKS:
    hk = cfg.hooks.get(h)
    out.append(f'<tr><th>{h} · {esc(getattr(hk, "name", "?"))}</th>' + ''.join(
        f'<td>{"✓" if m in PAIRS[h] else ""}{" (ticked)" if (h, m) in cfg.ticks else (" (not ticked yet)" if m in PAIRS[h] else "")}</td>'
        for m in MAGNETS) + '</tr>')
out.append('</table>')

# writer shared instructions
out.append('<h2>What the email-1 writer gets: shared instructions (real, word for word)</h2>'
           f'<details><summary>Show the shared writer instructions</summary><pre>{esc(head)}</pre></details>')

out.append('<h2>Hooks</h2>')
for h in HOOKS:
    hk = cfg.hooks.get(h)
    out.append(f'<h3>{h} · {esc(getattr(hk, "name", "(not on the sheet)"))}</h3>')
    out.append(table(hk, HOOK_FIELDS) if hk else '<p class="new">Not on the sheet.</p>')

out.append('<h2>Magnets</h2>')
for m in MAGNETS:
    mg = cfg.magnets.get(m)
    out.append(f'<h3>M{m} · {esc(getattr(mg, "name", "(not on the sheet)"))}</h3>')
    out.append(table(mg, MAG_FIELDS) if mg else '<p class="new">Not on the sheet.</p>')

out.append('<h2>Every pair × level: emails + exactly what each agent gets</h2>')
for h in HOOKS:
    hk = cfg.hooks.get(h)
    for m in PAIRS[h]:
        mg = cfg.magnets.get(m)
        if not hk or not mg:
            continue
        out.append(f'<h3>{h} × M{m} · {esc(hk.name)} × {esc(mg.name)}</h3>')
        blk = blocks.get((h, m))
        out.append(f'<details><summary>Email-1 writer: the per-person block it gets for this pair</summary><pre>{esc(blk)}</pre></details>'
                   if blk else '<p class="new">Writer block: this pair has not run yet (shown in the full Copy Book).</p>')
        links = ra.magnet_reply_links(mg)
        for lvl in ('L4', 'L3'):
            first, who = SAMPLE[lvl]
            ref = {'config_version': 'copy-book-quick'}
            ctx = mc.block(ref, mg, hk, level=lvl, deliver_by='(yes date + delivery days)', status_line='none yet',
                           assets=cfg.assets, today='2026-10-30')
            ctx += '\n\n' + mc.MAGNET_EXTRA + ('\n\n' + ra.magnet_link_rule(links) if links else '')
            e1 = f'Hi {first},\n\n{fill(hk.example, first)}\n\n{fill(mg.copy, first)}\n\nBest,\nLuka'
            out.append(f'<h4>{lvl} · {esc(who)}</h4>')
            out.append(card('Email 1 · Day 0 (as the sheet assembles it; the writer may fix facts, grammar, logic)', hk.subject, e1))
            out.append(card('Email 2 · Day 3', 'RE: ' + (hk.subject or ''), fill(mg.email_2, first)))
            out.append(card('Email 3 · Day 8', 'RE: ' + (hk.subject or ''), fill(mg.email_3, first)))
            out.append(f'<details><summary>Reply agent: what it gets for this pair when {first} replies</summary><pre>{esc(ctx)}</pre></details>')

out.append('</main></body></html>')
open(sys.argv[1], 'w').write('\n'.join(out))
print('wrote', sys.argv[1], 'pairs', sum(len(v) for v in PAIRS.values()), 'writer blocks found', sorted(blocks))
