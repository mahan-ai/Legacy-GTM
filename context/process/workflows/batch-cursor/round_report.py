"""Cursor round v3: the round report Luka gets once all 4 batches are in review.

    from round_report import draft
    path = draft(rs, root)     # writes tools/planner/runs/<D>-<L>-round-report.md

Why code and not the agent: on 10-13 the agent-written batch reports had to be
re-verified by hand, and the numbers Luka compares the two systems on (bars,
minutes, spend) are all in the run files. So every number here is computed
from those files, never from a subagent's notes, and the agent only confirms
the output checks the code cannot decide (the last section lists them, with
the candidates code could find already filled in).

Sources, per batch B = <L>-<bN>:
- the batch state (stages, contact rounds) and the frozen final plan
- the cohort file, pick.py's candidates file (employee_range)
- the finder reports (people found, spend) and the ONE round bank report
  (rows attributed to batches by bank.py's own concatenation order)
- the review render report (rendered emails, review stops, the text itself)
- the research runs (listing categories, stamped openers and hooks, judge holds)
- the final plan's run report (accounts the planner stopped)
"""
from __future__ import annotations

import csv
import glob
import json
import os
import re
from collections import Counter
from datetime import datetime, timedelta, timezone

RUNS = 'tools/planner/runs'
SYSTEM = 'Cursor round v3 (Grok 4.7)'
EXA_LOG_DIR = 'tools/research/runs'
EXA_LOGGING_STARTED = '2026-10-14'   # exa_cli.py started writing exa-calls-*.jsonl this day

BAR_ACCOUNTS, BAR_BIG, BAR_SMALL = 25, 12, 13
BAR_BANKED = 190
BAR_PICKS = 48
BAR_VERIFIED = 38
BAR_RENDERED = 20
BAR_SPEND = 4.50
BAR_LINKEDIN = (4, 12)

BARS = (('accounts', f'Accounts: {BAR_ACCOUNTS} = {BAR_BIG} at 51-250 + {BAR_SMALL} at 11-50'),
        ('banked', f'Target-role people banked ≥ {BAR_BANKED}'),
        ('picks', f'Picks in the final plan ≥ {BAR_PICKS}'),
        ('verified', f'Email picks with a verified email ≥ {BAR_VERIFIED}'),
        ('rendered', f'Personalised emails rendered for review ≥ {BAR_RENDERED}'),
        ('spend', f'Vendor spend ≤ ${BAR_SPEND:.2f}'),
        ('linkedin', f'LinkedIn picks {BAR_LINKEDIN[0]}-{BAR_LINKEDIN[1]} (LinkedIn batch only)'))

LISTING_GROUPS = (('with_days', '1 · Listing with days'),
                  ('no_days', '2 · Listing, no days'),
                  ('none', '3 · No listing of their own (goes to content)'))
NOT_RESEARCHED = 'Not researched'
LEVELS = ('L4', 'L3', 'L2', 'L1')
LANES = ('sales', 'podcast', 'mentorship', 'content')
# Review stops that are not holds: content picks go out on template copy, and
# LinkedIn picks go to the engine, not to the email review.
NOT_HOLDS = ('review:not_personalized', 'review:not_email')
DASHES = {'—': 'em dash', '–': 'en dash'}
BANNED = re.compile(r'\b(came across|saw|noticed)\b', re.I)
GREETING = re.compile(r'^(?:Hi|Hey|Hello)\s+([^,\n]*),', re.M)
ICP_WORDS = re.compile(r'\b(icp|commercial|retail|office|industrial|hoa|short-term|senior|nonprofit|'
                       r'housing authority)\b', re.I)


# ------------------------------------------------------------------ files

def local(root: str, p: str | None) -> str | None:
    """A path as this checkout sees it. Run files written on another machine
    carry its absolute paths (/workspace/tools/...), so re-root those."""
    if not p:
        return None
    if not os.path.isabs(p):
        return os.path.join(root, p)
    for anchor in ('/tools/', '/context/'):
        i = p.find(anchor)
        if i >= 0:
            cand = os.path.join(root, p[i + 1:])
            if os.path.exists(cand):
                return cand
    return p


def readj(root: str, p: str | None, default=None):
    full = local(root, p)
    if not full or not os.path.exists(full):
        return default
    try:
        with open(full) as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def files(root: str, pattern: str, *, drop: tuple[str, ...] = (), regex: str | None = None) -> list[str]:
    """Matches of pattern under root, oldest first by mtime, as root-relative paths."""
    hits = [h for h in glob.glob(os.path.join(root, pattern)) if os.path.isfile(h)
            and not any(d in os.path.basename(h) for d in drop)
            and (regex is None or re.search(regex, os.path.basename(h)))]
    return [os.path.relpath(h, root) for h in sorted(hits, key=os.path.getmtime)]


def newest(root: str, pattern: str, **kw) -> str | None:
    hits = files(root, pattern, **kw)
    return hits[-1] if hits else None


def slug(domain: str) -> str:
    return re.sub(r'[^a-z0-9]+', '-', domain.lower())


def ts(s: str | None) -> datetime | None:
    if not s:
        return None
    try:
        d = datetime.fromisoformat(str(s).replace('Z', '+00:00'))
    except ValueError:
        return None
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def minutes(a: str | None, b: str | None) -> float | None:
    x, y = ts(a), ts(b)
    return round((y - x).total_seconds() / 60, 1) if x and y else None


def fmt_min(m: float | None) -> str:
    return '-' if m is None else f'{m:.1f}'


def fmt_clock(m: float | None) -> str:
    if m is None:
        return 'n/a'
    h, mm = divmod(int(round(m)), 60)
    return f'{h} h {mm:02d} m' if h else f'{mm} m'


def usd(doc) -> float:
    cost = (doc or {}).get('cost') if isinstance(doc, dict) else None
    v = (cost or {}).get('total_usd') if isinstance(cost, dict) else None
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else 0.0


