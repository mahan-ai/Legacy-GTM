"""Copy Book page renderer: the data `build.collect` returns -> one static
HTML page. Light theme, no script of any kind (collapsibles are <details>),
Google Fonts stylesheet only. Every text is HTML-escaped."""
from __future__ import annotations

from html import escape

FONTS = ('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700'
         '&family=JetBrains+Mono:wght@400;500&display=swap')
FORBIDDEN = ('<script', 'fetch(', 'eval(', 'new Function')

CSS = """
:root{--bg:#f6f5f1;--card:#fff;--ink:#1c1c1a;--muted:#6a6862;--line:#e4e1d9;--soft:#faf9f6;
--accent:#2d5b4f;--accent-soft:#e7f0ec;--err:#b42318;--err-soft:#fdecea;--warn:#a15c07;--warn-soft:#fdf3e2;
--info:#1d4ed8;--info-soft:#e9f0fe;--ok:#067647;--ok-soft:#e5f5ec;color-scheme:light}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--ink);font:15px/1.55 Inter,system-ui,sans-serif}
.wrap{max-width:1180px;margin:0 auto;padding:28px 16px 80px}
h1{font-size:30px;margin:0 0 4px;letter-spacing:-.01em}
h2{font-size:22px;margin:48px 0 14px;padding-top:8px;border-top:2px solid var(--ink)}
h3{font-size:18px;margin:0}
.sub{color:var(--muted);margin:0 0 14px}
nav{display:flex;flex-wrap:wrap;gap:8px;margin:14px 0 6px}
nav a{color:var(--accent);text-decoration:none;font-weight:600;padding:4px 10px;border:1px solid var(--line);border-radius:999px;background:var(--card)}
ul.why{margin:8px 0 0;padding-left:20px}ul.why li{margin:3px 0}
.box{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:18px 18px 16px;margin:14px 0}
.head{display:flex;flex-wrap:wrap;align-items:baseline;gap:8px 12px;margin-bottom:8px}
.chip{display:inline-block;font-size:12px;font-weight:600;padding:2px 8px;border-radius:999px;background:var(--soft);border:1px solid var(--line);color:var(--muted)}
.chip.live{background:var(--ok-soft);color:var(--ok);border-color:#bfe3cc}
.chip.err{background:var(--err-soft);color:var(--err);border-color:#f5c2bd}
.chip.warn{background:var(--warn-soft);color:var(--warn);border-color:#f3d9ae}
.chip.info{background:var(--info-soft);color:var(--info);border-color:#c7d7fb}
.ruling{margin:2px 0 10px;color:var(--accent)}
.issues{list-style:none;margin:8px 0 12px;padding:0}
.issues li{margin:4px 0;padding:6px 10px;border-radius:8px;font-size:14px}
.issues .error{background:var(--err-soft);color:var(--err)}
.issues .warning{background:var(--warn-soft);color:var(--warn)}
.issues .fill{background:var(--info-soft);color:var(--info)}
.issues .ok{background:var(--ok-soft);color:var(--ok)}
dl.fields{display:grid;grid-template-columns:190px 1fr;gap:0;margin:10px 0;border-top:1px solid var(--line)}
dl.fields dt,dl.fields dd{margin:0;padding:8px 10px;border-bottom:1px solid var(--line)}
dl.fields dt{font-weight:600;font-size:13px;color:var(--muted)}
.copy{white-space:pre-wrap;overflow-wrap:anywhere}
.blank{color:var(--muted);font-style:italic}
.prompt{white-space:pre-wrap;overflow-wrap:anywhere;font:12.5px/1.5 'JetBrains Mono',ui-monospace,monospace;background:var(--soft);border:1px solid var(--line);border-radius:8px;padding:12px;margin:8px 0 0}
details{margin:10px 0;border:1px solid var(--line);border-radius:10px;background:var(--card)}
details>summary{cursor:pointer;padding:9px 12px;font-weight:600;font-size:14px;color:var(--accent)}
details[open]>summary{border-bottom:1px solid var(--line)}
details>.inner{padding:4px 12px 12px}
.note{font-size:13px;color:var(--muted);margin:6px 0 0}
table.matrix{border-collapse:collapse;width:100%;background:var(--card);font-size:14px}
table.matrix th,table.matrix td{border:1px solid var(--line);padding:8px;text-align:left;vertical-align:top}
table.matrix th{background:var(--soft);font-weight:600}
td.on{background:var(--ok-soft)}td.need{background:var(--warn-soft)}td.off{color:#b8b5ad}
td a{color:var(--accent);font-weight:600;text-decoration:none;margin-right:6px}
.scroll{overflow-x:auto}
.mails{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:12px;margin:12px 0}
.mail{border:1px solid var(--line);border-radius:10px;background:var(--card);overflow:hidden}
.mail .top{background:var(--soft);border-bottom:1px solid var(--line);padding:8px 12px;font-size:13px}
.mail .top b{color:var(--accent)}
.mail .subj{font-weight:600;font-size:14px;margin-top:2px}
.mail .body{padding:12px;white-space:pre-wrap;overflow-wrap:anywhere;font-size:14.5px;line-height:1.6}
.card{border-left:4px solid var(--accent)}
.stop{background:var(--err-soft);color:var(--err);padding:10px 12px;border-radius:8px;margin:10px 0}
.pairhead{margin:36px 0 4px;font-size:19px}
.two{display:grid;grid-template-columns:1fr 1fr;gap:12px}
@media (max-width:860px){.mails,.two{grid-template-columns:1fr}dl.fields{grid-template-columns:1fr}dl.fields dt{border-bottom:none;padding-bottom:0}}
"""


