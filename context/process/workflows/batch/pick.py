"""Step 1 of a batch round: pick fresh accounts for N batches, pre-check them,
and pin one cohort file per batch.

    python3 context/process/workflows/batch/pick.py --label loop-oct10 \
        --batches b21,b22,b23,b24 [--plan-date 2026-10-06] [--apply]

- Ranks the whole universe with the planner's own `accounts.pick_accounts`
  (its gates, ranking and size bands, uncapped), then drops every account
  already in any cohort file, frozen final plan or finder accounts CSV
  (never re-pick, never re-search) BEFORE taking candidates (`fresh_bands`;
  bug hunt 2026-10-21: ranking a top 400 first let used accounts fill the
  window, so a pick found 0 fresh while the pool held thousands).
- Takes 12 accounts at 51-250 + 13 at 11-50 per batch (Luka, 2026-10-08), plus
  spares, and runs the identity + ICP pre-check on them (about $0.0002 an
  account). Out verdicts and unverified identities are dropped; a short band
  fills from the other band, so each batch still gets 25 (the other band's
  spares are pre-checked for the slots the short band cannot fill).
- Size (Luka, 2026-10-21, account-mapping.md Rule 10): an icp_status In ICP
  account is in size at any vendor employee_range below 251-1K; an account
  with a blank icp_status needs 11-50 or 51-250. The band is
  `accounts.size_band`: 51-250 big, everything else (11-50, 1-10, blank)
  the 11-50 side. A pick's `employee_range` below is that band.
- `--apply` writes the pre-check's names and ICP verdicts to Attio (blank
  icp_status only) and pins the cohorts. Without it nothing is written.

Writes tools/planner/runs/<plan-date>-<label>-<bN>-cohort.txt and
tools/planner/runs/<plan-date>-<label>-find.txt ("<bN> <domain>" per line,
the input of find.sh). The pre-check reads its candidates from
tools/planner/runs/<plan-date>-<label>-candidates.json; with --apply that file
also names the batches ("batches": ["<label>-b21", ...]) and when the pick
started ("started", UTC ISO). The planner sheet's Batches tab (batch_log.py)
is synced right after it is written (the batches show as Picking accounts)
and again once the cohorts are pinned (Finding people).

Coexistence rule 2 (both batch systems pick from one pool): right after the
cohorts, the finder job list, the candidates file and the pool json are
written, --apply commits exactly those files plus the pre-check's run files
and pushes them to main, before the sync and before find.sh, so no other
batch on either system picks these accounts. It is the same commit round.py
makes for a Cursor pick (batch-cursor/batch.py commit_and_push), and never
`git add -A`. Only from a checkout on main; elsewhere (a Cursor VM's cursor/...
branch, where round.py commits right after) nothing is committed.
--no-push commits without pushing. A failed commit or push prints one loud
line and never fails the pick: push those files yourself before find.sh.

The pool json (what batch_log's Daily tab reads for "accounts never
picked"): every --apply pick writes
tools/planner/runs/<today>-<label>-pool.json, counted after its own cohorts
are written. --pool-only counts it without picking:

    python3 context/process/workflows/batch/pick.py --label pool-oct15 --pool-only [--apply]

- in_icp: the size-eligible universe (niche Property Management;
  `accounts.size_band`: In ICP below 251-1K, or 11-50/51-250 when
  unverified) minus icp_status Out - .../Unreachable/Borderline.
- never_picked: every account pick_accounts would return, uncapped (the
  same list the pick takes its candidates from), minus used_ids(). Dry prints the
  numbers; --apply writes the json (no Attio write, no sheet sync).
"""
from __future__ import annotations

import argparse
import csv
import glob
import importlib.util
import json
import os
import re
import subprocess
import sys
from datetime import date, datetime, timezone

from tools.ingest.attio import Attio
from tools.ingest.ledger import Ledger
from tools.planner import accounts as accounts_mod, fill, pairs, reasons, sheet as sheet_mod
from tools.planner.accounts import size_band

