"""The planner sheet's "Batches" tab: one row per batch per day sent, plus the
month tabs' E cells rolled up from it.

WHY (Luka, 2026-10-15): "add a tab for batches ... keep tab of everything ...
the numbers in there roll up into the executed columns ... dont overly
complicate it. its just to keep a log of everything happening." Two batch
systems (Claude Code loop-*, Cursor cursor-*) write E by hand-run writebacks
today; a batch whose dispatch report was never written (loop-oct14b-b30) has
no number anywhere but Attio. So Attio campaign_enrollments are the truth,
counted exactly like writeback.py (enrolled_date day, channel, lane = first
path segment of campaign_name, 'li/<lane>/...' uses the second), and every
row is rebuilt from the run files + Attio on every sync. The only state the
tab holds that is not recomputed is the Adjustment rows (manual corrections,
e.g. people paused before sending), which are read back and kept.

Every E cell of a lane row of the month tabs (found by its column-A label,
email Podcast..Content and the LinkedIn block, wherever they sit) becomes
=SUMIFS(Batches!<lane col>:<lane col>,Batches!$A:$A,DATE(y,m,d)); P cells and
the total rows are never touched. A lane row added later (Nov/Dec have no
LinkedIn block yet) needs `setup --apply` again.

Same rows on every machine: a tracked, unmodified run file is timed by its
last commit (a fresh clone resets mtimes), a send is credited by the dispatch
reports' own timestamps, and times print in Europe/London.

The "Daily" tab (2026-10-15, the Prospecting dashboard's only source; Luka:
built from sheet data only): one row per day from TRUTH_START, rebuilt by the
same sync from the same rows, plus the pool json files pick.py writes
(tools/planner/runs/<date>-<label>-pool.json) and the reply sheet (first
yes/later/question reply per person, counts only). Columns are found by their
header names (DAILY_HEADER), so the dashboard never reads a letter. A missing
pool json or an unreadable reply sheet leaves its columns blank, never fails.

    python3 context/process/workflows/batch/batch_log.py sync [--apply] [--quiet] [--min-interval-s N] [--strict]
    python3 context/process/workflows/batch/batch_log.py setup [--apply] [--month 'Oct 2026' ...] [--seed-adjustments] [--seed-through 2026-10-14]
    python3 context/process/workflows/batch/batch_log.py adjust --day 2026-10-09 --lane Email:content --n -2 --note '...' [--apply]
    python3 context/process/workflows/batch/batch_log.py verify [--day 2026-10-14 ...]

Dry by default: only --apply writes, and only the sheet (never Attio). sync
exits 0 even on failure (one 'batch_log: ...' line) unless --strict, so a
caller step never fails because of the log.
"""
from __future__ import annotations

import argparse
import collections
import json
import math
import os
import re
import subprocess
import sys
from datetime import date, datetime, timedelta

REPO = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..', '..'))
if REPO not in sys.path:
    sys.path.insert(0, REPO)

from tools.planner import sheet as sh  # noqa: E402
from tools.planner.models import SHEET_CHANNEL_ROWS, SHEET_LANE_ROWS  # noqa: E402

TAB = sh.BATCHES_TAB
TAB_RANGE = f'{TAB}!A1:W5000'
MONTHS = ['Oct 2026', 'Nov 2026', 'Dec 2026']
MONTH_RANGE = "'{tab}'!A1:BM20"
LANE_SCAN_ROWS = range(3, 21)                # lane rows found by label; totals are not lanes
START = date(2026, 10, 7)                    # batches from here on
TRUTH_START = date(2026, 10, 1)              # Attio truth (and Other rows) from here on
# The last day the old writeback.py wrote E values (Luka 2026-10-15: the sheet
# equals Attio for 10-14 and 10-15). seed_adjustments keeps differences only up
# to here: a later gap is a writeback that never ran, not a correction.
SEED_THROUGH = date(2026, 10, 14)
try:
    from zoneinfo import ZoneInfo
    TZ = ZoneInfo('Europe/London')          # the laptop's zone; one zone on every machine
    ET = ZoneInfo('America/New_York')       # the reply sheet's dates
except Exception:  # noqa: BLE001 - no tz database: local time
    TZ = ET = None
LAST_PATH = 'tools/planner/runs/batch-log-last.json'
RUN_DIRS = ('tools/planner/runs', 'tools/finder/runs', 'tools/research/runs', 'tools/ingest/runs')
INDEX_PATH = 'context/history/batch-index.jsonl'
OTHER, ADJUST = 'Other (not a batch)', 'Adjustment'
OTHER_NOTE = 'referrals, chase, pre-batch sends'

# 2026-10-15 (Luka: "33 in review and 38 in sent? i dont understand"): drafts written
# are the personalised emails that went to his review; Sent is everything that went
# out = the approved drafts (Podcast, Mentorship, Sales) + Content (template copy,
# never reviewed) + LinkedIn. "Not sent" = picks that did not go out (reason in Note).
# Lane columns stay M..T so the month-tab E formulas never move.
# Luka 2026-10-15: "put bench before sent".
HEADER = ['Date sent', 'Batch', 'System', 'Status', 'Updated', 'Accounts', 'People found', 'Picks',
          'With email', 'Drafts written', 'Bench', 'Sent', 'Podcast', 'Mentorship', 'Sales', 'Content (template)',
          'LI Podcast', 'LI Mentorship', 'LI Sales', 'LI Content', 'Not sent', 'Spend $', 'Note']
WIDTH = len(HEADER)                           # 23: A..W
LEGEND = [['How to read a row'],
          ['Drafts written = personalised emails that went to your Attio review'],
          ['Sent = approved drafts (Podcast + Mentorship + Sales) + Content (template, no review) + LinkedIn'],
          ['Not sent = picks that did not go out: held at review or by the rules, or no email (see Note)'],
          # 2026-10-15: pick.py never returns to a used account, so "later sweeps pick them" was false.
          ['Bench = target-role people found at these accounts but not picked this time (one per level per '
           'account per 21-day cycle). No second pass over used accounts exists yet.'],
          ['Executed (E) on the month tabs = these lane columns summed per day']]
# lane key (writeback's models.lane_key form) -> its header, and from HEADER its
# column letter. Rows already on the tab are read by their header names
# (header_index), so moving a column never misreads a number; only the month-tab
# E formulas then need `setup --apply` to point at the new letters.
LANE_HEADER = {'Email:podcast': 'Podcast', 'Email:mentorship': 'Mentorship', 'Email:sales': 'Sales',
               'Email:content': 'Content (template)', 'LinkedIn:podcast': 'LI Podcast',
               'LinkedIn:mentorship': 'LI Mentorship', 'LinkedIn:sales': 'LI Sales', 'LinkedIn:content': 'LI Content'}
OLD_NAMES = {'Content (template)': ('Content',)}          # headers before 2026-10-15
LANE_COL = {k: chr(65 + HEADER.index(h)) for k, h in LANE_HEADER.items()}
LANES = list(LANE_COL)
COL_IDX = {chr(65 + i): i for i in range(26)}

# The Daily tab (Contract 2 of the 2026-10-15 Prospecting build spec). The
# dashboard finds every column by these exact names, so renaming one breaks it.
DAILY_TAB = 'Daily'
DAILY_HEADER = ['Date', 'People contacted', 'Emails sent', 'Accounts used', 'Accounts selected', 'People found',
                'Contacted at searched accounts', 'Accounts reached to date', 'In-ICP accounts',
                'Accounts never picked', 'Never picked 51-250', 'Never picked 11-50', 'New conversations']
DAILY_LAST_COL = chr(64 + len(DAILY_HEADER))    # M
SYNCED_RANGE = f'{DAILY_TAB}!O1:O2'             # "Synced" / "15 Oct 2026, 14:02"
POOL_DIR = 'tools/planner/runs'
POOL_RE = re.compile(r'^\d{4}-\d{2}-\d{2}-.+-pool\.json$')
BANDS = ('51-250', '11-50')
# The fast-reply sheet (tools/ingest/lead_lists.py SHEET_ID): A Date (ET text
# "YYYY-MM-DD HH:MM"), D Email, H Type. A conversation = a person's first reply
# of one of these types; only counts ever reach the planner sheet.
REPLY_SHEET_ID = '1lmqrTyC8lY5zuK_Le3rF7MsioZdEZ6jtYEtHe_fH8fU'
REPLY_RANGE = 'Replies!A1:H5000'
CONVERSATION_TYPES = ('yes', 'later', 'question')


def header_index(header_row) -> dict[str, int]:
    """{column name: index} of a tab's row 1 (current names, plus the old ones);
    falls back to HEADER's own positions when row 1 is missing or unreadable."""
    names = [str(x).strip() for x in (header_row or [])]
    idx = {n: i for i, n in enumerate(names) if n}
    for new, olds in OLD_NAMES.items():
        for o in olds:
            if new not in idx and o in idx:
                idx[new] = idx[o]
    if not all(h in idx for h in ('Date sent', 'Batch', 'Note', *LANE_HEADER.values())):
        return {h: i for i, h in enumerate(HEADER)}
    return idx
STAGES = ['Picked', 'Searching', 'Researching', 'In review']
REVIEW_SENT_ANYWAY = ('not_personalized', 'not_email')   # template + LinkedIn picks: they go out
HOLD_LABEL = {'no_email': 'no email', 'missing_variable': 'missing personal line'}


