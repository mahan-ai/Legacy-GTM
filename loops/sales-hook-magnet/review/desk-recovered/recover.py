"""Replay Write/Edit tool calls on scratchpad files from session transcripts, in timestamp order."""
import json, glob, os, sys
BASE = '/Users/lukaeric/.claude/projects/-Users-lukaeric--superset-projects-gtm-hub/0d79e57f-e957-4a3d-af93-8693f4c48f6e'
SP = '/private/tmp/claude-501/-Users-lukaeric--superset-projects-gtm-hub/0d79e57f-e957-4a3d-af93-8693f4c48f6e/scratchpad/'
OUT = sys.argv[1]
want = sys.argv[2:]  # relative path prefixes under scratchpad, e.g. email-review/
files = [BASE + '.jsonl'] + glob.glob(BASE + '/subagents/**/*.jsonl', recursive=True)
ops = []
bash_touch = {}
for f in files:
    for line in open(f, errors='replace'):
        try: r = json.loads(line)
        except Exception: continue
        ts = r.get('timestamp', '')
        msg = r.get('message') or {}
        for b in (msg.get('content') or []) if isinstance(msg.get('content'), list) else []:
            if b.get('type') != 'tool_use': continue
            inp = b.get('input') or {}
            p = inp.get('file_path', '')
            if b.get('name') in ('Write', 'Edit') and p.startswith(SP):
                rel = p[len(SP):]
                if any(rel.startswith(w) for w in want):
                    ops.append((ts, b['name'], rel, inp, os.path.basename(f)))
            if b.get('name') == 'Bash':
                c = inp.get('command', '')
                for w in want:
                    if SP + w in c and ('>' in c or 'sed -i' in c or 'cp ' in c or 'mv ' in c):
                        bash_touch.setdefault(w, []).append((ts, c[:160]))
ops.sort(key=lambda x: x[0])
state, fails = {}, []
for ts, name, rel, inp, src in ops:
    if name == 'Write':
        state[rel] = inp.get('content', '')
    else:
        cur = state.get(rel)
        if cur is None:
            fails.append((ts, rel, 'edit before any write', src)); continue
        old, new = inp.get('old_string', ''), inp.get('new_string', '')
        if old not in cur:
            fails.append((ts, rel, 'old_string not found', src)); continue
        state[rel] = cur.replace(old, new) if inp.get('replace_all') else cur.replace(old, new, 1)
for rel, txt in state.items():
    p = os.path.join(OUT, rel); os.makedirs(os.path.dirname(p), exist_ok=True); open(p, 'w').write(txt)
print('ops', len(ops), 'files', len(state), 'edit failures', len(fails))
for x in fails[:20]: print('  FAIL', x)
for rel in sorted(state): print('  ', rel, len(state[rel]))
for w, l in bash_touch.items():
    print('bash writes touching', w, len(l))
    for ts, c in l[-8:]: print('   ', ts, c)

# ---- pass 2: interleave python-heredoc file rewrites run inside email-review/
import re, subprocess
ops2 = []
for f in files:
    for line in open(f, errors='replace'):
        try: r = json.loads(line)
        except Exception: continue
        ts = r.get('timestamp', ''); msg = r.get('message') or {}
        for b in (msg.get('content') or []) if isinstance(msg.get('content'), list) else []:
            if b.get('type') != 'tool_use': continue
            inp = b.get('input') or {}
            if b.get('name') in ('Write', 'Edit') and inp.get('file_path', '').startswith(SP):
                rel = inp['file_path'][len(SP):]
                if any(rel.startswith(w) for w in want): ops2.append((ts, b['name'], rel, inp))
            elif b.get('name') == 'Bash':
                c = inp.get('command', '')
                m = re.search(r"cd (\S*/scratchpad/email-review/?) && python3 - <<'EOF'\n(.*?)\nEOF", c, re.S)
                if m and ("'w')" in m.group(2) or '"w")' in m.group(2)) and 'tools.' not in m.group(2) and 'import tools' not in m.group(2):
                    ops2.append((ts, 'PY', 'email-review/', {'code': m.group(2)}))
                m2 = re.search(r"cat > (\S*/scratchpad/(email-review/[\w.]+)) <<'EOF'\n(.*?)\nEOF", c, re.S)
                if m2: ops2.append((ts, 'Write', m2.group(2), {'content': m2.group(3) + '\n'}))
ops2.sort(key=lambda x: x[0])
OUT2 = OUT + '-2'
st, fl, py = {}, [], 0
for ts, name, rel, inp in ops2:
    if name == 'Write': st[rel] = inp['content']
    elif name == 'Edit':
        cur = st.get(rel)
        if cur is None or inp['old_string'] not in cur: fl.append((ts, rel, name)); continue
        st[rel] = cur.replace(inp['old_string'], inp['new_string']) if inp.get('replace_all') else cur.replace(inp['old_string'], inp['new_string'], 1)
    else:
        d = os.path.join(OUT2, 'email-review'); os.makedirs(d, exist_ok=True)
        for k, v in st.items():
            if k.startswith('email-review/'): open(os.path.join(OUT2, k), 'w').write(v)
        res = subprocess.run([sys.executable, '-'], input=inp['code'], cwd=d, capture_output=True, text=True, timeout=60)
        py += 1
        if res.returncode: fl.append((ts, 'PY', res.stderr[-200:]))
        for fn in os.listdir(d):
            k = 'email-review/' + fn
            if os.path.isfile(os.path.join(d, fn)) and fn.endswith(('.py', '.js', '.html', '.md')):
                st[k] = open(os.path.join(d, fn)).read()
for k, v in st.items():
    p = os.path.join(OUT2, k); os.makedirs(os.path.dirname(p), exist_ok=True); open(p, 'w').write(v)
print('PASS2 ops', len(ops2), 'python rewrites run', py, 'failures', len(fl))
for x in fl[:10]: print('  FAIL', str(x)[:220])
for k in sorted(st): print('  ', k, len(st[k]))