BIG, SMALL = 12, 13          # 51-250 / 11-50 accounts per batch, no --accounts
SPARE = 1.25                 # pre-check this many candidates per needed slot
BANDS = ('51-250', '11-50')
UUID = re.compile(r'[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}')
POOL_DEF = ('never_picked = accounts pick_accounts would return (its own gate), uncapped, not in any earlier '
            'cohort/final plan/finder accounts CSV (used_ids); a pick writes it after its own cohorts')
HERE = os.path.dirname(os.path.abspath(__file__))
CURSOR_BATCH_PY = os.path.join(HERE, '..', 'batch-cursor', 'batch.py')
ARCHIVED_BATCHES_PATH = os.path.join(HERE, 'archived-batches.json')
COMMIT_BODY = 'Run files only, written by context/process/workflows/batch/pick.py (coexistence rule 2).'
_GIT = None

# Sales hook x magnet (CONTEXT.md §3.14 Picker, Luka 2026-10-25/26, F6/F7):
# any PAST firm is re-pickable now — the 90-day rule already protects each
# PERSON, so holding a firm forever just because it was once cohorted was
# never the actual rule. What still needs holding is a firm in a round that
# is PICKED but not yet DISPATCHED (so two rounds never fight over the same
# accounts): `open_ids()`, used only by `main()`'s own candidate selection.
# `pool()`'s historical "never picked" stat is unrelated and keeps
# `used_ids()` exactly as it reads today.
OPEN_SINCE = '2026-10-26'

# The one canary company (CONTEXT.md §3.14): never a real candidate. The
# name is `tools.ingest.canary`'s own literal, never imported (W5, not
# merged on this branch yet) — the same "copy, never import" pattern
# `models.MAGNET_USE_CASE` uses. Every `is_e2e` PERSON email is `fill.py`'s
# concern (pick.py candidates are companies, never people).
CANARY_COMPANY_NAME = 'Nairon E2E Canary'


def log_sync() -> None:
    """Refresh the planner sheet's Batches tab (batch_log.py) after this step
    changed a batch. Throttled to one sync per 120 s (a skipped call leaves one
    trailing sync behind, so the last change still shows). Fault tolerant: a
    failed sync prints one line and never changes this step's exit code (the
    log must never stop a batch)."""
    here = os.path.dirname(os.path.abspath(__file__))
    root = os.path.abspath(os.path.join(here, '..', '..', '..', '..'))
    env = dict(os.environ, PYTHONPATH=os.pathsep.join(x for x in (root, os.environ.get('PYTHONPATH')) if x))
    if not os.path.exists(os.path.join(here, 'batch_log.py')):
        print('batch_log: batch_log.py not found, Batches tab not synced')
        return
    sys.stdout.flush()           # this step's own lines first, then the sync's
    try:
        subprocess.run([sys.executable, os.path.join(here, 'batch_log.py'), 'sync', '--apply', '--quiet',
                        '--min-interval-s', '120'],
                       cwd=root, env=env, timeout=900)
    except Exception as e:  # noqa: BLE001
        print(f'batch_log: sync not run ({type(e).__name__}: {e})')


def git_mod():
    """Cursor's batch.py, loaded by path (a script, not a package): its
    commit_and_push is the one round.py commits a Cursor pick with."""
    global _GIT
    if _GIT is None:
        spec = importlib.util.spec_from_file_location('batch_cursor_batch', os.path.abspath(CURSOR_BATCH_PY))
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        _GIT = mod
    return _GIT


