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
=SUMIFS(INDEX(Batches!$A:$AZ,0,MATCH("<lane header>",Batches!$1:$1,0)),Batches!$A:$A,DATE(y,m,d))
(2026-10-15: by header NAME, so no column move, and no old checkout writing
the old layout, can ever point E at the wrong column; the letter form
=SUMIFS(Batches!M:M,...) is still read, see parse_e_formula). P cells and the
total rows are never touched. A lane row added later (Nov/Dec have no
LinkedIn block yet) needs `setup --apply` again.

Status and Progress (2026-10-15, Luka: "I would like to know what stage the
batch is in at least"): stage_of() turns a batch's evidence (run files, the
markers pick.py / approve_drafts.py / linkedin_approve_queue.py write, the
Cursor state files, Attio sends) into one of Picking accounts, Finding
people, Saving to CRM, Finding emails & research, Writing emails, Waiting for
you, Sending, Sent, plus Stalled (no new evidence for 3 h, never while
waiting for Luka) and Failed (a Cursor stage that failed). Progress says how
far inside the stage ("12 of 25 accounts", "email round 2 of 6").

Two machines, one tab: every row carries `Updated at` (UTC ISO of its newest
evidence, a hidden column). A batch this machine does not know, or whose
rows on the tab are newer than anything here, keeps its rows from the tab
(Other = Attio truth minus every chosen row, so E stays equal to Attio).

A sync skipped by --min-interval-s leaves ONE trailing sync behind (a
detached process, lock tools/planner/runs/batch-log-trailing.lock), so the
last change of a burst still reaches the tab. The interval runs from the
last --apply ATTEMPT too (stamped under a lock before the sync reads
anything, kept when it fails), so callers that land together sync once.

The Batches grid is 52 columns (A..AZ): setup widens a 26-column tab before
anything else, because the legend (AA) and the E formulas' range ($A:$AZ)
sit past Z.

Same rows on every machine: a tracked, unmodified run file is timed by its
last commit (a fresh clone resets mtimes), a send is credited by the dispatch
reports' own timestamps, and times print in Europe/London.

The "Daily" tab (2026-10-15, the Prospecting dashboard's only source; Luka:
built from sheet data only): one row per day from TRUTH_START, rebuilt by the
same sync from the same rows, plus the pool json files pick.py writes
(tools/planner/runs/<date>-<label>-pool.json) and Attio's conversations
(counts only). Columns are found by their header names (DAILY_HEADER), so the
dashboard never reads a letter. A missing pool json or an unreadable Attio
leaves its columns blank, never fails.

New conversations = the north star's own definition (tools/planner/
daily_review.py north_star, 2026-10-16): a person with a positive Attio
enrollment (interest Interested / Meeting booked, or outcome Replied -
positive / Meeting booked) or a positive contact_status, on an account that
is not Out / Unreachable / Borderline (blank ICP counts), on their first such
day from the watchlist's count_from (09-01). It used to be the fast-reply
sheet's Type column (yes/later/question) and said 7 when the north star said
9: the sheet starts 10-06, so a September reply never reaches it, and the
reply agent writes its own action over Type ("pointer ask"), hiding a
positive reply. Attio is what every webhook updates, so both now read it.
Conversations dated before the Daily tab's first day (09-01..09-30) are
counted on that first day, so the dashboard's all-days total equals the
north star's to-date. Dates are Attio's (the UTC day the webhook landed).

    python3 context/process/workflows/batch/batch_log.py sync [--apply] [--quiet] [--min-interval-s N] [--strict]
    python3 context/process/workflows/batch/batch_log.py setup [--apply] [--month 'Oct 2026' ...] [--seed-adjustments] [--seed-through 2026-10-14]
    python3 context/process/workflows/batch/batch_log.py adjust --day 2026-10-09 --lane Email:content --n -2 --note '...' [--apply]
    python3 context/process/workflows/batch/batch_log.py verify [--day 2026-10-14 ...]
    python3 context/process/workflows/batch/batch_log.py trailing --apply --due <epoch> --interval N   (internal)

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
import time
from datetime import date, datetime, timedelta, timezone

REPO = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..', '..'))
if REPO not in sys.path:
    sys.path.insert(0, REPO)

from tools.planner import sheet as sh  # noqa: E402
from tools.planner.models import SHEET_CHANNEL_ROWS, SHEET_LANE_ROWS  # noqa: E402

TAB = sh.BATCHES_TAB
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
except Exception:  # noqa: BLE001 - no tz database: local time
    TZ = None
LAST_PATH = 'tools/planner/runs/batch-log-last.json'
RUN_DIRS = ('tools/planner/runs', 'tools/finder/runs', 'tools/research/runs', 'tools/ingest/runs')
INDEX_PATH = 'context/history/batch-index.jsonl'
# Batches retired by hand, {batch: why}, committed so every machine agrees.
# One that never sent leaves the tab for good: the cross-machine merge keeps
# rows a machine does not know, so deleting its files would never clear it
# (2026-10-15: a dead loop-oct15-b31 pick sat on Picking accounts and would
# have blocked the next round's open-round check). A batch with sends is
# never dropped: its rows carry E.
ARCHIVE_PATH = 'context/process/workflows/batch/archived-batches.json'
OTHER, ADJUST = 'Other (not a batch)', 'Adjustment'
OTHER_NOTE = 'referrals, chase, pre-batch sends'

# 2026-10-15 (Luka: "33 in review and 38 in sent? i dont understand"): drafts written
# are the personalised emails that went to his review; Sent is everything that went
# out = the approved drafts (Podcast, Mentorship, Sales) + Content (template copy,
# never reviewed) + LinkedIn. "Not sent" = picks that did not go out (reason in Note).
# Luka 2026-10-15: "put bench before sent". Progress (after Status) and the
# hidden machine column Updated at (last) since the stages build; the month-tab
# E formulas find the lane columns by header name, so columns may move.
HEADER = ['Date sent', 'Batch', 'System', 'Status', 'Progress', 'Updated', 'Accounts', 'People found', 'Picks',
          'With email', 'Drafts written', 'Bench', 'Sent', 'Podcast', 'Mentorship', 'Sales', 'Content (template)',
          'LI Podcast', 'LI Mentorship', 'LI Sales', 'LI Content', 'Not sent', 'Spend $', 'Note', 'Updated at']
WIDTH = len(HEADER)                           # 25: A..Y
LAST_COL = sh.col_letter(WIDTH)               # Y
TAB_RANGE = f'{TAB}!A1:{LAST_COL}5000'
LEGEND_COL = sh.col_letter(WIDTH + 2)         # AA: two columns right of the last header
# The Batches grid must reach past the legend and the E formulas' INDEX range
# ($A:$AZ). A new Google tab is 26 columns (A..Z): the legend at AA and the
# formulas would sit outside it (2026-10-15 review: "exceeds grid limits").
# setup grows the tab to this width first; add_sheet creates tabs this wide.
GRID_COLS = 52                                # A..AZ
GRID_LAST = sh.col_letter(GRID_COLS)          # AZ
LEGEND = [['How to read a row'],
          ["Status = the batch's stage now; Progress = how far it is inside that stage. "
           'Waiting for you = drafts are in your Attio review.'],
          ['Drafts written = personalised emails that went to your Attio review'],
          ['Sent = approved drafts (Podcast + Mentorship + Sales) + Content (template, no review) + LinkedIn'],
          ['Not sent = picks that did not go out: held at review or by the rules, or no email (see Note)'],
          # 2026-10-15: pick.py never returns to a used account, so "later sweeps pick them" was false.
          ['Bench = target-role people found at these accounts but not picked this time (one per level per '
           'account per 21-day cycle). No second pass over used accounts exists yet.'],
          ['Executed (E) on the month tabs = these lane columns summed per day']]
# lane key (writeback's models.lane_key form) -> its header, and from HEADER its
# column letter. Rows already on the tab are read by their header names
# (header_index), so moving a column never misreads a number, and the month-tab
# E formulas MATCH the header name (e_formula), so they never need the letters.
LANE_HEADER = {'Email:podcast': 'Podcast', 'Email:mentorship': 'Mentorship', 'Email:sales': 'Sales',
               'Email:content': 'Content (template)', 'LinkedIn:podcast': 'LI Podcast',
               'LinkedIn:mentorship': 'LI Mentorship', 'LinkedIn:sales': 'LI Sales', 'LinkedIn:content': 'LI Content'}
OLD_NAMES = {'Content (template)': ('Content',)}          # headers before 2026-10-15
LANE_COL = {k: sh.col_letter(HEADER.index(h) + 1) for k, h in LANE_HEADER.items()}
LANES = list(LANE_COL)
COL_IDX = {chr(65 + i): i for i in range(26)}
# The letter-form E formulas setup wrote before the stages build pointed at
# M..T (the 23-column layout); parse_e_formula still reads them.
OLD_LANE_COL = {k: chr(65 + 12 + i) for i, k in enumerate(LANES)}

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
# New conversations: the north star's count_from lives in the review watchlist
# (daily_review reads the same key), so the two can never start on different days.
WATCHLIST_PATH = 'context/history/review-watchlist.json'
COUNT_FROM = '2026-09-01'                     # the watchlist's value, used when it cannot be read


def header_index(header_row) -> dict[str, int]:
    """{column name: index} of a tab's row 1 (current names, plus the old ones);
    falls back to HEADER's own positions when row 1 is missing or unreadable.
    A name on two columns maps to its FIRST: an old checkout writing the
    23-column layout over this one leaves a stale 'Note' to the right of
    its own, and the rows it just wrote hold their notes in the first."""
    names = [str(x).strip() for x in (header_row or [])]
    idx = {}
    for i, n in enumerate(names):
        if n and n not in idx:
            idx[n] = i
    for new, olds in OLD_NAMES.items():
        for o in olds:
            if new not in idx and o in idx:
                idx[new] = idx[o]
    if not all(h in idx for h in ('Date sent', 'Batch', 'Note', *LANE_HEADER.values())):
        return {h: i for i, h in enumerate(HEADER)}
    return idx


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


# --------------------------------------------------------------- the stages
#
# One Status per batch (build spec 2026-10-15, section 1), the same strings on
# both batch systems. stage_of() is pure: evidence in, (status, progress,
# newest evidence time) out. batch_numbers() gathers the evidence.

STATUS = {1: 'Picking accounts', 2: 'Finding people', 3: 'Saving to CRM', 4: 'Finding emails & research',
          5: 'Writing emails', 6: 'Waiting for you', 7: 'Sending', 8: 'Sent'}