def not_sent_note(not_sent: int, review_holds) -> str:
    """'not sent 8: no email 2, missing personal line 1, held at pre-send check 5'.
    The pre-send part is the rest: picks the review passed that dispatch or
    the pre-send rules (a hold by Claude or Luka) kept back."""
    parts = [f'{HOLD_LABEL.get(k, k.replace("_", " "))} {v}' for k, v in
             sorted(review_holds.items(), key=lambda kv: -kv[1]) if v]
    rest = not_sent - sum(review_holds.values())
    if rest > 0:
        parts.append(f'held at pre-send check {rest}')
    return f'not sent {not_sent}: ' + ', '.join(parts) if parts and not_sent else (
        'all sent' if not not_sent else f'not sent {not_sent}')


# ------------------------------------------------------------------ helpers

def _say(msg: str) -> None:
    print(f'batch_log: {msg}')


def _read_json(path: str):
    try:
        with open(path, encoding='utf-8') as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def _num(v) -> float:
    return v if isinstance(v, (int, float)) and not isinstance(v, bool) else 0


def _strict_int(text) -> int | None:
    """A sheet number as an int, or None when it is not one. '' / '-' -> 0,
    '1,234' -> 1234, accounting '(2)' and a typographic minus '−2' -> -2."""
    s = str(text if text is not None else '').replace(',', '').replace('\u2212', '-').strip()
    if s in ('', '-'):
        return 0
    if s.startswith('(') and s.endswith(')'):
        s = '-' + s[1:-1].strip()
    try:
        f = float(s)
    except ValueError:
        return None
    return int(f) if math.isfinite(f) and f == int(f) else None


def _int(text) -> int:
    """A sheet cell as an int: '' / '-' / junk -> 0, '1,234' -> 1234."""
    v = _strict_int(text)
    return 0 if v is None else v


def _day(text) -> date | None:
    """A Date sent cell read back (formatted): ISO, 10/14/2026, Oct 14, 2026."""
    s = str(text or '').strip()
    for fmt in ('%Y-%m-%d', '%m/%d/%Y', '%d/%m/%Y', '%b %d, %Y', '%d %b %Y', '%Y/%m/%d',
                '%B %d, %Y', '%d %B %Y', '%b %d %Y', '%a, %b %d, %Y', '%d.%m.%Y'):
        try:
            return datetime.strptime(s, fmt).date()
        except ValueError:
            pass
    return None


def _local(ts: float) -> datetime:
    """Epoch seconds in the one zone every machine prints (TZ)."""
    return datetime.fromtimestamp(ts, TZ) if TZ else datetime.fromtimestamp(ts)


def _today(now: datetime) -> date:
    return _local(now.timestamp()).date()


def _epoch(iso) -> float | None:
    """Attio's '2026-10-14T17:23:41.969203628Z' -> epoch seconds."""
    if not iso:
        return None
    s = re.sub(r'(\.\d{6})\d+', r'\1', str(iso)).replace('Z', '+00:00')
    try:
        return datetime.fromisoformat(s).timestamp()
    except ValueError:
        return None


def _load_env(root: str) -> None:
    """A logging step should not fail because its caller did not source .env.
    Fills only missing keys, never prints anything."""
    if os.environ.get('ATTIO_API_KEY'):
        return
    try:
        with open(os.path.join(root, '.env'), encoding='utf-8') as f:
            for line in f:
                line = line.strip()
                if '=' in line and not line.startswith('#'):
                    k, v = line.split('=', 1)
                    k = k.replace('export ', '').strip()
                    os.environ.setdefault(k, v.strip().strip('"').strip("'"))
    except OSError:
        pass


def lane_key_of(channel, campaign_name) -> str:
    """writeback.py's counting: lane = first path segment, li/<lane>/... the
    second; channel blank counts as Email."""
    name = str(campaign_name or '')
    lane = name.split('/')[0].lower()
    if lane == 'li':
        lane = (name.split('/') + [''])[1].lower()
    return f'{channel or "Email"}:{lane}'


# --------------------------------------------------------------- discovery

def _listing(root: str) -> dict[str, list[str]]:
    out = {}
    for d in RUN_DIRS:
        try:
            out[d] = sorted(os.listdir(os.path.join(root, d)))
        except OSError:
            out[d] = []
    return out


def _batch_files(listing, batch: str) -> list[str]:
    """Every run file (or hooks dir) whose name carries '-<batch>-' or ends
    '-<batch>.<ext>'; 'loop-oct07-b1' never catches 'loop-oct07-b10'."""
    mid, end = f'-{batch}-', f'-{batch}.'
    return [f'{d}/{n}' for d, names in listing.items() for n in names if mid in n or end in n]


def _index_rows(root: str) -> dict[str, dict]:
    rows = {}
    try:
        with open(os.path.join(root, INDEX_PATH), encoding='utf-8') as f:
            for line in f:
                try:
                    d = json.loads(line)
                except ValueError:
                    continue
                if isinstance(d, dict) and d.get('batch'):
                    rows[d['batch']] = d
    except OSError:
        pass
    return rows


COHORT_RE = re.compile(r'^\d{4}-\d{2}-\d{2}-((?:loop|cursor)-.+)-cohort\.txt$')


def git_times(root: str) -> dict[str, float]:
    """{run-dir entry ('tools/planner/runs/<name>'): last commit epoch} for
    every tracked entry with no local change. A fresh clone (Cursor VM) or a
    pull resets mtimes to checkout time; commit times are the same on every
    machine. An untracked or modified entry (a batch running here) is absent,
    so the caller falls back to its mtime. No git -> {} (mtimes only)."""
    def git(*args):
        return subprocess.run(['git', '-C', root, *args], capture_output=True, text=True,
                              check=False, timeout=60)
    try:
        top = git('rev-parse', '--show-toplevel')
        if top.returncode != 0 or os.path.realpath(top.stdout.strip()) != os.path.realpath(root):
            return {}
        log = git('log', '--format=%x00%ct', '--name-only', '--', *RUN_DIRS)
        status = git('status', '--porcelain', '-z', '--untracked-files=all', '--', *RUN_DIRS)
    except (OSError, subprocess.SubprocessError):
        return {}
    if log.returncode != 0 or status.returncode != 0:
        return {}

    def entry(path):
        parts = path.strip().strip('"').split('/')
        return '/'.join(parts[:4]) if len(parts) >= 4 else None

    out, ts = {}, None
    for line in log.stdout.splitlines():
        if line.startswith('\x00'):
            ts = float(line[1:] or 0)
        elif line.strip() and ts is not None:
            k = entry(line)
            if k and ts > out.get(k, 0):
                out[k] = ts
    toks = status.stdout.split('\x00')
    i = 0
    while i < len(toks):
        t = toks[i]
        i += 1
        if len(t) < 4:
            continue
        out.pop(entry(t[3:]), None)
        if t[0] in 'RC':          # a rename/copy: the next token is the old path
            out.pop(entry(toks[i]) if i < len(toks) else None, None)
            i += 1
    return out


def _ftime(root, rel, times) -> float | None:
    """The time a run entry was last touched: its commit time when tracked
    and unchanged (same on every machine), else its mtime."""
    return times[rel] if times and rel in times else _mtime(root, rel)


def discover_batches(root: str = REPO, listing=None, index=None, times=None) -> list[dict]:
    """Batches from the cohort files (tools/planner/runs/<date>-<batch>-cohort.txt)
    plus the batch-index rows, from START on. A batch's start is its cohort's
    time (else its oldest file, else the index run_date); file times come
    from git_times() where it knows the file."""
    listing = listing if listing is not None else _listing(root)
    index = index if index is not None else _index_rows(root)
    times = times if times is not None else {}
    cohorts = {}
    for n in listing.get('tools/planner/runs', []):
        m = COHORT_RE.match(n)
        if m:
            cohorts[m.group(1)] = f'tools/planner/runs/{n}'
    names = set(cohorts) | {b for b in index if re.match(r'^(loop|cursor)-', b)}
    out = []
    for b in names:
        files = _batch_files(listing, b)
        mtimes = {f: _ftime(root, f, times) for f in files}
        mtimes = {f: t for f, t in mtimes.items() if t is not None}
        if b in cohorts and cohorts[b] in mtimes:
            start = mtimes[cohorts[b]]
        elif mtimes:
            start = min(mtimes.values())
        else:
            rd = (index.get(b) or {}).get('run_date')
            start = datetime.fromisoformat(rd).timestamp() if rd else None
        if start is None:
            continue
        rd = (index.get(b) or {}).get('run_date')
        if (date.fromisoformat(rd) if rd else _local(start).date()) < START:
            continue
        out.append({'batch': b, 'system': 'Cursor' if b.startswith('cursor-') else 'Claude Code',
                    'start': start, 'cohort': cohorts.get(b), 'files': mtimes, 'index': index.get(b),
                    'local': {f for f in mtimes if f not in times}})
    return sorted(out, key=lambda x: (x['start'], x['batch']))


def _mtime(root, rel) -> float | None:
    try:
        return os.path.getmtime(os.path.join(root, rel))
    except OSError:
        return None


def _preferred(paths: list[str], docs: dict) -> dict | None:
    """The applied report wins over a dry one, else the latest filename."""
    have = [p for p in sorted(paths) if isinstance(docs.get(p), dict)]
    applied = [p for p in have if docs[p].get('applied') is True]
    pick = (applied or have)
    return docs[pick[-1]] if pick else None