def pick_files(label: str, plan_date: str, batches: list[str], pool_path: str) -> list[str]:
    """The pick's files, the set round.py pick_files() pushes for a Cursor
    pick: the cohorts, the finder job list, the candidates file, the pool json
    and the pre-check's run files (this label's only)."""
    paths = [f'tools/planner/runs/{plan_date}-{label}-{b}-cohort.txt' for b in batches] + [
        f'tools/planner/runs/{plan_date}-{label}-find.txt', f'tools/planner/runs/{plan_date}-{label}-candidates.json',
        pool_path]
    for pat in (f'tools/finder/runs/*-{label}-precheck*', f'tools/ingest/runs/*-{label}-precheck*'):
        paths += glob.glob(pat)
    return sorted({p for p in paths if os.path.isfile(p)})


def _tracks_origin_main(g) -> bool:
    """HEAD's upstream (`@{u}`) is exactly `origin/main`. No upstream at
    all (a plain local branch) or an upstream to anything else (a Cursor
    VM's `cursor/...` branch, tracking its own remote) both read False."""
    r = g.git('rev-parse', '--abbrev-ref', '--symbolic-full-name', '@{u}')
    return r.returncode == 0 and r.stdout.strip() == 'origin/main'


def commit_pick(label: str, paths: list[str], push: bool = True) -> str:
    """Coexistence rule 2: commit exactly `paths` and push them to main
    (batch.commit_and_push: one git lock, upstream merged in when it moved,
    never a stash, never `git add -A`; unchanged files commit nothing).

    Only when HEAD's upstream is `origin/main` (Luka, 2026-10-25/26): the
    live worktree runs on a branch named `live`, which tracks origin/main,
    so this commits and pushes from THAT branch too — the rule is never
    the branch's name. A Cursor VM's `cursor/...` branch (where round.py
    commits next) tracks something else, or nothing at all, and stays
    excluded. Fault tolerant: anything but a clean push prints one loud
    line and returns; it never fails the pick."""
    try:
        g = git_mod()
        if not _tracks_origin_main(g):
            branch = g.git('rev-parse', '--abbrev-ref', 'HEAD').stdout.strip()
            out = (f'on branch {branch or "?"}, upstream is not origin/main: nothing committed '
                   f'(round.py commits a Cursor pick itself)')
        else:
            rel = [os.path.relpath(os.path.realpath(p), os.path.realpath(g.ROOT)) for p in paths]
            out = g.commit_and_push(rel, f'{label}: accounts picked', COMMIT_BODY, push=push, target='main')
    except Exception as e:  # noqa: BLE001 - git must never fail the pick
        out = f'commit failed: {type(e).__name__}: {e}'[:300]
    if out == 'committed and pushed to main' or (not push and out == 'committed (no push)'):
        print(f'git: pick files {out} ({len(paths)} files)')
    elif out == 'nothing new to commit':
        print('git: pick files unchanged, nothing to commit')
    else:
        print(f'!!! PICK FILES NOT ON GITHUB ({out}). Commit and push them to main before find.sh, '
              f'or another batch can pick these accounts: {" ".join(paths)}')
    return out


def used_ids() -> set[str]:
    used: set[str] = set()
    for p in (glob.glob('tools/planner/runs/*cohort*') + glob.glob('tools/planner/runs/*-final-plan.json')
              + glob.glob('tools/finder/runs/*-accounts.csv')):
        try:
            used.update(UUID.findall(open(p).read()))
        except OSError:
            pass
    return used


def rank(attio, universe, n: int, today: date, rows, persona_fn) -> list:
    """pick_accounts' survivors in rank order (its own gate and ranking).
    `n` caps the bands at n/2 each; n = the universe size keeps every
    survivor. `today` is the REAL day (CLI `--today`, default `date.
    today()`) — never a frozen `--plan-date` label, which only names this
    pick's files: ranking by `plan_date` was a bug (a firm touched after
    2026-10-06 read `fill:in_sequence` forever, since every day-based gate
    measured from a date that never advanced). A fresh ledger per call: a
    stage takes each account once."""
    stage = Ledger('planner', reasons.REASONS, reasons.FLAGS).stage('accounts')
    picked, _ = accounts_mod.pick_accounts(attio, n, today=today, stage=stage,
                                           universe=universe, rows=rows, persona_fn=persona_fn,
                                           share_51_250=50, linkedin=False)
    return picked