def domain_of(email: str | None) -> str:
    return (email or '').rsplit('@', 1)[-1].lower().strip() if email and '@' in email else ''


def bare(domain: str | None) -> str:
    d = (domain or '').lower().strip()
    return d[4:] if d.startswith('www.') else d


# ------------------------------------------------------------------ round-level facts

def bank_rows(rs: dict, root: str) -> dict:
    """Banked target-role people per batch from the ONE round bank. bank.py
    concatenates each find.txt line's newest finder people CSV in order, and
    the bank report names rows `row:<i>`, so the rows of batch B are the
    ranges its accounts filled. Returns {'by_batch': {B: n}, 'label', 'note',
    'report'}; by_batch is empty when the rows cannot be attributed."""
    D, L = rs['plan_date'], rs['label']
    out = {'by_batch': {}, 'label': None, 'note': '', 'report': None, 'found': {}}
    find_txt = local(root, f'{RUNS}/{D}-{L}-find.txt')
    if not find_txt or not os.path.exists(find_txt):
        out['note'] = f'no {RUNS}/{D}-{L}-find.txt'
        return out
    pairs = [ln.split() for ln in open(find_txt) if ln.strip()]
    owner: list[str] = []
    missing_csv = []
    for pair in pairs:
        if len(pair) != 2:
            continue
        b, d = pair
        reps = files(root, f'tools/finder/runs/*-{b}-find-{slug(d)}*.json', drop=('-site-email-facts.json',))
        if not reps:
            continue                      # bank.py skips an account with no report
        rep = readj(root, reps[-1], {}) or {}
        p = local(root, (rep.get('report') or {}).get('people_csv'))
        if not p or not os.path.exists(p):
            missing_csv.append(d)
            continue
        with open(p) as fh:
            n = sum(1 for _ in csv.DictReader(fh))
        owner += [b] * n
        out['found'][b] = out['found'].get(b, 0) + n
    bank_reports = files(root, f'tools/ingest/runs/*-{L}-bank*.json')
    applied = [r for r in bank_reports if (readj(root, r, {}) or {}).get('applied')]
    path = (applied or bank_reports or [None])[-1]
    if not path:
        out['note'] = f'no bank report tools/ingest/runs/*-{L}-bank*.json'
        return out
    bank = readj(root, path, {}) or {}
    out['report'], out['label'] = path, 'banked' if bank.get('applied') else 'would bank (dry)'
    stages = bank.get('stages') or []
    arrived = stages[0].get('arrived') if stages else None
    if missing_csv:
        out['note'] = f'people CSV missing for {", ".join(missing_csv)}'
        return out
    if arrived != len(owner):
        out['note'] = f'finder rows {len(owner)} != bank rows {arrived}: rows cannot be attributed'
        return out
    stopped = {s.get('id') for st in stages if st.get('name') != 'queue' for s in st.get('stopped') or []}
    by = Counter(b for i, b in enumerate(owner) if f'row:{i}' not in stopped)
    out['by_batch'] = {b: by.get(b, 0) for b in set(owner)}
    return out


def prepare_steps(rs: dict, root: str) -> tuple[list[tuple[str, str, float | None, str | None]], dict]:
    """[(step, status, minutes, ended)] and the whole background prepare file.
    round.py stamps each step only when it ends (`at`), so a step's minutes run
    from the previous step's end (the first from the prepare's start). A rerun
    on a new VM leaves older steps with older stamps: those show no minutes
    rather than a wrong number."""
    D, L = rs['plan_date'], rs['label']
    doc = readj(root, rs.get('prepare_path') or f'{RUNS}/{D}-{L}-round-prepare.json', {}) or {}
    steps = doc.get('steps') or {}
    items = list(steps.items()) if isinstance(steps, dict) else [
        (x.get('name') or x.get('step') or '?', x) for x in steps if isinstance(x, dict)]
    rows, prev = [], doc.get('started')
    for name, st in items:
        st = st if isinstance(st, dict) else {}
        end = st.get('ended') or st.get('at')
        m = minutes(st.get('started') or prev, end)
        rows.append((name, str(st.get('status') or '-'), m if m is not None and m >= 0 else None, end))
        if ts(end) and (not ts(prev) or ts(end) > ts(prev)):
            prev = end
    return rows, doc


def exa_log_window(rs: dict, end: datetime | None = None) -> tuple[datetime | None, datetime]:
    """The round's window for subagent Exa accounting: state creation to
    the round's own end (`end`: its last batch in review), so a re-draft
    later, or another round started the same day, never adds its calls
    here. Now only when no end is known yet (a preview render)."""
    return ts(rs.get('created')), end or datetime.now(timezone.utc)


def exa_log_dates(start: datetime | None, end: datetime) -> list[str]:
    """UTC calendar dates (YYYY-MM-DD) the window touches -- exa_cli.py
    names its per-call log file by the UTC day a call happened on, so a
    round that crosses midnight reads from more than one file."""
    if not start:
        return []
    s, e = (start, end) if start <= end else (end, start)
    out, d = [], s.date()
    while d <= e.date():
        out.append(d.isoformat())
        d += timedelta(days=1)
    return out


def _other_round(rs: dict, tags) -> bool:
    """A line tagged for another round (its ROUND_LABEL, or a BATCH_LABEL
    that is not one of this round's batches). Untagged lines are nobody's
    and stay in the window."""
    if not isinstance(tags, dict):
        return False
    L = rs.get('label')
    mine = {f'{L}-{b}' for b in rs.get('batches') or []}
    rl, bl = tags.get('ROUND_LABEL'), tags.get('BATCH_LABEL')
    return bool((rl and rl != L) or (bl and bl not in mine))