def batch_accounts(root: str, b: dict) -> dict[str, set[str]]:
    """{account record_id: its domains} of a batch: the cohort file's lines
    (id, domain, domain), else the batch-index row's accounts. {} = unknown."""
    out = {}
    if b.get('cohort'):
        try:
            with open(os.path.join(root, b['cohort']), encoding='utf-8') as f:
                for line in f:
                    parts = [p.strip() for p in line.rstrip('\n').split('\t')]
                    if parts and parts[0]:
                        out.setdefault(parts[0], set()).update(p.lower() for p in parts[1:] if p)
        except OSError:
            pass
    if not out:
        for a in ((b.get('index') or {}).get('accounts') or []):
            if isinstance(a, dict) and a.get('record_id'):
                out.setdefault(str(a['record_id']), set()).update(
                    {str(a['domain']).strip().lower()} if a.get('domain') else set())
    return out


FIND_RE = re.compile(r'^\d{4}-\d{2}-\d{2}-(.+?)-find-.+\.json$')


def finder_people(root: str, batches, listing) -> dict[str, int]:
    """People found per batch, by cohort membership, not by file name.

    WHY (2026-10-15): on 10-09 finder reports were filed under the wrong batch
    label (the b13-labelled reports hold b14's cohort, b14's hold b15's) and
    b15's accounts were searched twice, so summing by label double-counted
    213 people. Every finder report filed under some batch's label is read;
    each account it covers (report.accounts) goes to the batch whose cohort
    holds that account (its own label's batch when that one does, else the
    cohort that started last before the report), and a batch keeps one report
    per account: the newest by its ended time (what the batch's own merged
    accounts CSV kept). Reports under no batch label (proof, research runs)
    are never a batch's search. A batch with no account assigned is absent,
    unless its label's reports covered accounts that went to other batches:
    then it is None (blank), never the label sum, which would count those
    people a second time."""
    names = {b['batch'] for b in batches}
    start = {b['batch']: b['start'] for b in batches}
    accts = {b['batch']: batch_accounts(root, b) for b in batches}
    by_id, by_dom = collections.defaultdict(set), collections.defaultdict(set)
    for name, ids in accts.items():
        for rid, doms in ids.items():
            by_id[rid].add(name)
            for d in doms:
                by_dom[d].add(name)
    best = collections.defaultdict(dict)        # batch -> {account id: ((ended, file), people)}
    listed = set()                              # labels whose reports covered some cohort's account
    for n in listing.get('tools/finder/runs', []):
        m = FIND_RE.match(n)
        if not m or m.group(1) not in names or n.endswith('-site-email-facts.json'):
            continue
        doc = _read_json(os.path.join(root, 'tools/finder/runs', n))
        if not isinstance(doc, dict):
            continue
        t = _epoch(doc.get('ended')) or _epoch(doc.get('started')) or 0
        for a in ((doc.get('report') or {}).get('accounts') or []):
            if not isinstance(a, dict):
                continue
            rid, dom = str(a.get('record_id') or '').strip(), str(a.get('domain') or '').strip().lower()
            hits = by_id.get(rid, set()) | by_dom.get(dom, set())
            if not hits:
                continue
            listed.add(m.group(1))
            if m.group(1) in hits:
                target = m.group(1)
            else:
                order = sorted(hits, key=lambda x: (start[x], x))
                target = ([x for x in order if start[x] <= t] or order)[-1]
            key = rid if rid in accts[target] else next(
                (i for i, ds in accts[target].items() if dom in ds), rid or dom)
            prev = best[target].get(key)
            if prev is None or (t, n) > prev[0]:
                best[target][key] = ((t, n), int(_num(a.get('people_found'))))
    out = {b: sum(p for _, p in v.values()) for b, v in best.items() if v}
    return {**{lab: None for lab in listed - set(out)}, **out}


def batch_numbers(root: str, b: dict, found=None) -> dict:
    """Everything the row shows except Sent, read from the batch's own files.
    Missing file -> blank, never a crash (a batch mid-run is the normal case).
    `found` = finder_people(): People found by cohort membership."""
    files = sorted(b['files'])
    idx = b.get('index') or {}
    j = {}

    def load(paths):
        for p in paths:
            if p not in j:
                j[p] = _read_json(os.path.join(root, p))
        return [p for p in paths if isinstance(j.get(p), dict)]

    name = b['batch']
    finds = load([f for f in files if f.startswith('tools/finder/runs/') and f'-{name}-find-' in f
                  and f.endswith('.json') and not f.endswith('-site-email-facts.json')])
    # c1b reruns and -contact-2 retries cost money too (2026-10-15: they were skipped)
    contacts = load([f for f in files if f.startswith('tools/finder/runs/') and re.search(
        rf'-{re.escape(name)}-c\d+[a-z]?-contact(-\d+)?\.json$', f)])
    plans = load([f for f in files if f.endswith(f'-{name}-final-plan.json')])
    routings = [f for f in files if f.endswith(f'-{name}-final-routing.json')]
    reviews = load([f for f in files if f.startswith('tools/ingest/runs/') and f'-{name}-review' in f
                    and f.endswith('.json')])
    dispatches = load([f for f in files if f.startswith('tools/ingest/runs/') and f'-{name}-dispatch' in f
                       and f.endswith('.json')])
    listings = [f for f in files if f.startswith('tools/research/runs/') and f'-{name}-listings' in f]
    hooks = load([f'{f}/state.json' for f in files if f.startswith('tools/research/runs/')
                  and re.search(rf'-{re.escape(name)}-hooks[^/]*$', f)
                  and os.path.isdir(os.path.join(root, f))])

    accounts = None
    if b.get('cohort'):
        try:
            with open(os.path.join(root, b['cohort']), encoding='utf-8') as f:
                accounts = sum(1 for line in f if line.strip())
        except OSError:
            pass
    if accounts is None and isinstance(idx.get('accounts'), list):
        accounts = len(idx['accounts'])

    people = None
    if found is not None and name in found:      # by cohort membership (finder_people); None = blank
        people = found[name]
    elif finds:                                  # reports that cover no known account
        people = int(sum(_num((j[p].get('cost') or {}).get('people')) for p in finds))
    elif (idx.get('finder') or {}).get('people_found') is not None:
        people = idx['finder']['people_found']

    plan = j[sorted(plans)[-1]] if plans else None
    # Bench: the final plan's fill stage stops a target-role person at an
    # account whose level is already taken this cycle as fill:level_taken
    # (lookup_failed and no_persona are not bench). pick.py never returns to a
    # used account, so nothing picks them later yet.
    finals = load([f for f in files if f.startswith('tools/planner/runs/') and re.search(
        rf'\d{{4}}-\d\d-\d\d-{re.escape(name)}-final2?\.json$', f)])
    bench = None
    if finals:
        fin = j[sorted(finals, key=lambda f: ('final2' in f, f))[-1]]
        for st in fin.get('stages') or []:
            if isinstance(st, dict) and st.get('name') == 'fill':
                bench = sum(1 for x in st.get('stopped') or [] if isinstance(x, dict)
                            and x.get('reason') == 'fill:level_taken')
    picks = with_email = None
    pick_accounts = {}                           # person record_id -> account_id (Accounts reached)
    if plan and isinstance(plan.get('picks'), list):
        picks = len(plan['picks'])
        with_email = sum(1 for p in plan['picks'] if isinstance(p, dict) and str(p.get('email') or '').strip())
        pick_accounts = {p['record_id']: p['account_id'] for p in plan['picks']
                         if isinstance(p, dict) and p.get('record_id') and p.get('account_id')}

    if plan is None and isinstance(idx.get('picks'), dict):   # files moved away: the index row remembers
        picks, with_email = idx['picks'].get('total'), idx['picks'].get('with_email')

    review = _preferred(reviews, j)
    rev = ((review or {}).get('report') or {}).get('review') or {}
    if review is None and isinstance(idx.get('review'), dict):
        rev = idx['review']
    in_review = rev.get('rendered') if isinstance(rev.get('rendered'), int) else None

    isp = idx.get('spend_usd') or {}
    spend = isp.get('total')
    find_usd = sum(_num((j[p].get('cost') or {}).get('total_usd')) for p in finds)
    if not isinstance(spend, (int, float)) or (not spend and (finds or contacts or hooks)):
        spend = find_usd + sum(_num((j[p].get('cost') or {}).get('total_usd')) for p in contacts) \
            + sum(_num((j[p].get('cost') or {}).get('exa_usd')) for p in hooks)
    elif not _num(isp.get('finder')) and finds:
        # The index row has no finder part (cursor-oct14a-b1..b4: finder null,
        # $9.59 of searches missing): its total plus the find reports' own.
        spend += find_usd
    spend = round(spend, 2) if (spend or finds or contacts or hooks) else None

    if in_review:
        stage = 'In review'
    elif listings or plans or picks is not None:
        stage = 'Researching'
    elif finds or people is not None:
        stage = 'Searching'
    else:
        stage = 'Picked'

    notes = []
    # Review stops that are NOT holds: content picks go out as template copy
    # (not_personalized) and LinkedIn picks go to the engine (not_email). Luka
    # 2026-10-15 read "review held 10 not personalized" as 10 people held.
    stops = rev.get('by_reason') or {}
    review_holds = collections.Counter({k.split(':')[-1]: v for k, v in stops.items()
                                        if v and k.split(':')[-1] not in REVIEW_SENT_ANYWAY})
    applied = [p for p in dispatches if 'dry' not in p.rsplit('/', 1)[-1]]
    dry = [p for p in dispatches if p not in applied]
    disp = _preferred(applied, j) or _preferred(dispatches, j)
    if disp is not None and disp.get('balanced') is False:
        notes.append('dispatch report unbalanced')
    fail = _cursor_failure(root, [f for f in files if f.endswith('-cursor.log')])

    routing = sorted(routings)[-1] if routings else None
    allow = set()
    if routing:
        doc = _read_json(os.path.join(root, routing))
        if isinstance(doc, dict) and isinstance(doc.get('people'), list):
            allow = {p for p in doc['people'] if isinstance(p, str)}
    # When this batch pushed, from the dispatch reports' own timestamps (the
    # same on every machine): the applied runs' [started, ended] windows; the
    # allowlist counts from the first applied start, else the last dry run
    # (b30: pushes, no applied report), else the routing file's time.
    windows = [(_epoch(j[p].get('started')), _epoch(j[p].get('ended'))) for p in applied]
    windows = [(a, z) for a, z in windows if a is not None and z is not None]
    dry_starts = [t for t in (_epoch(j[p].get('started')) for p in dry) if t is not None]
    allow_at = (min(a for a, _ in windows) if windows else max(dry_starts) if dry_starts
                else b['files'].get(routing) if routing else None)
    # Last activity: the reports' own ended/started times (a commit made
    # later, e.g. the round commit next morning, is not activity), plus any
    # file only this machine has (untracked or modified: a batch running here).
    load([f for f in files if f.startswith('tools/ingest/runs/') and f'-{name}-bank' in f and f.endswith('.json')])
    stamps = [t for doc in j.values() if isinstance(doc, dict)
              for t in (_epoch(doc.get('ended')), _epoch(doc.get('started'))) if t is not None]
    stamps += [b['files'][f] for f in b.get('local', b['files'])]
    newest = max(stamps) if stamps else max(b['files'].values()) if b['files'] else b['start']
    return {'accounts': accounts, 'people': people, 'picks': picks, 'with_email': with_email, 'bench': bench,
            'in_review': in_review, 'spend': spend, 'stage': stage, 'notes': notes, 'failure': fail,
            'review_holds': review_holds, 'pick_accounts': pick_accounts,
            'has_dispatch_report': bool(applied), 'allow': allow,
            'allow_at': allow_at, 'windows': windows,
            'newest': newest,
            'has_files': bool(b['files'])}


