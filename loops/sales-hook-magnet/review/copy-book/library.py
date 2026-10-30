"""Sales Email Library: the Copy Book's data as a list-and-detail page
(Luka 2026-10-30, "something more like this": the Keylead Email Library layout).
Same data as build.py (build.collect: real email1 prepare prompts, real reply
context, emails 2-3 from send vars); only the layout differs.
    python3 loops/sales-hook-magnet/review/copy-book/library.py SNAPSHOT_DIR --out OUT.html
Inline script only: click to select, search, filter. No fetch, no eval."""
import html
import json
import os
import sys
from datetime import date, datetime, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import build  # noqa: E402

e = lambda s: html.escape(str(s or ''))
LEVEL_WHO = {'L4': 'C-suite (owner, CEO, president)', 'L3': 'Head of leasing / VP or director of operations'}


def _when(iso):
    try:
        return datetime.fromisoformat(iso.replace('Z', '+00:00')).strftime('%d %b %Y, %H:%M UTC')
    except ValueError:
        return iso


def errs(problems):
    return [p for p in problems if p.severity == 'error']


def prob_li(p):
    col = f'{p.column}: ' if p.column else ''
    return f'<li class="{p.severity}"><b>{e(p.tab)} row {e(p.row)}</b> · {e(col)}{e(p.message)}</li>'


def badge(kind, text):
    return f'<span class="badge {kind}">{e(text)}</span>'


def card_state(d, c, hooks, mags):
    h, m = hooks[c['hook']], mags[c['magnet']]
    gaps = len(errs(h['problems'])) + len(errs(m['problems'])) + (1 if c.get('pair_missing') else 0)
    live = d['statuses'].get(c['hook']) == 'Live' and d['statuses'].get(c['magnet']) == 'Live'
    ticked = (c['hook'], c['magnet']) in d['ticked']
    if gaps:
        return 'gaps', f'{gaps} gap' + ('s' if gaps > 1 else ''), gaps
    if live and ticked:
        return 'live', 'Live', 0
    return 'todo', 'Not live yet', 0


def mail(mm, sender):
    return (f'<div class="mail"><div class="mh"><div class="from">{e(sender)}</div>'
            f'<div class="subj">{e(mm["subject"])}</div><div class="day">{e(mm["step"])} · Day {mm["day"]}</div></div>'
            f'<div class="mb">{e(mm["body"])}</div></div>')


def details(title, body, open_=False):
    return (f'<details{" open" if open_ else ""}><summary>{e(title)}</summary>'
            f'<pre>{e(body)}</pre></details>')