def subagent_exa(rs: dict, root: str, end: datetime | None = None) -> dict:
    """Sums Exa's own `costDollars.total` from exa_cli.py's per-call JSONL
    log (tools/research/runs/exa-calls-<UTC date>.jsonl) for lines whose
    `ts` falls inside the round's window. These are the listing-research,
    identify and opener-check calls the Cursor subagents make from their
    own terminal -- real spend ($1.20-6.00/round estimated), logged nowhere
    before 2026-10-14 (context/research/cost-reduction-2026-10-14.md).
    Malformed lines, lines outside the window (`exa_log_window`: it ends
    with the round, `end`) and lines tagged for another round are skipped
    rather than counted or raising.

    Returns {'total', 'calls', 'by_tag': {tag: {'total', 'calls'}},
    'logged'}. `by_tag` keys on BATCH_LABEL (or ROUND_LABEL) when a line
    carries one, so a per-batch split only shows where it is real.
    `logged` is False only when no exa-calls file exists for any date the
    window touches -- reported as "not logged", never as zero spend."""
    start, end = exa_log_window(rs, end)
    out = {'total': 0.0, 'calls': 0, 'by_tag': {}, 'logged': False}
    for d in exa_log_dates(start, end):
        p = os.path.join(root, EXA_LOG_DIR, f'exa-calls-{d}.jsonl')
        if not os.path.exists(p):
            continue
        out['logged'] = True
        with open(p) as fh:
            for ln in fh:
                ln = ln.strip()
                if not ln:
                    continue
                try:
                    row = json.loads(ln)
                except ValueError:
                    continue
                if not isinstance(row, dict):
                    continue
                t = ts(row.get('ts'))
                if not t or (start and t < start) or t > end or _other_round(rs, row.get('tags')):
                    continue
                cd = row.get('costDollars')
                total = (cd or {}).get('total') if isinstance(cd, dict) else None
                cost = float(total) if isinstance(total, (int, float)) and not isinstance(total, bool) else 0.0
                out['total'] += cost
                out['calls'] += 1
                rowtags = row.get('tags') or {}
                tag = rowtags.get('BATCH_LABEL') or rowtags.get('ROUND_LABEL') if isinstance(rowtags, dict) else None
                if tag:
                    bt = out['by_tag'].setdefault(tag, {'total': 0.0, 'calls': 0})
                    bt['total'] += cost
                    bt['calls'] += 1
    return out


# ------------------------------------------------------------------ one batch

def short(name: str) -> str:
    """'Gci Residential, | Goldberg Companies, . | ...' -> 'Gci Residential'."""
    return (name or '').split(' | ')[0].strip(' ,.') or name


def account_names(rs: dict, root: str, plan: dict) -> dict[str, str]:
    """record_id -> name, for cohort accounts the final plan no longer lists."""
    D, L = rs['plan_date'], rs['label']
    names: dict[str, str] = {}
    p = newest(root, f'tools/finder/runs/*-{L}-accounts.csv')
    if p:
        with open(os.path.join(root, p)) as fh:
            for row in csv.DictReader(fh):
                if row.get('record_id') and (row.get('attio_name') or row.get('site_name')):
                    names[row['record_id']] = row.get('attio_name') or row.get('site_name')
    for a in (readj(root, f'{RUNS}/{D}-{L}-candidates.json', {}) or {}).get('refill_accounts') or []:
        if a.get('record_id') and a.get('name'):
            names[a['record_id']] = a['name']
    for a in plan.get('accounts') or []:
        if a.get('record_id') and a.get('name'):
            names[a['record_id']] = a['name']
    return {k: short(v) for k, v in names.items()}


def employee_ranges(rs: dict, root: str, plan: dict) -> dict[str, str]:
    D, L = rs['plan_date'], rs['label']
    ranges: dict[str, str] = {}
    cand = readj(root, f'{RUNS}/{D}-{L}-candidates.json', {}) or {}
    for a in cand.get('refill_accounts') or []:
        if a.get('record_id') and a.get('employee_range'):
            ranges[a['record_id']] = a['employee_range']
    for a in plan.get('accounts') or []:
        if a.get('record_id') and a.get('employee_range'):
            ranges.setdefault(a['record_id'], a['employee_range'])
    return ranges


def cohort(root: str, path: str | None) -> list[tuple[str, str]]:
    full = local(root, path)
    if not full or not os.path.exists(full):
        return []
    out = []
    for ln in open(full):
        parts = ln.rstrip('\n').split('\t')
        if parts and parts[0].strip():
            out.append((parts[0].strip(), parts[1].strip() if len(parts) > 1 else ''))
    return out


def listing_categories(root: str, s: dict, plan: dict) -> dict[str, str]:
    """account_id -> its latest listing_category over this batch's facts files."""
    cat: dict[str, str] = {}
    paths = list(s.get('facts') or []) or list(plan.get('facts_paths') or [])
    for p in paths:
        for f in (readj(root, p, {}) or {}).get('facts') or []:
            if f.get('name') == 'listing_category' and f.get('account_id') and f.get('value'):
                cat[f['account_id']] = f['value']
    return cat


def final_plan_run(root: str, B: str) -> dict:
    """The planner's run report of the frozen plan (final2 when it ran)."""
    reps = files(root, f'{RUNS}/*-{B}-final*.json', regex=rf'^\d{{4}}-\d\d-\d\d-{re.escape(B)}-final2?(-\d+)?\.json$')
    reps.sort(key=lambda r: ('final2' in r, os.path.getmtime(os.path.join(root, r))))
    return (readj(root, reps[-1], {}) or {}) if reps else {}


def prepull_reports(root: str, L: str) -> list[str]:
    """The round's batched people search reports (`tools.finder prepull`,
    labelled `<L>-prepull` by find.sh), never its `-pulls.json` cache. Each
    carries that search's whole Apify bill: a finder answered from the
    cache charges nothing, so this is counted once, at round level."""
    return files(root, f'tools/finder/runs/*-{L}-prepull*.json',
                 regex=rf'-{re.escape(L)}-prepull(-\d+)?\.json$')