def band_sizes(n: int | None) -> tuple[int, int]:
    """`(at 51-250, at 11-50)` per batch: the fixed 12/13 split with no
    `--accounts`, else `n` split evenly between the two bands — an odd `n`
    gives the extra account to 11-50, the same direction as today's 12/13."""
    if n is None:
        return BIG, SMALL
    small = (n + 1) // 2
    return n - small, small


def canary_ids(companies: list[dict]) -> set[str]:
    """The one canary company's id, if it's in `companies` at all (F22.8):
    never a real candidate, in the pool count or in a cohort."""
    return {Attio.record_id(c) for c in companies if Attio.value(c, 'name') == CANARY_COMPANY_NAME}


def fresh_bands(ranked_all: list, used: set[str]) -> dict[str, list[dict]]:
    """The never-used survivors per band, in rank order. `used` goes first:
    the candidates come from the uncapped ranking minus used ids, never
    from a capped top-N that used accounts can fill (bug hunt 2026-10-21).
    Each row carries `searched` (`bool(p.people_found_at)`, F6/F7): a
    re-picked firm the finder already has a bank for needs no second
    search, only `find.txt` reads this key."""
    bands: dict[str, list[dict]] = {b: [] for b in BANDS}
    for p in ranked_all:
        if p.record_id not in used and p.employee_range in bands:
            bands[p.employee_range].append({'record_id': p.record_id, 'name': p.name, 'domain': p.domain,
                                            'employee_range': p.employee_range,
                                            'searched': bool(p.people_found_at)})
    return bands


def is_in_icp(company: dict) -> bool:
    """The pool's In-ICP count: size-eligible (`accounts.size_band`, the
    pick's own size rule) minus the icp_status values the pick's gate
    excludes (accounts._gate)."""
    icp = Attio.value(company, 'icp_status') or ''
    return bool(size_band(company)) and not (
        icp.startswith('Out') or icp in ('Unreachable', 'Borderline'))


def pool(label: str, plan_date: str, companies: list[dict], ranked_all: list, out=()) -> dict:
    """The pool json (Contract 1). `ranked_all` is rank(n=universe size);
    `out` is optional ids to leave out of both counts. A pick passes none:
    only some pre-check rejects get binned in Attio (bank.identity_values marks
    unverified names and out_ verdicts on a blank icp_status, not missing
    identity rows or accounts already 'In ICP'), so the rest come straight back
    on the next pick and belong in the pool (review 2026-10-15). used_ids() is
    read now, so a pick's own new cohorts already count as used.

    F22.8: the canary company is always left out too, on top of whatever
    `out` names — it is never part of this count, which is unrelated to
    whether it was ever "picked"."""
    out = set(out) | canary_ids(companies)
    used = used_ids() | out
    never = [p for p in ranked_all if p.record_id not in used]
    return {'at': datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'), 'label': label, 'plan_date': plan_date,
            'in_icp': sum(1 for c in companies if is_in_icp(c) and Attio.record_id(c) not in out),
            'never_picked': len(never),
            'never_picked_by_band': {b: sum(1 for p in never if p.employee_range == b) for b in BANDS},
            'definition': POOL_DEF}


def write_pool(doc: dict) -> str:
    path = f"tools/planner/runs/{date.today().isoformat()}-{doc['label']}-pool.json"
    json.dump(doc, open(path, 'w'), indent=1)
    return path


def pool_line(doc: dict) -> str:
    by = doc['never_picked_by_band']
    return (f"In-ICP {doc['in_icp']}, never picked {doc['never_picked']} "
            f"(51-250 {by['51-250']}, 11-50 {by['11-50']})")


# -------------------------------------------------------- open rounds (re-pick)


def _archived_batches() -> dict:
    try:
        with open(ARCHIVED_BATCHES_PATH) as f:
            return json.load(f)
    except (OSError, json.JSONDecodeError):
        return {}


