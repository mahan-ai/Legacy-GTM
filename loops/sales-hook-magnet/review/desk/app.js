const DATA = JSON.parse(document.getElementById('data').textContent);
const C = DATA.config;
const BATCHES = DATA.batches || [];
const $ = (s, el = document) => el.querySelector(s);
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const store = { get(k){ try { return localStorage.getItem('med:'+k) } catch(e){ return null } }, set(k,v){ try { localStorage.setItem('med:'+k, v) } catch(e){} } };

const LEVELS = ['L4','L3','L2','L1'];
const LEVEL_NAME = { L4:'C-suite', L3:'Head of leasing / ops', L2:'Leasing manager', L1:'Leasing agent' };
const START = { L4:'10:00', L3:'10:05', L2:'10:10', L1:'10:15' };
const SAMPLE = { first_name:'Alex', company:'Willow Creek', listing_name:'the 2-bed at Willow Creek' };
const CAP = C.max_drafts || 10;

// ---------- helpers
const hookName = id => (C.hooks[id] && C.hooks[id].name) || id || '';
const magName = id => (C.magnets[id] && C.magnets[id].name) || id || '';
const short = s => String(s || '').replace(/^TEST · /, '');
const levelOf = d => d.level || '';
const lane = name => String(name || '').split('/')[0];
function verdict(d){
  const v = (d.review_head && d.review_head.verifier) || '';
  if (/^fix/i.test(v)) return 'fix';
  if (/^hold/i.test(v)) return 'held';
  if (/^pass/i.test(v)) return 'pass';
  return '';
}
function fill(t, vars){ return String(t || '').replace(/\{\{\s*(\w+)\s*\}\}/g, (m, k) => vars[k] != null ? vars[k] : m); }
function markPlaceholders(html){ return html.replace(/\{\{\s*\w+\s*\}\}/g, m => `<mark class="ph">${m}</mark>`); }
// The magnet's sheet line inside an email 1, merge fields as wildcards. [start, end] or null.
function findMagnet(text, copy, vars){
  if (!copy) return null;
  const filled = fill(copy, vars || {});
  const src = filled.split(/(\{\{\s*\w+\s*\}\})/).map((p, i) => i % 2 ? '.+?' : p.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')).join('');
  const m = new RegExp(src).exec(String(text || ''));
  return m ? [m.index, m.index + m[0].length] : null;
}
// Mark the hook line and the magnet line inside a rendered email 1 body.
function markParts(text, magnetCopy, vars){
  const at = findMagnet(text, magnetCopy, vars);
  if (!at) return esc(text);
  const raw = String(text);
  const before = raw.slice(0, at[0]), mline = raw.slice(at[0], at[1]), after = raw.slice(at[1]);
  const gi = before.lastIndexOf('\n\n');
  const greet = gi >= 0 ? before.slice(0, gi + 2) : '';
  const hook = gi >= 0 ? before.slice(gi + 2) : before;
  return `${esc(greet)}<mark class="h">${esc(hook.trimEnd())}</mark>${hook.endsWith(' ') ? ' ' : ''}<mark class="m">${esc(mline)}</mark>${esc(after)}`;
}
function pill(kind, text){ return `<span class="pill p-${kind}">${esc(text)}</span>`; }
function nonSalesParts(re){
  const lines = String(re || '').split('\n');
  let i = lines.findIndex(l => /^Subject:/.test(l));
  const subject = i >= 0 ? lines[i].replace(/^Subject:\s*/, '') : '';
  const body = i >= 0 ? lines.slice(i + 1).join('\n').replace(/^\n+/, '') : re;
  return { subject, body };
}
const isCanaryBatch = b => /^e2e-/.test(b.batch);
function recBadge(r){
  if (r.parse_error || (r.problems && r.problems.length)) return ['held', 'Problem'];
  if (r.would_push) return ['live', 'Will push'];
  const code = (r.hold && r.hold[0]) || '';
  if (code === 'push:review_pending') return ['draft', r.hook_status === 'draft' ? 'To review' : 'Not approved'];
  return ['held', code.replace(/^push:/, '') || 'Held'];
}
function windowText(s){ return s ? `${s.days || ''} ${s.start || ''}–${s.end || ''} ${s.timezone || ''}`.trim() : ''; }
function poolText(p){ return p ? `${(p.from_names || []).join(', ') || '?'} · one of ${p.mailboxes} mailboxes` : 'unknown pool'; }

// ---------- top bar: what this desk holds, provably
function renderTop(){
  if (!BATCHES.length){ $('#top').innerHTML = ''; return; }
  $('#top').innerHTML = BATCHES.map(b => {
    const rv = b.review || {};
    const others = (b.others || []).length;
    return `<div class="batchline"><span class="bl-main">Batch ${esc(b.batch)} · ${b.records.length} leads · built ${esc(b.built_at)} · fingerprint set <span class="fp">${esc(b.set_hash_short)}</span></span>${b.archived ? pill('held', 'Archived: dispatch refuses it') : ''}</div>
      <div class="capnote">Draft cap: one render run writes at most ${CAP} new drafts (Luka 2026-10-28). This batch's render wrote ${rv.written ?? '?'}${rv.over_cap ? ` · ${rv.over_cap} stopped past the cap` : ' · none stopped past the cap'}.${others ? ` Plus ${others} other-lane pick${others > 1 ? 's' : ''} (email 1 only, not in the fingerprint set).` : ''}</div>`;
  }).join('');
}

// ---------- items
const items = [];
items.push({ id:'guide', group:'Start here', title:'How a magnet email is built', sub:'Subject, hook line, magnet line, emails 2–3, schedule', badge:['live', C.version], kind:'guide' });
for (const p of C.live_pairs){
  items.push({ id:'pair-'+p.key, group:'TEST pairs · Live', title:`${hookName(p.hook)} × ${short(magName(p.magnet))}`, sub:`${p.key} · levels ${p.levels.join(', ')}`, badge:['live','Live'], kind:'pair', pair:p, levels:p.levels });
}
for (const id of ['H92','H93']){
  const h = C.hooks[id]; if (!h) continue;
  for (const mid of ['90','91']){
    const p = { key:`${id}x${mid}`, hook:id, magnet:mid, levels:h.levels, always:h.signal==='none' };
    items.push({ id:'pair-'+p.key, group:'Stage 3 · Idea', title:`${h.name} × ${short(magName(mid))}`, sub:`${p.key} · goes Live at the stage-3 swap`, badge:['idea','Idea'], kind:'pair', pair:p, levels:p.levels });
  }
}
const pairOf = r => r.hook_id ? `${r.hook_id}x${r.magnet_id}` : 'no pair';
for (const b of BATCHES){
  const grp = isCanaryBatch(b) ? `Exerciser canaries · ${b.batch}` : `Batch ${b.batch} · full sequences`;
  const recs = b.records.slice().sort((x,y) => pairOf(x).localeCompare(pairOf(y)) || LEVELS.indexOf(x.level) - LEVELS.indexOf(y.level) || String(x.name).localeCompare(String(y.name)));
  for (const r of recs){
    items.push({ id:`r-${b.batch}-${r.record_id}`, group:grp, subgroup:pairOf(r), title:`${r.name}${r.firm ? ` · ${r.firm}` : ''}`,
      sub:`“${r.subject || '(no subject)'}” · ${r.title || ''}`, idline:`${r.level} · ${r.email || ''}`, badge:recBadge(r), kind:'rec', rec:r, batch:b, levels:[r.level] });
  }
  for (const d of (b.others || [])){
    const v = verdict(d);
    items.push({ id:`o-${b.batch}-${d.record_id}`, group:`Batch ${b.batch} · other lanes (email 1 only)`, subgroup:lane(d.campaign_name), title:`${d.first_name||''} ${d.last_name||''}`.trim() + (d.company ? ` · ${d.company}` : ''),
      sub:d.title || '', idline:`${levelOf(d)} · ${lane(d.campaign_name)}`, badge: v === 'fix' ? ['fix','Verifier fixed'] : v === 'held' ? ['held','Held'] : ['draft','Draft'], kind:'other', draft:d, batch:b, levels:[levelOf(d)] });
  }
}
const threads = (DATA.dev_threads || []).slice().sort((a,b) => a.seed.localeCompare(b.seed));
for (const t of threads){
  const sent = t.messages.filter(m => m.type === 'SENT').length, rep = t.messages.filter(m => m.type === 'REPLY').length;
  const lv = (t.seed.match(/-l(\d)-/)||[])[1];
  items.push({ id:'t-'+t.seed, group:'Dev test threads · sent', title:t.seed, sub:`${t.campaign} · ${sent} sent${rep?` · ${rep} reply`:''}`, badge: sent ? ['sent', `${sent}/3 sent`] : ['wait','Queued'], kind:'thread', thread:t, levels: lv ? ['L'+lv] : [] });
}

// ---------- state
const state = { q:'', level:'All', sel: store.get('sel') || 'guide', step:'all', device:'desktop', parts:true, plev:null };
if (!items.some(i => i.id === state.sel)) state.sel = (items.find(i => i.kind === 'rec') || items[0]).id;
try { const h = decodeURIComponent(location.hash.slice(1)); if (h && items.some(i => i.id === h)) state.sel = h; } catch(e){}

// ---------- nav
function renderChips(){
  $('#lv').innerHTML = ['All', ...LEVELS].map(l => `<button class="chip" aria-pressed="${state.level===l}" data-l="${l}">${l}</button>`).join('');
}
function hayOf(it){
  const r = it.rec;
  return [it.title, it.sub, it.subgroup, it.group, it.idline,
    r && [r.email, r.campaign_name, r.hook_id, r.magnet_id, hookName(r.hook_id), magName(r.magnet_id), ...(r.steps || []).map(s => s.subject + ' ' + s.body)].join(' '),
    it.draft && it.draft.review_email, it.thread && JSON.stringify(it.thread.messages)].join(' ').toLowerCase();
}
function matches(it){
  if (state.level !== 'All' && it.levels && it.levels.length && !it.levels.includes(state.level)) return false;
  if (state.level !== 'All' && it.kind === 'guide') return true;
  if (!state.q) return true;
  return hayOf(it).includes(state.q.toLowerCase());
}
function renderList(){
  const vis = items.filter(matches);
  let html = '', g = null, sg = null;
  const counts = {}; vis.forEach(i => counts[i.group] = (counts[i.group]||0) + 1);
  for (const it of vis){
    if (it.group !== g){ g = it.group; sg = null; html += `<div class="group"><span>${esc(g)}</span><span>${counts[g]}</span></div>`; }
    if (it.subgroup && it.subgroup !== sg && (it.kind === 'rec' || it.kind === 'other')){ sg = it.subgroup; html += `<div class="subgroup">${esc(/x/.test(sg) && it.kind === 'rec' ? `${sg} · ${short(hookName(sg.split('x')[0]))} × ${short(magName(sg.split('x')[1]))}` : sg)}</div>`; }
    html += `<button class="item" data-id="${esc(it.id)}" aria-current="${it.id===state.sel}"><span class="t">${esc(it.title)}</span>${pill(it.badge[0], it.badge[1])}<span class="s">${esc(it.sub||'')}</span>${it.idline?`<span class="id">${esc(it.idline)}</span>`:''}</button>`;
  }
  $('#list').innerHTML = html || '<div class="empty">Nothing matches. Clear the search or pick All levels.</div>';
  const sales = BATCHES.reduce((n, b) => n + b.records.length, 0), other = BATCHES.reduce((n, b) => n + (b.others || []).length, 0);
  $('#foot').textContent = `${sales} sales leads · ${other} other lanes · ${threads.length} dev threads · data ${DATA.generated_at}`;
}

// ---------- preview pieces
function mailHTML({ from, to, subject, day, body }, phone){
  return `<article class="mail ${phone?'phone':''}"><div class="mail-head"><span class="day">${esc(day||'')}</span><span class="from">${esc(from)}</span><span class="row">to ${esc(to)}</span><span class="row">${subject}</span></div><div class="mail-body">${body}</div></article>`;
}
function seg(name, opts, cur, disabled=[]){
  return `<div class="seg" role="group" aria-label="${esc(name)}">${opts.map(([v,l]) => `<button data-${name}="${v}" aria-pressed="${String(cur)===String(v)}" ${disabled.includes(v)?'disabled':''}>${esc(l)}</button>`).join('')}</div>`;
}
const FROM = 'Luka Eric <one of 136 rotating inboxes>';

// emails: [{label, make(phone) -> mail}] ; state.step is 'all' or an index
function previewCard(emails, opts){
  const phone = state.device === 'phone';
  if (state.step !== 'all' && !emails[state.step]) state.step = 'all';
  if (emails.length === 1) state.step = 0;
  const stepOpts = emails.length > 1 ? [['all','Full sequence'], ...emails.map((e,i) => [i, e.label])] : [];
  const legend = opts.parts && state.parts ? `<div class="legend"><span><i style="background:var(--hook)"></i>Hook line (written per person)</span><span><i style="background:var(--magnet)"></i>Magnet line (word for word from the sheet)</span>${opts.ph ? '<span><i style="background:var(--ph)"></i>Merge field</span>' : ''}</div>` : '';
  const stage = state.step === 'all'
    ? `<div class="stack">${emails.map(e => `<div class="stack-label">${esc(e.stackLabel || e.label)}</div>${mailHTML(e.make(phone), phone)}`).join('')}</div>`
    : mailHTML(emails[state.step].make(phone), phone);
  return `<section class="card"><div class="prev-head"><h2>${esc(opts.title || 'Preview')}</h2><div class="ctrls">${stepOpts.length ? seg('step', stepOpts, state.step) : ''}${opts.parts?seg('parts',[[1,'Marked'],[0,'Clean']], state.parts?1:0):''}${seg('device',[['desktop','Desktop'],['phone','Phone']], state.device)}<button class="btn" id="copy">Copy text</button></div></div>
    ${opts.note ? `<p class="note">${opts.note}</p>` : ''}${legend}<div class="stage">${stage}</div></section>`;
}

// ---------- detail views
function vGuide(){
  const p = C.live_pairs;
  return `<section class="card"><div class="crumbs">${pill('live','Live')} <span>outreach copy ${esc(C.version)}</span><span>· exported ${esc(String(C.exported_at).slice(0,16).replace('T',' '))} UTC</span></div>
  <h2 class="title">How a magnet email is built</h2>
  <div class="prose">
    <p>Every sales email 1 is the same frame. Only one line is written per person. The rest comes word for word from the Outreach Copy sheet. Each lead on this desk shows the exact text dispatch pushes into Smartlead (plain text, tracking off), read from Attio when the desk was built.</p>
    <div class="flow"><span>Subject (from the hook row)</span><span class="arrow">→</span><span>Hi {{first_name}},</span><span class="arrow">→</span><span style="background:var(--hook);color:var(--hook-ink)">Hook line · written per person</span><span class="arrow">→</span><span style="background:var(--magnet);color:var(--magnet-ink)">Magnet line · from the sheet</span><span class="arrow">→</span><span>Best, Luka</span></div>
    <p><code>${esc(C.email_1_frame)}</code></p>
    <h3>Emails 2 and 3</h3><p>Pre-written per magnet in the sheet (columns Email 2 and Email 3), filled with the person's first name and short firm name. The campaign leaves their subject blank, so Smartlead sends them as replies in the same thread (“RE: &lt;subject&gt;”), from the same mailbox as email 1.</p>
    <h3>When it sends</h3>
    <div class="tbl-wrap"><table><thead><tr><th>Step</th><th>Day</th><th>Window (America/Detroit, Mon–Fri)</th></tr></thead><tbody>
      <tr><td>Email 1</td><td>Day 0</td><td rowspan="3">L4 from 10:00 · L3 10:05 · L2 10:10 · L1 10:15, until 18:00</td></tr><tr><td>Email 2</td><td>Day 3</td></tr><tr><td>Email 3</td><td>Day 8</td></tr></tbody></table></div>
    <h3>Draft cap</h3><p>One render run writes at most ${CAP} new drafts (Luka 2026-10-28: “moving forward maximum of 10 drafts”). Picks past the cap stop as <code>review:over_cap</code> and get no draft. The bar at the top says how many each batch's render wrote and stopped.</p>
    <h3>The fingerprint set</h3><p>Each lead's 4 pushed fields (subject, emails 1–3) are hashed. The set hash at the top covers every lead, campaign, address and text. Right before approval, <code>send_records.py &lt;B&gt; --compare data.json</code> re-reads Attio and must report 0 changed, added or removed, so what gets approved is exactly what was reviewed here.</p>
    <h3>Live TEST pairs and the levels they reach</h3>
    <div class="tbl-wrap"><table><thead><tr><th>Pair</th><th>Hook</th><th>Magnet</th><th>Levels</th><th>Fits</th></tr></thead><tbody>
      ${p.map(x => `<tr><td class="mono">${x.key}</td><td>${esc(hookName(x.hook))}</td><td>${esc(magName(x.magnet))}</td><td class="mono">${x.levels.join(' ')}</td><td>${x.always ? 'everyone (no signal needed)' : 'needs a listing up 30–69 days'}</td></tr>`).join('')}
    </tbody></table></div>
    <h3>What is on this page</h3>
    <p><b>TEST pairs</b> show each pair as a template with a sample person. <b>Batch … full sequences</b> are the real leads of each batch: all three emails as Smartlead will hold them. <b>Other lanes</b> (podcast, advice) show email 1 only. <b>Exerciser canaries</b> are our own test people.${threads.length ? ' <b>Dev test threads</b> are what Smartlead actually sent to our own e2e inbox.' : ''}</p>
  </div></section>`;
}
function vPair(it){
  const p = it.pair, h = C.hooks[p.hook], m = C.magnets[p.magnet];
  if (!state.plev || !p.levels.includes(state.plev)) state.plev = p.levels[0];
  const vars = { ...SAMPLE };
  const subject = fill(h.subject, vars);
  const hookLine = h.example || '(hook line written per person)';
  const body1 = `Hi ${vars.first_name},\n\n${hookLine} ${fill(m.copy, vars)}\n\nBest,\nLuka`;
  const to = `${vars.first_name} · ${LEVEL_NAME[state.plev]} at ${vars.company}`;
  const e = [
    { label:'Email 1', stackLabel:'Day 0 · Email 1', make: phone => ({ from: FROM, to, subject: `Subject: <b>${esc(subject)}</b>`, day: `Day 0 · ${START[state.plev]}`, body: state.parts ? markPlaceholders(markParts(body1, m.copy, vars)) : esc(body1) }) },
    { label:'Email 2', stackLabel:'Day 3 · Email 2', make: phone => ({ from: FROM, to, subject: `Subject: <b>RE: ${esc(subject)}</b>`, day: 'Day 3', body: state.parts ? markPlaceholders(esc(m.email_2)) : esc(fill(m.email_2, vars)) }) },
    { label:'Email 3', stackLabel:'Day 8 · Email 3', make: phone => ({ from: FROM, to, subject: `Subject: <b>RE: ${esc(subject)}</b>`, day: 'Day 8', body: state.parts ? markPlaceholders(esc(m.email_3)) : esc(fill(m.email_3, vars)) }) },
  ];
  const inBatch = BATCHES.flatMap(b => b.records).filter(r => pairOf(r) === p.key);
  const byL = LEVELS.map(l => `${l} ${inBatch.filter(r => r.level === l).length}`).join(' · ');
  const asset = (m.assets||[]).map(a => C.assets[a]).filter(Boolean)[0];
  return `<section class="card"><div class="crumbs">${pill(it.badge[0], it.badge[1])}<span>${esc(p.key)}</span><span>· ${p.always ? 'fits everyone' : 'signal: ' + esc(h.signal)}</span></div>
    <h2 class="title">${esc(h.name)} × ${esc(m.name)}</h2>
    <p class="subj">Subject: <b>${esc(h.subject)}</b></p>
    <dl class="meta">
      <div><dt>Who gets it</dt><dd>${p.levels.map(l => `${l} ${LEVEL_NAME[l]}`).join('<br>')}</dd></div>
      <div><dt>Research must find</dt><dd>${esc(h.signal_text || h.signal)}${h.criteria_text ? `<br><span class="mono">${esc(h.criteria_text)}</span>` : ''}</dd></div>
      <div><dt>Leads on this desk</dt><dd class="mono">${inBatch.length} · ${byL}</dd></div>
      <div><dt>What they get</dt><dd>${esc(m.what_they_get)}</dd></div>
      <div class="wide"><dt>How to write the hook line</dt><dd>${esc(h.how_to_write)}</dd></div>
      <div class="wide"><dt>Reply context (the reply agent reads this)</dt><dd>${esc(m.reply_context)}</dd></div>
      ${asset ? `<div class="wide"><dt>Follow-up asset</dt><dd>${esc(asset.name)} — ${esc(asset.what||'')}${asset.link ? ` · <a href="${esc(asset.link)}" target="_blank" rel="noopener">${esc(asset.link)}</a>` : ''}</dd></div>` : ''}
    </dl></section>
    ${previewCard(e, { parts:true, ph:true, note:`Sample person “${SAMPLE.first_name}” at “${SAMPLE.company}”. The hook line shown is the sheet's Example; real drafts get one written per person. Level: ${seg('plev', p.levels.map(l=>[l,l]), state.plev)}` })}`;
}
function vRec(it){
  const r = it.rec, b = it.batch, camp = (b.campaigns || {})[r.campaign_id] || {};
  const pool = r.sender_pool || {}, sch = r.schedule || {};
  const m = C.magnets[r.magnet_id] || {};
  const from = poolText(pool);
  const to = `${r.name} <${r.email || '?'}>`;
  const multi = (r.steps || []).some(s => s.variant);
  const emails = (r.steps || []).map(st => {
    const label = `Email ${st.step}${st.variant}`;
    const when = st.step === 1 ? `Day ${st.day} · ${windowText(sch)}` : `Day ${st.day} · ${st.threaded ? 'reply in the same thread' : 'new thread'}`;
    return { label, stackLabel:`Day ${st.day} · ${label}${st.threaded ? ' · reply in the same thread' : ''}`,
      make: phone => ({ from, to, subject: `Subject: <b>${esc(st.subject)}</b>`, day: when,
        body: st.step === 1 && !st.variant && state.parts ? markParts(st.body, m.copy) : esc(st.body) }) };
  });
  const warn = [];
  if (r.parse_error) warn.push(['bad', `Email 1 does not parse: ${r.parse_error}. Dispatch holds this lead.`]);
  for (const p of (r.problems || [])) warn.push(['bad', p]);
  for (const st of (r.steps || [])) if (st.unfilled && st.unfilled.length) warn.push(['bad', `Email ${st.step}: merge field left unfilled: ${st.unfilled.join(', ')}`]);
  if (m.copy && r.email_1 && !findMagnet(r.email_1, m.copy)) warn.push(['warn', `Email 1 does not carry magnet ${r.magnet_id}'s sheet line word for word (edited, or the magnet was changed after the render). Emails 2–3 are magnet ${r.magnet_id}'s.`]);
  if (r.config_version && r.config_version !== C.version) warn.push(['warn', `Rendered with outreach copy ${r.config_version}; the sheet export now is ${C.version}.`]);
  if (multi) warn.push(['warn', 'This campaign has A/B variants: Smartlead picks one per lead. All are shown.']);
  const hold = r.would_push ? 'would push today' : `held today: ${(r.hold || []).join(' · ')}`;
  return `<section class="card"><div class="crumbs">${pill(it.badge[0], it.badge[1])}<span>${esc(b.batch)}</span><span>· ${esc(r.level)} ${esc(LEVEL_NAME[r.level] || '')}</span><span>· hook_status ${esc(r.hook_status || 'none')}</span>${r.luka_edit ? pill('fix', 'Luka edited email 1') : ''}</div>
    <h2 class="title">${esc(r.name)}${r.firm ? ` · ${esc(r.firm)}` : ''}</h2>
    <p class="subj">Subject: <b>${esc(r.subject || '')}</b> <span class="mono">· fp ${esc(String(r.fingerprint).slice(0, 12))}</span></p>
    ${warn.length ? `<ul class="warns">${warn.map(([k, t]) => `<li class="w-${k}">${esc(t)}</li>`).join('')}</ul>` : ''}
    <dl class="meta">
      <div><dt>To</dt><dd>${esc(r.name)}<br>${esc(r.title || '')}<br><span class="mono">${esc(r.email || '')}</span></dd></div>
      <div><dt>Campaign</dt><dd class="mono">${esc(r.campaign_name)}<br>id ${esc(r.campaign_id)} · ${esc(camp.status || '')}</dd></div>
      <div><dt>Sender</dt><dd>${esc((pool.from_names || []).join(', '))}, one of ${esc(pool.mailboxes)} mailboxes on ${esc(pool.domains)} domains. Smartlead picks it at send time${pool.ai_esp_matching ? ' (ESP matching on)' : ''}; emails 2–3 come from the same mailbox.</dd></div>
      <div><dt>When it sends</dt><dd>Day ${(sch.step_days || []).join(' / ')}<br>${esc(windowText(sch))}<br><span class="mono">${camp.plain_text ? 'plain text' : 'HTML'} · open ${camp.open_tracking ? 'on' : 'off'} · links ${camp.link_tracking ? 'on' : 'off'}</span></dd></div>
      <div><dt>Hook</dt><dd>${esc(r.hook_id || '—')}<br>${esc(hookName(r.hook_id))}</dd></div>
      <div><dt>Magnet</dt><dd>${esc(r.magnet_id || '—')}<br>${esc(magName(r.magnet_id))}</dd></div>
      <div class="wide"><dt>Dispatch</dt><dd class="mono">${esc(hold)}</dd></div>
    </dl></section>
    ${previewCard(emails, { title:'Full sequence', parts:true, note:`Exactly what Smartlead will hold for this lead: the 4 fields dispatch pushes, read from Attio at ${esc(b.built_at)}, placed into the campaign's ${emails.length} steps. Plain text, as sent.` })}`;
}
function vOther(it){
  const d = it.draft, b = it.batch;
  const to = `${d.first_name||''} ${d.last_name||''}`.trim() + (d.title ? ` · ${d.title}` : '') + (d.company ? ` · ${d.company}` : '');
  const p = nonSalesParts(d.review_email);
  const emails = [{ label:'Email 1', make: phone => ({ from: FROM, to, subject: `Subject: <b>${esc(p.subject)}</b>`, day: 'Day 0', body: esc(p.body) }) }];
  const v = verdict(d), vh = (d.review_head && d.review_head.verifier) || '';
  return `<section class="card"><div class="crumbs">${pill(it.badge[0], it.badge[1])}<span>${esc(b.batch)}</span><span>· ${esc(levelOf(d))}</span><span>· hook_status ${esc(d.hook_status||'')}</span></div>
    <h2 class="title">${esc(`${d.first_name||''} ${d.last_name||''}`.trim())}${d.company ? ` · ${esc(d.company)}` : ''}</h2>
    <p class="subj">Subject: <b>${esc(p.subject)}</b></p>
    <dl class="meta">
      <div><dt>Who gets it</dt><dd>${esc(d.title||'')}<br>${esc(levelOf(d))} ${esc(LEVEL_NAME[levelOf(d)]||'')}</dd></div>
      <div><dt>Campaign</dt><dd class="mono">${esc(d.campaign_name)}</dd></div>
      <div><dt>When it sends</dt><dd>with its lane</dd></div>
      ${vh ? `<div class="wide"><dt>Verifier</dt><dd>${v ? pill(v === 'fix' ? 'fix' : v === 'held' ? 'held' : 'live', v) + ' ' : ''}${esc(vh.replace(/^(pass|fix|hold):\s*/i,''))}</dd></div>` : ''}
    </dl></section>
    ${previewCard(emails, { parts:false, note:'Podcast and advice lanes keep their campaign\'s own copy; only email 1 is personalised, so only it is shown. Not in the fingerprint set.' })}`;
}
function vThread(it){
  const t = it.thread;
  const msgs = t.messages.map(mm => phone => ({ from: mm.type === 'REPLY' ? 'Reply from the seed inbox' : FROM.replace('<one of 136 rotating inboxes>', '(dev sender)'), to: t.seed, subject: `Subject: <b>${esc(mm.subject||'')}</b>`, day: `${mm.type} · ${String(mm.time||'').replace('T',' ').slice(0,16)} UTC`, body: esc(mm.text) }));
  const phone = state.device === 'phone';
  return `<section class="card"><div class="crumbs">${pill(it.badge[0], it.badge[1])}<span>${esc(t.campaign)}</span><span>· ${esc(t.status)}</span></div>
    <h2 class="title">${esc(t.seed)}</h2>
    <p class="subj">What Smartlead actually sent to our own e2e inbox, oldest first. Seeds ending <span class="mono">-b1</span> carry a real stage-1 draft; the others are exerciser canaries or rehearsal leads.</p></section>
    <section class="card"><div class="prev-head"><h2>Sent messages</h2><div class="ctrls">${seg('device',[['desktop','Desktop'],['phone','Phone']], state.device)}<button class="btn" id="copy">Copy text</button></div></div>
    <div class="stage"><div class="stack">${msgs.length ? msgs.map(f => mailHTML(f(phone), phone)).join('') : '<p class="empty">Queued in Smartlead; nothing sent yet.</p>'}</div></div></section>`;
}

let current = null;
function renderDetail(){
  const it = items.find(i => i.id === state.sel) || items[0];
  current = it;
  const html = it.kind === 'guide' ? vGuide() : it.kind === 'pair' ? vPair(it) : it.kind === 'rec' ? vRec(it) : it.kind === 'other' ? vOther(it) : vThread(it);
  $('#detail').innerHTML = html;
}
function shownText(){
  return [...$('#detail').querySelectorAll('.mail')].map(m => {
    const rows = [...m.querySelectorAll('.mail-head .row')].map(x => x.textContent);
    return `${rows[1] || ''}\n\n${m.querySelector('.mail-body').textContent}`;
  }).join('\n\n— — —\n\n');
}

// ---------- events
document.addEventListener('click', e => {
  const b = e.target.closest('button'); if (!b) return;
  if (b.dataset.l){ state.level = b.dataset.l; renderChips(); renderList(); return; }
  if (b.dataset.id){ state.sel = b.dataset.id; state.step = 'all'; store.set('sel', state.sel); renderList(); renderDetail(); if (window.innerWidth <= 860) $('#detail').scrollIntoView({behavior:'smooth', block:'start'}); return; }
  if (b.dataset.step !== undefined && !b.disabled){ state.step = b.dataset.step === 'all' ? 'all' : +b.dataset.step; renderDetail(); return; }
  if (b.dataset.device){ state.device = b.dataset.device; renderDetail(); return; }
  if (b.dataset.parts !== undefined){ state.parts = b.dataset.parts === '1'; renderDetail(); return; }
  if (b.dataset.plev){ state.plev = b.dataset.plev; renderDetail(); return; }
  if (b.id === 'copy'){
    const text = shownText();
    const done = () => { b.textContent = 'Copied'; setTimeout(() => b.textContent = 'Copy text', 1400); };
    try { navigator.clipboard.writeText(text).then(done, () => { selectText(); }); } catch(err){ selectText(); }
  }
});
function selectText(){ const el = $('#detail .stage'); if (!el) return; const r = document.createRange(); r.selectNodeContents(el); const s = getSelection(); s.removeAllRanges(); s.addRange(r); }
$('#q').addEventListener('input', e => { state.q = e.target.value.trim(); renderList(); });
document.addEventListener('keydown', e => {
  if (e.target.id === 'q') return;
  if (e.key !== 'ArrowDown' && e.key !== 'ArrowUp') return;
  const vis = items.filter(matches); const i = vis.findIndex(x => x.id === state.sel);
  const n = vis[Math.max(0, Math.min(vis.length - 1, i + (e.key === 'ArrowDown' ? 1 : -1)))];
  if (n && n.id !== state.sel){ e.preventDefault(); state.sel = n.id; state.step = 'all'; store.set('sel', n.id); renderList(); renderDetail(); const el = document.querySelector(`.item[data-id="${CSS.escape(n.id)}"]`); if (el) el.scrollIntoView({block:'nearest'}); }
});
$('#ver').textContent = C.version;
renderTop(); renderChips(); renderList(); renderDetail();