def spend(root: str, B: str, s: dict) -> dict:
    finder = sum(usd(readj(root, p)) for p in files(root, f'tools/finder/runs/*-{B}-find*.json',
                                                     drop=('-site-email-facts.json',)))
    contact = sum(usd(readj(root, p)) for p in files(root, f'tools/finder/runs/*-{B}-c*-contact*.json',
                                                      regex=r'-c\d+[a-z]?-contact(-\d+)?\.json$'))
    presence = sum(usd(readj(root, p)) for p in files(root, f'tools/finder/runs/*-{B}-presence-presence*.json',
                                                       drop=('-facts',)))
    hk = ((s.get('writes') or {}).get('hooks') or {}).get('run_id')
    hs = readj(root, f'tools/research/runs/{hk}/state.json', {}) if hk else {}
    exa = float(((hs or {}).get('cost') or {}).get('exa_usd') or 0.0)
    return {'finder': finder, 'contact': contact, 'presence': presence, 'hooks_exa': exa,
            'total': finder + contact + presence + exa}


def post_freeze_verified(root: str, B: str, run: dict) -> int:
    """Verified finds by lookup rounds that started after the last freeze: in
    Attio (dispatch reads them there) but not in the frozen plan."""
    frozen = ts(run.get('ended'))
    if not frozen:
        return 0
    n = 0
    for p in files(root, f'tools/finder/runs/*-{B}-c*-contact*.json', regex=r'-c\d+[a-z]?-contact(-\d+)?\.json$'):
        doc = readj(root, p, {}) or {}
        st = ts(doc.get('started'))
        if st and st >= frozen:
            n += ((doc.get('report') or {}).get('outcome_counts') or {}).get('found_verified', 0)
    return n


def snippet(text: str, i: int, n: int = 30) -> str:
    return ' '.join(text[max(0, i - n): i + n].split())


def copy_hits(texts: list[tuple[str, str]]) -> list[tuple[str, str, list[str]]]:
    """(rule, snippet, [who]) for every dash or banned phrase; a snippet in many
    texts (template copy) collapses into one row."""
    hits: dict[tuple[str, str], list[str]] = {}
    for who, text in texts:
        for ch, rule in DASHES.items():
            for m in re.finditer(re.escape(ch), text or ''):
                hits.setdefault((rule, snippet(text, m.start())), []).append(who)
        for m in BANNED.finditer(text or ''):
            hits.setdefault((f'"{m.group(1).lower()}"', snippet(text, m.start())), []).append(who)
    return [(r, sn, sorted(set(w))) for (r, sn), w in hits.items()]