def _dispatch_applied(batch: str) -> bool:
    """Whether `batch` already has an applied dispatch report
    (`tools.ingest.report.newest`, Rev 5 — not merged on this branch yet;
    lazy import). Never on this branch yet means never applied: a batch
    never looks closed just because the report resolver isn't built,
    which only widens `open_ids()`, the safe direction (never over-picks
    an account someone else's round is still working)."""
    try:
        from tools.ingest.report import newest
    except Exception:  # noqa: BLE001 - report.py's Rev 5 additions, W4's, not merged yet
        return False
    return newest('dispatch', batch) is not None


def open_ids() -> set[str]:
    """Accounts in a round that is still OPEN: its candidates file started
    on or after `OPEN_SINCE`, and it is neither archived nor already
    dispatched (`_dispatch_applied`). A closed round's accounts are free
    to re-pick (Luka, 2026-10-25: "re-pick: any past firm" — the 90-day
    rule already protects each PERSON, never the firm). While a batch
    hasn't pinned a cohort yet, its own candidates file's
    `refill_accounts` is what is held (nothing more specific exists)."""
    archived = _archived_batches()
    held: set[str] = set()
    for cfile in glob.glob('tools/planner/runs/*-candidates.json'):
        try:
            with open(cfile) as f:
                doc = json.load(f)
        except (OSError, json.JSONDecodeError):
            continue
        started = doc.get('started') or ''
        if started < OPEN_SINCE:
            continue
        for b in doc.get('batches') or []:
            if b in archived or _dispatch_applied(b):
                continue
            cohorts = glob.glob(f'tools/planner/runs/*-{b}-cohort.txt')
            if cohorts:
                for cf in cohorts:
                    try:
                        held.update(UUID.findall(open(cf).read()))
                    except OSError:
                        pass
            else:
                held.update(x['record_id'] for x in doc.get('refill_accounts') or [] if x.get('record_id'))
    return held


# ------------------------------------------------- freshness + pairs preflight


def _load_outreach_copy():
    """`tools.ingest.outreach_copy` (W1, CONTEXT.md §3.4): not on this
    branch yet. A plain function, never a module-level import, so a test
    can monkeypatch it with a fake module-like object exposing
    `require_fresh(client)` and `ConfigError` without that module needing
    to exist."""
    return importlib.import_module('tools.ingest.outreach_copy')


def _load_outreach_copy_cli():
    """`tools.ingest.outreach_copy_cli` (W1, CONTEXT.md §4.2): not on this
    branch yet either. Its `default_client()` lazily builds the
    `GsheetsCLI(sheet_id=SHEET_ID, dry_run=True)` bound to the outreach
    copy sheet (1wXhVf7y...) — never the planner sheet client this file
    builds for `read_campaigns` (1kQGmoW1...). A plain function, mockable
    like `_load_outreach_copy`."""
    return importlib.import_module('tools.ingest.outreach_copy_cli')


