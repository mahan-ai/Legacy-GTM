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
- the final plan's run report (accounts the planner stopped, the fill funnel)
- batch.py check's preflight file (vendor health, at the top of the report)
- round_dispatch.reject_rule_breakers's result in the round state (rs['rule_rejects'])

The plan-by-campaign table is the shared one (tools/planner/summary.share_check,
the code behind the daily review's and the Slack summary's tables), so both
batch systems' share checks are one implementation.
"""
from __future__ import annotations

import csv
import glob
import importlib
import importlib.util
import json
import os
import re
import sys
from collections import Counter
from datetime import date, datetime, timedelta, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
CODE_ROOT = os.path.abspath(os.path.join(HERE, '..', '..', '..', '..'))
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
                  ('none', '3 · No listing of their own'))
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
# Luka's ICP rulings (2026-10-08), the same list as batch-runbook.md steps 6-7.
ICP_OUT = ('pure office, retail or industrial, HOA-only, short-term rentals (STR), housing authorities, '
           'nonprofit housing and senior living are Out')

# The runbook's four hard rule-breakers (steps 6-7): rejected before Luka
# approves (round_dispatch.reject_rule_breakers sets hook_status=rejected).
# F9.6: a listing-hook sales email 1 follows its pair's listing_days window
# (the sheet's, via the exported config), never LISTING_MAX_DAYS; the 70-day
# rule stays for openers only.
HARD_RULES = {'listing_gone': 'listing gone or not theirs',
              'listing_window': "listing past its pair's listing_days max",
              'listing_70': 'listing over 70 days',
              'senior_nonprofit': 'senior/nonprofit housing', 'left_firm': 'person left the firm'}
LISTING_MAX_DAYS = 70                    # openers only: tools/research/listings.py's old MAX_DAYS
OUTREACH_COPY_YAML = 'context/strategy/outreach-copy.yaml'      # tools/ingest/outreach_copy.YAML_PATH
EMAIL1_HOLDS = ('email1:held_by_writer', 'verify1:hold')
_NEG = re.compile(r"\b(not|no|never|isn'?t|wasn'?t|hasn'?t|hadn'?t|nor)\s+(\w+\s+){0,2}$", re.I)
DAYS_IN_TEXT = re.compile(r'\b(\d{2,3})\+?\s*days?\b', re.I)


def shared(name: str):
    """A repo module (tools.*), from the code next to this file (the tests'
    root is a temp dir with run files only)."""
    if CODE_ROOT not in sys.path:
        sys.path.insert(0, CODE_ROOT)
    return importlib.import_module(name)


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
    out = {'total': 0.0, 'calls': 0, 'by_tag': {}, 'by_job': {}, 'logged': False}
    paths = [os.path.join(root, EXA_LOG_DIR, f'exa-calls-{d}.jsonl') for d in exa_log_dates(start, end)]
    # 2026-10-23 (context/process/19-exa-cost-trim.md): on a round VM exa_cli
    # writes <D>-<L>-exa-calls.jsonl, committed with the round's run files.
    paths += sorted(glob.glob(os.path.join(root, EXA_LOG_DIR, f"*-{rs.get('label')}-exa-calls.jsonl")))
    for p in paths:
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
                job = row.get('job') if isinstance(row.get('job'), str) else None
                if job:
                    bj = out['by_job'].setdefault(job, {'total': 0.0, 'calls': 0})
                    bj['total'] += cost
                    bj['calls'] += 1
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


def _guarded(rx: re.Pattern, text: str, min_days: int | None = None) -> bool:
    """rx matches somewhere in text, not right after a negation ('not
    retired', 'no sign he left'); with min_days, its first group must be a
    day count of at least that."""
    for m in rx.finditer(text or ''):
        if _NEG.search((text or '')[max(0, m.start() - 40):m.start()]):
            continue
        if min_days is not None and int(m.group(1)) < min_days:
            continue
        return True
    return False


RULE_RX = {
    'left_firm': re.compile(r"\b(deceased|retir\w*|gone from|left (the|his|her|their) (firm|company|role|job)|"
                            r"has left|no longer (at|with|works)|departed|passed away|died)\b", re.I),
    'listing_70': re.compile(r'\b(\d{2,3})\+?\s*(?:or more\s+)?days?\b', re.I),
    'listing_gone': re.compile(r"\b(listing|unit|vacancy|apartment|home|house)s?\b[^.;:]{0,30}?\b(gone(?! from)|not live|"
                               r"no longer|not verifiable|not current|not available)\b|\bno (live |open |specific )?"
                               r"(listing|unit|vacanc)\w*|\bnot (his|her|their) book\b|\bnot (theirs|his|hers)\b|"
                               r"\bnot the firm'?s\b", re.I),
    'senior_nonprofit': re.compile(r'\b(senior[- ](living|housing|communit\w*|apartments?)|age[- ]restricted|'
                                   r'non-?profit|not-for-profit|housing authorit\w*|public housing)\b', re.I),
}
# Doubts an identify answer still marked confirmed can carry in its notes.
# Calibrated on the 351 confirmed answers in the repo (10-15): "Do not treat
# CR K as Craig" and "NO LONGER AT THE TITLE GIVEN" are real; "a different
# person", "Not retired" and "retired CPA license" describe other hits and
# are the norm, so they are never a flag.
FLAG_RX = re.compile(r"\b(do not treat|don'?t treat|not the same person|(cannot|can'?t|could not|couldn'?t) confirm|"
                     r"no longer (at|with|works)|has left (the|his|her|their) (firm|company))\b", re.I)
_SENTENCE_NEG = re.compile(r"\b(no sign|no evidence|no departure|not|never)\b", re.I)


def hold_rules(text: str) -> list[str]:
    """Which of the four hard rules a research hold names. The writer and
    the judge lead a hold with its label ('listing gone: ...', 'retired:
    ...', 'listing up 70+ days: ...', 'not the firm's vacancy: ...'), so
    the label decides. A label that names none ('firm outside the ICP: ...
    the city's housing authority, a nonprofit') is read whole for senior/
    nonprofit housing only: the rest of a reason describes other things."""
    def match(t: str, rules) -> list[str]:
        out = []
        for rule in rules:
            rx = RULE_RX[rule]
            if rule == 'listing_70':
                if _guarded(rx, t, LISTING_MAX_DAYS) or re.search(r'\b70\+', t):
                    out.append(rule)
            elif _guarded(rx, t):
                out.append(rule)
        return out
    m = re.match(r'\s*([^:]{1,80}):', text or '')
    return (match(m.group(1), RULE_RX) if m else []) or match(text or '', ('senior_nonprofit',))


def research_flag(notes: str) -> str | None:
    """A doubt an identify answer raises about a person it still marked
    confirmed (cursor-oct14a-b1: 'Do not treat CR K as Craig'): the phrase,
    or None. A phrase after a negation in its own sentence ('No sign she is
    deceased or no longer at the company') is no doubt."""
    for m in FLAG_RX.finditer(notes or ''):
        start = max((notes or '').rfind('.', 0, m.start()), (notes or '').rfind(';', 0, m.start())) + 1
        if not _SENTENCE_NEG.search((notes or '')[start:m.start()]):
            return m.group(0)
    return None


def listing_ages(root: str, s: dict, plan: dict) -> dict[str, tuple[int, str]]:
    """account_id -> (listing_days, found_at) of its latest listing research,
    only where that research is with_days (the one category with a day count)."""
    out: dict[str, tuple[int, str]] = {}
    for p in list(s.get('facts') or []) or list(plan.get('facts_paths') or []):
        per: dict[str, dict] = {}
        for f in (readj(root, p, {}) or {}).get('facts') or []:
            if f.get('account_id'):
                per.setdefault(f['account_id'], {})[f.get('name')] = f
        for aid, fs in per.items():
            if 'listing_category' not in fs:
                continue
            out.pop(aid, None)                       # a later research of the account replaces the earlier
            days = (fs.get('listing_days') or {}).get('value')
            if (fs['listing_category'].get('value') == 'with_days' and str(days or '').strip().isdigit()):
                out[aid] = (int(days), str(fs['listing_days'].get('found_at') or fs['listing_category'].get('found_at')
                                           or '')[:10])
    return out


def email1_people(root: str, s: dict, B: str) -> dict:
    """The batch's email1 state.json `people` (CONTEXT SS3.8): the run the
    batch state names (writes.email1.run_id), else the newest
    tools/research/runs/<T>-<B>-email1 run. {} when there is none."""
    rid = ((s.get('writes') or {}).get('email1') or {}).get('run_id')
    paths = ([f'tools/research/runs/{rid}/state.json'] if rid else []) + \
        list(reversed(files(root, f'tools/research/runs/*-{B}-email1/state.json')))
    for p in paths:
        people = (readj(root, p, {}) or {}).get('people')
        if isinstance(people, dict) and people:
            return people
    return {}


def outreach_config(root: str):
    """The exported sheet config (tools.ingest.outreach_copy.load on the
    round root's context/strategy/outreach-copy.yaml), or None when it is
    absent or unreadable: the email1 state rows then carry the hook's own
    criteria, as prepare read them."""
    path = os.path.join(root, OUTREACH_COPY_YAML)
    if not os.path.isfile(path):
        return None
    try:
        return shared('tools.ingest.outreach_copy').load(path)
    except Exception:  # noqa: BLE001 - a config error never fails the report; the row's criteria stand in
        return None


def pair_listing(cfg, row: dict) -> tuple[str | None, tuple[int, int] | None]:
    """(the hook's signal, the listing_days window its PAIR allows) for one
    email1 row. The window is the hook's `listing_days` criterion narrowed by
    the magnet's, when the magnet has one (pairs.fit: both must hold), from
    the exported sheet config; the row's own hook criteria (the config at
    prepare) when the config can't be read or lacks the hook."""
    h = cfg.hook(str(row.get('hook_id'))) if cfg is not None else None
    m = cfg.magnet(str(row.get('magnet_id'))) if cfg is not None else None
    rh = row.get('hook') if isinstance(row.get('hook'), dict) else {}
    signal = h.signal if h is not None else rh.get('signal')
    wins = []
    for crit in ((h.criteria if h is not None else rh.get('criteria')), (m.criteria if m is not None else None)):
        w = (crit or {}).get('listing_days') if isinstance(crit, dict) else None
        if isinstance(w, (list, tuple)) and len(w) == 2:
            wins.append((int(w[0]), int(w[1])))
    if not wins:
        return signal, None
    return signal, (max(w[0] for w in wins), min(w[1] for w in wins))


def rule_checks(root: str, f: dict, s: dict, plan: dict, *, hstate: dict, oi: dict, pre_rows: list[dict],
                stamped: dict[str, tuple[str, str]], rendered: set, acct_name, as_of: date,
                e1: dict | None = None, cfg=None) -> tuple[list, list]:
    """(hard-rule hits, research flags) for one batch. Every hit comes from a
    structured fact or an explicit research verdict, never from guessing:
    - a listing-hook sales email 1 (F9.6, follows the pair): its account's
      newest listing research is `none` (listing gone), or listing_days plus
      the days since it is past the pair's listing_days max (pair_listing:
      the sheet's window, never LISTING_MAX_DAYS)
    - listing over 70 days (openers only): the account's with_days research plus the days
      since it (listing_days + (as_of - found_at) >= 70), for every pick whose
      stamped opener names that listing; or a stamped opener that says 70+ days
    - senior/nonprofit housing: the pre-check's out_not_pm verdict whose
      evidence says senior living, nonprofit or housing authority, for every
      pick at that account
    - any of the four: an opener writer's, the judge's, the email1 writer's
      or the email1 verifier's hold that names it (hold_rules; an email1
      hold never counts as listing_70), for that person
    Hits: {record_id, name, company, channel, rule, evidence, source, draft}
    (draft = an email rendered into Attio review). Research flags are
    identify notes that doubt a person still going out (a draft or a stamped
    LinkedIn hook); they are listed for Luka, never rejected."""
    picks = {p.get('record_id'): p for p in f['picks']}
    hits: dict[tuple[str, str], dict] = {}

    def add(rid: str, rule: str, evidence: str, source: str, name: str | None = None) -> None:
        p = picks.get(rid) or {}
        key = (rid, rule)
        if key not in hits:
            hits[key] = {'record_id': rid, 'name': p.get('name') or name or rid,
                         'company': acct_name(p.get('account_id') or '', p.get('company_domain') or ''),
                         'channel': p.get('channel') or 'Email', 'rule': rule, 'evidence': ' '.join(evidence.split())[:300],
                         'source': source, 'draft': rid in rendered and (p.get('channel') or 'Email') == 'Email'}
    ages = listing_ages(root, s, plan)
    cats = listing_categories(root, s, plan)

    def days_by(days: int, found: str) -> int:
        try:
            return days + (as_of - date.fromisoformat(found)).days
        except ValueError:
            return days
    for rid, row in (e1 or {}).items():
        if not isinstance(row, dict) or row.get('status') != 'verified':
            continue                                      # held before review: no draft, its hold is read below
        signal, window = pair_listing(cfg, row)
        if signal != 'listing':
            continue
        aid = row.get('account_id') or (picks.get(rid) or {}).get('account_id')
        rf = row.get('facts') if isinstance(row.get('facts'), dict) else {}
        cat = cats.get(aid) or ((rf.get('listing_category') or {}).get('value'))
        pair = f"{row.get('hook_id')} x {row.get('magnet_id')}"
        name = row.get('name') or (row.get('person') or {}).get('name')
        if cat == 'none':
            add(rid, 'listing_gone', f"{pair}: the newest listing research says {cat} (no listing of their own), "
                                     f"the email names {row.get('listing_name') or 'a listing'}", 'listing facts', name)
            continue
        age = ages.get(aid)
        if not age and str((rf.get('listing_days') or {}).get('value') or '').strip().isdigit():
            age = (int(rf['listing_days']['value']), str(rf['listing_days'].get('found_at') or '')[:10])
        if age and window:
            now_days = days_by(*age)
            if now_days > window[1]:
                add(rid, 'listing_window', f'{pair} window {window[0]}-{window[1]}: listing_days {age[0]} on {age[1]}, '
                                           f'so {now_days} days by {as_of}', 'listing facts', name)
    for rid, (text, kind) in stamped.items():
        p = picks.get(rid) or {}
        if kind != 'opener':
            continue
        age = ages.get(p.get('account_id'))
        if age:
            try:
                now_days = age[0] + (as_of - date.fromisoformat(age[1])).days
            except ValueError:
                now_days = age[0]
            if now_days >= LISTING_MAX_DAYS:
                add(rid, 'listing_70', f'listing_days {age[0]} on {age[1]}, so {now_days} days by {as_of}', 'listing facts')
        m = next((x for x in DAYS_IN_TEXT.finditer(text) if int(x.group(1)) >= LISTING_MAX_DAYS), None)
        if m:
            add(rid, 'listing_70', f'the stamped opener says "{snippet(text, m.start())}"', 'openers stamp')
    out_accts = {}
    for row in pre_rows:
        if row.get('icp_verdict') == 'out_not_pm' and _guarded(RULE_RX['senior_nonprofit'], row.get('icp_evidence') or ''):
            out_accts[row.get('record_id')] = row.get('icp_evidence') or ''
    for rid, p in picks.items():
        if p.get('account_id') in out_accts:
            add(rid, 'senior_nonprofit', f"pre-check out_not_pm: {out_accts[p['account_id']]}", 'pre-check')
    for stg in oi.get('stages') or []:
        for x in stg.get('stopped') or []:
            if x.get('reason') == 'openers:held_by_writer':
                for rule in hold_rules(x.get('detail') or ''):
                    add(x.get('id'), rule, x.get('detail') or '', 'opener writer hold')
    for rid, hp in ((hstate or {}).get('people') or {}).items():
        stop = hp.get('stop') or {}
        if hp.get('status') == 'stopped' and stop.get('reason') == 'judge:hold':
            for rule in hold_rules(stop.get('detail') or ''):
                add(rid, rule, stop.get('detail') or '', 'judge hold', (hp.get('person') or {}).get('name'))
    for rid, row in (e1 or {}).items():
        stop = (row.get('stop') or {}) if isinstance(row, dict) else {}
        if isinstance(row, dict) and stop.get('reason') in EMAIL1_HOLDS:
            # The writer and verifier hold on gone or wrong listings, left
            # people and out-of-ICP firms; an age they mention is never the
            # 70-day opener rule (F9.6).
            for rule in hold_rules(stop.get('detail') or ''):
                if rule != 'listing_70':
                    add(rid, rule, stop.get('detail') or '', stop['reason'].replace(':', ' ').replace('_', ' '),
                        row.get('name'))
    flags = []
    hk = ((s.get('writes') or {}).get('hooks') or {}).get('run_id')
    going = rendered | {rid for rid, (_, kind) in stamped.items() if kind == 'hook'
                        and (picks.get(rid) or {}).get('channel') == 'LinkedIn'}
    for path in files(root, f'tools/research/runs/{hk}/responses/identify-*.json') if hk else []:
        for row in (readj(root, path, {}) or {}).get('people') or []:
            rid = row.get('key') if isinstance(row, dict) else None
            if rid not in going or row.get('identity') != 'confirmed':
                continue                                  # held already: identify stops all but confirmed
            why = research_flag(row.get('notes') or '')
            if not why and row.get('company_matches') is False:
                why = 'company does not match'
            if why:
                p = picks.get(rid) or {}
                flags.append({'record_id': rid, 'name': p.get('name') or rid,
                              'company': acct_name(p.get('account_id') or '', p.get('company_domain') or ''),
                              'flag': why, 'notes': ' '.join((row.get('notes') or '').split())[:300], 'source': path})
    return list(hits.values()), flags


def share_check(plans: list[dict]) -> tuple[list[dict], list[str]]:
    """The plan-by-campaign share check, by the shared code
    (tools/planner/summary.share_check, as the daily review uses it): per
    Campaigns-tab row (its sheet row number), Target %, Allotted (quota),
    Final (where the walk landed people), Final % of level, then one line
    per gap. Empty when no plan carries an allocation."""
    plans = [p for p in plans if isinstance(p.get('allocation'), dict)]
    if not plans:
        return [], []
    summary = shared('tools.planner.summary')
    channel_of: dict = {}
    for p in (x for plan in plans for x in plan.get('picks') or [] if isinstance(x, dict)):
        if p.get('campaign_row') is not None:
            channel_of[p['campaign_row']] = p.get('channel') or 'Email'
    shares: dict = {}
    for plan in plans:
        for g in plan['allocation'].get('groups') or []:
            for r in g.get('rows') or []:
                if r.get('row') is None or f"row:{r['row']}" in shares:
                    continue
                m = re.search(r'/(L[1-4])/', r.get('name') or '')
                ch = channel_of.get(r['row']) or ('LinkedIn' if (r.get('name') or '').startswith('li/') else 'Email')
                row = {'name': r['name'], 'level': m.group(1) if m else None, 'share': r.get('share'), 'channel': ch}
                shares[f"row:{r['row']}"] = row
                shares.setdefault(r['name'], row)
    rows, gaps = summary.share_check([{'report': {'allocation': p['allocation']}} for p in plans], shares)
    for r in rows:
        if r['channel'] == 'LinkedIn':
            r['label'] = f"{r['name']} (LinkedIn)"     # campaign_label reads email row names only
    return rows, gaps


FUNNEL = ('fill:no_persona', 'fill:level_taken', 'fill:no_row_fits')


def funnel(run: dict, picks: list[dict]) -> dict | None:
    """The final plan's fill stage: people in the bank for these accounts,
    the three stops v5 names, every other stop, picks, picks with an email."""
    st = next((x for x in run.get('stages') or [] if x.get('name') == 'fill'), None)
    if not st:
        return None
    by = Counter(x.get('reason') for x in st.get('stopped') or [])
    return {'bank': st.get('arrived') or 0, **{k.split(':')[1]: by.get(k, 0) for k in FUNNEL},
            'other': sum(n for k, n in by.items() if k not in FUNNEL), 'picks': st.get('passed') or 0,
            'with_email': sum(1 for p in picks if p.get('email'))}


def funnel_line(fu: dict | None) -> str:
    if not fu:
        return 'Funnel: no fill stage in the final plan\'s run report.'
    return (f"Funnel: {fu['bank']} people in the bank for these accounts → {fu['no_persona']} no_persona → "
            f"{fu['level_taken']} level_taken (benched for later batches) → {fu['no_row_fits']} no_row_fits → "
            f"{fu['other']} other stops → {fu['picks']} picks → {fu['with_email']} with email.")


def batch_facts(rs: dict, root: str, bN: str, bank: dict, as_of: date | None = None) -> dict:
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
    f['share_rows'], f['share_gaps'] = share_check([plan])
    f['funnel'] = funnel(run, picks)
    f['plan_accounts'] = len({p.get('account_id') for p in picks if p.get('account_id')})
    f['content'] = [(p.get('name') or p.get('record_id'), acct_name(p.get('account_id') or '', p.get('company_domain')
                                                                    or ''), bool(p.get('email')))
                    for p in picks if p.get('lane') == 'content']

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
    pre_rows = []
    if pre:
        with open(os.path.join(root, pre)) as fh:
            pre_rows = [row for row in csv.DictReader(fh) if row.get('record_id') in dom_of]
    for row in pre_rows:
        v = row.get('icp_verdict') or ''
        if v and v != 'in_icp':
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
    stamped_by_id: dict[str, tuple[str, str]] = {}
    sp = newest(root, f'tools/research/runs/*-{B}-openers-openers-stamp*.json')
    for w in ((readj(root, sp, {}) or {}).get('report') or {}).get('writes') or []:
        stamped.append((name_of(w.get('record_id')), w.get('outreach_hook') or ''))
        stamped_by_id[w.get('record_id')] = (w.get('outreach_hook') or '', 'opener')
    for rid, hp in ((hstate or {}).get('people') or {}).items():
        if hp.get('status') == 'stamped':
            stamped.append(((hp.get('person') or {}).get('name') or name_of(rid), hp.get('outreach_hook') or ''))
            stamped_by_id.setdefault(rid, (hp.get('outreach_hook') or '', 'hook'))
    f['stamped'] = stamped
    f['stamp_sources'] = [p for p in (sp, f'tools/research/runs/{hk}/state.json' if hk else None) if p]
    unrendered = {name_of(r) for r in by_id if r not in rendered_ids}
    f['copy_hits'] = copy_hits(texts + [(w, t) for w, t in stamped if w in unrendered])
    f['hard_hits'], f['research_flags'] = rule_checks(
        root, f, s, plan, hstate=hstate or {}, oi=oi, pre_rows=pre_rows, stamped=stamped_by_id,
        rendered={r.get('record_id') for r in f['renders']}, acct_name=acct_name,
        as_of=as_of or datetime.now(timezone.utc).date(), e1=email1_people(root, s, B), cfg=outreach_config(root))
    # Luka 10-12: never a company's full name in any email ("leasing at Atrium").
    full = full_names(rs, root, plan)
    texts_by_id = [(r.get('record_id'), r.get('text') or '', 'rendered email') for r in f['renders']]
    texts_by_id += [(rid, t, f'stamped {kind}') for rid, (t, kind) in stamped_by_id.items() if rid not in rendered_ids]
    names_hit = []
    for rid, t, where in texts_by_id:
        aid = (by_id.get(rid) or {}).get('account_id')
        if aid in full and shared('tools.ingest.reply_text').has_full_company_name(t, full[aid]):
            names_hit.append((name_of(rid), full[aid][0], where))
    f['name_hits'] = names_hit
    return f


def full_names(rs: dict, root: str, plan: dict) -> dict[str, list[str]]:
    """account_id -> every full name on record for it (the Attio name, the
    site name, pick.py's and the plan's), each ' | ' part apart."""
    D, L = rs['plan_date'], rs['label']
    raw: dict[str, list[str]] = {}

    def put(aid, name):
        for part in str(name or '').split(' | '):
            part = part.strip(' ,.')
            if aid and part and part not in raw.setdefault(aid, []):
                raw[aid].append(part)
    p = newest(root, f'tools/finder/runs/*-{L}-accounts.csv')
    if p:
        with open(os.path.join(root, p)) as fh:
            for row in csv.DictReader(fh):
                put(row.get('record_id'), row.get('attio_name'))
                put(row.get('record_id'), row.get('site_name'))
    for a in (readj(root, f'{RUNS}/{D}-{L}-candidates.json', {}) or {}).get('refill_accounts') or []:
        put(a.get('record_id'), a.get('name'))
    for a in plan.get('accounts') or []:
        put(a.get('record_id'), a.get('name'))
    return raw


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


def share_table(rows: list[dict], gaps: list[str], people: int, accounts: int, *, round_level: bool = False) -> list[str]:
    """v5's plan-by-campaign table: Campaign | Target % | Allotted | Final |
    Final % of level in Campaigns-tab order, then one line per gap. Across
    batches the small-level rounding lines are collapsed into a count (each
    batch lists its own), as the daily review does."""
    if round_level:
        rounding = [g for g in gaps if ', rounded to ' in g]
        gaps = [g for g in gaps if ', rounded to ' not in g]
        if rounding:
            gaps.append(f'{len(rounding)} small-level rounding gaps (each batch below lists its own)')
    out = [f'**Plan: {people} people across {accounts} accounts**', '']
    out += table(('Campaign', 'Target %', 'Allotted', 'Final', 'Final % of level'),
                 [(r['label'], f"{r['share']:g}%" if isinstance(r.get('share'), (int, float)) else '-', r['allotted'],
                   r['final'], f"{r['final_pct']}%") for r in rows])
    return out + [''] + ([f'- {g}' for g in gaps] or ['- every campaign matches its share'])


def preflight(rs: dict, root: str) -> dict:
    """batch.py check's findings for this round (round.py preflight_rel)."""
    return readj(root, f"{RUNS}/{rs['plan_date']}-{rs['label']}-preflight.json", {}) or {}


def email1_tables_mod():
    """context/process/workflows/batch/email1_tables.py (W2), the settled
    contract: load_rows(runs_dir, batch) -> (run_id | None, people dict),
    rule_hits(people) -> {people, stopped, findings, flags, magnet_altered,
    subject_mismatch}, pair_table(people) -> str, person_table(people) ->
    str. Lazy, by path like batch.py's own siblings, and fault tolerant -- a
    round report must still render when that module, or any email1 run,
    doesn't exist yet. None when it can't be loaded at all."""
    path = os.path.join(HERE, '..', 'batch', 'email1_tables.py')
    if not os.path.exists(path):
        return None
    try:
        spec = importlib.util.spec_from_file_location('batch_cursor_email1_tables', path)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod
    except Exception:  # noqa: BLE001 - never fail the round report over this
        return None


def hook_magnet_section(rs: dict, root: str, facts: list[dict], pre: dict) -> list[str]:
    """Hook x magnet (round): the Config line (outreach copy version and
    status) and the H2 row (whether the hiring-signal hook is Live, and
    whether hiring.py actually ran this round), then the pair table and
    check 7 (email1 rule hits, via email1_tables.rule_hits -- imports
    email1.check_email1, no copied regexes, and never LISTING_MAX_DAYS: the
    listing window for a listing-hook draft is the sheet's own, F9.6).
    Before '### Listing groups (round)' (CONTEXT SS4.2)."""
    L = rs['label']
    oc = pre.get('outreach_copy') or {}
    live_hooks = oc.get('live_hooks') or []
    h2 = next((h for h in live_hooks if h.get('signal') == 'hiring'), None)
    lines = ['', '### Hook x magnet (round)', '',
            f"Config: outreach copy {oc.get('version') or 'unknown version'} "
            f"({oc.get('status') or 'not checked'}), {len(live_hooks)} live hook(s)."]
    hiring_ran = bool(glob.glob(os.path.join(root, 'tools/research/runs', f'*-{L}-hiring-facts.json')))
    lines.append(f"H2 (hiring): {'Live' if h2 else 'not Live'}"
                 + (f", hiring.py {'ran' if hiring_ran else 'did not run'} this round" if h2 else '') + '.')
    et = email1_tables_mod()
    if et is None:
        lines += ['', 'Pair table and check 7 (email1 rule hits): email1_tables.py is not built yet.', '']
        return lines
    runs_dir = os.path.join(root, 'tools/research/runs')
    people: dict = {}
    runs: list[str] = []
    for f in facts:
        try:
            run_id, rows = et.load_rows(runs_dir, f['B'])
        except Exception as e:  # noqa: BLE001 - one unreadable run never fails the report
            runs.append(f"{f['B']} unreadable ({type(e).__name__}: {str(e)[:80]})")
            continue
        if run_id and isinstance(rows, dict) and rows:
            runs.append(f"{f['B']} `{run_id}` ({len(rows)} people)")
            people.update(rows)               # record ids are unique across a round's batches
    if not people:
        lines += ['', 'No email1 run for any batch this round.'
                  + (f" ({'; '.join(runs)})" if runs else ''), '']
        return lines
    lines += ['', f"Email 1 runs: {'; '.join(runs)}.", '']
    for name in ('pair_table', 'person_table'):
        try:
            lines += str(getattr(et, name)(people)).split('\n') + ['']
        except Exception as e:  # noqa: BLE001 - a table is a nicety; check 7 still renders
            lines += [f'{name} could not be built ({type(e).__name__}: {str(e)[:120]}).', '']
    try:
        lines += [email1_rules_line(et.rule_hits(people)), '']
    except Exception as e:  # noqa: BLE001 - never silent: the agent runs the CLI and lists its line
        lines += [f'Email 1 rules (check 7): could not run ({type(e).__name__}: {str(e)[:120]}). Run '
                  f'`python3 context/process/workflows/batch/email1_tables.py --batch <B>` per batch and list '
                  f'its `Email 1 rules` line.', '']
    return lines


def email1_rules_line(hits: dict) -> str:
    """Check 7 from email1_tables.rule_hits: every check_email1 finding and
    flag on a verified email, plus a magnet line not sent word for word
    (magnet_altered) and a subject that does not match the hook's subject
    (subject_mismatch). 'Email 1 rules: 0 hits' when clean (F11.4)."""
    findings, flags = dict(hits.get('findings') or {}), dict(hits.get('flags') or {})
    total = (sum(findings.values()) + sum(flags.values()) + int(hits.get('magnet_altered') or 0)
             + int(hits.get('subject_mismatch') or 0))
    scope = f"{hits.get('people', 0)} verified email(s), {hits.get('stopped', 0)} held before review"
    if not total:
        return f'Email 1 rules: 0 hits (check 7 = 0; {scope})'

    def counts(d: dict) -> str:
        return ', '.join(f'{k} {v}' for k, v in sorted(d.items())) or 'none'
    return (f"Email 1 rules: {total} hits (check 7 = {total}; {scope}); findings {counts(findings)}; "
            f"flags {counts(flags)}; magnet_altered {hits.get('magnet_altered', 0)}; "
            f"subject_mismatch {hits.get('subject_mismatch', 0)}")


def render_vendor(rs: dict, root: str) -> list[str]:
    """The vendor health batch.py check read before the round (the daily
    review's red flags), first in the report: Luka 10-08, a paid vendor
    with zero finds, refusals or errors leads the message."""
    pre = preflight(rs, root)
    vh = pre.get('vendor_health') or {}
    lines = ['## Vendor health (before the round)', '']
    if not pre:
        return lines + ['Not checked: no preflight file (batch.py check ran before 2026-10-15). Run '
                        '`python3 -m tools.planner.daily_review` on the box or the laptop.', '']
    if vh.get('error'):
        lines.append(f"Not read: {vh['error']}.")
    flags = vh.get('flags') or []
    lines += ([f'**RED FLAGS ({len(flags)})**'] + [f'- {x}' for x in flags]) if flags else ['Red flags: none.']
    lines += [''] + list(vh.get('table') or []) + [f'- {n}' for n in vh.get('notes') or []]
    d = pre.get('demand') or {}
    if d.get('planned'):
        lines.append('- Plan day ' + str(d.get('plan_today')) + ': ' + '; '.join(
            f"{ch} P {sum(v.values())}" for ch, v in d['planned'].items()) + '.')
    eng = pre.get('linkedin_engine') or {}
    if eng:
        lines.append(f"- LinkedIn engine: {eng.get('live', 0)} of {eng.get('campaigns', 0)} campaigns live, seats "
                     f"sending {', '.join(eng.get('seats_sending') or []) or 'none'}; dryRun "
                     f"{eng.get('dry_run', 'not checked')}.")
    lines.append(f"- From `{RUNS}/{rs['plan_date']}-{rs['label']}-preflight.json` (batch.py check, {pre.get('at')}).")
    return lines + ['']


def hit_status(h: dict, rr: dict | None) -> str:
    out = ((rr or {}).get('by_id') or {}).get(h['record_id'])
    if out:
        return out
    if h['channel'] == 'LinkedIn':
        return 'LinkedIn: not an email draft, not rejected here (cancel it in the engine if Luka says so)'
    if not h['draft']:
        return 'held already: no email draft'
    if (rr or {}).get('status') == 'failed':
        return f"NOT rejected (rejection failed: {rr.get('error')}): reject it in Attio before approving"
    return 'not rejected yet (report preview)'


def render_holds(rs: dict, facts: list[dict]) -> list[str]:
    """'Hold these before approving', at the top: the runbook's four hard
    rule-breakers (set to hook_status=rejected in code before this report)
    and the research flags (identify doubts about people still going out)."""
    rr = rs.get('rule_rejects') or {}
    hits = [(f['bN'], h) for f in facts for h in f.get('hard_hits') or []]
    flags = [(f['bN'], x) for f in facts for x in f.get('research_flags') or []]
    lines = ['## Hold these before approving', '',
             'Hard rule-breakers (batch-runbook.md steps 6-7: ' + ', '.join(HARD_RULES.values()) + '). Their email '
             'drafts were set to hook_status=rejected in code before this report (round_dispatch.reject_rule_breakers, '
             'nothing else in Attio): approve_drafts.py never flips a rejected draft and dispatch holds it as '
             'push:review_rejected.', '']
    if hits:
        lines += table(('Batch', 'Person', 'Company', 'Rule', 'Evidence', 'Status'),
                       [(b, h['name'], h['company'], HARD_RULES[h['rule']], f"{h['source']}: {h['evidence']}",
                         hit_status(h, rr)) for b, h in hits])
    else:
        lines.append('None found in the listing facts, the pre-check, the opener, email1 or judge holds.')
    if rr.get('log'):
        lines.append(f"\nRejection log: `{rr['log']}`.")
    lines += ['', 'Research flags (identify notes doubting someone still going out; not rejected, Luka decides):', '']
    if flags:
        lines += table(('Batch', 'Person', 'Company', 'Flag', 'Notes'),
                       [(b, x['name'], x['company'], x['flag'], x['notes']) for b, x in flags])
    else:
        lines.append('None.')
    return lines + ['']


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
             f'Every number below is computed from the run files by round_report.py.', '']
    lines += render_vendor(rs, root) + render_holds(rs, facts)
    lines += ['## Headline', '',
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
         f'${se["total"]:.2f} ({se["calls"]} calls'
         + ''.join(f'; {j} ${v["total"]:.2f} / {v["calls"]}' for j, v in sorted(se.get('by_job', {}).items()))
         + ')' if se['logged']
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
    lines += hook_magnet_section(rs, root, facts, preflight(rs, root))
    lines += ['', '### Listing groups (round)', '']
    allg: dict[str, list[str]] = {}
    for f in facts:
        for k, v in f['listing_groups'].items():
            allg.setdefault(k, []).extend(v)
    lines += group_table(allg, names=False)
    lines += ['', '### Plan by campaign (round)', '']
    rows, gaps = share_check([f['plan'] for f in facts])
    t, tot = plan_table(sum((f['plan_rows'] for f in facts), Counter()))
    if rows:
        lines += share_table(rows, gaps, sum(f['n_picks'] for f in facts), sum(f['plan_accounts'] for f in facts),
                             round_level=True)
        fus = [f['funnel'] for f in facts if f['funnel']]
        lines += ['', funnel_line({k: sum(x[k] for x in fus) for k in fus[0]} if fus else None)]
    else:
        lines += t
    lines += ['', tot]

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
    t, tot = plan_table(f['plan_rows'])
    if f['share_rows']:
        lines += ['', '### Plan by campaign', '']
        lines += share_table(f['share_rows'], list(f['share_gaps']), f['n_picks'], f['plan_accounts'])
        lines += ['', funnel_line(f['funnel'])]
    else:
        lines += ['', '### Level | Lane | Use case | People', ''] + t
    lines += ['', tot]
    content = f.get('content') or []
    with_email = [f'{n} ({c})' for n, c, e in content if e]
    no_email = [f'{n} ({c})' for n, c, e in content if not e]
    lines.append(f"Content picks (template copy, go out with the approval): {len(content)}"
                 + (f"; with an email: {', '.join(with_email)}" if with_email else '')
                 + (f"; no email yet: {', '.join(no_email)}" if no_email else '') + '.')
    return lines


ANSWER = 'Answer: _(agent: confirmed / hits listed)_'


def check_block(title: str, rows: list[str], none: str) -> list[str]:
    """One check: its title, the candidates code found (or why none), the answer line."""
    return ['', title, ''] + (rows or [none]) + ['', ANSWER]


def render_checks(facts: list[dict]) -> list[str]:
    lines = ['', '## Output checks (agent fills this in)', '',
             'For each batch, confirm every item from the files named and fill in its Answer line. List every '
             'hit with the person and the file it is in; Luka fixes or holds it in Attio at review. Never edit a draft, '
             'a run file or icp_status yourself. The four hard rule-breakers are already rejected in code: see '
             '"Hold these before approving" at the top.']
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
            f'commercial and residential counts as In; {ICP_OUT}.',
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
        lines += check_block(
            '**6. Full company names.** Never a company\'s full name in any email (Luka 10-12: "leasing at Atrium", '
            'not "Atrium Management Company").',
            table(('Person', 'Full name found', 'In'), f['name_hits']) if f.get('name_hits') else [],
            'Code found no full company name in the rendered emails or the stamped lines '
            '(tools/ingest/reply_text.has_full_company_name).')
    return lines


def batches_facts(rs: dict, root: str, as_of: date | None = None) -> tuple[list[dict], dict]:
    bank = bank_rows(rs, root)
    return [batch_facts(rs, root, bN, bank, as_of) for bN in rs.get('batches') or []], bank


def rule_breakers(rs: dict, root: str, as_of: date | None = None) -> list[dict]:
    """Every hard-rule hit of the batches in review, each with its batch
    ('bN', 'B'): what round_dispatch.reject_rule_breakers rejects (the hits
    whose 'draft' is True) and what the report lists. Read-only."""
    facts, _ = batches_facts(rs, root, as_of)
    return [dict(h, bN=f['bN'], B=f['B']) for f in facts if f['in_review'] for h in f['hard_hits']]


def text(rs: dict, root: str, as_of: date | None = None) -> str:
    """The report's markdown, read-only over the files."""
    facts, bank = batches_facts(rs, root, as_of)
    return render(rs, root, facts, bank)


def draft(rs: dict, root: str, as_of: date | None = None) -> str:
    """Write tools/planner/runs/<D>-<L>-round-report.md; returns its repo-relative path."""
    path = f"{RUNS}/{rs['plan_date']}-{rs['label']}-round-report.md"
    full = os.path.join(root, path)
    os.makedirs(os.path.dirname(full), exist_ok=True)
    body = text(rs, root, as_of)
    tmp = full + '.tmp'
    with open(tmp, 'w') as fh:
        fh.write(body)
    os.replace(tmp, full)
    return path