def batch_facts(rs: dict, root: str, bN: str, bank: dict) -> dict:
    """Everything the report says about one batch, from its files."""
    D, L = rs['plan_date'], rs['label']
    B = f'{L}-{bN}'
    s = readj(root, (rs.get('state_paths') or {}).get(bN) or f'{RUNS}/{D}-{B}-cursor-state.json', {}) or {}
    B = s.get('B') or B
    fin = s.get('final') or {}
    plan = readj(root, fin.get('plan') or f'{RUNS}/{D}-{B}-final-plan.json', {}) or {}
    picks = [p for p in plan.get('picks') or [] if isinstance(p, dict)]
    by_id = {p.get('record_id'): p for p in picks}
    accounts = {a.get('record_id'): a for a in plan.get('accounts') or []}
    names = account_names(rs, root, plan)
    coh = cohort(root, s.get('cohort') or f'{RUNS}/{D}-{B}-cohort.txt')
    ranges = employee_ranges(rs, root, plan)
    run = final_plan_run(root, B)
    f = {'bN': bN, 'B': B, 'state': s, 'plan': plan, 'picks': picks, 'cohort': coh}

    def name_of(rid: str) -> str:
        p = by_id.get(rid)
        return p.get('name') if p else rid

    def acct_name(aid: str, dom: str = '') -> str:
        return names.get(aid) or dom or aid

    # accounts
    sizes = Counter(ranges.get(rid) for rid, _ in coh)
    unknown = sum(n for k, n in sizes.items() if k not in ('51-250', '11-50'))
    big, small = sizes.get('51-250', 0), sizes.get('11-50', 0)
    f['accounts'] = {'n': len(coh), 'big': big, 'small': small, 'unknown': unknown}
    # people
    f['found'] = bank['found'].get(B)
    f['banked'] = bank['by_batch'].get(B) if bank['by_batch'] else None
    # picks
    email_picks = [p for p in picks if (p.get('channel') or 'Email') == 'Email']
    verified = [p for p in email_picks if p.get('email') and p.get('verification') == 'Verified']
    f['n_picks'], f['n_verified'] = len(picks), len(verified)
    f['post_freeze_verified'] = post_freeze_verified(root, B, run)
    f['n_linkedin'] = sum(1 for p in picks if p.get('channel') == 'LinkedIn')
    # review render
    rv_path = newest(root, f'tools/ingest/runs/*-{B}-review*.json')
    rv = readj(root, rv_path, {}) or {}
    review = (rv.get('report') or {}).get('review') or {}
    stops = [x for st in rv.get('stages') or [] for x in st.get('stopped') or []]
    f['review_path'], f['review_applied'] = rv_path, rv.get('applied')
    f['renders'] = review.get('renders') or []
    f['n_rendered'] = review.get('rendered') if rv else None
    f['review_stops'] = stops
    f['review_by_reason'] = Counter(x.get('reason') for x in stops)
    # spend, stages
    f['spend'] = spend(root, B, s)
    st = s.get('stages') or {}
    f['stages'] = [(k, (st.get(k) or {}).get('status'), minutes((st.get(k) or {}).get('started'),
                                                               (st.get(k) or {}).get('ended')))
                   for k in ('prepare', 'contact', 'contact2', 'hooks-write', 'hooks-judge', 'finish') if k in st]
    order = [k for k, _, _ in f['stages']]
    f['waits'] = [(f'{a} → {b}', minutes((st.get(a) or {}).get('ended'), (st.get(b) or {}).get('started')))
                  for a, b in zip(order, order[1:])]
    f['ended'] = (st.get('finish') or {}).get('ended')
    f['started'] = min((x for x in ((st.get(k) or {}).get('started') for k in order) if x), default=None)
    f['in_review'] = (st.get('finish') or {}).get('status') == 'done' and s.get('next') is None
    f['failed'] = [(k, (st.get(k) or {}).get('error')) for k in order if (st.get(k) or {}).get('status') == 'failed']

    # holds, with reasons
    holds = []
    for x in stops:
        if x.get('reason') not in NOT_HOLDS:
            detail = x.get('detail') or ''
            if detail.startswith(x.get('id') or '\0'):
                detail = detail[len(x['id']):].strip() or detail
            holds.append((name_of(x.get('id')), x.get('reason'), detail))
    hk = ((s.get('writes') or {}).get('hooks') or {}).get('run_id')
    hstate = readj(root, f'tools/research/runs/{hk}/state.json', {}) if hk else {}
    for rid, hp in ((hstate or {}).get('people') or {}).items():
        if hp.get('status') == 'stopped':
            stop = hp.get('stop') or {}
            who = (hp.get('person') or {}).get('name') or name_of(rid)
            holds.append((who, stop.get('reason') or f"{stop.get('stage')} stop", stop.get('detail') or ''))
    oi = readj(root, newest(root, f'tools/research/runs/*-{B}-openers-openers-ingest*.json'), {}) or {}
    for stg in oi.get('stages') or []:
        for x in stg.get('stopped') or []:
            if x.get('reason') == 'openers:held_by_writer':
                holds.append((name_of(x.get('id')), x.get('reason'), x.get('detail') or ''))
    acct_stops = [x for stg in run.get('stages') or [] if stg.get('name') == 'accounts'
                  for x in stg.get('stopped') or []]
    dom_of = dict(coh)
    for x in acct_stops:
        holds.append((acct_name(x.get('id'), dom_of.get(x.get('id'), '')), x.get('reason'), x.get('detail') or ''))
    f['holds'] = holds

    # the two tables
    cat = listing_categories(root, s, plan)
    groups: dict[str, list[str]] = {label: [] for _, label in LISTING_GROUPS}
    groups[NOT_RESEARCHED] = []
    label_of = dict(LISTING_GROUPS)
    for rid, dom in coh:
        groups[label_of.get(cat.get(rid), NOT_RESEARCHED)].append(acct_name(rid, dom))
    f['listing_groups'] = groups
    f['plan_rows'] = Counter((p.get('level') or '?', p.get('lane') or '?', p.get('use_case') or '?',
                              p.get('channel') or 'Email') for p in picks)

    # output check candidates
    rendered_ids = {r.get('record_id') for r in f['renders']}
    stop_of = {x.get('id'): x.get('reason') for x in stops}
    greet = []
    for p in email_picks:
        first = (p.get('name') or '').split()[0] if (p.get('name') or '').split() else ''
        if len(first.strip('.')) <= 1 or first.endswith('.'):
            where = 'rendered' if p.get('record_id') in rendered_ids else (stop_of.get(p.get('record_id')) or 'not rendered')
            greet.append((p.get('name') or p.get('record_id'), repr(first), where))
    for r in f['renders']:
        for m in GREETING.finditer(r.get('text') or ''):
            g = m.group(1).strip()
            if len(g.strip('.')) <= 1 or g.endswith('.') or ' ' in g:
                greet.append((name_of(r.get('record_id')), repr(g), 'rendered greeting'))
    f['greet'] = sorted(set(greet))
    mism = []
    for p in picks:
        ed = domain_of(p.get('email'))
        ad = bare(p.get('company_domain') or (accounts.get(p.get('account_id')) or {}).get('domain'))
        if ed and ad and bare(ed) != ad:
            mism.append((p.get('name') or p.get('record_id'), ed, ad))
    f['domain_mismatch'] = mism
    f['no_email_rendered'] = [name_of(r.get('record_id')) for r in f['renders']
                              if not (by_id.get(r.get('record_id')) or {}).get('email')]
    icp = []
    pre = newest(root, f'tools/finder/runs/*-{L}-precheck-identity.csv')
    if pre:
        with open(os.path.join(root, pre)) as fh:
            for row in csv.DictReader(fh):
                v = row.get('icp_verdict') or ''
                if row.get('record_id') in dom_of and v and v != 'in_icp':
                    icp.append((acct_name(row['record_id'], row.get('company_domain', '')), f'pre-check {v}',
                                (row.get('icp_evidence') or '')[:200]))
    for x in acct_stops:
        if 'icp' in (x.get('reason') or ''):
            icp.append((acct_name(x.get('id'), dom_of.get(x.get('id'), '')), x.get('reason'), x.get('detail') or ''))
    for who, reason, detail in holds:
        if reason and reason.startswith('judge') and ICP_WORDS.search(detail):
            icp.append((who, reason, detail[:200]))
    for rid, dom in coh:
        if cat.get(rid) == 'none':
            icp.append((acct_name(rid, dom), 'listing category none', 'no listing of their own'))
    f['icp'] = icp
    texts = [(name_of(r.get('record_id')), r.get('text') or '') for r in f['renders']]
    stamped = []
    sp = newest(root, f'tools/research/runs/*-{B}-openers-openers-stamp*.json')
    for w in ((readj(root, sp, {}) or {}).get('report') or {}).get('writes') or []:
        stamped.append((name_of(w.get('record_id')), w.get('outreach_hook') or ''))
    for rid, hp in ((hstate or {}).get('people') or {}).items():
        if hp.get('status') == 'stamped':
            stamped.append(((hp.get('person') or {}).get('name') or name_of(rid), hp.get('outreach_hook') or ''))
    f['stamped'] = stamped
    f['stamp_sources'] = [p for p in (sp, f'tools/research/runs/{hk}/state.json' if hk else None) if p]
    unrendered = {name_of(r) for r in by_id if r not in rendered_ids}
    f['copy_hits'] = copy_hits(texts + [(w, t) for w, t in stamped if w in unrendered])
    return f