def _cursor_failure(root, logs) -> str | None:
    """A Cursor round log that ended '[exit N]' (N != 0): its last error line."""
    for p in sorted(logs, reverse=True):
        try:
            with open(os.path.join(root, p), encoding='utf-8', errors='replace') as f:
                lines = [ln.strip() for ln in f.read().splitlines() if ln.strip()]
        except OSError:
            continue
        m = re.match(r'\[exit (\d+)\]', lines[-1]) if lines else None
        if m and m.group(1) != '0':
            err = next((ln for ln in reversed(lines) if re.match(r'^[\w.]*(Error|Exception)\b', ln)), lines[-1])
            err = re.sub(r'^[\w.]*\.(\w+(Error|Exception))', r'\1', err).split(': {')[0]
            code = re.search(r'\b(4\d\d|5\d\d)\b', err)
            name = err.split(':')[0]
            return f'failed: {name} {code.group(1)}' if code else f'failed: {err[:60]}'
    return None


# -------------------------------------------------------------------- truth

def fetch_enrollments(since: date, attio=None) -> list[dict]:
    """Every campaign_enrollment with enrolled_date >= since (one Attio read,
    the same filter writeback.py uses), normalised."""
    from tools.ingest.attio import Attio
    attio = attio or Attio(dry_run=True)
    out = []
    for e in attio.query('campaign_enrollments', {'enrolled_date': {'$gte': since.isoformat()}}):
        day = str(Attio.value(e, 'enrolled_date') or '')[:10]
        try:
            d = date.fromisoformat(day)
        except ValueError:
            continue
        ref = ((e.get('values') or {}).get('person') or [{}])[0]
        out.append({'person': ref.get('target_record_id'), 'day': d,
                    'lane': lane_key_of(Attio.value(e, 'channel'), Attio.value(e, 'campaign_name')),
                    'at': _epoch(e.get('created_at'))})
    return out


def attio_truth(days, enrollments=None, attio=None) -> dict[date, collections.Counter]:
    """Per day, the eight lane counts writeback.py would write (other lanes,
    e.g. referral, are not sheet lanes and are dropped the same way)."""
    days = sorted({d if isinstance(d, date) else date.fromisoformat(d) for d in days})
    if enrollments is None:
        enrollments = fetch_enrollments(days[0], attio) if days else []
    want = set(days)
    out = {d: collections.Counter() for d in days}
    for e in enrollments:
        if e['day'] in want and e['lane'] in LANE_COL:
            out[e['day']][e['lane']] += 1
    return out


WINDOW_SLACK_S = (120, 900)    # an enrollment lands just before/after its report's started/ended


def attribute(enrollments, allowlists) -> tuple[dict, dict]:
    """Each enrollment to at most one batch: the one whose frozen routing
    allowlist holds the person. A person in two allowlists (a re-pick) goes to
    the batch whose applied dispatch was running when the enrollment was
    created, else the batch that started dispatching most recently before it
    (allowlists = {batch: (people, allow_at[, windows])}), so no send is ever
    counted twice. Returns ({(batch, day): Counter(lane)}, {(batch, day):
    first enrollment time})."""
    counts = collections.defaultdict(collections.Counter)
    first = {}
    for e, b in attributed_each(enrollments, allowlists):
        counts[(b, e['day'])][e['lane']] += 1
        t = e.get('at') if e.get('at') is not None else 0
        first[(b, e['day'])] = min(first.get((b, e['day']), t), t)
    return dict(counts), first


def attributed_each(enrollments, allowlists):
    """(enrollment, batch) for every sheet-lane enrollment a batch claims, by
    attribute()'s rule; the Daily tab maps each person to their account."""
    by_person = collections.defaultdict(list)
    for b, spec in allowlists.items():
        people, at = spec[0], spec[1]
        windows = spec[2] if len(spec) > 2 else ()
        for p in people:
            by_person[p].append((at or 0, b, tuple(windows or ())))
    lo, hi = WINDOW_SLACK_S
    for e in enrollments:
        cands = sorted(by_person.get(e['person']) or [])
        if not cands or e['lane'] not in LANE_COL:
            continue
        at = e.get('at')
        live = [c for c in cands if at is not None and any(a - lo <= at <= z + hi for a, z in c[2])]
        before = [c for c in cands if at is None or c[0] <= at]
        yield e, (live[-1] if live else before[-1] if before else cands[0])[1]


# --------------------------------------------------------------------- rows

def read_tab(client) -> list[list] | None:
    """The Batches tab as formatted values, or None when it cannot be read
    (missing tab, or the helper failed: the caller decides which is fatal)."""
    try:
        return client.get(TAB_RANGE)
    except Exception:
        return None


class AdjustmentRowError(ValueError):
    """An Adjustment row that cannot be read back. Raised so the sync aborts
    and writes nothing: dropping the row would silently move E."""


def _is_adjust(cell) -> bool:
    return str(cell or '').strip().lower() == ADJUST.lower()


def parse_adjustments(rows) -> list[dict]:
    """The persisted Adjustment rows, read back from the tab (never
    recomputed: they are the only human state the tab holds). Column B is
    matched case- and space-insensitively; a row whose date or any lane
    number does not parse raises AdjustmentRowError (never skipped)."""
    out = []
    hi = header_index((rows or [[]])[0] if rows else [])
    width = max(hi.values()) + 1
    for n, r in enumerate((rows or [])[1:], start=2):
        r = list(r) + [''] * (width - len(r))
        if not _is_adjust(r[hi['Batch']]):
            continue
        d = _day(r[hi['Date sent']])
        if d is None:
            raise AdjustmentRowError(f'{TAB} row {n}: Adjustment date {str(r[hi["Date sent"]])!r} does not parse '
                                     '(write it as YYYY-MM-DD)')
        lanes = collections.Counter()
        for k, h in LANE_HEADER.items():
            v = _strict_int(r[hi[h]])
            if v is None:
                raise AdjustmentRowError(f'{TAB} row {n}: Adjustment {h} {str(r[hi[h]])!r} is not a number')
            if v:
                lanes[k] = v
        if lanes:
            out.append({'day': d, 'lanes': lanes, 'note': str(r[hi['Note']]).strip()})
    return out


def _adj_key(a) -> tuple:
    return (a['day'], tuple(sorted((k, v) for k, v in a['lanes'].items() if v)), str(a.get('note') or '').strip())


def merge_adjustments(have: list[dict], latest: list[dict]) -> list[dict]:
    """`have` plus every row of `latest` it does not already hold (as a
    multiset: two identical corrections stay two). Used on the re-read just
    before a write, so an `adjust` that landed mid-sync is kept."""
    missing = collections.Counter(_adj_key(a) for a in latest) - collections.Counter(_adj_key(a) for a in have)
    out = list(have)
    for a in latest:
        k = _adj_key(a)
        if missing[k] > 0:
            out.append(a)
            missing[k] -= 1
    return out


def tab_totals(rows, *, adjustments: bool) -> dict[date, collections.Counter]:
    """Per day the lane sums of the tab rows (with or without Adjustment rows)."""
    out = collections.defaultdict(collections.Counter)
    hi = header_index((rows or [[]])[0] if rows else [])
    width = max(hi.values()) + 1
    for r in (rows or [])[1:]:
        r = list(r) + [''] * (width - len(r))
        d = _day(r[hi['Date sent']])
        if d is None or (not adjustments and _is_adjust(r[hi['Batch']])):
            continue
        for k, h in LANE_HEADER.items():
            out[d][k] += _int(r[hi[h]])
    return out