def card_panel(d, c, hooks, mags):
    h, m = hooks[c['hook']], mags[c['magnet']]
    kind, label, _ = card_state(d, c, hooks, mags)
    s = c['sample']
    seq = c['sequence'] or {'mails': [], 'campaign': '', 'unfilled': []}
    mails = seq['mails']
    subj = mails[0]['subject'] if mails else ''
    probs = errs(h['problems']) + errs(m['problems'])
    fills = h['fills'] + m['fills']
    out = [f'<section class="panel" id="{e(c["id"])}">',
           f'<div class="box head"><div class="crumbs">{badge(kind, label)} <code>{e(c["hook"])}×M{e(c["magnet"])} · {e(c["level"])}</code>'
           f' · {e(h["name"])} × {e(m["name"])}</div>',
           f'<h2>{e(m["name"])}</h2><div class="subject">Subject: <b>{e(subj)}</b></div>',
           '<div class="meta">',
           f'<div><h6>Who gets it</h6><p>{e(c["level"])} · {e(LEVEL_WHO.get(c["level"], ""))}. Sample: {e(s["name"])}, {e(s["job_title"])} at Oakridge (fake)</p></div>',
           f'<div><h6>Why this hook</h6><p>{e(h["ruling"])}</p></div>',
           f'<div><h6>Campaign</h6><p><code>{e(seq["campaign"])}</code></p></div>',
           f'<div><h6>Sheet status</h6><p>Hook {e(d["statuses"].get(c["hook"]))} · Magnet {e(d["statuses"].get(c["magnet"]))} · '
           f'pair {"ticked" if (c["hook"], c["magnet"]) in d["ticked"] else "not ticked"}</p></div>',
           '</div>',
           '<h6>When it sends</h6><p>Email 1 day 0, email 2 day 3, email 3 day 8 (same thread). Mon–Fri 10:00–18:00 Detroit.</p>']
    missing_pair = ([f"<li class=\"error\"><b>{e(build.oc.PAIR_EMAILS_TAB)}</b> · no row for {e(c['hook'])}×M{e(c['magnet'])}: "
                     "write its Subject and Email 1</li>"] if c.get('pair_missing') else [])
    if probs or fills or seq['unfilled'] or missing_pair:
        out.append('<div class="gapbox"><h6>Missing before go-live</h6><ul>' + ''.join(missing_pair)
                   + ''.join(prob_li(p) for p in probs)
                   + ''.join(f'<li class="fill">{e(f)}</li>' for f in fills)
                   + ''.join(f'<li class="error">Unfilled in the email: {e(u)}</li>' for u in seq['unfilled']) + '</ul></div>')
    out.append('</div>')
    pair = c.get('pair')
    if pair:
        where = f"{pair['tab']} row {pair['row']}" if pair.get('row') else pair['tab']
        slots = '; '.join(f'{{{{{k}}}}} = "{v}"' for k, v in pair['slots'].items()) or 'none'
        out.append(f'<div class="box"><div class="ph"><b>Email 1, as you wrote it in the sheet</b><span class="note">{e(where)}. '
                   'Code fills only the slots; nobody edits it.</span></div>'
                   f'<pre>Subject: {e(pair["sheet_subject"])}\n\n{e(pair["sheet_body"])}</pre>'
                   f'<p class="note">Filled for the sample lead: {e(slots)}</p></div>')
        note = 'Email 1 is your pair email filled for the sample lead, exactly as it sends. Emails 2–3 are filled by code exactly as they send.'
    else:
        note = ('No Email 1 by pair row yet: email 1 below is the old sheet frame the writer agent would edit. '
                'Emails 2–3 are filled by code exactly as they send.')
    out.append(f'<div class="box"><div class="ph"><b>Preview</b><span class="note">{e(note)}</span></div>')
    if c['stop']:
        out.append(f'<p class="gap">The real prepare code stopped this lead: {e(c["stop"])}</p>')
    out.append(''.join(mail(mm, 'Luka (sales mailbox)') for mm in mails))
    out.append('</div>')
    out.append('<div class="box"><div class="ph"><b>Exactly what each agent gets</b><span class="note">Generated by the real code, word for word.</span></div>')
    if c['prompt']:
        out.append(details('Email 1 writer agent: full prompt for this lead', c['prompt']))
    out.append(details('Reply agent: context it gets when this lead replies', c['reply']))
    out.append('</div></section>')
    return '\n'.join(out)


def row_panel(kind_name, r, spec, extra=''):
    probs = r['problems']
    cells = ''.join(f'<tr><th>{e(label)}</th><td>'
                    + (f'<pre>{e(r["cells"].get(key, ""))}</pre>' if str(r['cells'].get(key, '')).strip()
                       else '<span class="gap">empty</span>') + '</td></tr>' for label, key in spec)
    gap = ('<div class="gapbox"><h6>Missing before go-live</h6><ul>' + ''.join(prob_li(p) for p in probs)
           + ''.join(f'<li class="fill">{e(f)}</li>' for f in r['fills']) + '</ul></div>') if (probs or r['fills']) else ''
    rid = r['id'] if kind_name == 'Hook' else 'M' + r['id']
    n = len(errs(probs))
    b = badge('gaps', f'{n} gaps') if n else badge('live', 'Complete')
    return (f'<section class="panel" id="row-{e(rid)}"><div class="box head"><div class="crumbs">{b} <code>{e(rid)}</code> · {kind_name} row {e(r["row"])} in the sheet</div>'
            f'<h2>{e(r["name"])}</h2><p class="note">{e(r["ruling"])}</p>{gap}</div>'
            f'<div class="box"><div class="ph"><b>Every field, verbatim from the sheet</b></div><table class="kv">{cells}</table></div>'
            f'<div class="box"><div class="ph"><b>What the agents get from this row</b></div>'
            + details('Email 1 writer agent: this row\'s lines in the prompt', r['writer'])
            + details('Reply agent: this row\'s lines in its context', r['reply'])
            + extra + '</div></section>')