# ------------------------------------------------------------------ bars

def bars(f: dict, linkedin: bool, bank: dict) -> dict[str, tuple[str, str]]:
    a = f['accounts']
    out = {}
    if a['n'] != BAR_ACCOUNTS:
        out['accounts'] = ('missed', f"{a['n']} accounts ({a['big']} at 51-250, {a['small']} at 11-50"
                                     + (f", {a['unknown']} size unknown)" if a['unknown'] else ')'))
    elif a['unknown']:
        out['accounts'] = ('n/a', f"25 accounts; employee_range unknown for {a['unknown']} "
                                  f"(not in pick.py's candidates file or the final plan)")
    else:
        ok = a['big'] == BAR_BIG and a['small'] == BAR_SMALL
        out['accounts'] = ('met' if ok else 'missed', f"25 ({a['big']} at 51-250, {a['small']} at 11-50)")
    if f['banked'] is None:
        out['banked'] = ('n/a', f"not attributable per batch: {bank['note'] or 'no bank rows'}"
                         + (f"; finder found {f['found']}" if f['found'] is not None else ''))
    else:
        out['banked'] = ('met' if f['banked'] >= BAR_BANKED else 'missed',
                         f"{f['banked']} {bank['label']} of {f['found']} found")
    out['picks'] = ('met' if f['n_picks'] >= BAR_PICKS else 'missed', str(f['n_picks']))
    v, extra = f['n_verified'], f['post_freeze_verified']
    out['verified'] = ('met' if v + extra >= BAR_VERIFIED else 'missed',
                       f'{v + extra}' + (f' ({v} in the frozen plan + {extra} verified by the last lookup '
                                          f'round, in Attio)' if extra else ''))
    if f['n_rendered'] is None:
        out['rendered'] = ('missed', 'no review render report')
    else:
        dry = '' if f['review_applied'] else ' (dry render, nothing written)'
        out['rendered'] = ('met' if f['n_rendered'] >= BAR_RENDERED and f['review_applied'] else 'missed',
                           f"{f['n_rendered']}{dry}; {f['review_by_reason'].get('review:no_email', 0)} stopped "
                           f"review:no_email")
    sp = f['spend']
    out['spend'] = ('met' if sp['total'] <= BAR_SPEND else 'missed',
                    f"${sp['total']:.2f} (finder ${sp['finder']:.2f} · lookups ${sp['contact']:.2f}"
                    f" · presence ${sp['presence']:.2f} · hooks Exa ${sp['hooks_exa']:.2f})")
    if linkedin:
        lo, hi = BAR_LINKEDIN
        out['linkedin'] = ('met' if lo <= f['n_linkedin'] <= hi else 'missed', str(f['n_linkedin']))
    else:
        out['linkedin'] = ('n/a', f"not the LinkedIn batch ({f['n_linkedin']})")
    return out


# ------------------------------------------------------------------ render

def table(head: tuple, rows: list[tuple]) -> list[str]:
    out = ['| ' + ' | '.join(head) + ' |', '|' + '|'.join('---' for _ in head) + '|']
    out += ['| ' + ' | '.join(str(c).replace('|', '/').replace('\n', ' ') for c in r) + ' |' for r in rows]
    return out


def plan_table(rows: Counter) -> tuple[list[str], str]:
    def key(k):
        lv, lane, uc, ch = k
        return (ch != 'Email', LEVELS.index(lv) if lv in LEVELS else 9, LANES.index(lane) if lane in LANES else 9, uc)
    body = [(lv, lane if ch == 'Email' else f'{lane} (LinkedIn)', uc, n) for (lv, lane, uc, ch), n in
            sorted(rows.items(), key=lambda kv: key(kv[0]))]
    lanes = Counter()
    chans = Counter()
    for (lv, lane, uc, ch), n in rows.items():
        lanes[lane] += n
        chans[ch] += n
    total = ', '.join(f'{ln} {lanes.get(ln, 0)}' for ln in LANES)
    extra = ', '.join(f'{ln} {n}' for ln, n in lanes.items() if ln not in LANES)
    line = (f"Lane totals: {total}{', ' + extra if extra else ''}. "
            f"Channel: Email {chans.get('Email', 0)}, LinkedIn {chans.get('LinkedIn', 0)}.")
    return table(('Level', 'Lane', 'Use case', 'People'), body), line


def group_table(groups: dict[str, list[str]], names: bool = True) -> list[str]:
    rows = []
    for label in [lb for _, lb in LISTING_GROUPS] + [NOT_RESEARCHED]:
        accts = groups.get(label) or []
        if label == NOT_RESEARCHED and not accts:
            continue
        rows.append((label, f"{len(accts)}" + (f": {', '.join(accts)}" if names and accts else '')))
    return table(('Group', 'Accounts'), rows)