STALLED, FAILED = 'Stalled', 'Failed'
STAGE_NO = {v: k for k, v in STATUS.items()}
SHORT = {**STATUS, 4: 'Finding emails'}          # "at Finding emails since 15 Oct 14:05"
STALL_S = 3 * 3600
STALLABLE = (1, 2, 3, 4, 5, 7)                   # never 6: waiting on Luka is not stalled
MAX_ROUNDS = 6                                    # email rounds (contact_driver.py, batch.py MAX_ROUNDS_DEFAULT)
# Cursor batch.py stage -> stage number; prepare is left to the files (1-3).
CURSOR_STAGE = {'contact': 4, 'contact2': 4, 'hooks-write': 5, 'hooks-judge': 5, 'finish': 5}
HOOK_DONE = ('written', 'judged', 'stamped', 'stopped')   # a hooks state.json person that is done
EMAIL1_DONE = ('verified', 'stopped')  # an email1 state.json person that is done: 'written' still awaits the
# verifier, so it is NOT done (ORC-CC; CONTEXT.md 3.8 status order prompted/written/verified/stopped)


def _stamp(ts: float) -> str:
    t = _local(ts)
    return f'{t.day} {t:%b} {t:%H:%M}'                # "15 Oct 14:05"


def _iso(ts: float) -> str:
    """UTC ISO of an epoch, whole seconds (the Updated at column)."""
    return datetime.fromtimestamp(int(ts), timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def file_stage(ev: dict) -> int | None:
    """The stage the run files alone show (1-6), latest first."""
    if isinstance(ev.get('rendered'), int):
        return 6
    if ev.get('frozen'):
        return 5
    if ev.get('bank_ended'):
        return 4
    if ev.get('cohort'):
        acc = ev.get('accounts')
        return 3 if acc and (ev.get('accounts_done') or 0) >= acc else 2
    return 1 if ev.get('picking') else None


def cursor_stage(state) -> int | None:
    """A Cursor cursor-state.json's stage number: the running (or failed)
    stage, or between stages the next one; finish done = in review (6).
    prepare (and no state) -> None: the files decide 1-3 (or 4)."""
    if not isinstance(state, dict):
        return None
    cur, nxt = state.get('current'), state.get('next')
    st = ((state.get('stages') or {}).get(cur) or {}).get('status')
    if cur == 'finish' and st == 'done':
        return 6
    return CURSOR_STAGE.get(nxt if st == 'done' and nxt else cur)


def _progress(n: int, ev: dict, sent: int) -> str:
    if n == 2 and ev.get('accounts'):
        return f"{ev.get('accounts_done') or 0} of {ev['accounts']} accounts"
    if n == 4 and ev.get('contact_round'):
        k = ev['contact_round']
        return f"email round {k} of {max(ev.get('max_rounds') or MAX_ROUNDS, k)}"
    # Of the hooks state's people when it lists them: it holds the personalised
    # and LinkedIn picks only, so "of picks" never reached N of N for a batch
    # with Content (template) picks. Picks when the state is not there yet.
    total = ev.get('hooks_total') or ev.get('picks')
    if n == 5 and isinstance(ev.get('written'), int) and total:
        return f"{ev['written']} of {total} written"
    if n == 6 and isinstance(ev.get('rendered'), int):
        return f"{ev['rendered']} drafts"
    if n == 7:
        return f"{sent} of {ev['allow']} sent" if ev.get('allow') else f'{sent} sent'
    if n == 8:
        return f"{sent} of {ev['picks']} sent" if ev.get('picks') else f'{sent} sent'
    return ''


def stage_of(ev: dict, now_ts: float) -> tuple[str, str, float | None]:
    """(Status, Progress, newest evidence epoch) of one batch.

    ev: picking (the candidates file names it), cohort, accounts,
    accounts_done, bank_ended, contact_round, max_rounds, frozen (final
    plan), picks, written (hooks plus email1 people done), hooks_total (the
    hooks plus email1 states' people), rendered (an applied review, None = no review yet),
    approved (an approved marker with approved > 0, or a Cursor dispatch
    past the approval: approved_at, gate, dispatching, done),
    dispatch_started (a dispatch dry run before an apply, or an applied
    report), dispatch_active (Cursor gate/dispatching), dispatch_done (an
    applied report that ended, or Cursor done), sent (sends attributed),
    allow (routing size), cursor (its cursor-state.json), failure (a short
    reason), times (every evidence epoch), last_send (the newest attributed
    send: evidence only while Sending, so a send record Attio created later
    never moves a finished batch's Updated).

    Sent also covers a batch from before the markers: sends exist and no
    approval or Cursor dispatch is in flight. A Cursor state's explicit
    stage wins over the files; dispatch evidence (approved, started, done)
    comes after every batch.py stage, so it lifts the stage to 7/8. Failed
    never hides a finished dispatch."""
    times = [t for t in (ev.get('times') or ()) if isinstance(t, (int, float)) and not isinstance(t, bool)]
    newest = max(times) if times else None
    sent = int(ev.get('sent') or 0)
    if ev.get('dispatch_done') or (sent and not ev.get('approved') and not ev.get('dispatch_active')):
        n = 8
    elif ev.get('approved') or ev.get('dispatch_started') or ev.get('dispatch_active'):
        n = 7
    else:
        n = cursor_stage(ev.get('cursor')) or file_stage(ev) or (2 if ev.get('accounts') else 1)
    if n == 7 and isinstance(ev.get('last_send'), (int, float)):
        newest = max(newest or 0, ev['last_send'])
    if n != 8 and ev.get('failure'):
        return FAILED, str(ev['failure'])[:60], newest
    if n in STALLABLE and newest is not None and now_ts - newest > STALL_S:
        return STALLED, f'at {SHORT[n]} since {_stamp(newest)}', newest
    return STATUS[n], _progress(n, ev, sent), newest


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


CAND_RE = re.compile(r'^\d{4}-\d{2}-\d{2}-(.+)-candidates\.json$')
FINDLOG_RE = re.compile(r'^\d{4}-\d{2}-\d{2}-(.+?)-find(?:-todo)?-find\.log$')
EXIT_RE = re.compile(r'^((?:loop|cursor)-\S+)\s+(\S+)\s+exit\s+(-?\d+)\s*$')
BANK_RE = re.compile(r'^\d{4}-\d{2}-\d{2}-(.+)-bank(?:-\d+)?\.json$')
PEOPLE_RE = re.compile(r'^\d{4}-\d{2}-\d{2}-(.+)-people\.csv$')
ROUND_RE = re.compile(r'^(\d{4}-\d{2}-\d{2})-(.+)-round-state\.json$')
BATCH_RE = re.compile(r'^(loop|cursor)-')
FINDTXT_RE = re.compile(r'^\d{4}-\d{2}-\d{2}-(.+)-find\.txt$')          # pick.py's finder job list, per pick label
BATCH_SUFFIX_RE = re.compile(r'^(.+)-b\d+[a-z]?$')                      # a full batch name -> its pick label


def round_context(root: str, listing, times=None) -> dict:
    """What a batch's stage needs from files named by its ROUND (label L, not
    the batch B): the pick's start marker (candidates 'batches' + 'started'),
    the find logs' '<B> <domain> exit N' lines (a batch's round is the log
    that names it: loop-oct12-b25 was searched by round loop-oct12r2), the
    bank reports and combined people CSVs per label, and the Cursor round
    state (+ its prepare file) per batch. find.txt (pick.py's finder job
    list, one per pick label, every sub-batch's lines in it) says which
    accounts still need a finder run; an account a re-pick reuses from the
    bank is never in it, so find_needed/find_labels let a batch's "Finding
    people" count it done without waiting for a report that will never
    come. Missing or broken files are skipped; nothing here ever fails a
    sync."""
    times = times or {}
    P, F, I = 'tools/planner/runs', 'tools/finder/runs', 'tools/ingest/runs'
    ctx = {'picking': {}, 'rounds': collections.defaultdict(set), 'exits': collections.defaultdict(dict),
           'logs': collections.defaultdict(set), 'banks': collections.defaultdict(list), 'people_csv': {},
           'cursor_round': {}, 'find_needed': collections.defaultdict(set), 'find_labels': set(),
           'times': times}
    for n in listing.get(P, []):
        rel = f'{P}/{n}'
        m = CAND_RE.match(n)
        if m:
            doc = _read_json(os.path.join(root, rel))
            bs = doc.get('batches') if isinstance(doc, dict) else None
            if isinstance(bs, list):
                at = _epoch(doc.get('started')) or _ftime(root, rel, times)
                for B in bs:
                    if isinstance(B, str) and BATCH_RE.match(B):
                        ctx['picking'][B] = {'round': m.group(1), 'at': at, 'file': rel}
                        ctx['rounds'][B].add(m.group(1))
            continue
        m = FINDLOG_RE.match(n)
        if m:
            try:
                with open(os.path.join(root, rel), encoding='utf-8', errors='replace') as f:
                    for line in f:
                        e = EXIT_RE.match(line.strip())
                        if e:
                            ctx['exits'][e.group(1)][e.group(2).lower()] = int(e.group(3))
                            ctx['rounds'][e.group(1)].add(m.group(1))
                            ctx['logs'][e.group(1)].add(rel)
            except OSError:
                pass
            continue
        m = FINDTXT_RE.match(n)
        if m:
            ctx['find_labels'].add(m.group(1))
            try:
                with open(os.path.join(root, rel), encoding='utf-8', errors='replace') as f:
                    for line in f:
                        parts = line.strip().split(None, 1)
                        if len(parts) == 2:
                            ctx['find_needed'][parts[0]].add(parts[1].strip().lower())
            except OSError:
                pass
            continue
        m = ROUND_RE.match(n)
        if m:
            rs = _read_json(os.path.join(root, rel))
            if not isinstance(rs, dict):
                continue
            L = str(rs.get('label') or m.group(2))
            prep_rel = rs.get('prepare_path') or f'{P}/{m.group(1)}-{L}-round-prepare.json'
            prep = _read_json(os.path.join(root, prep_rel))
            for bx in rs.get('batches') or []:
                if isinstance(bx, str):
                    ctx['cursor_round'][f'{L}-{bx}'] = {'b': bx, 'rs': rs, 'file': rel,
                                                        'prepare': prep if isinstance(prep, dict) else None}
                    ctx['rounds'][f'{L}-{bx}'].add(L)
    for n in listing.get(I, []):
        m = BANK_RE.match(n)
        if m:
            doc = _read_json(os.path.join(root, I, n))
            if isinstance(doc, dict):
                ctx['banks'][m.group(1)].append({'applied': doc.get('applied') is True, 'file': f'{I}/{n}',
                                                 'started': _epoch(doc.get('started')),
                                                 'ended': _epoch(doc.get('ended'))})
    for n in listing.get(F, []):
        m = PEOPLE_RE.match(n)
        if m and '-find-' not in m.group(1):
            ctx['people_csv'][m.group(1)] = f'{F}/{n}'
    return ctx


def rounds_of(ctx: dict, batch: str) -> set[str]:
    """The round labels a batch belongs to: the ones whose candidates file,
    find log or Cursor round state names it; else (a batch from before those
    files) every bank/people label it starts with ('loop-oct14b-' for
    loop-oct14b-b30). The batch's own label is always in (old per-batch banks)."""
    named = set((ctx.get('rounds') or {}).get(batch) or ())
    if not named:
        labels = set(ctx.get('banks') or {}) | set(ctx.get('people_csv') or {})
        named = {L for L in labels if batch.startswith(L + '-')}
    return named | {batch}


def discover_batches(root: str = REPO, listing=None, index=None, times=None, ctx=None) -> list[dict]:
    """Batches from the cohort files (tools/planner/runs/<date>-<batch>-cohort.txt),
    the batch-index rows and the pick's start marker (a candidates file's
    'batches': Picking accounts before any cohort exists), from START on. A
    batch's start is its cohort's time (else its oldest file, else the pick's
    'started', else the index run_date); file times come from git_times()
    where it knows the file."""
    listing = listing if listing is not None else _listing(root)
    index = index if index is not None else _index_rows(root)
    times = times if times is not None else {}
    picking = (ctx or {}).get('picking') or {}
    cohorts = {}
    for n in listing.get('tools/planner/runs', []):
        m = COHORT_RE.match(n)
        if m:
            cohorts[m.group(1)] = f'tools/planner/runs/{n}'
    names = set(cohorts) | {b for b in index if BATCH_RE.match(b)} | set(picking)
    out = []
    for b in names:
        files = _batch_files(listing, b)
        mtimes = {f: _ftime(root, f, times) for f in files}
        mtimes = {f: t for f, t in mtimes.items() if t is not None}
        if b in cohorts and cohorts[b] in mtimes:
            start = mtimes[cohorts[b]]
        elif mtimes:
            start = min(mtimes.values())
        elif (picking.get(b) or {}).get('at'):
            start = picking[b]['at']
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
    """The applied report wins over a dry one; among those, the newest by
    its own `started` (report.newest's rule: never by filename or mtime,
    which a fresh clone or a retry's `-retry`/`-2` suffix can reorder). The
    path is the final tiebreak, only for an exact-same `started` or a report
    with none to read."""
    have = [p for p in paths if isinstance(docs.get(p), dict)]
    applied = [p for p in have if docs[p].get('applied') is True]
    pick = applied or have
    if not pick:
        return None
    newest = max(pick, key=lambda p: (_epoch(docs[p].get('started')) or 0.0, p))
    return docs[newest]


def _find_needed(ctx: dict, name: str) -> set[str] | None:
    """Domains find.txt still wants searched for this batch, or None when
    no find.txt round was found for it at all (an old batch from before
    find.txt existed, or one this sync's file listing doesn't cover): the
    caller then falls back to the coverage signals alone. A batch with a
    key in `find_needed` (even an empty set: every account was re-picked,
    so find.txt names none of them) is a known round; so is one whose pick
    label (name minus its trailing `-b<N>`) is in `find_labels`, even with
    zero lines of its own."""
    fn = ctx.get('find_needed') or {}
    if name in fn:
        return fn[name]
    m = BATCH_SUFFIX_RE.match(name)
    if m and m.group(1) in (ctx.get('find_labels') or ()):
        return set()
    return None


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


def finder_people(root: str, batches, listing, covered: dict | None = None) -> dict[str, int]:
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
    people a second time. `covered`, when given, is filled with {batch: the
    cohort account ids some report covers} (Finding people's "12 of 25")."""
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
    if covered is not None:
        for b, v in best.items():
            covered[b] = {k for k in v if k in accts[b]}
    return {**{lab: None for lab in listed - set(out)}, **out}


def batch_numbers(root: str, b: dict, found=None, ctx=None) -> dict:
    """Everything the row shows except Sent, read from the batch's own files.
    Missing file -> blank, never a crash (a batch mid-run is the normal case).
    `found` = finder_people(): People found by cohort membership; `ctx` =
    round_context() + 'covered': the round files the stage engine needs
    ('ev', see batch_evidence)."""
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
    hooks = load([f'{f}/state.json' for f in files if f.startswith('tools/research/runs/')
                  and re.search(rf'-{re.escape(name)}-hooks[^/]*$', f)
                  and os.path.isdir(os.path.join(root, f))])
    # Sales hook x magnet (ORC-CC, F12): email1's own state.json, read the
    # same way as hooks' (a separate run dir, `prompted/written/verified/
    # stopped`), so "Writing emails" counts the sales lane too.
    email1s = load([f'{f}/state.json' for f in files if f.startswith('tools/research/runs/')
                    and re.search(rf'-{re.escape(name)}-email1[^/]*$', f)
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
    if not stamps and b['files']:
        stamps.append(max(b['files'].values()))
    ev = batch_evidence(root, b, j, ctx or {}, files=files, accounts=accounts, picks=picks, plans=plans,
                        reviews=reviews, dispatches=dispatches, applied=applied, hooks=hooks, email1s=email1s,
                        stamps=stamps)
    return {'accounts': accounts, 'people': people, 'picks': picks, 'with_email': with_email, 'bench': bench,
            'in_review': in_review, 'spend': spend, 'notes': notes,
            'review_holds': review_holds, 'pick_accounts': pick_accounts,
            'has_dispatch_report': bool(applied), 'allow': allow,
            'allow_at': allow_at, 'windows': windows, 'ev': ev,
            'newest': max(ev['times']) if ev['times'] else None,
            'has_files': bool(b['files'])}


def batch_evidence(root: str, b: dict, j: dict, ctx: dict, *, files, accounts, picks, plans, reviews,
                   dispatches, applied, hooks, email1s=(), stamps) -> dict:
    """The stage_of() evidence of one batch (everything but its Attio sends,
    which _collect adds). `j` = the batch's loaded run files; `ctx` =
    round_context() plus 'covered' (finder_people). Read-only, never raises
    on a missing or broken file."""
    name = b['batch']
    idx = b.get('index') or {}
    times = list(stamps)
    ftimes = ctx.get('times') or {}

    def local_time(rel):
        """A file's mtime only when this machine has it untracked/modified:
        git_times() keys run-dir entries (tools/<tool>/runs/<name>), so a
        file inside a run dir (hooks/state.json) is judged by its entry."""
        return None if '/'.join(rel.split('/')[:4]) in ftimes else _mtime(root, rel)

    def add(*ts):
        times.extend(t for t in ts if isinstance(t, (int, float)) and not isinstance(t, bool))

    pick = (ctx.get('picking') or {}).get(name)
    if pick:
        add(pick.get('at'))
    # Finding people: a cohort account is done when a finder report covers it
    # (by its report.accounts, else by the report's file slug), a find log
    # has its '<B> <domain> exit N' line, or (re-picked firms, which reuse
    # the bank and are never searched again) find.txt never asked for it.
    accts = batch_accounts(root, b) if b.get('cohort') else {}
    exits = set((ctx.get('exits') or {}).get(name) or ())
    covered = set((ctx.get('covered') or {}).get(name) or ())
    slugs = {f.rsplit('-find-', 1)[1][:-5] for f in files if f.startswith('tools/finder/runs/')
             and f'-{name}-find-' in f and f.endswith('.json') and not f.endswith('-site-email-facts.json')}
    needed = _find_needed(ctx, name)
    done = sum(1 for rid, doms in accts.items()
               if rid in covered or doms & exits or {d.replace('.', '-') for d in doms} & slugs
               or (needed is not None and not (doms & needed)))
    for rel in (ctx.get('logs') or {}).get(name) or ():
        add(local_time(rel))
    # Saving to CRM: the round's bank (a batch's round = rounds_of)
    rounds = rounds_of(ctx, name)
    bank_ended = False
    for L in rounds:
        for rep in (ctx.get('banks') or {}).get(L) or ():
            add(rep.get('started'), rep.get('ended'))
            bank_ended = bank_ended or bool(rep.get('applied') and rep.get('ended'))
        csv = (ctx.get('people_csv') or {}).get(L)
        if csv:
            add(local_time(csv))
    if not bank_ended and (idx.get('banked') or idx.get('finder')):
        bank_ended = True                       # the index row is written after the bank, by the finish
    # Finding emails: the highest email round started (c<k> files; the f1
    # plan is round 1 starting), and the Cursor state's own count. A round
    # starts with its input file (tools/planner/runs/<PD>-<B>-c<k>-input.json,
    # written by contact_driver.py and batch.py before the round-start sync),
    # so the sync at a round's start already says that round.
    ks = [int(m.group(1)) for f in files if f.startswith('tools/finder/runs/')
          and (m := re.search(rf'-{re.escape(name)}-c(\d+)[a-z]?-contact', f))]
    inputs = [(f, int(m.group(1))) for f in files if f.startswith('tools/planner/runs/')
              and (m := re.search(rf'-{re.escape(name)}-c(\d+)[a-z]?-input\.json$', f))]
    ks += [k for _, k in inputs]
    for f, _ in inputs:
        add(local_time(f))
    if any(f.endswith(f'-{name}-f1-contact.json') for f in files):
        ks.append(1)
    states = [f for f in files if f.endswith(f'-{name}-cursor-state.json')]
    state = j.get(states[-1]) if states else None
    if states and states[-1] not in j:
        state = j[states[-1]] = _read_json(os.path.join(root, states[-1]))
    state = state if isinstance(state, dict) else None
    cr = (ctx.get('cursor_round') or {}).get(name) or {}
    rs = cr.get('rs') if isinstance(cr.get('rs'), dict) else {}
    max_rounds = None
    if state:
        c = state.get('contact') if isinstance(state.get('contact'), dict) else {}
        ks += [int(r['round']) for r in c.get('by_round') or [] if isinstance(r, dict)
               and isinstance(r.get('round'), int)]
        if isinstance(c.get('rounds_attempted'), int):
            ks.append(c['rounds_attempted'])
        # batch.py: the highest round started (max_rounds + 1 for the coverage round)
        if isinstance(c.get('round_started'), int) and not isinstance(c.get('round_started'), bool):
            ks.append(c['round_started'])
        add(_epoch(c.get('round_started_at')))
        max_rounds = state.get('max_rounds')
        add(_epoch(state.get('updated')), _epoch(state.get('created')))
        for st in (state.get('stages') or {}).values():
            if isinstance(st, dict):
                add(_epoch(st.get('started')), _epoch(st.get('ended')), _epoch(st.get('at')))
    max_rounds = max_rounds if isinstance(max_rounds, int) else rs.get('max_rounds')
    for f in files:
        if f.startswith('tools/finder/runs/') and f.endswith('-contact-finds.jsonl'):
            add(local_time(f))
    # Writing emails: the hooks state.json people that are done, of picks,
    # plus email1's own (sales) people that are done, of its own total
    # (ORC-CC, F12): the writer/verifier pair runs in parallel with the
    # hooks pipeline in the same Write phase, so one combined count, never
    # two separate progress lines for the same stage.
    people = {}
    for p in sorted(hooks):
        for key, v in ((j.get(p) or {}).get('people') or {}).items():
            if isinstance(v, dict):
                people[key] = v.get('status')
    for p in hooks:
        add(local_time(p))
    email1_people = {}
    for p in sorted(email1s):
        for key, v in ((j.get(p) or {}).get('people') or {}).items():
            if isinstance(v, dict):
                email1_people[key] = v.get('status')
    for p in email1s:
        add(local_time(p))
    written = sum(1 for s in people.values() if s in HOOK_DONE) if people else None
    hooks_total = len(people) or None
    email1_written = sum(1 for s in email1_people.values() if s in EMAIL1_DONE) if email1_people else None
    email1_total = len(email1_people) or None
    if written is None and email1_written is None:
        written = hooks_total = None
    else:
        written = (written or 0) + (email1_written or 0)
        hooks_total = (hooks_total or 0) + (email1_total or 0)
    # Waiting for you: an applied review (it is in Attio), else the index row
    rendered = None
    rev_docs = [p for p in reviews if (j.get(p) or {}).get('applied') is True]
    if rev_docs:
        r = (((j[sorted(rev_docs)[-1]].get('report') or {}).get('review')) or {}).get('rendered')
        rendered = r if isinstance(r, int) else None
    elif not reviews and isinstance((idx.get('review') or {}).get('rendered'), int):
        rendered = idx['review']['rendered']
    # Sending / Sent: the markers, the dispatch reports, the Cursor round state.
    # Approved = drafts approved in Attio: an approved marker that approved
    # some. approve_drafts.py writes none for 0 (LinkedIn-only, every draft held,
    # or run before the render); an older 0 marker is still not Sending.
    approved = False
    for f in files:
        if f.startswith('tools/ingest/runs/') and (f.endswith(f'-{name}-approved.json')
                                                   or f.endswith(f'-{name}-linkedin-queued.json')):
            doc = j.get(f)
            if f not in j:
                doc = j[f] = _read_json(os.path.join(root, f))
            add(_epoch((doc or {}).get('at')) if isinstance(doc, dict) else None)
            n_ok = doc.get('approved') if isinstance(doc, dict) else None
            approved = approved or (f.endswith('-approved.json') and isinstance(n_ok, int)
                                    and not isinstance(n_ok, bool) and n_ok > 0)
    dispatch_done = any(j[p].get('applied') is True and j[p].get('ended') for p in applied)
    dispatch_started = bool(applied) or any('-dispatch-dry' in p and '-dispatch-dry-check' not in p
                                            for p in dispatches)
    dispatch_active = False
    failure = None
    bx = cr.get('b')
    if bx:
        # round_dispatch.py: dry (a preview: nothing approved) -> approve_drafts
        # --apply (approved_at) -> gate -> dispatching -> done, or stopped /
        # failed. rs['approval'] is recorded by a dry run too, so it is
        # evidence of activity, never an approval of drafts.
        d = (rs.get('dispatch') or {}).get(bx) or {}
        d = d if isinstance(d, dict) else {}
        dst = d.get('status')
        add(_epoch(d.get('at')), _epoch(d.get('approved_at')))
        if dst in ('gate', 'dispatching', 'done') or d.get('approved_at'):
            approved = True
        if dst == 'done':
            dispatch_done = True
        elif dst in ('gate', 'dispatching'):
            dispatch_active = True
        elif dst in ('failed', 'stopped'):
            failure = f"dispatch {dst}: {_short(d.get('error')) or 'see the round state'}"
        elif dst == 'dry':
            g = d.get('gate') if isinstance(d.get('gate'), dict) else {}
            if g.get('ok') is False:
                bad = next((c for c in g.get('checks') or [] if isinstance(c, dict) and not c.get('ok')), {})
                failure = f"dispatch gate failed: {_short(bad.get('check')) or 'see the round state'}"
        appr = rs.get('approval') if isinstance(rs.get('approval'), dict) else {}
        if appr and (bx in (appr.get('batches') or rs.get('batches') or [])):
            add(_epoch(appr.get('at')))
        # The round's final word on a batch (round.py marks it after a stage
        # failed twice or its process was lost twice): the stage status on
        # disk can still say running, and a failed stage alone may be relaunched.
        run = (rs.get('runs') or {}).get(bx)
        run = run if isinstance(run, dict) else {}
        if failure is None and run.get('failed'):
            failure = f"{run.get('stage') or 'stage'} failed: {_short(run.get('error')) or 'see the round state'}"
        prep = cr.get('prepare') or {}
        add(_epoch(prep.get('started')), _epoch(prep.get('ended')))
        for st in (prep.get('steps') or {}).values():
            if isinstance(st, dict):
                add(_epoch(st.get('started')), _epoch(st.get('at')))
        if failure is None and prep.get('status') == 'failed' and not (
                state and any((s or {}).get('status') == 'done' for s in (state.get('stages') or {}).values())):
            failure = f"prepare failed: {_short(prep.get('error')) or 'see the round prepare file'}"
    # Failed: a Cursor stage that failed (its log names the error best), or a
    # Cursor log that ended '[exit N]' when no state says otherwise.
    log_fail = _cursor_failure(root, [f for f in files if f.endswith('-cursor.log')])
    if failure is None and state:
        cur = state.get('current')
        st = (state.get('stages') or {}).get(cur) or {}
        if st.get('status') == 'failed':
            failure = f'{cur} failed: {log_fail or _short(st.get("error")) or "see the cursor state"}'
        elif log_fail and st.get('status') not in ('done', 'running'):
            failure = f'failed: {log_fail}'
    elif failure is None and log_fail:
        failure = f'failed: {log_fail}'
    return {'picking': bool(pick), 'cohort': bool(b.get('cohort')) or bool(idx.get('accounts')),
            'accounts': accounts, 'accounts_done': done, 'bank_ended': bank_ended,
            'contact_round': max(ks) if ks else None, 'max_rounds': max_rounds,
            'frozen': bool(plans) or isinstance(idx.get('picks'), dict), 'picks': picks, 'written': written,
            'hooks_total': hooks_total, 'rendered': rendered, 'approved': approved, 'dispatch_started': dispatch_started,
            'dispatch_active': dispatch_active, 'dispatch_done': dispatch_done, 'cursor': state,
            'failure': failure, 'times': times}


URL_RE = re.compile(r'\b[a-z][a-z0-9+.-]*://[^\s\'"<>()]+', re.I)   # '(see https://...)' keeps its ')'
EMAIL_RE = re.compile(r'[^\s\'"<>(),;:]+@[^\s\'"<>(),;:]+')


def _short(text) -> str:
    """The first line of an error, URLs and email addresses replaced (no PII
    on the sheet: an Attio error can quote a person's email or a record URL),
    paths cut to their file name and module paths to the exception name, no
    trailing ':'. At most 60 characters."""
    line = next((ln.strip() for ln in str(text or '').splitlines() if ln.strip()), '')
    line = EMAIL_RE.sub('<email>', URL_RE.sub('<url>', line))
    line = re.sub(r'(?:[\w.~-]*/)+([\w.-]+)', r'\1', line)
    line = re.sub(r'\b(?:[a-z_]\w*\.)+([A-Z]\w*(?:Error|Exception))', r'\1', line)   # tools.x.AttioError
    return line.rstrip(':').strip()[:60]


def _cursor_failure(root, logs) -> str | None:
    """A Cursor round log that ended '[exit N]' (N != 0): its last error
    line, short ('AttioError 429'), through _short (no email or URL)."""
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
            return _short(f'{name} {code.group(1)}' if code else err)
    return None


# -------------------------------------------------------------------- truth

# Sales hook x magnet canaries (CONTEXT.md 3.14, F22, F22.11): "canaries
# never inflate the north star." The one canary company's name, copied
# rather than imported from tools.ingest.canary, the same "copy, never
# import" pattern tools.planner.daily_review's own CANARY_COMPANY_NAME (and
# models.MAGNET_USE_CASE) uses, so this file never grows a dependency on a
# module another wave owns.
CANARY_COMPANY_NAME = 'Nairon E2E Canary'


def _ref(record: dict, slug: str) -> str | None:
    v = (record.get('values') or {}).get(slug) or []
    return v[0].get('target_record_id') if v and isinstance(v[0], dict) else None


def fetch_enrollments(since: date, attio=None) -> list[dict]:
    """Every campaign_enrollment with enrolled_date >= since (one Attio read,
    the same filter writeback.py uses), normalised. F22.11: an enrollment at
    the canary company is dropped here, never counted, so a canary send
    never inflates the Batches tab's Sent lanes or the Daily tab's People
    contacted / New conversations (both read from this)."""
    from tools.ingest.attio import Attio
    attio = attio or Attio(dry_run=True)
    recs = attio.query('campaign_enrollments', {'enrolled_date': {'$gte': since.isoformat()}})
    company_ids = {cid for cid in (_ref(e, 'company') for e in recs) if cid}
    companies = attio.by_ids('companies', company_ids) if company_ids else {}
    out = []
    for e in recs:
        if Attio.value(companies.get(_ref(e, 'company'), {}), 'name') == CANARY_COMPANY_NAME:
            continue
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


# ------------------------------------------------- rows kept from the tab
#
# Two machines write one tab (the laptop, the box, a Cursor VM), each from the
# run files it has. A batch's rows already on the tab are kept, not rebuilt,
# when this machine does not know the batch or the tab's rows are newer than
# its newest evidence here ('Updated at'), so a Status never moves back
# because a file has not reached this machine yet.

CONT_RE = re.compile(r'\s*\(cont\.\)\s*$')
CLAMP_NOTE = 'counts newer than this machine'
KEPT_KEYS = {'Accounts': 'accounts', 'People found': 'people', 'Picks': 'picks', 'With email': 'with_email',
             'Drafts written': 'in_review', 'Bench': 'bench', 'Not sent': 'not_sent', 'Spend $': 'spend'}


def _base(batch: str) -> str:
    return CONT_RE.sub('', str(batch or '').strip())


def parse_batch_rows(rows) -> dict[str, list[dict]]:
    """{batch: its rows on the tab, in tab order} for every batch row (Other,
    Adjustment and non-batch rows left out), read by header name: the old
    23-column layout (no Progress / Updated at) reads too, those cells blank.
    A row keeps its cells as the sheet shows them; lanes are read as numbers
    (a dated row only)."""
    out: dict[str, list[dict]] = {}
    if not rows:
        return out
    hi = header_index(rows[0])
    if 'Progress' not in hi:
        # The old layout has no Updated at: a header name 'Updated at' there
        # is a stale tail an old checkout left right of its own columns, and
        # its cells belong to whatever rows sat there before. Older than local.
        hi.pop('Updated at', None)
    width = max(hi.values()) + 1
    for r in rows[1:]:
        r = [str(x) for x in r] + [''] * (width - len(r))
        name = r[hi['Batch']].strip()
        if not BATCH_RE.match(name):
            continue

        def get(h):
            return r[hi[h]].strip() if h in hi and hi[h] < len(r) else ''
        day = _day(get('Date sent'))
        lanes = None
        if day is not None:
            lanes = collections.Counter({k: v for k, h in LANE_HEADER.items() if (v := _int(get(h)))})
        note = get('Note')
        for cut in ('; ' + CLAMP_NOTE, CLAMP_NOTE):
            if note.endswith(cut):
                note = note[:-len(cut)]
                break
        row = {'kept': True, 'day': day, 'batch': name, 'system': get('System'), 'status': get('Status'),
               'progress': get('Progress'), 'updated': get('Updated'), 'updated_at': get('Updated at'),
               'lanes': lanes, 'note': note, **{k: get(h) for h, k in KEPT_KEYS.items()}}
        out.setdefault(_base(name), []).append(row)
    return out


def kept_rows(existing, known, local_newest: dict, now: datetime, local_status=None, local_explicit=None,
              overlay: dict | None = None) -> dict[str, list[dict]]:
    """The tab's rows to keep as they are, per batch: a batch unknown here
    (no cohort, candidates or index entry on this machine), or one whose rows'
    Updated at is newer than this machine's newest evidence for it. A row
    with no Updated at (the old layout) is older than anything here.

    A batch this machine sees as Sent overrides newer tab rows only when its
    Sent is explicit here (`local_explicit`: an applied dispatch report that
    ended, or the round state's dispatch 'done'), or the tab says Sent too:
    then it is rebuilt here, so its sends on every day are attributed. The
    fallback Sent (sends exist, no approval or dispatch marker on this
    machine) is a missing file, not news: the tab's Status, Progress, Note
    and Updated stand (`overlay`, filled with {batch: those}, for build_rows,
    which still builds that batch's day rows and lanes here, so a new day's
    sends stay out of Other and E stays equal to Attio).

    A kept (or overlaid) batch still in a stage that can stall is Stalled
    once its Updated at is 3 h old, the same rule stage_of() applies; its
    Updated cell is printed again from Updated at (a row kept on a later day
    must not read '14:05' as if it were today)."""
    out = {}
    for base, rs in parse_batch_rows(existing).items():
        at = max((_epoch(r['updated_at']) or 0 for r in rs), default=0) or None
        mine = local_newest.get(base)
        if not (base not in known or (at is not None and (mine is None or int(at) > int(mine)))):
            continue
        if base in known and (local_status or {}).get(base) == STATUS[8]:
            if (local_explicit or {}).get(base) or rs[0]['status'] == STATUS[8]:
                continue                    # rebuilt here
            if overlay is not None:
                overlay[base] = rs
            continue
        out[base] = rs
    now_ts = now.timestamp()
    for rs in list(out.values()) + list((overlay or {}).values()):
        n = STAGE_NO.get(rs[0]['status'])
        at = max((_epoch(r['updated_at']) or 0 for r in rs), default=0) or None
        if n in STALLABLE and at and now_ts - at > STALL_S:
            for i, r in enumerate(rs):
                r['status'], r['progress'] = STALLED, (f'at {SHORT[n]} since {_stamp(at)}' if i == 0 else '')
        for r in rs:
            t = _epoch(r['updated_at'])
            if r.get('updated') and t:
                r['updated'] = _updated(t, now)
            r['_sort'] = (r['day'] or (_local(t).date() if t else _today(now)), 0, t or 0, r['batch'])
    if overlay is not None:
        for base, rs in list(overlay.items()):
            at = max((_epoch(r['updated_at']) or 0 for r in rs), default=0) or None
            first = rs[0]
            overlay[base] = {'status': first['status'], 'progress': first['progress'], 'note': first['note'],
                             'updated': _updated(at, now) if at else first['updated'],
                             'updated_at': _iso(at) if at else first['updated_at']}
    return out


def build_rows(batches, numbers, attributed, first_at, truth, adjustments, now: datetime,
               kept=None, overlay=None) -> list[dict]:
    """Batch rows (one per batch per day sent; an unsent batch gets one row
    with no date), the rows kept from the tab (kept_rows; those batches are
    not rebuilt here), one Other row per day for the remainder of Attio
    truth, and the persisted Adjustment rows. Chronological, oldest first.
    A batch in `overlay` (kept_rows) is built here, day rows and lanes, but
    shows the tab's Status, Progress, Note and Updated.

    Other = truth minus every chosen batch row of the day, kept rows
    included, so E stays equal to Attio; a kept row that pushes a lane above
    truth keeps its counts, Other is clamped at 0 and the kept row's Note
    says '; counts newer than this machine'."""
    kept = kept or {}
    overlay = overlay or {}
    rows = []
    for b in batches:
        if b['batch'] in kept:
            continue
        n = numbers[b['batch']]
        ov = overlay.get(b['batch'])
        days = sorted(d for (name, d) in attributed if name == b['batch'])
        status = ov['status'] if ov else n.get('status') or ''
        upd_at = ov['updated_at'] if ov else _iso(n['newest']) if n.get('newest') is not None else ''
        base = {'system': b['system'], 'status': status,
                'progress': ov['progress'] if ov else n.get('progress') or '',
                'updated': ov['updated'] if ov else _updated(n['newest'], now) if n.get('newest') is not None else '',
                'updated_at': upd_at, 'accounts': n['accounts'],
                'people': n['people'], 'picks': n['picks'], 'with_email': n['with_email'], 'bench': n.get('bench'),
                'in_review': n['in_review'], 'spend': n['spend']}
        notes = list(n['notes'])
        if days:
            total = sum(sum(attributed[(b['batch'], d)].values()) for d in days)
            if isinstance(n['picks'], int) and status != STATUS[7]:
                # Not sent = picks minus everything the batch sent on ALL its
                # days, the (cont.) rows included (the note and the cell agree).
                # Not while it is still Sending: the rest may still go out.
                base['not_sent'] = max(0, n['picks'] - total)
                notes.insert(0, not_sent_note(base['not_sent'], n.get('review_holds') or {}))
            if not n['has_dispatch_report']:
                notes.append('no dispatch report, sent counts from Attio')
            if ov:
                notes = [ov['note']] if ov['note'] else []
            for i, d in enumerate(days):
                row = dict(base) if i == 0 else {'system': b['system'], 'status': status, 'updated_at': upd_at}
                row.update({'day': d, 'batch': b['batch'] + (' (cont.)' if i else ''),
                            'lanes': attributed[(b['batch'], d)], 'note': '; '.join(notes) if i == 0 else '',
                            '_sort': (d, 0, first_at.get((b['batch'], d), 0), b['batch'])})
                rows.append(row)
        else:
            rh = n.get('review_holds') or {}
            if rh:
                notes.append('review held ' + ', '.join(f'{HOLD_LABEL.get(k, k)} {v}' for k, v in rh.items()))
            if ov:
                notes = [ov['note']] if ov['note'] else []
            row = dict(base)
            row.update({'day': None, 'batch': b['batch'], 'lanes': None, 'note': '; '.join(notes),
                        '_sort': (_local(b['start']).date(), 0, b['start'], b['batch'])})
            rows.append(row)
    for rs in kept.values():
        rows.extend(rs)
    for d in sorted(truth):
        sent = collections.Counter()
        for r in rows:
            if r.get('day') == d and r.get('lanes'):
                sent.update(r['lanes'])
        rest = collections.Counter({k: truth[d][k] - sent[k] for k in LANES if truth[d][k] - sent[k] > 0})
        over = {k for k in LANES if sent[k] > truth[d][k]}
        for r in rows:
            if over and r.get('kept') and r.get('day') == d and any((r['lanes'] or {}).get(k) for k in over):
                r['note'] = '; '.join(x for x in (r.get('note'), CLAMP_NOTE) if x)
        if rest:
            rows.append({'day': d, 'batch': OTHER, 'system': '-', 'status': '-', 'lanes': rest,
                         'note': OTHER_NOTE, '_sort': (d, 1, 0, '')})
    for i, a in enumerate(adjustments):
        rows.append({'day': a['day'], 'batch': ADJUST, 'system': '-', 'status': '-', 'lanes': a['lanes'],
                     'note': a['note'], '_sort': (a['day'], 2, i, '')})
    return sorted(rows, key=lambda r: r['_sort'])


def _cell(v):
    return '' if v is None else v


def _text(v) -> str:
    """Forced text ("'..."), so the sheet never re-reads 18:20 as a time or a
    reason as a formula; blank stays blank."""
    return f"'{v}" if v not in (None, '') else ''


def _not_sent(r) -> int | str:
    """Picks that did not go out, on a batch's first sent row only: picks
    minus the batch's total sent across all its days (build_rows sets it;
    blank while the batch is still Sending). A kept row keeps the tab's own
    cell."""
    if r.get('kept'):
        return r.get('not_sent') or ''
    return r['not_sent'] if isinstance(r.get('not_sent'), int) and r.get('lanes') is not None else ''


def render(rows) -> list[list]:
    """Header + one list per row, exactly A..Y. Dates go out as ISO strings
    (USER_ENTERED turns them into real dates, so SUMIFS on DATE() matches);
    Progress, Updated and Updated at are forced to text ("'18:20") so the
    sheet never re-reads them as a time or a formula."""
    out = [list(HEADER)]
    for r in rows:
        lanes = r.get('lanes')
        cells = {
            'Date sent': r['day'].isoformat() if r.get('day') else '', 'Batch': r['batch'],
            'System': r.get('system', ''), 'Status': r.get('status', ''), 'Progress': _text(r.get('progress')),
            'Updated': _text(r.get('updated')), 'Accounts': _cell(r.get('accounts')),
            'People found': _cell(r.get('people')), 'Picks': _cell(r.get('picks')),
            'With email': _cell(r.get('with_email')), 'Drafts written': _cell(r.get('in_review')),
            'Bench': _cell(r.get('bench')), 'Sent': sum(lanes.values()) if lanes is not None else '',
            **{LANE_HEADER[k]: (lanes[k] or '') if lanes is not None else '' for k in LANES},
            'Not sent': _not_sent(r), 'Spend $': _cell(r.get('spend')), 'Note': r.get('note') or '',
            'Updated at': _text(r.get('updated_at')),
        }
        out.append([cells[h] for h in HEADER])
    return out


def layout_ok(client, existing) -> bool:
    """May a sync write THIS layout over the tab? Yes on an empty tab (or a
    header row without the lane columns), one already in a layout with
    Progress (written after the E formulas went by header name), or once
    `setup` has rewritten the E formulas by header name (its sync leaves the
    legend at LEGEND_COL). No on the 23-column layout while the month tabs may
    still hold the letter-form formulas setup wrote for the 23-column layout:
    moving the lane columns one right under them would point every E cell
    at the wrong column. The legend probe on a tab still 26 columns wide
    (setup not run: it grows the grid first) is refused by Sheets as outside
    the grid; that reads as 'no legend', never as an error."""
    head = [str(x).strip() for x in ((existing or [[]])[0] if existing else [])]
    old = all(h in head or any(o in head for o in OLD_NAMES.get(h, ())) for h in LANE_HEADER.values())
    if not old or 'Progress' in head:
        return True
    try:
        got = client.get(f'{TAB}!{LEGEND_COL}1:{LEGEND_COL}1')
    except Exception:  # noqa: BLE001 - outside the grid, or cannot tell: do not move columns
        return False
    return bool(got and got[0] and str(got[0][0]).strip() == LEGEND[0][0])


def _err_line(e: Exception, n: int = 120) -> str:
    return (str(e).splitlines()[0][:n] if str(e) else type(e).__name__)


def write_tab(client, values, existing_rows: int, apply: bool) -> str:
    """One update of A1:Y<n>, padded with blank rows down to the old length
    so a row that disappeared never lingers below the new ones; then the
    legend two columns right of the table. The legend is a note, not data:
    a write that fails (a grid still 26 columns wide) is one line and the
    sync carries on, so the last-sync stamp and the Daily tab still happen."""
    n = max(len(values), existing_rows)
    padded = values + [[''] * WIDTH for _ in range(n - len(values))]
    a1 = f'{TAB}!A1:{LAST_COL}{n}'
    if apply:
        client.update(a1, padded)
        try:
            client.update(f'{TAB}!{LEGEND_COL}1:{LEGEND_COL}{len(LEGEND)}', LEGEND)   # the how-to-read note
        except Exception as e:  # noqa: BLE001 - see above
            _say(f'legend not written ({_err_line(e)}); batch_log.py setup --apply widens the {TAB} tab')
    return a1


def grid_has_column(client, n: int, title: str = TAB) -> bool | None:
    """True when column n (1-based) of the tab exists, False when the tab
    reads but its grid stops before n (Sheets refuses a range that starts
    outside the grid), None when the tab does not read at all. The wide
    probe is asked twice, around the A1 read, so one failed call is never
    taken for a narrow grid."""
    col = sh.col_letter(n)
    for attempt in range(2):
        try:
            client.get(f'{title}!{col}1:{col}1')
            return True
        except Exception:  # noqa: BLE001 - outside the grid, or a failed call
            pass
        if attempt == 0:
            try:
                client.get(f'{title}!A1:A1')
            except Exception:  # noqa: BLE001
                return None
    return False


def _gsheets_batch(client, requests: list[dict]) -> None:
    """spreadsheets.batchUpdate through ~/bin/gsheets 'batch' (the Cursor
    helper is get/update only: SheetError)."""
    binary = getattr(client, 'binary', None)
    if not binary:
        raise sh.SheetError('this sheet helper has no batch command')
    res = subprocess.run([binary, 'batch', client.sheet_id], input=json.dumps(requests), capture_output=True,
                         text=True, check=False, timeout=120)
    if res.returncode != 0:
        raise sh.SheetError(sh.GsheetsCLI._first_line(res.stderr or res.stdout, 'gsheets batch failed'))


def _gsheets_sheet_id(client, title: str) -> int:
    binary = getattr(client, 'binary', None)
    if not binary:
        raise sh.SheetError('this sheet helper cannot look up a tab id')
    res = subprocess.run([binary, 'sheet-id', client.sheet_id, title], capture_output=True, text=True,
                         check=False, timeout=120)
    if res.returncode != 0 or not res.stdout.strip().isdigit():
        raise sh.SheetError(sh.GsheetsCLI._first_line(res.stderr or res.stdout, 'gsheets sheet-id failed'))
    return int(res.stdout.strip())


def set_grid_columns(client, title: str, n: int) -> None:
    """Sets a tab's grid to n columns (updateSheetProperties). ensure_grid
    calls it only on a grid it found narrower than n, so it only grows."""
    if hasattr(client, 'set_grid_columns'):
        return client.set_grid_columns(title, n)
    _gsheets_batch(client, [{'updateSheetProperties': {
        'properties': {'sheetId': _gsheets_sheet_id(client, title), 'gridProperties': {'columnCount': n}},
        'fields': 'gridProperties.columnCount'}}])


def ensure_grid(client, apply: bool) -> str:
    """The Batches grid at least GRID_COLS wide (the legend at AA and the E
    formulas' INDEX range $A:$AZ inside it): 'ok' (it is), 'grown', or
    'would grow' (dry run). Raises SheetError when the tab does not read or
    the grid cannot be grown here (the Cursor helper has no batch)."""
    have = grid_has_column(client, GRID_COLS)
    if have:
        return 'ok'
    if have is None:
        raise sh.SheetError(f'cannot read the {TAB} tab to check its width')
    if not apply:
        return 'would grow'
    set_grid_columns(client, TAB, GRID_COLS)
    if not grid_has_column(client, GRID_COLS):
        raise sh.SheetError(f'the {TAB} grid is still narrower than {GRID_COLS} columns after the resize')
    return 'grown'


# ----------------------------------------------------------------- the E cells

def e_formula(day: date, lane: str) -> str:
    """The E cell of one day x lane: the Batches tab's lane column, found by
    its header NAME in row 1, summed over the rows dated that day."""
    return (f'=SUMIFS(INDEX({TAB}!$A:${GRID_LAST},0,MATCH("{LANE_HEADER[lane]}",{TAB}!$1:$1,0)),'
            f'{TAB}!$A:$A,DATE({day.year},{day.month},{day.day}))')


E_LETTER_RE = re.compile(r"^=SUMIFS\('?(\w+)'?!\$?([A-Z]+):\$?\2,'?\1'?!\$A:\$A,DATE\((\d+),(\d+),(\d+)\)\)$")
E_HEADER_RE = re.compile(r"^=SUMIFS\(INDEX\('?(\w+)'?!\$A:\$[A-Z]+,0,MATCH\(\"([^\"]+)\",'?\1'?!\$1:\$1,0\)\),"
                         r"'?\1'?!\$A:\$A,DATE\((\d+),(\d+),(\d+)\)\)$")


def parse_e_formula(text) -> tuple[str, date] | None:
    """(lane key, day) of an E formula over the Batches tab, in either form:
    the header form e_formula() writes, or the letter form setup wrote before
    2026-10-15's stages build (=SUMIFS(Batches!M:M,...), M..T in the
    23-column layout). None for anything else (a value, another formula)."""
    s = str(text or '').strip()
    m = E_HEADER_RE.match(s)
    if m and m.group(1) == TAB:
        header = m.group(2)
        lane = next((k for k, h in LANE_HEADER.items() if header == h or header in OLD_NAMES.get(h, ())), None)
        return (lane, date(int(m.group(3)), int(m.group(4)), int(m.group(5)))) if lane else None
    m = E_LETTER_RE.match(s)
    if m and m.group(1) == TAB:
        lane = next((k for k, c in OLD_LANE_COL.items() if c == m.group(2)), None)
        return (lane, date(int(m.group(3)), int(m.group(4)), int(m.group(5)))) if lane else None
    return None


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
    """Creates the tab with row 1 frozen (at `index` when given), GRID_COLS
    columns wide (a default tab is 26: the Batches legend and E range would
    sit outside it). Only ~/bin/gsheets has 'batch' (spreadsheets.batchUpdate);
    the Cursor helper is get/update only."""
    if hasattr(client, 'add_sheet'):
        return client.add_sheet(title, cols=GRID_COLS, **({'index': index} if index is not None else {}))
    props = {'title': title, 'gridProperties': {'frozenRowCount': 1, 'columnCount': GRID_COLS}}
    if index is not None:
        props['index'] = index
    _gsheets_batch(client, [{'addSheet': {'properties': props}}])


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


def count_from(root: str = REPO) -> str:
    """The north star's first counted day: the review watchlist's
    north_star.count_from (daily_review reads the same key), else COUNT_FROM."""
    doc = _read_json(os.path.join(root, WATCHLIST_PATH))
    v = ((doc.get('north_star') or {}).get('count_from') if isinstance(doc, dict) else None)
    return str(v) if v and _day(str(v)) else COUNT_FROM


class _DateFloor:
    """An Attio client whose query() on the named objects also requires a
    date floor ({object: extra filter}); everything else goes straight to the
    real client (its by_ids pages through its own query, unfloored)."""

    def __init__(self, attio, floors: dict):
        self._attio, self._floors = attio, floors

    def query(self, obj, filter=None, *a, **k):
        floor = self._floors.get(obj)
        return self._attio.query(obj, {'$and': [filter, floor]} if floor and filter else (filter or floor),
                                 *a, **k)

    def by_ids(self, obj, ids):
        return self._attio.by_ids(obj, ids)


def attio_conversations(attio, since: str) -> list[dict]:
    """The north star's own Attio read (daily_review.attio_conversations, so
    the definition lives in one place) with a date floor on its two queries:
    a positive enrollment replied (else ended) on or after `since`, a
    positive person last replied on or after it. The floor only drops rows
    north_star drops anyway (an enrollment replied before `since` but ended
    after it still comes back, and conversation_days drops it), so the count
    is the north star's. Measured 2026-10-16: 9 + 9 rows and 8 companies in
    3 requests (2.7-4.8 s), instead of 308 + 290 rows (mostly the Close-era
    import) and 308 companies in 6 requests (7.5-12.4 s); same counts."""
    from tools.planner import daily_review as dr
    from tools.planner.accounts import ENROLLMENTS, PEOPLE
    floors = {ENROLLMENTS: {'$or': [{'replied_date': {'$gte': since}}, {'ended_date': {'$gte': since}}]},
              PEOPLE: {'last_replied': {'$gte': since}}}
    return dr.attio_conversations(_DateFloor(attio, floors))


def conversation_days(rows, today: date, since: str = COUNT_FROM) -> collections.Counter:
    """{day: people whose first conversation is that day}, by north_star's own
    rule: a date from `since` to today, the account not Out / Unreachable /
    Borderline (blank counts), one per person on their earliest day. So the
    days always sum to the north star's to-date (test_conversations_match_
    north_star)."""
    from tools.planner.daily_review import is_bad
    first = {}
    for r in rows or ():
        d = r.get('date')
        if not d or d < since or d > today.isoformat() or is_bad(r.get('icp')):
            continue
        pid = r['person_id']
        if pid not in first or d < first[pid]:
            first[pid] = d
    return collections.Counter(day for day in (_day(str(d)[:10]) for d in first.values()) if day)


def read_conversations(attio, today: date, root: str = REPO, rows=None
                       ) -> tuple[collections.Counter | None, str | None]:
    """(conversations per day, None), or (None, why) when Attio cannot be
    read: the sync then leaves New conversations blank. `rows`: the
    attio_conversations rows, already read (tests)."""
    since = count_from(root)
    if rows is None:
        if attio is None:
            return None, 'no Attio client'
        try:
            rows = attio_conversations(attio, since)
        except Exception as e:  # noqa: BLE001 - a read failure must not fail the sync
            return None, f'{type(e).__name__}: {_short(e)}'
    return conversation_days(rows, today, since), None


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
    that file (backfill by identity); the bands stay blank there. New
    conversations: `convs` per day (read_conversations); those before the
    first day (count_from 09-01 .. 09-30) are counted on the first day, so
    the column's total is the north star's to-date."""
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
    if convs is not None and days:
        out[days[0]]['New conversations'] += sum(n for d, n in convs.items() if d < days[0])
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
    """Discovery + numbers + Attio + attribution + each batch's stage, shared
    by sync and setup. `who` = (batch, day, person) per attributed send;
    `pools` = read_pools()."""
    listing = _listing(root)
    index = _index_rows(root)
    times = git_times(root)
    ctx = round_context(root, listing, times)
    batches = discover_batches(root, listing, index, times, ctx)
    ctx['covered'] = {}
    found = finder_people(root, batches, listing, ctx['covered'])
    numbers = {b['batch']: batch_numbers(root, b, found, ctx) for b in batches}
    if enrollments is None:
        enrollments = fetch_enrollments(TRUTH_START, attio)
    # No upper bound: a send dated after this machine's today (another zone,
    # around midnight) still belongs on its own day's row and SUMIFS.
    days = sorted({e['day'] for e in enrollments if TRUTH_START <= e['day']})
    truth = attio_truth(days, enrollments)
    allow = {b: (n['allow'], n['allow_at'], n['windows']) for b, n in numbers.items() if n['allow']}
    sends = [e for e in enrollments if TRUTH_START <= e['day']]
    attributed, first_at = attribute(sends, allow)
    who, sent, last = [], collections.Counter(), {}
    for e, b in attributed_each(sends, allow):
        who.append((b, e['day'], e['person']))
        sent[b] += 1
        if e.get('at') is not None:
            last[b] = max(last.get(b, e['at']), e['at'])
    stage_now(numbers, sent, last, now)
    dropped = {b for b in archived_batches(root) if not sent.get(b)}
    batches = [b for b in batches if b['batch'] not in dropped]
    numbers = {k: v for k, v in numbers.items() if k not in dropped}
    return {'batches': batches, 'numbers': numbers, 'enrollments': enrollments, 'truth': truth,
            'attributed': attributed, 'first_at': first_at, 'who': who,
            'pools': read_pools(root, listing, times), 'archived': dropped}


def archived_batches(root: str) -> dict:
    """ARCHIVE_PATH as {batch: why}; a missing or unreadable file = none."""
    doc = _read_json(os.path.join(root, ARCHIVE_PATH))
    return {str(k): str(v) for k, v in doc.items()} if isinstance(doc, dict) else {}


def stage_now(numbers: dict, sent, last: dict, now: datetime) -> None:
    """Adds each batch's sends to its evidence, then its status, progress and
    newest evidence (stage_of) to its numbers."""
    for name, n in numbers.items():
        ev = n['ev']
        ev.update(sent=sent.get(name, 0), allow=len(n['allow']) or None, picks=n['picks'], last_send=last.get(name))
        n['status'], n['progress'], n['newest'] = stage_of(ev, now.timestamp())


def _daily(root, client, attio, c, rows, now, apply, quiet, conversation_rows=None) -> dict:
    """Build (and with apply write) the Daily tab. An Attio conversations read
    that fails leaves New conversations blank and says so; it never fails the
    sync. `conversation_rows`: attio_conversations rows already read (tests)."""
    convs, why = read_conversations(attio, _today(now), root, conversation_rows)
    if why:
        _say(f'Attio conversations not read ({why}): New conversations left blank')
    early = sum(n for d, n in (convs or {}).items() if d < TRUTH_START)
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
         + (f'; {early} conversation(s) before {TRUTH_START:%m-%d} counted on {TRUTH_START:%m-%d}' if early else '')
         + (f'; written to {a1} + {SYNCED_RANGE}' if apply else '; dry run, nothing written'))
    return {'values': values, 'rows': drows, 'range': a1, 'conversations_error': why}


# ------------------------------------------------------------ trailing sync
#
# Every batch step calls `sync --apply --quiet --min-interval-s 120`; a call
# inside the interval is skipped. So the LAST change of a burst is never lost,
# a skipped --apply call leaves ONE trailing sync behind: a detached process
# (its own session, no stdout/stderr, so it never holds a caller's pipe) that
# sleeps until the interval has passed, then syncs. The lock file holds its pid
# and due time; while one is pending a second skipped call does nothing (one
# that lands while the trailing sync is already reading asks it for one more
# pass). A lock whose pid is gone or whose due time is > 15 min past is stale
# and replaced. fcntl locking: macOS and Linux (the Cursor VM).

TRAIL_LOCK = 'tools/planner/runs/batch-log-trailing.lock'
TRAIL_STALE_S = 15 * 60
# The throttle's check-and-stamp (2026-10-15 review): an --apply sync stamps
# its ATTEMPT in LAST_PATH under this lock before it reads anything, so
# callers that land while it runs (batch.py's sync point and round.py's
# safety net seconds apart, four batches at once) see it and skip, leaving
# one trailing sync, instead of each running a full Attio + Sheets read. A
# failed sync keeps its attempt: retries go through the trailing sync, once
# per interval, never a burst into an Attio 429 or the Sheets quota.
ATTEMPT_LOCK = 'tools/planner/runs/batch-log-attempt.lock'


def _pid_alive(pid) -> bool:
    try:
        os.kill(int(pid), 0)
        return True
    except PermissionError:
        return True
    except (OSError, TypeError, ValueError):
        return False


class _Lock:
    """A lock file (the trailing lock by default), held with flock for one
    read-modify-write. Never unlinked (a waiter would lock a deleted file):
    empty = no lock."""

    def __init__(self, root: str, rel: str = TRAIL_LOCK):
        self.path = os.path.join(root, rel)

    def __enter__(self):
        import fcntl
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        self.fd = os.open(self.path, os.O_RDWR | os.O_CREAT, 0o644)
        fcntl.flock(self.fd, fcntl.LOCK_EX)
        return self

    def read(self) -> dict:
        os.lseek(self.fd, 0, os.SEEK_SET)
        raw = b''
        while True:
            chunk = os.read(self.fd, 4096)
            if not chunk:
                break
            raw += chunk
        try:
            doc = json.loads(raw.decode('utf-8') or '{}')
        except ValueError:
            return {}
        return doc if isinstance(doc, dict) else {}

    def write(self, doc: dict | None) -> None:
        os.lseek(self.fd, 0, os.SEEK_SET)
        os.ftruncate(self.fd, 0)
        if doc:
            os.write(self.fd, json.dumps(doc).encode('utf-8'))

    def __exit__(self, *exc):
        os.close(self.fd)            # closing releases the flock
        return False


def _spawn_trailing(args: list[str], root: str) -> int:
    """Starts `batch_log.py <args>` detached: its own session, stdin/stdout/
    stderr to DEVNULL. Returns its pid."""
    env = dict(os.environ, PYTHONPATH=os.pathsep.join(x for x in (root, os.environ.get('PYTHONPATH')) if x))
    p = subprocess.Popen([sys.executable, os.path.abspath(__file__), *args], cwd=root, env=env,
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         start_new_session=True, close_fds=True)
    return p.pid


def schedule_trailing(root: str, due: float, interval: int, *, now_ts: float | None = None, spawn=None) -> str:
    """After a skipped --apply sync: 'scheduled' (a trailing sync was started,
    due at `due`), 'pending' (one is already waiting: nothing to do) or
    'flagged' (one is syncing right now: it runs once more after it)."""
    now_ts = time.time() if now_ts is None else now_ts
    with _Lock(root) as lk:
        cur = lk.read()
        if cur.get('pid') and _pid_alive(cur['pid']) and now_ts - float(cur.get('due') or 0) <= TRAIL_STALE_S:
            if cur.get('running') and not cur.get('again'):
                cur['again'] = True
                lk.write(cur)
                return 'flagged'
            return 'pending'
        args = ['trailing', '--apply', '--due', f'{due:.0f}', '--interval', str(int(interval))]
        if os.path.realpath(root) != os.path.realpath(REPO):
            args += ['--root', root]
        pid = (spawn or _spawn_trailing)(args, root)
        lk.write({'pid': pid, 'due': due, 'at': _iso(now_ts)})
    return 'scheduled'


def run_trailing(root: str, due: float, interval: int, *, apply: bool = False, sync_fn=None, sleep=time.sleep,
                 clock=time.time, pid: int | None = None) -> str:
    """The trailing process: sleep until due, sync (no interval), and again
    (after the interval) while a skipped call flagged a newer change. It
    writes only with `apply` (schedule_trailing passes --apply; the CLI
    refuses `trailing` without it). Returns 'done', or 'replaced' when the
    lock no longer names this process."""
    me = pid or os.getpid()
    sync_fn = sync_fn or (lambda: sync(apply=apply, quiet=True, root=root))
    while True:
        wait = due - clock()
        if wait > 0:
            sleep(wait)
        with _Lock(root) as lk:
            cur = lk.read()
            if cur.get('pid') != me:
                return 'replaced'
            cur.update(running=True, again=False)
            lk.write(cur)
        try:
            sync_fn()
        except Exception:  # noqa: BLE001 - nobody reads this process's output
            pass
        with _Lock(root) as lk:
            cur = lk.read()
            if cur.get('pid') != me:
                return 'replaced'
            if not cur.get('again'):
                lk.write(None)
                return 'done'
            due = clock() + interval
            cur.update(running=False, again=False, due=due)
            lk.write(cur)


# --------------------------------------------------------------------- sync

def _write_last(root: str, doc: dict) -> None:
    """LAST_PATH replaced whole (a dry reader never sees half a file)."""
    path = os.path.join(root, LAST_PATH)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = f'{path}.{os.getpid()}.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(doc, f)
    os.replace(tmp, path)


def _last_sync(root: str) -> tuple[dict, float]:
    """(LAST_PATH, the time that throttles: the newer of the last success
    (at_epoch) and the last --apply attempt (attempt_epoch))."""
    last = _read_json(os.path.join(root, LAST_PATH))
    last = last if isinstance(last, dict) else {}
    return last, max(float(_num(last.get('at_epoch'))), float(_num(last.get('attempt_epoch'))))


def claim_sync(root: str, now_ts: float, min_interval_s: int, apply: bool) -> tuple[float, float] | None:
    """None = go; else (age, last) of the sync that throttles this call. An
    --apply call that goes stamps its attempt first, under ATTEMPT_LOCK, so
    the check and the stamp are one step: of callers landing together one
    syncs and the rest skip. A dry run never stamps."""
    def hit(last_at):
        age = now_ts - last_at
        return (age, last_at) if min_interval_s and 0 <= age < min_interval_s else None
    if not apply:
        return hit(_last_sync(root)[1])
    with _Lock(root, ATTEMPT_LOCK):
        last, last_at = _last_sync(root)
        skip = hit(last_at)
        if skip is None:
            _write_last(root, {**last, 'attempt': _iso(now_ts), 'attempt_epoch': now_ts})
        return skip


def _record_success(root: str, now: datetime, rows: int, batches: int) -> None:
    """The last success, keeping the newest attempt (a trailing sync that
    started meanwhile)."""
    with _Lock(root, ATTEMPT_LOCK):
        last, _ = _last_sync(root)
        doc = {'at': now.isoformat(timespec='seconds'), 'at_epoch': now.timestamp(), 'rows': rows,
               'batches': batches}
        if _num(last.get('attempt_epoch')) > now.timestamp():
            doc.update(attempt=last.get('attempt'), attempt_epoch=last['attempt_epoch'])
        else:
            doc.update(attempt=_iso(now.timestamp()), attempt_epoch=now.timestamp())
        _write_last(root, doc)


def sync(apply: bool = False, quiet: bool = False, min_interval_s: int = 0, strict: bool = False, *,
         root: str = REPO, client=None, attio=None, now: datetime | None = None,
         extra_adjustments=None, enrollments=None, conversations=None, spawn=None,
         force_layout: bool = False) -> dict:
    """Rebuild every row and (with apply) write the Batches tab, then the
    Daily tab. Never raises unless strict: a caller step must never fail
    because of the log. A Daily failure is said and never undoes Batches.
    A skipped --apply call (min interval, counted from the last success or
    the last --apply attempt, whichever is newer: claim_sync) leaves one
    trailing sync behind (schedule_trailing; `spawn` stubs the process start
    in tests). Rows of a batch this machine does not know, or knows less
    recently than the tab, are kept from the tab (kept_rows). `force_layout`
    is setup's: write this layout although layout_ok() says the E formulas
    may still be letters. New conversations come from the same Attio
    client as the enrollments: a real one only when the enrollments are
    read for real (a test that injects `enrollments` and no `attio` or
    `conversations` gets a blank column, never a live read)."""
    now = now or datetime.now()
    try:
        skip = claim_sync(root, now.timestamp(), min_interval_s, apply)
        if skip:
            age, last_at = skip
            trail = None
            # Only the real path (no injected client) leaves a trailing
            # process behind: it syncs with the real helper, so a test's
            # fake sheet must never start one (unless it stubs `spawn`).
            if apply and (client is None or spawn is not None):
                try:
                    trail = schedule_trailing(root, last_at + min_interval_s + 1, min_interval_s,
                                              now_ts=now.timestamp(), spawn=spawn)
                except Exception as e:  # noqa: BLE001 - a skipped call must still return quietly
                    trail = f'not scheduled ({type(e).__name__})'
            if not quiet:
                _say(f'skipped, last sync {int(age)}s ago (< {min_interval_s}s)'
                     + (f'; trailing sync {trail}' if trail else ''))
            return {'ok': True, 'skipped': True, 'applied': False, 'trailing': trail}
        _load_env(root)
        if attio is None and enrollments is None:
            from tools.ingest.attio import Attio
            attio = Attio(dry_run=True)        # one client for the enrollments and the conversations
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
        overlay = {}
        kept = kept_rows(existing, {b['batch'] for b in batches},
                         {k: n.get('newest') for k, n in c['numbers'].items()}, now,
                         {k: n.get('status') for k, n in c['numbers'].items()},
                         {k: bool((n.get('ev') or {}).get('dispatch_done')) for k, n in c['numbers'].items()},
                         overlay)
        for b in c.get('archived') or ():       # retired and never sent: off the tab, never kept
            if not any(sum((r.get('lanes') or {}).values()) for r in kept.get(b, []) + overlay.get(b, [])):
                kept.pop(b, None)
                overlay.pop(b, None)
        rows = build_rows(batches, c['numbers'], c['attributed'], c['first_at'], truth, adjustments, now, kept,
                          overlay)
        values = render(rows)
        if existing and not force_layout and not layout_ok(client, existing):
            why = ('the month-tab E formulas may still read the Batches tab by column letter; run '
                   'batch_log.py setup --apply first (it rewrites them by header name)')
            if apply:
                raise sh.SheetError(f'{TAB} not written: {why}')
            _say(f'an --apply sync would refuse: {why}')
        a1 = write_tab(client, values, len(existing or []), apply)
        if apply:
            _record_success(root, now, len(values) - 1, len(batches))
        msg = (f'{len(values) - 1} rows ({len(batches)} batches, {len(truth)} days'
               + (f', {len(kept)} kept from the tab' if kept else '')
               + (f", {len(overlay)} with the tab's status" if overlay else '') + ') '
               + (f'written to {a1}' if apply else 'dry run, nothing written'))
        if not quiet and not apply:
            for v in values:
                print(' | '.join(str(x) for x in v))
        _say(msg)
        out = {'ok': True, 'applied': apply, 'rows': rows, 'values': values, 'truth': truth,
               'adjustments': adjustments, 'batches': len(batches), 'range': a1, 'kept': sorted(kept),
               'overlaid': sorted(overlay)}
        try:
            out['daily'] = _daily(root, client, attio, c, rows, now, apply, quiet, conversations)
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
    """Create the Batches tab if missing (GRID_COLS wide), or widen an
    existing one to GRID_COLS columns FIRST (a Google tab is 26: the legend
    at AA and the E formulas' $A:$AZ would sit outside the grid), seed
    Adjustment rows (before any E turns into a formula), write the tab and
    the E formulas (by header name; on an existing tab with nothing to seed
    the formulas go first), then hide the Updated at column. Idempotent."""
    now = now or datetime.now()
    months = months or MONTHS
    _load_env(root)
    client = client or _client(apply)
    out = {'created': False, 'seeds': [], 'formulas': {}, 'ok': True, 'grid': None}
    existing = read_tab(client)
    if existing is None:
        if not apply:
            _say(f'would create the {TAB} tab ({GRID_COLS} columns, A..{GRID_LAST})')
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
    if existing is not None:
        try:
            out['grid'] = ensure_grid(client, apply)
        except Exception as e:  # noqa: BLE001 - nothing written yet: stop before the formulas and the tab
            _say(f'cannot widen the {TAB} tab to {GRID_COLS} columns on this machine ({_err_line(e)}); '
                 'run setup on the laptop or the box (~/bin/gsheets has batch). Nothing written.')
            out['ok'] = False
            return out
        if out['grid'] != 'ok':
            _say(f"{TAB}: grid {'widened' if out['grid'] == 'grown' else 'would be widened'} to "
                 f'{GRID_COLS} columns (A..{GRID_LAST})')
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
    # E by header name (2026-10-15). On a tab that already has its header row
    # and nothing to seed, the formulas go FIRST: MATCH finds the lane columns
    # in the old layout as in the new one, so E never points at a moved
    # column, not even for the minutes the formula writes take. A fresh tab
    # (or seeds to land first) keeps the old order: tab, then formulas.
    head = [str(x).strip() for x in ((existing or [[]])[0] if existing else [])]
    formulas_first = bool(existing) and not out['seeds'] and all(h in head for h in LANE_HEADER.values())

    def formulas():
        for tab in months:
            try:
                cells = month_e_cells(client, tab)
            except Exception as e:  # noqa: BLE001
                _say(f"{tab}: cannot read ({str(e)[:100]}), no formulas written")
                continue
            out['formulas'][tab] = write_formulas(client, tab, cells, apply)
            _say(f"{tab}: {len(cells)} E cells -> SUMIFS over {TAB} by header name, "
                 f"{len(out['formulas'][tab])} updates {'written' if apply else '(dry run)'}")
    if formulas_first:
        formulas()
    res = sync(apply=apply, quiet=True, root=root, client=client, attio=attio, now=now,
               extra_adjustments=out['seeds'], enrollments=enrollments, force_layout=True)
    out['sync'] = res
    if not res.get('ok'):
        out['ok'] = False
        return out   # never point formulas at a tab that was not written
    if not formulas_first:
        formulas()
    if apply:
        try:
            hide_column(client, TAB, HEADER.index('Updated at'))
            _say(f"{TAB}: column {sh.col_letter(HEADER.index('Updated at') + 1)} (Updated at) hidden")
        except Exception as e:  # noqa: BLE001 - a visible machine column is cosmetic
            _say(f"{TAB}: Updated at not hidden on this machine ({str(e)[:100]})")
    return out


def hide_column(client, title: str, index: int) -> None:
    """Hides one column (0-based) of a tab: ~/bin/gsheets sheet-id + batch
    updateDimensionProperties. The Cursor helper (get/update only) cannot:
    SheetError."""
    if hasattr(client, 'hide_columns'):
        return client.hide_columns(title, index, index + 1)
    if not getattr(client, 'binary', None):
        raise sh.SheetError('this sheet helper cannot hide columns')
    _gsheets_batch(client, [{'updateDimensionProperties': {
        'range': {'sheetId': _gsheets_sheet_id(client, title), 'dimension': 'COLUMNS', 'startIndex': index,
                  'endIndex': index + 1},
        'properties': {'hiddenByUser': True}, 'fields': 'hiddenByUser'}}])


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
    t = sub.add_parser('trailing', help='internal: the trailing sync a skipped --apply sync leaves behind')
    t.add_argument('--apply', action='store_true')
    t.add_argument('--due', type=float, required=True)
    t.add_argument('--interval', type=int, default=120)
    t.add_argument('--root', default=REPO)
    args = p.parse_args(argv)

    if args.cmd == 'trailing':
        if not args.apply:
            _say('trailing writes the sheet, so it runs only with --apply (a skipped sync --apply starts it '
                 'that way); for a dry look run: batch_log.py sync')
            return 2
        run_trailing(args.root, args.due, args.interval, apply=True)
        return 0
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