def page_all(d):
    hooks = {h['id']: h for h in d['hooks']}
    mags = {m['id']: m for m in d['magnets']}
    cards = d['cards']
    n_gaps = d['strict']['errors']
    n_live = sum(1 for c in cards if card_state(d, c, hooks, mags)[0] == 'live')
    items, panels = [], []
    items.append('<div class="grp">Start here: sheet rows</div>')
    for h in d['hooks']:
        n = len(errs(h['problems']))
        items.append(f'<a class="it" href="#row-{e(h["id"])}" data-k="{"gaps" if n else "live"}"><div class="t">{e(h["name"])}'
                     f'{badge("gaps", f"{n} gaps") if n else badge("live", "ok")}</div><div class="id">{e(h["id"])} · hook</div></a>')
        panels.append(row_panel('Hook', h, build.HOOK_FIELDS))
    for m in d['magnets']:
        n = len(errs(m['problems']))
        items.append(f'<a class="it" href="#row-M{e(m["id"])}" data-k="{"gaps" if n else "live"}"><div class="t">{e(m["name"])}'
                     f'{badge("gaps", f"{n} gaps") if n else badge("live", "ok")}</div><div class="id">M{e(m["id"])} · magnet</div></a>')
        extra = details('Delivery agent: what it gets after a yes (no link in Reply context)', m['delivery']) if m.get('delivery') else ''
        panels.append(row_panel('Magnet', m, build.MAGNET_FIELDS, extra))
    missing = d['strict'].get('pair_missing') or []
    pair_probs = d['strict']['groups'].get('pairs') or []
    n_pair = len(missing) + len(errs(pair_probs))
    items.append(f'<a class="it" href="#row-pairs" data-k="{"gaps" if n_pair else "live"}"><div class="t">Email 1 by pair'
                 f'{badge("gaps", f"{len(missing)} missing") if missing else badge("live", "ok")}</div>'
                 f'<div class="id">{len(build.LAUNCH_PAIRS) - len(missing)}/{len(build.LAUNCH_PAIRS)} launch pairs written</div></a>')
    lis = ([] if d.get('pair_tab') else ['<li class="error">The sheet has no &#39;Email 1 by pair&#39; tab yet '
                                         '(header: Hook | Magnet | Subject | Email 1 | Notes)</li>'])
    lis += [f'<li class="error"><b>{e(k)}</b> · no row with a Subject and an Email 1</li>' for k in missing]
    lis += [prob_li(p) for p in pair_probs]
    gap = (f'<div class="gapbox"><h6>Missing before go-live</h6><ul>{"".join(lis)}</ul></div>' if lis
           else '<p class="note">Every launch pair has its email 1.</p>')
    panels.append(f'<section class="panel" id="row-pairs"><div class="box head"><div class="crumbs">'
                  f'{badge("gaps", f"{len(missing)} missing") if missing else badge("live", "Complete")} '
                  f'<code>Email 1 by pair</code> · sheet tab</div><h2>Email 1 by pair</h2>'
                  '<p class="note">Your ruling 2026-10-30: email 1 is written once per hook × magnet pair, by you; '
                  'code changes nothing but the slots {{first_name}}, {{company}}, {{listing_name}}, '
                  '{{listing_age}}, {{hiring_role}}.</p>' + gap + '</div></section>')
    for hid, h in hooks.items():
        cs = [c for c in cards if c['hook'] == hid]
        items.append(f'<div class="grp">{e(hid)} · {e(h["name"])} <span>{len(cs)}</span></div>')
        for c in cs:
            kind, label, _ = card_state(d, c, hooks, mags)
            m = mags[c['magnet']]
            subj = c['sequence']['mails'][0]['subject'] if c['sequence'] and c['sequence']['mails'] else ''
            items.append(f'<a class="it" href="#{e(c["id"])}" data-k="{kind}"><div class="t">{e(m["name"])} {badge(kind, label)}</div>'
                         f'<div class="id">{e(c["hook"])}×M{e(c["magnet"])} · {e(c["level"])}</div>'
                         f'<div class="sub">{e(c["sample"]["job_title"])} · {e(subj)}</div></a>')
            panels.append(card_panel(d, c, hooks, mags))
    first = cards[0]['id'] if cards else ''
    css = CSS
    js = JS.replace('__FIRST__', json.dumps(first))
    return f'''<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Sales Email Library</title><style>{css}</style></head><body class="light"><div class="wrap">
<header><div><h1>Sales Email Library</h1><p class="lede">Every sales email in your launch set (3 hooks, 5 magnets, L4 and L3), built by the real code from the Outreach Copy sheet with a fake sample lead. Read-only: nothing exported or sent. Sheet read {e(_when(d["meta"].get("fetched_at", "")))}.</p></div>
<div class="stats"><div><b>{len(cards)}</b>emails (10 pairs × L4/L3)</div><div><b>{n_live}</b>live on the sheet</div><div><b>{n_gaps}</b>gaps before go-live</div><div><b>{len(d["hooks"])}·{len(d["magnets"])}</b>hooks · magnets</div></div></header>
<div class="bar"><div class="seg"><button data-f="all" class="on">All</button><button data-f="live">Live</button><button data-f="gaps">Gaps</button></div>
<input id="q" placeholder="Search hook, magnet, subject, level"></div>
<div class="cols"><nav id="list">{"".join(items)}</nav><main id="panes">{"".join(panels)}</main></div></div>
<script>{js}</script></body></html>'''