def render(rs: dict, root: str, facts: list[dict], bank: dict) -> str:
    D, L = rs['plan_date'], rs['label']
    li = rs.get('linkedin_batch')
    steps, prep = prepare_steps(rs, root)
    # The prepare's own start, unless a rerun overwrote it: then the round's creation.
    start = prep.get('started')
    first_end = min((e for *_, e in steps if ts(e)), key=ts, default=None)
    if first_end and (not ts(start) or ts(first_end) < ts(start)):
        start = rs.get('created') if ts(rs.get('created')) and ts(rs['created']) <= ts(first_end) else first_end
    start = start or rs.get('created')
    allbars = {f['bN']: bars(f, f['bN'] == li, bank) for f in facts}
    in_review = [f for f in facts if f['in_review']]
    rendered = sum(f['n_rendered'] or 0 for f in facts)
    pre_cost = sum(usd(readj(root, p)) for p in files(root, f'tools/finder/runs/*-{L}-precheck.json'))
    prepulls = prepull_reports(root, L)
    prepull_cost = sum(usd(readj(root, p)) for p in prepulls)
    last = max((f['ended'] for f in in_review if f['ended']), key=lambda x: ts(x), default=None)
    # the round's end bounds its Exa window; a preview (not all in review) runs to now
    se = subagent_exa(rs, root, ts(last) if facts and len(in_review) == len(facts) else None)
    total_spend = sum(f['spend']['total'] for f in facts) + pre_cost + prepull_cost + se['total']
    wall = minutes(start, last)
    lines = [f'# Round {L}: {SYSTEM}', '',
             f'System: **{SYSTEM}**, for the comparison with the Claude Code system. Plan date {D}, '
             f"today {rs.get('today')}, plan today {rs.get('plan_today')}. Batches: "
             + ', '.join(f['B'] for f in facts) + (f'. LinkedIn batch: {L}-{li}.' if li else '.'),
             f'Every number below is computed from the run files by round_report.py.', '',
             '## Headline', '',
             f'{rendered} personalised emails are in Luka\'s Attio review across {len(in_review)} of '
             f'{len(facts)} batches, each with an email address (the render stops review:no_email first). '
             f'Holds and their reasons are listed per batch below.', '']
    met = Counter(st for b in allbars.values() for st, _ in b.values())
    lines.append(f"Bars: {met.get('met', 0)} met, {met.get('missed', 0)} missed, {met.get('n/a', 0)} n/a.")
    lines += ['', '## Round totals', '']
    lines += table(('Measure', 'Result'), [
        ('Accounts', sum(f['accounts']['n'] for f in facts)),
        ('People found (finder)', sum(f['found'] or 0 for f in facts)),
        ('People banked', sum(bank['by_batch'].values()) if bank['by_batch'] else f"n/a ({bank['note']})"),
        ('Picks in the final plans', sum(f['n_picks'] for f in facts)),
        ('Email picks with a verified email', sum(f['n_verified'] + f['post_freeze_verified'] for f in facts)),
        ('Personalised emails rendered for review', rendered),
        ('LinkedIn picks', sum(f['n_linkedin'] for f in facts)),
        ('Vendor spend', f'${total_spend:.2f} (pre-check ${pre_cost:.4f}'
                         + (f', batched people search ${prepull_cost:.2f}' if prepulls else '')
                         + (f', subagent Exa ${se["total"]:.2f}' if se['logged'] else ', subagent Exa not logged')
                         + ' included)'),
        ('Subagent Exa (listing research, identify, opener checks)',
         f'${se["total"]:.2f} ({se["calls"]} calls)' if se['logged']
         else f'not logged (exa_cli.py logging started {EXA_LOGGING_STARTED})'),
        ('Round wall clock (prepare start to last batch in review)',
         fmt_clock(wall) + ('' if len(in_review) == len(facts) else f' ({len(in_review)} of {len(facts)} in review)')),
    ])
    lines += ['', '### Bars by batch', '']
    lines += table(('Bar',) + tuple(f['bN'] for f in facts),
                   [(label,) + tuple(f'{allbars[f["bN"]][k][0]} · {allbars[f["bN"]][k][1]}' for f in facts)
                    for k, label in BARS])
    lines += ['', '### Prepare (shared steps, once for the round)', '']
    if steps:
        lines += table(('Step', 'Status', 'Minutes'), [(n, st, fmt_min(m)) for n, st, m, _ in steps])
    lines.append(f"\nPrepare: {prep.get('status') or 'no prepare file'}, "
                 f"{fmt_clock(minutes(prep.get('started'), prep.get('ended')))}"
                 + (f"; error: {prep.get('error')}" if prep.get('error') else '') + '.')
    runs = rs.get('runs') or {}
    failed = [(b, r) for b, r in runs.items() if r.get('failed') or r.get('error')]
    failed += [(f['bN'], {'stage': k, 'error': e}) for f in facts for k, e in f['failed'] if f['bN'] not in runs
               or not (runs[f['bN']].get('failed') or runs[f['bN']].get('error'))]
    lines += ['', '### Failures, retries, waves', '']
    lines.append('Failed batches: ' + ('; '.join(f"{b} at {r.get('stage')}: {str(r.get('error') or '')[:300]}"
                                                  for b, r in failed) or 'none') + '.')
    retried = {p: n for p, n in (rs.get('prompt_attempts') or {}).items() if n and n > 1}
    lines.append(f"Prompts re-issued: {len(retried)}. Gave up (picks held): "
                 + (', '.join(rs.get('gave_up') or []) or 'none') + '.')
    waves = rs.get('waves') or []
    lines.append(f"Subagent waves: {len(waves)}, {sum(len(w.get('jobs') or []) for w in waves)} jobs.")
    if rs.get('dispatch'):
        lines += ['', '### Dispatch', '']
        lines += table(('Batch', 'Status', 'Pushed', 'Held', 'Report'),
                       [(b, d.get('status'), d.get('pushed', '-'), d.get('held', '-'), d.get('report') or '-')
                        for b, d in sorted(rs['dispatch'].items())])
    lines += ['', '### Listing groups (round)', '']
    allg: dict[str, list[str]] = {}
    for f in facts:
        for k, v in f['listing_groups'].items():
            allg.setdefault(k, []).extend(v)
    lines += group_table(allg, names=False)
    lines += ['', '### Plan by campaign (round)', '']
    t, tot = plan_table(sum((f['plan_rows'] for f in facts), Counter()))
    lines += t + ['', tot]

    for f in facts:
        lines += render_batch(f, allbars[f['bN']], se)
    lines += render_checks(facts)
    return '\n'.join(lines) + '\n'