# Text that names these (a doc that mentions fetch(), say) is shown through
# an entity, so the page source never holds the literal and FORBIDDEN only
# fires on raw markup. The browser shows the same characters.
NEUTRAL = (('fetch(', 'fetch&#40;'), ('eval(', 'eval&#40;'), ('new Function', 'new&#32;Function'))


def e(text) -> str:
    out = escape(str(text if text is not None else ''), quote=True)
    for raw, shown in NEUTRAL:
        out = out.replace(raw, shown)
    return out


def text_or_blank(text: str) -> str:
    return f'<div class="copy">{e(text)}</div>' if str(text or '').strip() else '<span class="blank">(blank)</span>'


def collapsible(title: str, body: str, *, open_: bool = False, cls: str = 'prompt', kind: str = '') -> str:
    attr = ' open' if open_ else ''
    data = f' data-block="{e(kind)}"' if kind else ''
    return (f'<details{attr}><summary>{e(title)}</summary><div class="inner">'
            f'<pre class="{cls}"{data}>{e(body)}</pre></div></details>')


def issues(problems, fills, extra=(), todo=()) -> str:
    items = [f'<li class="warning"><b>TO DO</b> {e(t)}</li>' for t in todo]
    items += [f'<li class="{e(p.severity)}"><b>{e(p.severity.upper())}</b> {e(p.code)} · '
              f'{e(p.column or "")}: {e(p.message)}</li>' for p in problems]
    items += [f'<li class="fill"><b>PREVIEW</b> {e(f)}</li>' for f in fills]
    items += [f'<li class="error"><b>STOP</b> {e(x)}</li>' for x in extra]
    if not items:
        items = ['<li class="ok">Nothing missing: the validator passes this row as Live.</li>']
    return '<ul class="issues">' + ''.join(items) + '</ul>'


def status_chip(status: str) -> str:
    s = str(status or '').strip()
    cls = 'live' if s.lower() == 'live' else ''
    return f'<span class="chip {cls}">sheet status: {e(s or "blank")}</span>'


def fields(cells: dict, spec) -> str:
    rows = ''.join(f'<dt>{e(label)}</dt><dd>{text_or_blank(cells.get(key, ""))}</dd>' for label, key in spec)
    return f'<dl class="fields">{rows}</dl>'


def matrix(d: dict, launch_pairs, hooks, magnets) -> str:
    cards = {c['id'] for c in d['cards']}
    head = '<tr><th>Hook \\ Magnet</th>' + ''.join(
        f'<th><a href="#magnet-{e(m["id"])}">{e(m["id"])}</a> · {e(m["name"])}</th>' for m in magnets) + '</tr>'
    body = ''
    for h in hooks:
        tds = ''
        for m in magnets:
            pair = (h['id'], m['id'])
            if pair in launch_pairs:
                links = ''.join(f'<a href="#card-{e(h["id"])}x{e(m["id"])}-{lv}">{lv}</a>'
                                for lv in ('L4', 'L3') if f'card-{h["id"]}x{m["id"]}-{lv}' in cards)
                if pair in d['ticked']:
                    tds += f'<td class="on">launch · ticked in sheet<br>{links}</td>'
                else:
                    tds += f'<td class="need">launch · <b>tick it in the sheet</b><br>{links}</td>'
            else:
                tds += '<td class="off">not in launch' + (' (ticked in sheet)' if pair in d['ticked'] else '') + '</td>'
        body += f'<tr><th><a href="#hook-{e(h["id"])}">{e(h["id"])}</a> · {e(h["name"])}</th>{tds}</tr>'
    return f'<div class="scroll"><table class="matrix">{head}{body}</table></div>'