def _updated(ts: float, now: datetime) -> str:
    t = _local(ts)
    return t.strftime('%H:%M') if t.date() == _today(now) else f'{t:%b} {t.day} {t:%H:%M}'


def build_rows(batches, numbers, attributed, first_at, truth, adjustments, now: datetime) -> list[dict]:
    """Batch rows (one per batch per day sent; an unsent batch gets one row
    with no date), one Other row per day for the remainder of Attio truth,
    and the persisted Adjustment rows. Chronological, oldest first."""
    rows = []
    for b in batches:
        n = numbers[b['batch']]
        days = sorted(d for (name, d) in attributed if name == b['batch'])
        base = {'system': b['system'], 'updated': _updated(n['newest'], now) if n['has_files'] else '',
                'accounts': n['accounts'],
                'people': n['people'], 'picks': n['picks'], 'with_email': n['with_email'], 'bench': n.get('bench'),
                'in_review': n['in_review'], 'spend': n['spend']}
        notes = list(n['notes'])
        if days:
            total = sum(sum(attributed[(b['batch'], d)].values()) for d in days)
            if isinstance(n['picks'], int):
                # Not sent = picks minus everything the batch sent on ALL its
                # days, the (cont.) rows included (the note and the cell agree)
                base['not_sent'] = max(0, n['picks'] - total)
                notes.insert(0, not_sent_note(base['not_sent'], n.get('review_holds') or {}))
            if not n['has_dispatch_report']:
                notes.append('no dispatch report, sent counts from Attio')
            for i, d in enumerate(days):
                row = dict(base) if i == 0 else {'system': b['system']}
                row.update({'day': d, 'batch': b['batch'] + (' (cont.)' if i else ''), 'status': 'Sent',
                            'lanes': attributed[(b['batch'], d)], 'note': '; '.join(notes) if i == 0 else '',
                            '_sort': (d, 0, first_at.get((b['batch'], d), 0), b['batch'])})
                rows.append(row)
        else:
            stopped = now.timestamp() - n['newest'] > 24 * 3600
            if stopped:
                notes.insert(0, f"stopped at {n['stage']}")
            rh = n.get('review_holds') or {}
            if rh:
                notes.append('review held ' + ', '.join(f'{HOLD_LABEL.get(k, k)} {v}' for k, v in rh.items()))
            if n['failure']:
                notes.append(n['failure'])
            row = dict(base)
            row.update({'day': None, 'batch': b['batch'], 'status': 'Stopped' if stopped else n['stage'],
                        'lanes': None, 'note': '; '.join(notes),
                        '_sort': (_local(b['start']).date(), 0, b['start'], b['batch'])})
            rows.append(row)
    for d in sorted(truth):
        sent = collections.Counter()
        for (name, day), c in attributed.items():
            if day == d:
                sent.update(c)
        rest = collections.Counter({k: truth[d][k] - sent[k] for k in LANES if truth[d][k] - sent[k]})
        if rest:
            rows.append({'day': d, 'batch': OTHER, 'system': '-', 'status': '-', 'lanes': rest,
                         'note': OTHER_NOTE, '_sort': (d, 1, 0, '')})
    for i, a in enumerate(adjustments):
        rows.append({'day': a['day'], 'batch': ADJUST, 'system': '-', 'status': '-', 'lanes': a['lanes'],
                     'note': a['note'], '_sort': (a['day'], 2, i, '')})
    return sorted(rows, key=lambda r: r['_sort'])


def _cell(v):
    return '' if v is None else v


def _not_sent(r) -> int | str:
    """Picks that did not go out, on a batch's first sent row only: picks
    minus the batch's total sent across all its days (build_rows)."""
    lanes, picks = r.get('lanes'), r.get('picks')
    if lanes is None or not isinstance(picks, int) or r.get('batch', '').endswith('(cont.)'):
        return ''
    return r['not_sent'] if isinstance(r.get('not_sent'), int) else max(0, picks - sum(lanes.values()))


def render(rows) -> list[list]:
    """Header + one list per row, exactly A..W. Dates go out as ISO strings
    (USER_ENTERED turns them into real dates, so SUMIFS on DATE() matches);
    Updated is forced to text ("'18:20") so the sheet never re-reads it as a time."""
    out = [list(HEADER)]
    for r in rows:
        lanes = r.get('lanes')
        out.append([
            r['day'].isoformat() if r.get('day') else '', r['batch'], r.get('system', ''), r.get('status', ''),
            f"'{r['updated']}" if r.get('updated') else '',
            _cell(r.get('accounts')), _cell(r.get('people')), _cell(r.get('picks')),
            _cell(r.get('with_email')), _cell(r.get('in_review')), _cell(r.get('bench')),
            sum(lanes.values()) if lanes is not None else '',
            *[(lanes[k] or '') if lanes is not None else '' for k in LANES],
            _not_sent(r), _cell(r.get('spend')), r.get('note') or '',
        ])
    return out


def write_tab(client, values, existing_rows: int, apply: bool) -> str:
    """One update of A1:W<n>, padded with blank rows down to the old length
    so a row that disappeared never lingers below the new ones."""
    n = max(len(values), existing_rows)
    padded = values + [[''] * WIDTH for _ in range(n - len(values))]
    a1 = f'{TAB}!A1:W{n}'
    if apply:
        client.update(a1, padded)
        client.update(f'{TAB}!Y1:Y{len(LEGEND)}', LEGEND)   # the how-to-read note beside the table
    return a1


# ----------------------------------------------------------------- the E cells

def e_formula(day: date, lane: str) -> str:
    """The E cell of one day x lane: the Batches tab's lane column summed over
    the rows dated that day."""
    c = LANE_COL[lane]
    return f'=SUMIFS({TAB}!{c}:{c},{TAB}!$A:$A,DATE({day.year},{day.month},{day.day}))'


def _tab_month(tab: str) -> date:
    return datetime.strptime(tab, '%b %Y').date()


def lane_rows(rows) -> dict[str, int]:
    """{lane key: sheet row} from the column-A labels of rows 3-20 (the
    planner's SHEET_LANE_ROWS names), wherever they sit: the email block and
    the LinkedIn block, also one added later. A key on two rows is left out
    (and said), never guessed; totals and section labels are not lanes."""
    hits = collections.defaultdict(list)
    for r in LANE_SCAN_ROWS:
        row = rows[r - 1] if len(rows) >= r else []
        label = str(row[0] if row else '').strip()
        lane = SHEET_LANE_ROWS.get(label)
        if lane:
            hits[f"{SHEET_CHANNEL_ROWS.get(label, 'Email')}:{lane}"].append(r)
    out = {}
    for k, rs in hits.items():
        if len(rs) == 1:
            out[k] = rs[0]
        else:
            _say(f'{k}: rows {", ".join(map(str, rs))} carry the same lane, none used')
    return out


def month_e_cells(client, tab: str) -> dict[tuple[date, str], tuple[str, int, int | None]]:
    """{(day, lane key): (E column letter, row, current formatted value, None if blank)}, from a
    fresh read of rows 1-2 (day labels, P/E) and the lane labels in column A
    (lane_rows). Never assumes a column or a row."""
    rows = client.get(MONTH_RANGE.format(tab=tab))
    first = _tab_month(tab)
    header = rows[0] if rows else []
    pe = rows[1] if len(rows) > 1 else []
    lanes = lane_rows(rows)
    out = {}
    d = first
    while d.month == first.month:
        cols = sh.day_columns(header, d)
        if cols:
            e_col = cols[1]
            ei = sh._col_index(e_col)
            if ei < len(pe) and str(pe[ei]).strip().upper() != 'E':
                d += timedelta(days=1)
                continue
            for key, r in lanes.items():
                row = rows[r - 1]
                raw = str(row[ei] if ei < len(row) else '').strip()
                out[(d, key)] = (e_col, r, _int(raw) if raw else None)   # None = blank
        d += timedelta(days=1)
    return out


def _paced_update(client, a1: str, values) -> None:
    """Sheets allows about 60 writes a minute per user, and setup makes about
    190 (2026-10-15: the first live setup failed partway on that quota). One
    write a second, and one retry after a minute when a write is refused."""
    import time
    if getattr(client, 'binary', None):        # the real helper only; fakes and tests run unpaced
        time.sleep(1.1)
    try:
        client.update(a1, values)
    except sh.SheetError:
        if not getattr(client, 'binary', None):
            raise
        time.sleep(65)
        client.update(a1, values)


def write_formulas(client, tab: str, cells, apply: bool) -> list[str]:
    """One update per run of consecutive lane rows in one E column (E3:E6,
    E10:E13), formulas only; returns the ranges."""
    by_col = collections.defaultdict(dict)
    for (d, lane), (col, r, _) in cells.items():
        by_col[(col, d)][r] = e_formula(d, lane)
    ranges = []
    for (col, d), rows in sorted(by_col.items(), key=lambda kv: (kv[0][1], kv[0][0])):
        run = []
        for r in sorted(rows) + [None]:
            if run and (r is None or r != run[-1] + 1):
                a1 = f"'{tab}'!{col}{run[0]}:{col}{run[-1]}"
                if apply:
                    _paced_update(client, a1, [[rows[x]] for x in run])
                ranges.append(a1)
                run = []
            if r is not None:
                run.append(r)
    return ranges