def render_batch(f: dict, b: dict, se: dict) -> list[str]:
    s = f['state']
    lines = ['', f"## {f['B']}" + ('' if f['in_review'] else ' (NOT in review)'), '',
             f"Frozen plan `{(s.get('final') or {}).get('plan', '')}` · review report `{f['review_path'] or 'none'}`.", '']
    lines += table(('Bar', 'Result', 'Number'), [(label, b[k][0], b[k][1]) for k, label in BARS])
    lines += ['', '### Holds', '']
    if f['holds']:
        lines += table(('Who', 'Reason', 'Detail'), [(w, r, d[:300]) for w, r, d in f['holds']])
    else:
        lines.append('None found in the review, judge, opener or planner reports.')
    rb = f['review_by_reason']
    lines.append(f"\nNot holds: {rb.get('review:not_personalized', 0)} content picks (template copy, go out with "
                 f"the approval), {rb.get('review:not_email', 0)} LinkedIn picks (to the engine).")
    lines += ['', '### Minutes', '']
    lines += table(('Stage', 'Status', 'Minutes'), [(k, st, fmt_min(m)) for k, st, m in f['stages']])
    if f['waits']:
        lines.append('\nWaiting on judgment tasks between stages: '
                     + ', '.join(f'{k} {fmt_min(m)}' for k, m in f['waits']) + '.')
    lines.append(f"Batch wall clock (first stage start to in review): {fmt_clock(minutes(f['started'], f['ended']))}.")
    c = s.get('contact') or {}
    if not se['logged']:
        exa_note = f'not logged (exa_cli.py logging started {EXA_LOGGING_STARTED})'
    else:
        bt = se['by_tag'].get(f['B'])
        if bt:
            exa_note = f"${bt['total']:.2f} ({bt['calls']} call{'s' if bt['calls'] != 1 else ''})"
        else:
            exa_note = (f"${se['total']:.2f} ({se['calls']} call{'s' if se['calls'] != 1 else ''}) at round level "
                        f"only (not tagged per batch)")
    lines.append(f"Email lookups: {c.get('rounds', 0)} rounds, ${f['spend']['contact']:.2f}, {c.get('found', 0)} found. "
                 f"Listing research Exa calls from subagents: {exa_note}.")
    lines += ['', '### Group | Accounts', '']
    lines += group_table(f['listing_groups'])
    lines += ['', '### Level | Lane | Use case | People', '']
    t, tot = plan_table(f['plan_rows'])
    lines += t + ['', tot]
    return lines


ANSWER = 'Answer: _(agent: confirmed / hits listed)_'


def check_block(title: str, rows: list[str], none: str) -> list[str]:
    """One check: its title, the candidates code found (or why none), the answer line."""
    return ['', title, ''] + (rows or [none]) + ['', ANSWER]


def render_checks(facts: list[dict]) -> list[str]:
    lines = ['', '## Output checks (agent fills this in)', '',
             'For each batch, confirm every item from the files named and fill in its Answer line. List every '
             'hit with the person and the file it is in; Luka fixes or holds it in Attio at review. Never edit a draft, '
             'a run file or icp_status yourself.']
    for f in facts:
        rb = f['review_by_reason']
        lines += ['', f"### {f['B']}"]
        lines += check_block(
            '**1. Greeting names.** No greeting may be one letter or an initial.',
            table(('Person', 'Greeting / first name', 'Where'), f['greet']) if f['greet'] else [],
            'Code found no candidate in the plan names or the rendered greetings.')
        lines += check_block(
            '**2. Email domain differs from the account domain.** Luka decides.',
            table(('Person', 'Email domain', 'Account domain', ''),
                  [(p, e, a, 'Luka decides') for p, e, a in f['domain_mismatch']]) if f['domain_mismatch'] else [],
            'Code found none in the frozen plan.')
        lines += check_block(
            '**3. Review rows without an email** (0 expected).',
            [f"{rb.get('review:no_email', 0)} picks stopped review:no_email and were not rendered. Rendered rows "
             f"whose frozen pick had no email: {', '.join(f['no_email_rendered']) or 'none'} (expected only when "
             f"the last lookup round found the email after the freeze)."], '')
        lines += check_block(
            '**4. Out-of-ICP or borderline accounts**, with evidence. Luka decides; never change icp_status. Mixed '
            'commercial and residential counts as In.',
            table(('Account / person', 'Signal', 'Evidence', ''), [r + ('Luka decides',) for r in f['icp']])
            if f['icp'] else [], 'Code found no candidate in the pre-check, planner, judge or listing files.')
        hits = table(('Rule', 'Text', 'In'), [(r, sn, ', '.join(w[:6]) + (f' (+{len(w) - 6})' if len(w) > 6 else ''))
                                              for r, sn, w in f['copy_hits']]) if f['copy_hits'] else \
            ['Code found no dash or banned phrase in the rendered emails or the stamped lines.']
        lines += check_block(
            '**5. Copy rules.** No em or en dashes, no "came across / saw / noticed", no explaining their business '
            'to them, a clear ask where the template requires one.',
            hits + ['', f"Read the {len(f['stamped'])} stamped openers and hooks for the last two rules: "
                    + (', '.join(f'`{p}`' for p in f['stamp_sources']) or 'no stamp files') + '.'], '')
    return lines


def text(rs: dict, root: str) -> str:
    """The report's markdown, read-only over the files."""
    bank = bank_rows(rs, root)
    facts = [batch_facts(rs, root, bN, bank) for bN in rs.get('batches') or []]
    return render(rs, root, facts, bank)


def draft(rs: dict, root: str) -> str:
    """Write tools/planner/runs/<D>-<L>-round-report.md; returns its repo-relative path."""
    path = f"{RUNS}/{rs['plan_date']}-{rs['label']}-round-report.md"
    full = os.path.join(root, path)
    os.makedirs(os.path.dirname(full), exist_ok=True)
    body = text(rs, root)
    tmp = full + '.tmp'
    with open(tmp, 'w') as fh:
        fh.write(body)
    os.replace(tmp, full)
    return path