def checklist(d: dict) -> str:
    out = []
    for row in d['hooks'] + d['magnets']:
        kind = 'hook' if row['id'].startswith('H') else 'magnet'
        stops = [f"{c['key']} {c['level']}: {c['stop']}" for c in d['cards']
                 if c['stop'] and c[kind] == row['id']]
        status = d['statuses'].get(row['id'], '')
        flip = [] if status.strip().lower() == 'live' else [f'Status is "{status or "blank"}": set it to Live']
        n_err = sum(1 for p in row['problems'] if p.severity == 'error')
        tag = f'<span class="chip err">{n_err} blocking</span>' if n_err else '<span class="chip live">exports</span>'
        out.append(f'<div class="box"><div class="head"><h3><a href="#{kind}-{e(row["id"])}">'
                   f'{e(row["id"])} · {e(row["name"])}</a></h3>{tag}{status_chip(status)}</div>'
                   + issues(row['problems'], row['fills'], stops, todo=flip) + '</div>')
    mx = d['strict']['groups'].get('matrix') or []
    if mx:
        out.append('<div class="box"><div class="head"><h3>Hook x magnet tab</h3></div>' + issues(mx, []) + '</div>')
    out.append(pair_box(d))
    return ''.join(out)


def pair_box(d: dict) -> str:
    """The 'Email 1 by pair' tab: every launch pair with no row, plus the
    validator's other findings on the tab."""
    missing = d['strict'].get('pair_missing') or []
    todo = [] if d.get('pair_tab') else [
        "The sheet has no 'Email 1 by pair' tab yet (header: Hook | Magnet | Subject | Email 1 | Notes)"]
    probs = d['strict']['groups'].get('pairs') or []
    tag = (f'<span class="chip err">{len(missing)} missing</span>' if missing
           else '<span class="chip live">every launch pair written</span>')
    return ('<div class="box" id="pair-emails"><div class="head"><h3>Email 1 by pair</h3>' + tag + '</div>'
            + issues(probs, [], [f'{k}: no row with a Subject and an Email 1' for k in missing], todo=todo)
            + '</div>')


def hook_section(h: dict, spec) -> str:
    return (f'<article class="box" id="hook-{e(h["id"])}"><div class="head"><h3>{e(h["id"])} · {e(h["name"])}</h3>'
            f'{status_chip(h["cells"].get("status", ""))}<span class="chip">sheet row {h["row"]}</span></div>'
            f'<p class="ruling">Your ruling: {e(h["ruling"])}</p>'
            + issues(h['problems'], h['fills']) + fields(h['cells'], spec)
            + '<div class="two">'
            + collapsible('Email 1 writer gets, for this hook (exact lines of its prompt)', h['writer'],
                          open_=True, kind='hook-writer')
            + collapsible(f'Reply agent gets, for this hook (exact line; shown on {h["reply_pair"]})', h['reply'],
                          open_=True, kind='hook-reply')
            + '</div></article>')


def magnet_section(m: dict, spec) -> str:
    if m['links']:
        yes = (f'<p><b>On a yes:</b> this is a <b>link magnet</b>. The reply carries {e(" and ".join(m["links"]))} '
               'right away (Luka sends the draft), and the magnet counts as delivered.</p>'
               + collapsible('Link-magnet rule the reply agent gets (exact)', m['link_rule'], kind='link-rule'))
    else:
        dl = m['delivery'] or {}
        yes = ('<p><b>On a yes:</b> no link in the Reply context, so this is the <b>Magnet needed</b> path: '
               'the reply says you are on it and offers call times; the person goes on the Attio '
               '"Magnet needed" list; on day 3 the chase drafts the delivery email with '
               f'<code>{e(dl.get("slot", ""))}</code> where you paste the link (draft due {e(dl.get("draft_due", ""))}, '
               f'deliver by {e(dl.get("deliver_by", ""))} for a yes today). Send refuses while the slot is left.</p>'
               + collapsible('Day-3 delivery draft: what the reply agent gets (exact)', dl.get('extra', ''),
                             kind='delivery')
               + collapsible('Day-3 delivery draft: its instructions (exact)', dl.get('instructions', ''),
                             kind='delivery-instructions'))
    assets = ''.join(f'<li>{e(a.id)} · {e(a.name)} · {e(a.link or "no link")}</li>' for a in m['assets'])
    if assets:
        yes += f'<p class="note">Follow-up assets its Reply context names:</p><ul>{assets}</ul>'
    return (f'<article class="box" id="magnet-{e(m["id"])}"><div class="head"><h3>{e(m["id"])} · {e(m["name"])}</h3>'
            f'{status_chip(m["cells"].get("status", ""))}<span class="chip">sheet row {m["row"]}</span></div>'
            f'<p class="ruling">Your ruling: {e(m["ruling"])}</p>'
            + issues(m['problems'], m['fills']) + fields(m['cells'], spec)
            + '<div class="two">'
            + collapsible('Email 1 writer gets, for this magnet (exact lines of its prompt)', m['writer'],
                          open_=True, kind='magnet-writer')
            + collapsible(f'Reply agent gets, for this magnet (exact magnet section; shown on {m["reply_pair"]})',
                          m['reply'], open_=True, kind='magnet-reply')
            + '</div>' + yes + '</article>')