SAMPLE_FILL = {'first_name': 'Jordan', 'company': 'Oakridge', 'listing_name': '2-bed at 412 Oak St',
               'listing_age': '5 weeks', 'hiring_role': 'leasing agent'}


def load_pairs(snap):
    """The 'Email 1 by pair' tab (Luka's per-pair email 1) from the snapshot (fetch.py
    saves it as pair_emails.json); an older snapshot without it reads the tab live once."""
    path = os.path.join(snap, 'pair_emails.json')
    if not os.path.exists(path):
        import subprocess
        out = subprocess.run([os.path.expanduser('~/bin/gsheets'), 'get', '1wXhVf7yY5whP6cWdYVqyMYGA09vVfwzip6xINK9RON8',
                              "'Email 1 by pair'!A1:E50"], check=True, capture_output=True, text=True).stdout
        open(path, 'w').write(out)
    rows = json.load(open(path))
    hdr = [str(c).strip().lower() for c in rows[0]]
    out = []
    for r in rows[1:]:
        r = dict(zip(hdr, [str(c) for c in r] + [''] * (len(hdr) - len(r))))
        if r.get('hook', '').strip():
            r['magnet'] = r['magnet'].strip().lstrip('Mm')
            out.append(r)
    return out


def fill(text):
    for k, v in SAMPLE_FILL.items():
        text = text.replace('{{' + k + '}}', v)
    return text


def emails_of(pr, mags):
    """Raw texts (slots kept) of one thread: e1 from the pair row, e2/e3 from the magnet row."""
    mid = pr['magnet']
    cells = (mags.get(mid) or {}).get('cells') or {}
    return {'e1': {'subject': pr.get('subject', ''), 'body': pr.get('email 1', '')},
            'e2': {'body': cells.get('email 2', '')}, 'e3': {'body': cells.get('email 3', '')}}


def mail_box(key, step, day, subject, body, thread, owner=''):
    note = f'<div class="own">{e(owner)}</div>' if owner else ''
    return (f'<div class="mail" data-key="{e(key)}" data-thread="{e(thread)}" data-step="{e(step)}">'
            f'<div class="mh"><div class="from">Luka (sales mailbox) <span class="edited"></span></div>'
            f'<div class="subj">{e(subject)}</div><div class="day">{e(step)} · Day {day} '
            f'<button class="ed" type="button">Edit</button></div></div>{note}'
            f'<div class="mb">{e(body)}</div></div>')