def add_sheet(client, title: str, index: int | None = None) -> None:
    """Creates the tab with row 1 frozen (at `index` when given). Only
    ~/bin/gsheets has 'batch' (spreadsheets.batchUpdate); the Cursor helper
    is get/update only."""
    if hasattr(client, 'add_sheet'):
        return client.add_sheet(title, **({'index': index} if index is not None else {}))
    props = {'title': title, 'gridProperties': {'frozenRowCount': 1}}
    if index is not None:
        props['index'] = index
    req = [{'addSheet': {'properties': props}}]
    res = subprocess.run([client.binary, 'batch', client.sheet_id], input=json.dumps(req),
                         capture_output=True, text=True, check=False, timeout=120)
    if res.returncode != 0:
        raise sh.SheetError(sh.GsheetsCLI._first_line(res.stderr or res.stdout, 'gsheets batch failed'))


def tab_titles(client) -> list[str] | None:
    """The tab names in sheet order (~/bin/gsheets 'tabs'), None when this
    helper cannot list them (the Cursor helper): the caller then appends."""
    if hasattr(client, 'tab_titles'):
        return client.tab_titles()
    if not getattr(client, 'binary', None):
        return None
    try:
        res = subprocess.run([client.binary, 'tabs', client.sheet_id], capture_output=True, text=True,
                             check=False, timeout=120)
    except (OSError, subprocess.SubprocessError):
        return None
    return [ln.strip() for ln in res.stdout.splitlines() if ln.strip()] if res.returncode == 0 else None


# --------------------------------------------------------------- the Daily tab

def read_pools(root: str, listing, times=None) -> list[dict]:
    """The pool json files (Contract 1, written by pick.py), oldest first:
    {'at': epoch, 'day': local day of at, 'ftime': file time, 'in_icp',
    'never_picked', 'bands': {band: n}}. A file that does not parse is skipped."""
    out = []
    for n in listing.get(POOL_DIR, []):
        if not POOL_RE.match(n):
            continue
        rel = f'{POOL_DIR}/{n}'
        doc = _read_json(os.path.join(root, rel))
        at = _epoch((doc or {}).get('at')) if isinstance(doc, dict) else None
        if at is None or not all(isinstance(doc.get(k), int) and not isinstance(doc.get(k), bool)
                                 for k in ('in_icp', 'never_picked')):
            continue
        bands = doc.get('never_picked_by_band') if isinstance(doc.get('never_picked_by_band'), dict) else {}
        out.append({'at': at, 'day': _local(at).date(), 'ftime': _ftime(root, rel, times or {}) or at,
                    'in_icp': doc['in_icp'], 'never_picked': doc['never_picked'],
                    'bands': {b: bands[b] for b in BANDS if isinstance(bands.get(b), int)}, 'file': rel})
    return sorted(out, key=lambda p: (p['at'], p['file']))


def _reply_day(text) -> date | None:
    """The reply sheet's 'YYYY-MM-DD HH:MM' (ET) as a Europe/London day, the
    Daily tab's days (10-13 20:12 ET is 10-14 in London). No zone database:
    the date as written."""
    s = str(text or '').strip()
    try:
        t = datetime.strptime(s[:16], '%Y-%m-%d %H:%M')
    except ValueError:
        return _day(s[:10])
    if ET is None or TZ is None:
        return t.date()
    return t.replace(tzinfo=ET).astimezone(TZ).date()


def conversations(rows) -> collections.Counter:
    """{day: people whose FIRST qualifying reply (Type in CONVERSATION_TYPES)
    is that day}, one per unique lower(Email). Columns found by header name
    (Date / Email / Type), else A / D / H."""
    head = [str(x).strip().lower() for x in ((rows or [[]])[0] if rows else [])]

    def col(name, default):
        return next((i for i, h in enumerate(head) if h.startswith(name)), default)
    di, ei, ti = col('date', 0), col('email', 3), col('type', 7)
    first = {}
    for r in (rows or [])[1:]:
        r = list(r) + [''] * (max(di, ei, ti) + 1 - len(r))
        email, typ = str(r[ei]).strip().lower(), str(r[ti]).strip().lower()
        d = _reply_day(r[di])
        if typ in CONVERSATION_TYPES and email and d is not None and (email not in first or d < first[email]):
            first[email] = d
    return collections.Counter(first.values())


def read_conversations(client) -> tuple[collections.Counter | None, str | None]:
    """(conversations per day, None), or (None, why) when the reply sheet
    cannot be read: the sync then leaves New conversations blank."""
    if client is None:
        return None, 'no reply-sheet client'
    try:
        return conversations(client.get(REPLY_RANGE)), None
    except Exception as e:  # noqa: BLE001 - a read failure must not fail the sync
        return None, (str(e).splitlines()[0][:120] if str(e) else type(e).__name__)


def daily_rows(today: date, rows, batches, numbers, attributed, who, pools, convs, root: str = REPO) -> list[dict]:
    """One dict per day TRUTH_START..today, keyed by DAILY_HEADER (None = blank).

    People contacted / Emails sent: every Batches row of the day (batch,
    Other, Adjustment), so they equal the month tabs' E. Accounts used: the
    accounts (cohort ids) first used that day, by the earliest-starting batch
    that holds them (a stopped batch counts, a re-used account does not).
    Accounts selected / People found: batches with a People found value, on
    their first send day; Contacted at searched accounts: their sends on every
    send day. Accounts reached to date: distinct accounts of the people sent so
    far (their pick's account_id in the batch's final plan). In-ICP and Never
    picked: the newest pool json on or before the day; before the first one,
    In-ICP carries the first value back and Never picked adds back the
    accounts first used after the day by batches that started no later than
    that file (backfill by identity); the bands stay blank there."""
    days = [TRUTH_START + timedelta(days=i) for i in range((today - TRUTH_START).days + 1)]
    out = {d: dict.fromkeys(DAILY_HEADER[1:]) for d in days}
    for d in days:
        for k in ('People contacted', 'Emails sent', 'Accounts used', 'Accounts selected', 'People found',
                  'Contacted at searched accounts'):
            out[d][k] = 0
    for r in rows:
        if r.get('day') in out and r.get('lanes'):
            out[r['day']]['People contacted'] += sum(r['lanes'].values())
            out[r['day']]['Emails sent'] += sum(v for k, v in r['lanes'].items() if k.startswith('Email:'))

    first_use = {}                                  # account id -> (start epoch, batch)
    for b in sorted(batches, key=lambda x: (x['start'], x['batch'])):
        for rid in batch_accounts(root, b):
            first_use.setdefault(rid, (b['start'], b['batch']))
    for t, _ in first_use.values():
        if _local(t).date() in out:
            out[_local(t).date()]['Accounts used'] += 1

    searched = {name for name, n in numbers.items() if n.get('people') is not None}
    for name in searched:
        sent_days = sorted(d for (b, d) in attributed if b == name)
        if sent_days and sent_days[0] in out:
            out[sent_days[0]]['Accounts selected'] += numbers[name].get('accounts') or 0
            out[sent_days[0]]['People found'] += numbers[name]['people']
    for (name, d), c in attributed.items():
        if name in searched and d in out:
            out[d]['Contacted at searched accounts'] += sum(c.values())

    reached = {}
    for name, d, person in who:
        acct = (numbers.get(name) or {}).get('pick_accounts', {}).get(person)
        if acct and (acct not in reached or d < reached[acct]):
            reached[acct] = d
    for d in days:
        out[d]['Accounts reached to date'] = sum(1 for x in reached.values() if x <= d)

    for d in days:
        on = [p for p in pools if p['day'] <= d]
        if on:
            cur = on[-1]
            out[d].update({'In-ICP accounts': cur['in_icp'], 'Accounts never picked': cur['never_picked'],
                           'Never picked 51-250': cur['bands'].get('51-250'),
                           'Never picked 11-50': cur['bands'].get('11-50')})
        elif pools:
            first = pools[0]
            back = sum(1 for t, _ in first_use.values()
                       if d < _local(t).date() <= first['day'] and t <= first['ftime'])
            out[d].update({'In-ICP accounts': first['in_icp'], 'Accounts never picked': first['never_picked'] + back})
        out[d]['New conversations'] = convs.get(d, 0) if convs is not None else None
    return [{'Date': d, **out[d]} for d in days]


def render_daily(drows) -> list[list]:
    """Header + one row per day; the date as ISO (USER_ENTERED: a real date)."""
    return [list(DAILY_HEADER)] + [[r['Date'].isoformat()] + [_cell(r[h]) for h in DAILY_HEADER[1:]]
                                   for r in drows]


def synced_text(now: datetime) -> str:
    t = _local(now.timestamp())
    return f'{t.day} {t:%b %Y}, {t:%H:%M}'                # "15 Oct 2026, 14:02"


def ensure_daily_tab(client, apply: bool) -> bool:
    """True when the Daily tab exists or was just created (after Batches)."""
    try:
        client.get(f'{DAILY_TAB}!A1:A1')
        return True
    except Exception:  # noqa: BLE001 - missing tab (or a helper failure: the add then fails too)
        pass
    if not apply:
        return False
    titles = tab_titles(client)
    add_sheet(client, DAILY_TAB, titles.index(TAB) + 1 if titles and TAB in titles else None)
    return True


def write_daily(client, values, now: datetime, apply: bool) -> str:
    """The whole Daily tab in one update, then the Synced cell (O1:O2)."""
    a1 = f'{DAILY_TAB}!A1:{DAILY_LAST_COL}{len(values)}'
    if apply:
        _paced_update(client, a1, values)
        _paced_update(client, SYNCED_RANGE, [['Synced'], [f"'{synced_text(now)}"]])
    return a1