def mail(m: dict) -> str:
    probs = (f'<p class="note" style="color:var(--err);padding:0 12px 10px">{e(", ".join(m["problems"]))}</p>'
             if m['problems'] else '')
    body = m['body'] if m['body'].strip() else '(blank in the sheet: this email does not exist yet)'
    return (f'<div class="mail"><div class="top"><b>Day {m["day"]} · {e(m["step"])}</b>'
            f'<div class="subj">{e(m["subject"])}</div></div><div class="body">{e(body)}</div>{probs}</div>')


def card(c: dict) -> str:
    s = c['sample']
    head = (f'<div class="head"><h3>{e(c["level"])} · {e(s["name"])}, {e(s["job_title"])}, Oakridge</h3>'
            f'<span class="chip">{e(c["key"])}</span>')
    if c['sequence']:
        head += f'<span class="chip">{e(c["sequence"]["campaign"])}</span>'
    head += '</div>'
    pair = c.get('pair')
    if pair:
        where = f"{pair['tab']} row {pair['row']}" if pair.get('row') else pair['tab']
        slots = '; '.join(f'{{{{{k}}}}} = "{v}"' for k, v in pair['slots'].items()) or 'none'
        pre = (f'<p class="note">Email 1 for {e(c["key"])}, exactly as written in the sheet ({e(where)}):</p>'
               f'<pre class="prompt" data-block="pair-sheet">Subject: {e(pair["sheet_subject"])}\n\n'
               f'{e(pair["sheet_body"])}</pre><p class="note">Slots code filled for the sample lead: {e(slots)}. '
               'Nobody edits this email; the writer only answers ok or hold.</p>')
    else:
        pre = (f'<div class="stop">No \'Email 1 by pair\' row for {e(c["key"])} yet: write its Subject and '
               'Email 1 in the sheet. Until then the old frame below is what the writer would edit.</div>')
    if c['stop']:
        inner = pre + f'<div class="stop">The real prepare stopped this person: {e(c["stop"])}</div>'
    elif pair:
        unfilled = c['sequence']['unfilled']
        inner = (pre + '<p class="note">Email 1 below is that pair email filled for the sample lead, exactly '
                 'as it sends.</p>'
                 '<div class="mails">' + ''.join(mail(m) for m in c['sequence']['mails']) + '</div>'
                 + (f'<div class="stop">Left unfilled: {e(", ".join(unfilled))}</div>' if unfilled else ''))
    else:
        unfilled = c['sequence']['unfilled']
        inner = (pre + '<p class="note">Email 1 below is the sheet text in the frame BEFORE the writer edits it. '
                 'The writer may change words only for facts, grammar or logic, and lists every change.</p>'
                 '<div class="mails">' + ''.join(mail(m) for m in c['sequence']['mails']) + '</div>'
                 + (f'<div class="stop">Left unfilled: {e(", ".join(unfilled))}</div>' if unfilled else ''))
    inner += collapsible('Email 1 writer prompt (exact, as email1 prepare writes it)', c['prompt'], kind='writer-prompt')
    inner += collapsible('Reply agent: the magnet section of its prompt (exact)', c['reply'], kind='reply-section')
    return f'<article class="box card" id="{e(c["id"])}">{head}{inner}</article>'