def thread_panel(d, pr, hooks, mags, idx, raw):
    hid, mid = pr['hook'].strip(), pr['magnet']
    h, m = hooks.get(hid), mags.get(mid)
    c = next((c for c in d['cards'] if c['hook'] == hid and c['magnet'] == mid and c['level'] == 'L4'), None)
    em = emails_of(pr, mags)
    k1, k2, k3 = f'e1:{hid}x{mid}', f'e2:M{mid}', f'e3:M{mid}'
    raw.update({k1: em['e1'], k2: em['e2'], k3: em['e3']})
    subj = fill(em['e1']['subject'])
    gaps = [f'Email {n}' for n, k in ((2, 'e2'), (3, 'e3')) if not em[k]['body'].strip()]
    out = [f'<section class="panel" id="t{idx}">',
           f'<div class="box head"><div class="crumbs"><code>{e(hid)} × M{e(mid)}</code></div>',
           f'<h2>{e(h["name"] if h else hid)} × {e(m["name"] if m else mid)}</h2>',
           '<div class="meta">',
           '<div><h6>Who gets it</h6><p>L4 and L3. Sample lead (fake): Jordan Reyes, CEO at Oakridge; listing 2-bed at 412 Oak St, up 5 weeks.</p></div>',
           f'<div><h6>Why this hook</h6><p>{e(h["ruling"] if h else "")}</p></div>',
           '<div><h6>When it sends</h6><p>Day 0, day 3, day 8, same thread. Mon–Fri 10:00–18:00 Detroit.</p></div>',
           '</div>']
    if pr.get('notes', '').strip():
        out.append(f'<h6>What Claude changed from your blocks</h6><p>{e(pr["notes"])}</p>')
    out.append('</div><div class="box"><div class="ph"><b>The thread</b><span class="note">Click Edit on any email. '
               'You edit the text with its {{slots}}; the card shows it filled for the sample lead. Saved edits wait here until Claude syncs them to the sheet.</span></div>')
    own = f'Email 2 and 3 belong to magnet M{mid}: an edit here changes them in every thread that uses M{mid}.'
    out.append(mail_box(k1, 'Email 1', 0, subj, fill(em['e1']['body']), k1))
    out.append(mail_box(k2, 'Email 2', 3, 'Re: ' + subj, fill(em['e2']['body']) or '(not written yet: click Edit)', k1, own))
    out.append(mail_box(k3, 'Email 3', 8, 'Re: ' + subj, fill(em['e3']['body']) or '(not written yet: click Edit)', k1, own))
    if c:
        out.append(details('Reply agent: what it gets when this lead replies', c['reply']))
    out.append('</div></section>')
    return '\n'.join(out), len(gaps)