# ------------------------------------------------------------------- engine

def _client(apply: bool):
    return sh.GsheetsCLI(dry_run=not apply)


def _collect(root, client, attio, now, enrollments=None):
    """Discovery + numbers + Attio + attribution, shared by sync and setup.
    `who` = (batch, day, person) per attributed send; `pools` = read_pools()."""
    listing = _listing(root)
    index = _index_rows(root)
    times = git_times(root)
    batches = discover_batches(root, listing, index, times)
    found = finder_people(root, batches, listing)
    numbers = {b['batch']: batch_numbers(root, b, found) for b in batches}
    if enrollments is None:
        enrollments = fetch_enrollments(TRUTH_START, attio)
    # No upper bound: a send dated after this machine's today (another zone,
    # around midnight) still belongs on its own day's row and SUMIFS.
    days = sorted({e['day'] for e in enrollments if TRUTH_START <= e['day']})
    truth = attio_truth(days, enrollments)
    allow = {b: (n['allow'], n['allow_at'], n['windows']) for b, n in numbers.items() if n['allow']}
    sends = [e for e in enrollments if TRUTH_START <= e['day']]
    attributed, first_at = attribute(sends, allow)
    who = [(b, e['day'], e['person']) for e, b in attributed_each(sends, allow)]
    return {'batches': batches, 'numbers': numbers, 'enrollments': enrollments, 'truth': truth,
            'attributed': attributed, 'first_at': first_at, 'who': who,
            'pools': read_pools(root, listing, times)}


def _daily(root, client, reply_client, c, rows, now, apply, quiet) -> dict:
    """Build (and with apply write) the Daily tab. A reply sheet that does not
    read leaves New conversations blank and says so; it never fails the sync."""
    convs, why = read_conversations(reply_client)
    if why:
        _say(f'reply sheet not read ({why}): New conversations left blank')
    drows = daily_rows(_today(now), rows, c['batches'], c['numbers'], c['attributed'], c['who'], c['pools'],
                       convs, root)
    values = render_daily(drows)
    if not c['pools']:
        _say('no pool json yet (pick.py writes it): In-ICP and Never picked left blank')
    exists = ensure_daily_tab(client, apply)
    if not exists and not apply:
        _say(f'would create the {DAILY_TAB} tab')
    a1 = write_daily(client, values, now, apply)
    if not quiet and not apply:
        for v in values:
            print(' | '.join(str(x) for x in v))
    tot = {h: sum(r[h] or 0 for r in drows) for h in ('People contacted', 'Emails sent', 'Accounts used',
                                                      'Accounts selected', 'People found',
                                                      'Contacted at searched accounts', 'New conversations')}
    last = drows[-1] if drows else {}
    _say(f'{DAILY_TAB}: {len(drows)} days; totals ' + ', '.join(f'{k} {v}' for k, v in tot.items())
         + f"; reached to date {last.get('Accounts reached to date')}, In-ICP {last.get('In-ICP accounts')}, "
         f"never picked {last.get('Accounts never picked')}"
         + (f'; written to {a1} + {SYNCED_RANGE}' if apply else '; dry run, nothing written'))
    return {'values': values, 'rows': drows, 'range': a1, 'conversations_error': why}


def _reply_client(client):
    """The reply sheet through the same helper as the planner sheet
    (~/bin/gsheets, or $GSHEETS_BIN = gsheets_oauth.py on the Cursor VM),
    read-only. A test fake has no helper: None (New conversations blank)."""
    binary = getattr(client, 'binary', None)
    return sh.GsheetsCLI(sheet_id=REPLY_SHEET_ID, binary=binary, dry_run=True) if binary else None


def sync(apply: bool = False, quiet: bool = False, min_interval_s: int = 0, strict: bool = False, *,
         root: str = REPO, client=None, attio=None, now: datetime | None = None,
         extra_adjustments=None, enrollments=None, reply_client=None) -> dict:
    """Rebuild every row and (with apply) write the Batches tab, then the
    Daily tab. Never raises unless strict: a caller step must never fail
    because of the log. A Daily failure is said and never undoes Batches."""
    now = now or datetime.now()
    last_path = os.path.join(root, LAST_PATH)
    try:
        if min_interval_s:
            last = _read_json(last_path) or {}
            age = now.timestamp() - float(last.get('at_epoch') or 0)
            if 0 <= age < min_interval_s:
                if not quiet:
                    _say(f'skipped, last sync {int(age)}s ago (< {min_interval_s}s)')
                return {'ok': True, 'skipped': True, 'applied': False}
        _load_env(root)
        client = client or _client(apply)
        existing = read_tab(client)
        if existing is None and apply:
            raise sh.SheetError(f'cannot read the {TAB} tab (missing? run setup --apply first)')
        adjustments = parse_adjustments(existing) + list(extra_adjustments or [])
        c = _collect(root, client, attio, now, enrollments)
        batches, truth = c['batches'], c['truth']
        if apply:
            # The Attio read above takes seconds; an `adjust` or another sync
            # may have written meanwhile. Re-read right before the write and
            # keep every Adjustment row this sync has not seen.
            latest = read_tab(client)
            if latest is None:
                raise sh.SheetError(f'cannot re-read the {TAB} tab before writing')
            adjustments = merge_adjustments(adjustments, parse_adjustments(latest))
            existing = latest
        rows = build_rows(batches, c['numbers'], c['attributed'], c['first_at'], truth, adjustments, now)
        values = render(rows)
        a1 = write_tab(client, values, len(existing or []), apply)
        if apply:
            os.makedirs(os.path.dirname(last_path), exist_ok=True)
            with open(last_path, 'w', encoding='utf-8') as f:
                json.dump({'at': now.isoformat(timespec='seconds'), 'at_epoch': now.timestamp(),
                           'rows': len(values) - 1, 'batches': len(batches)}, f)
        msg = (f'{len(values) - 1} rows ({len(batches)} batches, {len(truth)} days) '
               + (f'written to {a1}' if apply else 'dry run, nothing written'))
        if not quiet and not apply:
            for v in values:
                print(' | '.join(str(x) for x in v))
        _say(msg)
        out = {'ok': True, 'applied': apply, 'rows': rows, 'values': values, 'truth': truth,
               'adjustments': adjustments, 'batches': len(batches), 'range': a1}
        try:
            rc = reply_client if reply_client is not None else _reply_client(client)
            out['daily'] = _daily(root, client, rc, c, rows, now, apply, quiet)
        except Exception as e:  # noqa: BLE001 - the Batches tab is already written
            # Never raised, even under strict: `adjust` (strict) must return
            # once its row is on the Batches tab, or writeback.py adds it twice.
            line = str(e).splitlines()[0][:200] if str(e) else type(e).__name__
            _say(f'{DAILY_TAB} not written: {type(e).__name__}: {line}')
            out['daily'] = {'error': line}
        return out
    except Exception as e:  # noqa: BLE001 - the log must never break a caller
        line = str(e).splitlines()[0][:200] if str(e) else type(e).__name__
        _say(f'failed: {type(e).__name__}: {line}')
        if strict:
            raise
        return {'ok': False, 'applied': False, 'error': line}


def seed_adjustments(client, months, truth, existing_adj, now: datetime,
                     seed_through: date = SEED_THROUGH) -> list[dict]:
    """One Adjustment row per past day (up to seed_through) where today's E
    value differs from Attio truth (minus any adjustment already kept for
    it), so switching E to formulas changes no historical number. Re-running
    adds nothing.

    A day whose E cells are ALL blank was never written back (10-13: blank on
    the sheet, 159 sends in Attio): blank is no number to keep, so that day is
    not seeded and takes Attio truth. A day after seed_through that differs
    is printed, never seeded: after the old writeback stopped, a gap is a
    writeback that did not run (stale E), and saving it would make the wrong
    number permanent. A real correction there is added with `adjust`."""
    have = collections.defaultdict(collections.Counter)
    for a in existing_adj:
        have[a['day']].update(a['lanes'])
    today = _today(now)
    seeds = []
    for tab in months:
        cells = month_e_cells(client, tab)
        written = {d for (d, _), (_, _, v) in cells.items() if v is not None}
        per_day = collections.defaultdict(collections.Counter)
        for (d, lane), (_, _, value) in cells.items():
            if d >= today:
                continue
            if d not in written:
                continue
            diff = (value or 0) - truth.get(d, collections.Counter())[lane] - have[d][lane]
            if diff:
                per_day[d][lane] = diff
        for d in sorted({d for (d, _) in cells} - written):
            if d < today and sum(truth.get(d, collections.Counter()).values()):
                _say(f'{d}: E never written (all blank), not seeded: takes Attio '
                     f'{sum(truth[d].values())}')
        for d in sorted(per_day):
            if d > seed_through:
                _say(f'{d}: E differs from Attio (' + ', '.join(f'{k} {v:+d}' for k, v in sorted(per_day[d].items()))
                     + f') but is after --seed-through {seed_through}: NOT seeded, takes Attio. A real '
                     'correction: batch_log.py adjust --day ... --apply')
                continue
            seeds.append({'day': d, 'lanes': per_day[d],
                          'note': f'kept from the sheet before {today.isoformat()}'})
    return seeds


