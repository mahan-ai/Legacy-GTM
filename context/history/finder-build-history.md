# tools/finder — build history

Covers: dated incident narratives from `tools/finder/CLAUDE.md` — the
181-account silent-failure audit, the rank-cap postmortem, the pre-check
batch-accuracy measurement, and "Fixed 2026-xx" vendor/behavior stories.
Moved verbatim from tools/finder/CLAUDE.md on 2026-10-10; the rules an
agent needs every turn stay in that file.

---

## The 181-account silent-failure audit (2026-10-08)

Why (silent-failure audit, 2026-10-08): until then (I6, 2026-10-05) an
account where one source answered was written to the accounts CSV, flagged
`result:some_sources_failed` and stamped searched for good, to save its
pulls. The 2026-10-07/08 loop batches ran `find --cap-usd 0.10` per
account: E and L ($0.088 priced) fit, O and X never did, and 181 accounts
were stamped searched without their heads of operations or owner-title
pulls (20 of them with nobody found at all). Re-running by hand was the
documented recovery; nobody did. A budget stop now also prints one line,
`[find] WARNING: the $0.10 budget cap skipped N LinkedIn pull(s) (O n, X n)
...; N account(s) are NOT marked searched ...`, and the report carries
`budget_skipped` (`cap_usd`, `pulls`, `by_pull`, `website`, `label_rows`,
`accounts`). The gate prices the four pulls at $0.144 an account, so a
per-account cap under $0.144 never runs X and can never mark an account
with a LinkedIn page searched: every run of it comes back (and pays E and
L again). Use the loop's default (`FIND_CAP`, $2) or at least $0.20 with
room for the team-page call and the persona model. Rows the persona model had to read but did not answer still
stop `label:unchecked` / `label:unclassified` (never banked on the rule's
guess); a complete account with such rows is flagged
`result:labels_unanswered` and stays marked searched (open: a label row
skipped for budget alone is lost the same way; it only happens when the
cap is hit after every source ran).


## The two rank caps / rank-cap postmortem (2026-09-15)

### The two rank caps, and why they are not the dispatch rule

`rank` keeps a bench; `dispatch` picks one person per slice. They are
different jobs and they used to be the same code.

Until 2026-09-15 rank allowed exactly ONE person per
`function/level/approach` slice per account. On that day's 150-account run
that cut **1,129 people `rank:slice_taken`** and left the email waterfall
only ~3.6 names an account — about **2 emailable contacts an account**,
against a required 4. Nothing about a second Ops/L2 makes her a worse
*candidate*; she is only a worse *person to email this cycle*, and that
decision belongs to `tools/planner/fill.py`, where the lane is actually
known and `account_state.slices_collide` already enforces one active person
per slice.

So `config.json` now carries two discovery limits:

| Key | Default | What it caps |
|---|---|---|
| `per_slice_candidates` | 3 | people kept per **function x level** bucket per account |
| `candidates_per_account` | 12 | the whole bench at one account |

`rank:slice_taken` and `rank:over_account_cap` still name what is cut, and
now carry the limit that cut it in `detail`. `candidates_per_account` falls
back to the caller's `picks_per_account` when the config doesn't name it,
so an old call site keeps its old cap.

**Measured, same evening, on the pinned 25-account cohort**
(`tools/planner/runs/2026-09-15-cohort.txt`, one live `--apply` run per
account, 6 in parallel —
`runs/2026-09-15-yield-runner.py`, `runs/2026-09-15-yield-summary.json`):

| Per account | Before (150-account run) | After |
|---|---|---|
| ranked into the waterfall | 3.6 | 11.0 |
| **emailable contacts (Verified + Catch-all)** | **2.0** | **8.4** |
| `rank:unclassified_title` | 6.8 | 1.8 |

25 of 25 accounts reached 4 or more; 210 emailable contacts for $4.26, or
**$0.020 per emailable contact** ($0.025 per Verified). Every stage balanced
on every account.


## The pre-check batch-accuracy measurement (2026-10-08)

**Cost and accuracy, measured 2026-10-08** (`runs/2026-10-08-icp-dry*`,
`--icp-recheck --icp-cap-usd 0.2`, 30 accounts: 20 blank never-searched
accounts sampled from the universe, 10 that were blank when a 10-06..08
batch picked them and that research has classified since): 28 asked (two
homepages answered 403: no text), $0.0056, so $0.0002 an account. Blank
sample: 5 of 20 out (2 commercial, 2 short-term, 1 developer). Research
sample: 4 of 6 known outs caught (commercial, not-PM, STR, HOA), 0 of 3 In
ICP accounts called out, the Borderline one in. The two misses follow the
rules as given: Pacific Continental Realty also manages apartments (mixed
is in), and Brookline Housing Authority is a public housing authority
(research files those Out - Not PM; the rules say nothing about them).