def page(d: dict, *, launch_pairs, hook_spec, magnet_spec, launch_levels) -> str:
    meta = d['meta']
    hooks, magnets = d['hooks'], d['magnets']
    sub = (f'Phase-2 sales launch · hooks {", ".join(h["id"] for h in hooks)} · magnets '
           f'{", ".join(m["id"] for m in magnets)} · {" + ".join(launch_levels)} · sheet snapshot '
           f'{e(meta.get("fetched_at", "fixture"))} · preview config {e(d["version"])} · built {e(d["built_at"])}')
    n_err = d['strict']['errors']
    pairs_html = ''
    for hid, mid in launch_pairs:
        h = next(x for x in hooks if x['id'] == hid)
        m = next(x for x in magnets if x['id'] == mid)
        pairs_html += (f'<h3 class="pairhead" id="pair-{e(hid)}x{e(mid)}">{e(hid)} {e(h["name"])} × '
                       f'{e(mid)} {e(m["name"])}</h3>')
        pairs_html += ''.join(card(c) for c in d['cards'] if (c['hook'], c['magnet']) == (hid, mid))
    reading = ''.join(collapsible(f'{r["path"]} (the writer is told to read this in full)', r['text'],
                                  kind='reading') for r in d['reading'])
    sr = d['sample_reply']
    if sr:
        reading += collapsible(f'Reply agent, the WHOLE prompt for one sample reply ("{sr["reply"]}") on '
                               f'{sr["pair"]} {sr["level"]}: system message', sr['system'], kind='reply-system')
        reading += collapsible('... and its user message', sr['user'], kind='reply-user')
    body = f"""
<header><h1>Copy Book</h1><p class="sub">{sub}</p>
<nav><a href="#summary">Summary</a><a href="#hooks">Hooks</a><a href="#magnets">Magnets</a>
<a href="#emails">All emails</a><a href="#reading">What the agents also read</a></nav>
<ul class="why">
<li>Every email and prompt here is built by the real code from the sheet, for a fake sample firm: Oakridge, with Jordan Reyes (CEO, L4) and Sam Patel (Head of Leasing, L3).</li>
<li>Sample facts: a listing "{e(d['sample_facts']['listing']['name'])}" up {e(d['sample_facts']['listing']['days'])} days (H1) and a {e(d['sample_facts']['hiring']['title'])} job on {e(d['sample_facts']['hiring']['board'])} (H92).</li>
<li>Email 1 is written once per pair on the sheet's 'Email 1 by pair' tab (your 2026-10-30 ruling): code fills only the slots. A pair with no row there still shows the old frame below, and is listed under Missing before go-live.</li>
<li>The launch rows are previewed as Live with the launch pairs ticked. Nothing was written to the sheet, S3, Attio or Smartlead, and no model was called.</li>
<li>Blue PREVIEW lines mark where the sheet is still blank and the preview filled it in from your rulings.</li>
<li>Each writer prompt carries a config version of its own: the preview config with only that one pair ticked, so the real pair picker picks exactly that pair. The reply-agent text uses the preview config {e(d['version'])}, with every launch pair ticked.</li>
</ul></header>
<h2 id="summary">Summary</h2>
<p>Launch matrix: {len(launch_pairs)} pairs × {len(launch_levels)} levels = {len(d['cards'])} email sequences. Click L4 or L3 to jump to its emails.</p>
{matrix(d, set(launch_pairs), hooks, magnets)}
<h3 style="margin-top:22px">Missing before go-live</h3>
<p class="note">From the export's own validator, run as if these rows were Live with the pairs ticked: {n_err} blocking error(s) in total. Red rows would stop the export.</p>
{checklist(d)}
<h2 id="hooks">Hooks</h2>{''.join(hook_section(h, hook_spec) for h in hooks)}
<h2 id="magnets">Lead magnets</h2>{''.join(magnet_section(m, magnet_spec) for m in magnets)}
<h2 id="emails">All emails</h2>
<p class="note">Day 0, Day 3, Day 8: the campaign's step delays [3, 5, 0]. Emails 2 and 3 are sent in the same thread, so the inbox shows "Re:" plus email 1's subject.</p>
{pairs_html}
<h2 id="reading">What the agents also read</h2>
<p class="note">Every writer prompt starts by telling the writer to read these two files in full. The reply agent's whole prompt is shown once for one sample reply; only its magnet section changes per pair.</p>
{reading}
"""
    doc = ('<!doctype html><html lang="en"><head><meta charset="utf-8">'
           '<meta name="viewport" content="width=device-width,initial-scale=1">'
           '<title>Copy Book</title>'
           f'<link rel="stylesheet" href="{FONTS}"><style>{CSS}</style></head>'
           f'<body><div class="wrap">{body}</div></body></html>')
    bad = [b for b in FORBIDDEN if b in doc]
    if bad:
        raise ValueError(f'refusing to write a page that holds {bad}')
    return doc