def setup(apply: bool = False, months=None, seed: bool = False, *, root: str = REPO, client=None,
          attio=None, now: datetime | None = None, enrollments=None,
          seed_through: date = SEED_THROUGH) -> dict:
    """Create the Batches tab if missing, seed Adjustment rows (before any E
    turns into a formula), write the tab, then the E formulas. Idempotent."""
    now = now or datetime.now()
    months = months or MONTHS
    _load_env(root)
    client = client or _client(apply)
    out = {'created': False, 'seeds': [], 'formulas': {}, 'ok': True}
    existing = read_tab(client)
    if existing is None:
        if not apply:
            _say(f'would create the {TAB} tab')
        else:
            try:
                add_sheet(client, TAB)
                out['created'] = True
                existing = []
            except Exception as e:  # noqa: BLE001
                _say(f'cannot create the {TAB} tab on this machine ({str(e)[:120]}); '
                     'run setup on the laptop or the box (~/bin/gsheets has batch addSheet). Skipped.')
                out['ok'] = False
                return out
    if enrollments is None:
        enrollments = fetch_enrollments(TRUTH_START, attio)
    if seed:
        days = sorted({e['day'] for e in enrollments})
        for tab in months:
            first = _tab_month(tab)
            d = first
            while d.month == first.month and d < _today(now):
                days.append(d)
                d += timedelta(days=1)
        truth = attio_truth(days, enrollments)
        out['seeds'] = seed_adjustments(client, months, truth, parse_adjustments(existing), now, seed_through)
        for s in out['seeds']:
            _say(f"seed Adjustment {s['day']}: " + ', '.join(f'{k} {v:+d}' for k, v in sorted(s['lanes'].items())))
    res = sync(apply=apply, quiet=True, root=root, client=client, attio=attio, now=now,
               extra_adjustments=out['seeds'], enrollments=enrollments)
    out['sync'] = res
    if not res.get('ok'):
        out['ok'] = False
        return out   # never point formulas at a tab that was not written
    for tab in months:
        try:
            cells = month_e_cells(client, tab)
        except Exception as e:  # noqa: BLE001
            _say(f"{tab}: cannot read ({str(e)[:100]}), no formulas written")
            continue
        out['formulas'][tab] = write_formulas(client, tab, cells, apply)
        _say(f"{tab}: {len(cells)} E cells -> SUMIFS over {TAB}, "
             f"{len(out['formulas'][tab])} updates {'written' if apply else '(dry run)'}")
    return out


def adjust(day: date, lane: str, n: int, note: str, apply: bool = False, **kw) -> dict:
    """A persisted Adjustment row (people dispatched then paused before
    sending): added once, then read back and kept by every later sync."""
    if lane not in LANE_COL:
        raise ValueError(f'lane must be one of {", ".join(LANES)}')
    row = {'day': day, 'lanes': collections.Counter({lane: n}), 'note': note or 'manual correction'}
    res = sync(apply=apply, quiet=True, strict=True, extra_adjustments=[row], **kw)
    if apply:
        # Read it back: a caller (writeback.py) records the adjustment as done
        # only when this returns, so a row that did not stick must raise.
        client = kw.get('client') or _client(False)
        want = collections.Counter(_adj_key(a) for a in res.get('adjustments') or [])[_adj_key(row)]
        back = collections.Counter(_adj_key(a) for a in parse_adjustments(read_tab(client)))[_adj_key(row)]
        if back < want:
            raise sh.SheetError(f'Adjustment {day} {lane} {n:+d} is not on the {TAB} tab after the write')
    return res


ADJUST_RECORD = 'tools/planner/runs/{day}-writeback-adjust.json'


def recorded_adjustments(root: str, day: date) -> list[dict]:
    """The adjustments writeback.py recorded as done on this machine for one
    day (its <day>-writeback-adjust.json), as {'day', 'lanes', 'note'}."""
    doc = _read_json(os.path.join(root, ADJUST_RECORD.format(day=day.isoformat()))) or {}
    out = []
    for r in doc.get('adjustments') or []:
        if isinstance(r, dict) and r.get('lane') in LANE_COL and isinstance(r.get('n'), int) and r['n']:
            out.append({'day': day, 'lanes': collections.Counter({r['lane']: r['n']}), 'note': r.get('note') or ''})
    return out


def verify(days=None, *, root: str = REPO, client=None, attio=None, now: datetime | None = None,
           enrollments=None) -> list[dict]:
    """Read-only. Month-tab E (formatted value) vs Attio truth + the tab's
    kept adjustments, and the tab's batch + Other rows vs Attio truth, per
    day x lane. Returns the mismatches. Anything it cannot check is a
    mismatch too (kind 'unread': a month tab or the Batches tab that did not
    read, or an Adjustment row that does not parse), and so is an adjustment
    writeback.py recorded here that is missing from the tab (kind
    'adjust_missing'): a check that did not run must never read as OK."""
    now = now or datetime.now()
    _load_env(root)
    client = client or _client(False)
    if not days:
        days = [TRUTH_START + timedelta(days=i) for i in range((_today(now) - TRUTH_START).days + 1)]
    days = sorted({d if isinstance(d, date) else date.fromisoformat(d) for d in days})
    if enrollments is None:
        enrollments = fetch_enrollments(days[0], attio)
    truth = attio_truth(days, enrollments)
    out = []
    tab = read_tab(client)
    if tab is None:
        out.append({'kind': 'unread', 'what': TAB, 'reason': f'cannot read the {TAB} tab (missing? run setup)'})
    tab_adj = []
    try:
        tab_adj = parse_adjustments(tab)
    except AdjustmentRowError as e:
        out.append({'kind': 'unread', 'what': TAB, 'reason': str(e)[:200]})
        tab = None
    adj = collections.defaultdict(collections.Counter)
    for a in tab_adj:
        adj[a['day']].update(a['lanes'])
    sums = tab_totals(tab, adjustments=False) if tab is not None else None
    if tab is not None:
        on_tab = collections.Counter(_adj_key(a) for a in tab_adj)
        for d in days:
            need = collections.Counter(_adj_key(a) for a in recorded_adjustments(root, d))
            for k, n in (need - on_tab).items():
                out.append({'kind': 'adjust_missing', 'day': d.isoformat(),
                            'lane': ', '.join(f'{x}={y:+d}' for x, y in k[1]), 'note': k[2], 'missing': n})
    cells = {}
    for t in sorted({sh.month_tab(d) for d in days}):
        try:
            cells.update(month_e_cells(client, t))
        except Exception as e:  # noqa: BLE001
            out.append({'kind': 'unread', 'what': t, 'reason': str(e)[:200] or type(e).__name__})
            _say(f'{t}: cannot read ({str(e)[:100]})')
    unread = {m['what'] for m in out if m['kind'] == 'unread'}
    for d in days:
        for k in LANES:
            want = truth[d][k] + adj[d][k]
            col, r, have = cells.get((d, k), (None, None, None))
            have = 0 if have is None else have
            if sh.month_tab(d) not in unread and have != want:
                out.append({'kind': 'month_e', 'day': d.isoformat(), 'lane': k,
                            'cell': f'{col}{r}' if col else '(no lane row)',
                            'sheet': have, 'expected': want, 'truth': truth[d][k], 'adjust': adj[d][k]})
            if sums is not None and sums[d][k] != truth[d][k]:
                out.append({'kind': 'tab', 'day': d.isoformat(), 'lane': k, 'tab': sums[d][k],
                            'truth': truth[d][k]})
    return out


# ---------------------------------------------------------------------- cli

def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog='batch_log.py', description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest='cmd', required=True)
    s = sub.add_parser('sync')
    s.add_argument('--apply', action='store_true')
    s.add_argument('--quiet', action='store_true')
    s.add_argument('--min-interval-s', type=int, default=0)
    s.add_argument('--strict', action='store_true')
    u = sub.add_parser('setup')
    u.add_argument('--apply', action='store_true')
    u.add_argument('--month', action='append')
    u.add_argument('--seed-adjustments', action='store_true')
    u.add_argument('--seed-through', default=SEED_THROUGH.isoformat(),
                   help='seed only days up to here (default: the last day the old writeback wrote E)')
    a = sub.add_parser('adjust')
    a.add_argument('--day', required=True)
    a.add_argument('--lane', required=True)
    a.add_argument('--n', type=int, required=True)
    a.add_argument('--note', default='')
    a.add_argument('--apply', action='store_true')
    v = sub.add_parser('verify')
    v.add_argument('--day', action='append')
    args = p.parse_args(argv)

    if args.cmd == 'sync':
        res = sync(apply=args.apply, quiet=args.quiet, min_interval_s=args.min_interval_s, strict=False)
        return 1 if (args.strict and not res.get('ok')) else 0
    if args.cmd == 'setup':
        return 0 if setup(apply=args.apply, months=args.month, seed=args.seed_adjustments,
                          seed_through=date.fromisoformat(args.seed_through)).get('ok') else 1
    if args.cmd == 'adjust':
        try:
            res = adjust(date.fromisoformat(args.day), args.lane, args.n, args.note, apply=args.apply)
        except Exception as e:  # noqa: BLE001
            _say(f'adjust failed: {str(e)[:200]}')
            return 1
        _say(f"Adjustment {args.day} {args.lane} {args.n:+d} {'kept' if args.apply else '(dry run)'}")
        return 0 if res.get('ok') else 1
    mism = verify(args.day)
    for m in mism:
        print(json.dumps(m))
    _say(f'{len(mism)} mismatch(es)')
    return 1 if mism else 0


if __name__ == '__main__':
    sys.exit(main())