## "Fixed" stories (run path)

- **Fixed 2026-09-15 — a run with no `--demand` file stamped a lane
  anyway.** `rank._select_approach` returned `'sales'` for every L1-L3
  person and alternated podcast/mentorship for L4 regardless of whether
  demand was ever given, so a run's `slice` column always carried a full
  `function/level/approach` even when the lane was never decided — 460
  people ingested from the 2026-09-15 no-demand run all landed on
  `.../sales` in Attio, a default that looked like a decision. `rank()` now
  only calls `_select_approach`/`_spend_approach` when `demand` is not
  `None`; with no demand the slice stays two tokens (`function/level`,
  `person.approach` unset) and the planner decides the lane later at fill
  time (`tools/planner/fill.py`). `account_state.slices_collide` already
  treats a short slice as colliding with any longer one sharing its
  prefix, so `rank:slice_taken` still blocks a second same-function/level
  pick at an account with no demand — including two L4s, who used to
  survive as `podcast`/`mentorship` even without a decided lane.
  `test_no_demand_never_asserts_an_approach` and
  `test_no_demand_two_l4s_at_one_account_collide` are the regression lock.

- **`sumitr_mardy~email-verifier` is gone, and its answer was wrong.** It
  was the decider until 2026-09-15, when it reported "accept-all: Yes" for
  all five pinned-cohort domains while vulnv rejected every one of fifteen
  random garbage addresses on those same domains
  (`runs/2026-09-15-catchall-step0.json`). A server that rejects a mailbox
  nobody owns is not accept-all, so the finder mislabelled those accounts,
  the label propagated to every person at them (renewinginc.com:
  0 Verified / 9 Catch-all / 2 Invalid), and the planner then capped each
  at one send per cycle. The actor is no longer called anywhere — nothing
  else ever read it — and `catch_all_actor` / `catch_all_probe_local` are
  out of `config.json`. Corrected in `runs/2026-09-15-catchall-correction.json`.

- **Anymailfinder v5.1 answers `email_status`, not `validation`**
  (2026-10-08). The adapter read only v5.0's `validation`, so every v5.1
  find was recorded `not_found`: 4 finds in three weeks with 9,976 credits
  untouched. It now reads `email_status` first; a hand test on 3 Findymail
  misses found 1 valid address.

- **Writing a select the option it already holds does not re-date it**
  (probed live 2026-10-08). Pre-flight, the planner and `contact` age a
  grade by its value entry's `active_from`; a PUT or PATCH of the same
  `email_verification` keeps the old entry, so 12 picks re-verified that
  morning were still held `gate:stale_verification` ("set 66 days ago").
  Clearing it (`merge` with `[]`) and then writing it opens a new entry
  dated now. `contact._same_grade` does this for any `found` pick whose
  grade equals the one held (flag `contact:grade_refreshed`), never for a
  pick the verifier did not grade this run. `test_regrade_reads_fresh`
  models Attio's behaviour and is the regression lock.

## "Fixed" story (email waterfall, catch-all control)

**2. The catch-all control could never say yes (fixed).** Asked the
domains' own MX at RCPT about one random garbage address (free SMTP probe
from the operator machine, no DATA): of 125 account domains of failed
lookups, **28 accept any address (22%; 28 of 101 with a definite answer,
28%)**, 73 reject, 23 unknown, 1 blocked. On those 28 garbage addresses
vulnv said `invalid` 28/28, Icypeas not found 28/28, Enrow invalid 27/28.
Why: vulnv's README lists only `valid` / `invalid` / `invalid_format` /
`error`; it resolves accept-all servers itself, so a garbage control run
through it can never come back all-valid. Its `valid` on real people at
those domains held up: on 25 vulnv-Verified addresses there, Enrow agreed
24/25 and Icypeas 21/25 (6 "probable"); on 10 vulnv-Invalid ones the
vendors called 4-5 valid (vulnv is conservative). The fix:
`probe_catch_all(..., mx_probe=)` asks the domain's own MX
(`mxprobe.probe`) about the SAME three garbage addresses; all three
accepted is `'Yes'` whatever vulnv says, so verify grades a valid address
there `Catch-all` (sendable, one per account per cycle, the 2026-09-14
rule). `contact` passes it on a real run only when `catch_all_mx_probe`
is true in config (**default off, pending Luka**: on, it caps ~22% of new domains at one send per cycle, and it probes prospects' MX from our IP; never with fixtures or an injected verifier). Port 25
closed (AWS Lambda, many networks), no MX, greylisting or a policy block:
every answer `unknown` and vulnv alone decides, as before. **Not
backfilled:** the 157 domains Attio already holds as `catch_all = No` are
never re-probed (`contact` probes only blank / Unknown), so today's
Verified people stay Verified; re-probing them is Luka's call.