def page(d, pairs):
    hooks = {h['id']: h for h in d['hooks']}
    mags = {m['id']: m for m in d['magnets']}
    items, panels, raw, total_gaps = [], [], {}, 0
    last_hook = None
    for i, pr in enumerate(pairs):
        hid, mid = pr['hook'].strip(), pr['magnet']
        if hid != last_hook:
            items.append(f'<div class="grp">{e(hid)} · {e(hooks[hid]["name"] if hid in hooks else hid)}</div>')
            last_hook = hid
        html_, g = thread_panel(d, pr, hooks, mags, i, raw)
        total_gaps += g
        panels.append(html_)
        mname = mags[mid]['name'] if mid in mags else mid
        items.append(f'<a class="it" href="#t{i}" data-e1="e1:{e(hid)}x{e(mid)}" data-e2="e2:M{e(mid)}" data-e3="e3:M{e(mid)}">'
                     f'<div class="t">{e(hid)} × M{e(mid)} <span class="st">'
                     f'{badge("gaps", f"{g} missing") if g else badge("live", "ready")}</span></div>'
                     f'<div class="sub">{e(mname)}</div><div class="id">{e(fill(pr.get("subject", "")))}</div></a>')
    data = json.dumps({'raw': raw, 'sample': SAMPLE_FILL}).replace('</', '<\\/')
    js = JS.replace('__FIRST__', json.dumps('t0'))
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Sales Email Library</title><style>{CSS}</style></head><body class="light"><div class="wrap">
<header><div><h1>Sales Email Library</h1><p class="lede">Your 10 hook × magnet threads, 3 emails each, as they would send to a fake sample lead. Edit any email here; Claude syncs saved edits into the Outreach Copy sheet.</p></div>
<div class="stats"><div><b>{len(pairs)}</b>threads</div><div><b>{len(pairs) * 3}</b>emails</div><div><b id="n-edits">0</b>edits not synced yet</div></div></header>
<div class="bar"><input id="q" placeholder="Search hook, magnet, subject"><span id="save-state" class="note"></span></div>
<div class="cols"><nav id="list">{"".join(items)}</nav><main id="panes">{"".join(panels)}</main></div></div>
<script type="application/json" id="data">{data}</script>
<script>{js}</script></body></html>"""

CSS = '''
:root{--g:#1f7a4d;--gbg:#e7f4ec;--a:#9a5b00;--abg:#fdf1de;--r:#b42318;--rbg:#fdecea;--b:#2456c9;--bbg:#e8eefc}
body{margin:0;background:#f6f7f9;color:#15181d;font:15px/1.5 -apple-system,BlinkMacSystemFont,"Segoe UI",system-ui,sans-serif}
.wrap{max-width:1500px;margin:0 auto;padding:24px 16px}
header{display:flex;justify-content:space-between;gap:24px;flex-wrap:wrap;align-items:flex-start}
h1{font-size:26px;margin:0 0 6px}.lede{margin:0;max-width:720px;color:#4a5160}
.stats{display:flex;gap:28px}.stats div{font-size:13px;color:#4a5160;display:flex;flex-direction:column}.stats b{font:600 22px ui-monospace,Menlo,monospace;color:#15181d}
.bar{display:flex;gap:12px;margin:20px 0 16px;flex-wrap:wrap}.seg{display:flex;background:#eceef2;border-radius:10px;padding:3px}
.seg button{border:0;background:none;padding:7px 14px;border-radius:8px;font:inherit;cursor:pointer;color:#4a5160}.seg button.on{background:#fff;color:#15181d;box-shadow:0 1px 2px #0002}
#q{flex:1;max-width:420px;border:1px solid #d9dce3;border-radius:10px;padding:8px 14px;font:inherit;background:#fff}
.cols{display:grid;grid-template-columns:360px 1fr;gap:24px;align-items:start}
nav{background:#fff;border:1px solid #e3e5ea;border-radius:12px;max-height:calc(100vh - 40px);overflow:auto;position:sticky;top:16px}
.grp{font:600 11.5px/1 system-ui;letter-spacing:.08em;text-transform:uppercase;color:#6b7280;padding:18px 16px 8px;display:flex;justify-content:space-between}
.it{display:block;padding:12px 16px;border-top:1px solid #f0f1f4;color:inherit;text-decoration:none}.it:hover{background:#f7f8fa}.it.sel{background:#eef2fb}
.it .t{font-weight:600;display:flex;justify-content:space-between;gap:8px;align-items:flex-start}.it .id{font:12.5px ui-monospace,Menlo,monospace;color:#6b7280;margin-top:2px}
.it .sub{font-size:13px;color:#4a5160;margin-top:2px}
.badge{font:500 11.5px ui-monospace,Menlo,monospace;padding:2px 8px;border-radius:999px;white-space:nowrap}
.badge::before{content:"●";margin-right:5px;font-size:9px;vertical-align:1px}
.badge.live{background:var(--gbg);color:var(--g)}.badge.todo{background:var(--abg);color:var(--a)}.badge.gaps{background:var(--rbg);color:var(--r)}
.panel{display:none}.panel.show{display:block}
.box{background:#fff;border:1px solid #e3e5ea;border-radius:12px;padding:20px 22px;margin-bottom:16px}
.crumbs{font-size:13.5px;color:#4a5160;display:flex;gap:8px;align-items:center;flex-wrap:wrap}code{font:12.5px ui-monospace,Menlo,monospace}
h2{font-size:22px;margin:10px 0 4px}.subject{color:#4a5160;margin-bottom:14px}.subject b{color:#15181d}
h6{font:600 11.5px/1 system-ui;letter-spacing:.08em;text-transform:uppercase;color:#6b7280;margin:14px 0 6px}
.meta{display:grid;grid-template-columns:repeat(auto-fit,minmax(200px,1fr));gap:4px 24px}.meta p,.box>p{margin:0}
.gapbox{background:var(--rbg);border-radius:10px;padding:4px 14px 10px;margin-top:14px}.gapbox ul{margin:0;padding-left:18px}
.gapbox li.fill{color:var(--a)}.gapbox li.warning{color:#6b7280}.gap{color:var(--r);font-weight:600}.note{color:#6b7280;font-size:13.5px}
.ph{display:flex;gap:14px;align-items:baseline;flex-wrap:wrap;margin-bottom:12px}
.mail{border:1px solid #e3e5ea;border-radius:10px;margin:12px auto;max-width:680px;overflow:hidden}
.mh{background:#f7f8fa;padding:10px 16px;border-bottom:1px solid #eceef2;display:grid;grid-template-columns:1fr auto}
.mh .from{font-weight:600}.mh .subj{grid-column:1}.mh .day{grid-row:1;grid-column:2;white-space:nowrap;font:12.5px ui-monospace,Menlo,monospace;color:#6b7280}
.ed{margin-left:10px;border:1px solid #d9dce3;background:#fff;border-radius:6px;padding:2px 10px;font:12.5px system-ui;cursor:pointer}
.edited{font:500 11.5px ui-monospace,Menlo,monospace;color:var(--b)}.own{font-size:12.5px;color:#6b7280;padding:6px 16px 0}
.mail textarea{width:100%;min-height:260px;border:0;border-top:1px solid #eceef2;padding:14px 18px;font:15px/1.6 Arial,Helvetica,sans-serif;box-sizing:border-box;resize:vertical}
.mail input.subj-in{width:100%;border:1px solid #d9dce3;border-radius:6px;padding:6px 10px;font:inherit;box-sizing:border-box;margin-top:6px}
.acts{display:flex;gap:8px;padding:10px 16px;border-top:1px solid #eceef2;align-items:center}.acts button{border:1px solid #d9dce3;background:#fff;border-radius:8px;padding:6px 14px;font:inherit;cursor:pointer}.acts button.save{background:#15181d;color:#fff;border-color:#15181d}
.mb{padding:16px 18px;white-space:pre-wrap;font:15px/1.6 Arial,Helvetica,sans-serif}
details{border:1px solid #e3e5ea;border-radius:10px;margin:10px 0;padding:10px 14px}summary{cursor:pointer;font-weight:600}
pre{white-space:pre-wrap;margin:10px 0 0;font:12.5px/1.55 ui-monospace,Menlo,monospace;max-height:70vh;overflow:auto}
.kv{border-collapse:collapse;width:100%}.kv th{text-align:left;vertical-align:top;width:170px;padding:8px 10px 8px 0;color:#6b7280;font-weight:600;font-size:13.5px}
.kv td{padding:8px 0;border-top:1px solid #f0f1f4}.kv tr:first-child td{border-top:0}.kv pre{margin:0;font:14px/1.55 -apple-system,system-ui,sans-serif;max-height:none}
@media(max-width:900px){.cols{grid-template-columns:1fr}nav{position:static;max-height:50vh}.stats{gap:16px}}
'''

JS = r'''
(function(){
  var D=JSON.parse(document.getElementById('data').textContent), RAW=D.raw, S=D.sample, edits={};
  var store=window.superset&&window.superset.storage, canSave=false;
  function fill(t){return (t||'').replace(/\{\{(\w+)\}\}/g,function(m,k){return S[k]!==undefined?S[k]:m})}
  function cur(k){return edits[k]||RAW[k]||{body:''}}
  function setState(t){document.getElementById('save-state').textContent=t}
  function render(){
    [].forEach.call(document.querySelectorAll('.mail[data-key]'),function(el){
      if(el.classList.contains('editing'))return;
      var k=el.dataset.key, v=cur(k), s1=fill(cur(el.dataset.thread).subject||'');
      el.querySelector('.subj').textContent=(el.dataset.step==='Email 1'?'':'Re: ')+s1;
      el.querySelector('.mb').textContent=fill(v.body)||'(not written yet: click Edit)';
      el.querySelector('.edited').textContent=edits[k]?'edited, not synced yet':'';
    });
    [].forEach.call(document.querySelectorAll('.it'),function(a){
      var miss=['e2','e3'].filter(function(x){return !(cur(a.dataset[x]).body||'').trim()}).length;
      var ed=['e1','e2','e3'].filter(function(x){return edits[a.dataset[x]]}).length;
      a.querySelector('.st').innerHTML=miss?'<span class="badge gaps">'+miss+' missing</span>':(ed?'<span class="badge todo">edited</span>':'<span class="badge live">ready</span>');
      a.querySelector('.id').textContent=fill(cur(a.dataset.e1).subject||'');
    });
    document.getElementById('n-edits').textContent=Object.keys(edits).length;
  }
  function edit(el){
    var k=el.dataset.key, v=cur(k), isE1=el.dataset.step==='Email 1';
    el.classList.add('editing');
    var mb=el.querySelector('.mb'); mb.style.display='none';
    var box=document.createElement('div'); box.className='editor';
    if(isE1){var si=document.createElement('input');si.className='subj-in';si.value=v.subject||'';si.placeholder='Subject';el.querySelector('.mh').appendChild(si);box._si=si}
    var ta=document.createElement('textarea'); ta.value=v.body||''; box.appendChild(ta);
    var acts=document.createElement('div'); acts.className='acts';
    acts.innerHTML='<button class="save" type="button">Save</button><button class="cancel" type="button">Cancel</button><span class="note">'+(canSave?'Saves to this page. Slots like {{first_name}} stay as written.':'Saving needs this page open in Superset, signed in.')+'</span>';
    box.appendChild(acts); el.appendChild(box); ta.focus();
    function close(){el.classList.remove('editing');box.remove();if(box._si)box._si.remove();mb.style.display='';render()}
    acts.querySelector('.cancel').onclick=close;
    acts.querySelector('.save').onclick=function(){
      var val={body:ta.value}; if(isE1)val.subject=box._si.value;
      if(!canSave){setState('Not saved: open the page in Superset, signed in.');return}
      setState('Saving…');
      store.set(k,val,{scope:'shared'}).then(function(){edits[k]=val;setState('Saved.');close()},function(err){setState('Not saved: '+((err&&err.code)||'error'))});
    };
  }
  document.addEventListener('click',function(ev){var b=ev.target.closest('.ed');if(b){var el=b.closest('.mail');if(!el.classList.contains('editing'))edit(el)}});
  var items=[].slice.call(document.querySelectorAll('.it'));
  function show(id){
    var p=document.getElementById(id); if(!p) return;
    [].forEach.call(document.querySelectorAll('.panel.show'),function(x){x.classList.remove('show')});
    p.classList.add('show');
    items.forEach(function(a){a.classList.toggle('sel',a.getAttribute('href')==='#'+id)});
  }
  function route(){show((location.hash||'').slice(1)||__FIRST__); window.scrollTo(0,0)}
  window.addEventListener('hashchange',route); route();
  document.getElementById('q').addEventListener('input',function(){
    var q=this.value.toLowerCase();
    items.forEach(function(a){a.style.display=(!q||a.textContent.toLowerCase().indexOf(q)>=0)?'':'none'});
  });
  render();
  Promise.resolve(store&&store.ready).then(function(ok){
    canSave=!!ok; if(!ok){setState('Read-only here: open in Superset, signed in, to edit.');return}
    return Promise.all(Object.keys(RAW).map(function(k){
      return store.get(k,{scope:'shared'}).then(function(v){if(v&&typeof v==='object'&&'body' in v)edits[k]=v},function(){});
    })).then(render);
  }).catch(function(){});
})();
'''


def main(argv):
    snap = argv[0]
    out = argv[argv.index('--out') + 1] if '--out' in argv else os.path.join(HERE, 'library.html')
    today = date.fromisoformat(argv[argv.index('--today') + 1]) if '--today' in argv else datetime.now(timezone.utc).date()
    d = build.collect(snap, today)
    doc = page(d, load_pairs(snap))
    for bad in ('<script src', 'fetch(', 'eval(', 'new Function'):
        assert bad not in doc.replace('<script>' + JS.replace('__FIRST__', json.dumps('t0')) + '</script>', ''), bad
    open(out, 'w').write(doc)
    print(f'library {out} · {len(doc):,} bytes · emails {len(d["cards"])} · gaps {d["strict"]["errors"]}')
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