def freshness_gate(rows, *, apply: bool) -> tuple[bool, object | None]:
    """The gate right after the `--batches` check, before `Attio(...)`
    (skipped entirely for `--pool-only`): `require_fresh`, then `pairs.
    preflight_gaps`. `apply=True` and a refusal means the caller exits 2
    before any Attio read or spend; `apply=False` prints the same lines
    prefixed `WARNING (dry run continues): ` and the dry run goes on.
    Returns `(ok, cfg)`; `cfg` is the loaded config only on a clean pass.

    `require_fresh` reads the outreach-copy sheet through its own client
    (`outreach_copy_cli.default_client()`), engineering-spec PLN-3 and
    CONTEXT.md §4.2 — this file's planner-sheet client is never handed to
    it, so a stale planner-sheet read never masks (or stands in for) a
    stale outreach-copy export."""
    prefix = '' if apply else 'WARNING (dry run continues): '
    try:
        outreach_copy = _load_outreach_copy()
        outreach_copy_cli = _load_outreach_copy_cli()
        cfg = outreach_copy.require_fresh(outreach_copy_cli.default_client())
    except Exception as e:  # noqa: BLE001 - outreach_copy.ConfigError, or the module missing entirely
        code = getattr(e, 'code', type(e).__name__)
        detail = getattr(e, 'detail', str(e))
        print(f'{prefix}REFUSED: outreach copy {code}: {detail}. '
              f'Luka runs: python3 -m tools.ingest.outreach_copy export --apply')
        return (not apply), None
    gaps = pairs.preflight_gaps(cfg, rows)
    if gaps:
        print(f'{prefix}pairs preflight: REFUSED')
        for g in gaps:
            print(f'{prefix}  {g.persona} · {g.level} · row {g.row} {g.name}: {g.detail}')
        print(f'{prefix}Fix: tick a Live pair that needs no signal for that level, '
              f'or set that magnet row to Planning')
        return (not apply), None
    print(f'outreach copy: FRESH {cfg.version}')
    return True, cfg


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('--label', required=True)
    ap.add_argument('--batches', help='comma list, e.g. b21,b22,b23,b24 (required unless --pool-only)')
    ap.add_argument('--plan-date', default='2026-10-06')
    ap.add_argument('--today', help='YYYY-MM-DD: the real day used for ranking and the freshness gate '
                    '(default: date.today()); never the --plan-date label, which only names files')
    ap.add_argument('--accounts', type=int, default=None,
                    help='N accounts per batch in place of 25, split evenly between 51-250 and 11-50 '
                         '(an odd N gives the extra one to 11-50); no flag keeps 12 + 13')
    ap.add_argument('--pool-only', action='store_true',
                    help='count the fresh pool, pick nothing; --apply writes the pool json only')
    ap.add_argument('--apply', action='store_true')
    ap.add_argument('--no-push', action='store_true',
                    help="--apply commits the pick's files but does not push them (a caller that pushes itself)")
    a = ap.parse_args()
    if not a.pool_only and not a.batches:
        ap.error('--batches is required (or --pool-only)')
    today = date.fromisoformat(a.today) if a.today else date.today()

    sheet_client = sheet_mod.GsheetsCLI(dry_run=True)
    rows = sheet_mod.read_campaigns(sheet_client)
    magnet_cfg = None
    if not a.pool_only:
        # Right after the --batches check, before Attio(...); skipped whole
        # for --pool-only, which spends nothing (CONTEXT.md §3.14 Picker).
        gate_ok, magnet_cfg = freshness_gate(rows, apply=a.apply)
        if not gate_ok:
            return 2

    attio = Attio(dry_run=True)
    persona_fn, _ = fill.load_persona_fn()
    universe = accounts_mod.load_universe(attio)     # one read, shared by both rankings
    ranked_all = rank(attio, universe, len(universe[0]), today, rows, persona_fn)
    if a.pool_only:
        doc = pool(a.label, a.plan_date, universe[0], ranked_all)
        print(f"pool: {pool_line(doc)} -> {write_pool(doc) if a.apply else '(dry run)'}")
        return 0

    batches = a.batches.split(',')
    n = len(batches)
    big_n, small_n = band_sizes(a.accounts)
    held = open_ids()
    print(f're-pick: any past firm (Luka 2026-10-25); held back as in an unsent round: {len(held)}')
    bands = fresh_bands(ranked_all, held | canary_ids(universe[0]))
    want = {'51-250': int(big_n * n * SPARE) + 2, '11-50': int(small_n * n * SPARE) + 2}
    for b, other in (('51-250', '11-50'), ('11-50', '51-250')):   # a short band's slots
        want[other] += max(0, want[b] - len(bands[b]))            # go to the other band
    cand = bands['51-250'][:want['51-250']] + bands['11-50'][:want['11-50']]
    print(f"fresh ranked: 51-250 {len(bands['51-250'])}, 11-50 {len(bands['11-50'])}; pre-checking {len(cand)}")
    print(f"fresh pool before this pick (uncapped): {pool_line(pool(a.label, a.plan_date, universe[0], ranked_all))}")
    cfile = f'tools/planner/runs/{a.plan_date}-{a.label}-candidates.json'
    cdoc = {'refill_accounts': cand}
    if magnet_cfg is not None:
        cdoc['outreach_copy_version'] = magnet_cfg.version
    if a.apply:      # the start marker: these batches show as Picking accounts until their cohorts exist
        cdoc.update(batches=[f'{a.label}-{b}' for b in batches],
                   started=datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'))
    with open(cfile, 'w') as f:      # closed before the sync and the pre-check read it
        json.dump(cdoc, f, indent=1)
    if a.apply:
        log_sync()

    pre = f'{a.label}-precheck'
    subprocess.run([sys.executable, '-m', 'tools.finder', 'identity', '--accounts-file', cfile, '--label', pre], check=True)
    ident = sorted(glob.glob(f'tools/finder/runs/*-{pre}-identity.csv'))[-1]
    if a.apply:
        subprocess.run([sys.executable, '-m', 'tools.ingest.run', 'identity', ident, '--label', pre, '--apply'], check=True)
    verdict = {r['record_id']: r for r in csv.DictReader(open(ident))}

    def ok(x):
        r = verdict.get(x['record_id'])
        st = (r or {}).get('attio_icp_status') or ''
        return bool(r) and not r['icp_verdict'].startswith('out_') and r['name_action'] != 'unverified' \
            and not st.startswith(('Out', 'Unreachable'))
    big = [x for x in cand if x['employee_range'] == '51-250' and ok(x)]
    small = [x for x in cand if x['employee_range'] == '11-50' and ok(x)]
    print(f'passing pre-check: 51-250 {len(big)}, 11-50 {len(small)}')

    find_lines = []
    for b in batches:
        take_b, big = big[:big_n], big[big_n:]
        take_s, small = small[:small_n], small[small_n:]
        short = big_n + small_n - len(take_b) - len(take_s)
        if short:                                 # a short band fills from the other
            extra = (big or small)[:short]
            big, small = (big[short:], small) if big else (big, small[short:])
            take_b += [x for x in extra if x['employee_range'] == '51-250']
            take_s += [x for x in extra if x['employee_range'] == '11-50']
        cohort = take_b + take_s
        path = f'tools/planner/runs/{a.plan_date}-{a.label}-{b}-cohort.txt'
        if a.apply:
            open(path, 'w').write(''.join(f"{x['record_id']}\t{x['domain']}\t{x['domain']}\n" for x in cohort))
        # re-picked firms reuse the bank: find.txt (the finder job list)
        # carries only firms never searched before; the cohort keeps all.
        find_lines += [f"{a.label}-{b} {x['domain']}" for x in cohort if not x.get('searched')]
        repicked = sum(1 for x in cohort if x.get('searched'))
        print(f"{b}: {len(cohort)} accounts (51-250: {len(take_b)} · 11-50: {len(take_s)}; "
              f"{repicked} re-picked: bank reused, not searched again) -> {path if a.apply else '(dry run)'}")
    if a.apply:
        out = f'tools/planner/runs/{a.plan_date}-{a.label}-find.txt'
        open(out, 'w').write('\n'.join(find_lines) + '\n')
        print('finder job list:', out)
        # after the cohorts exist (used_ids reads them), before the sync that reads it
        doc = pool(a.label, a.plan_date, universe[0], ranked_all)
        pool_path = write_pool(doc)
        print(f'pool after this pick: {pool_line(doc)} -> {pool_path}')
        # coexistence rule 2: on GitHub before the sync and before find.sh
        commit_pick(a.label, pick_files(a.label, a.plan_date, batches, pool_path), push=not a.no_push)
        log_sync()
    return 0


if __name__ == '__main__':
    sys.exit(main())
