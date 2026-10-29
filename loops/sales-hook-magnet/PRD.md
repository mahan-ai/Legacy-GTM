# Sales hook x magnet, phase 1 (plumbing): core PRD

- **2026-10-26. Readers:** Luka and his software architect.
- **What this is:** the core of `spec/prd-full.md` revision 5. **`spec/prd-full.md` is the complete version and wins on detail:** exact commands, re-checks, shared check scripts, frozen interfaces, file ownership, and Appendix A (every departure from the engineering spec).
- **Authority:** Luka's rulings (`spec/rulings-2026-10-24-26.md`, later entries win), then prd-full, then `spec/engineering-spec.md` §2 (contracts, less prd-full's Appendix A deltas), then this file.
- **Criteria ids** (F#.n) match prd-full. Only the essential testable ones are here, each with a check and its visible evidence.
- **One ruling block is newer than prd-full revision 5.** It settles Q5 and Q8 and adds a who-I-am hook to the test rotation. Both are now applied here and in prd-full (F2, §6, §11 O1; prd-full A129).
- **AMENDMENT (2026-10-29):** Luka's 2026-10-28/29 rulings on the test rounds (sales-only, lower account/draft caps, no L1/L2 canary, magnets M92/M93, the stage-3 hook swap replaced, every magnet-thread reply as a Slack draft Luka sends, plus the canary and activate fixes) are recorded as dated amendment notes in `CONTEXT.md` §§2.4, 3.13, 3.14, 10, 11 and in `spec/done-statements.md` DS7-DS9; see `spec/prd-full.md`'s own amendment line and `context/process/decisions.md` 2026-10-28/29.

## How to read the criteria

- **A box flips only in the turn that pastes** the exact command and its trimmed output (a file or link alone never counts), and only when the suites pass (0 new failures against the BASE-0 pin), a fresh verifier's read-only re-check agrees (F26.5), and end-to-end evidence comes from real systems.
- **Copy quality is "needs eyes".** Luka judges it; it is never auto-passed.
- **Shared checks** (scripts in prd-full): PERSON and ENROLL (Attio), HISTORY (Smartlead), THREAD (S3 thread state), SLACK (thread read back), READBACK (§5), P-CELLS (planner day total), LAMBDA (deployed identity), LOOPDIFF (the loop's own commits, by the `Loop: sales-hook-magnet` trailer).
- **ENV** = run from `../gtm-hub-live` after `git pull --ff-only` and loading `.env` (never printed).
- **Two valid stops:** BLOCKED (a Luka door; names the line needed; after a failure also what was tried, why each attempt failed, the best theory and the one thing needed; no Slack ping) and WAITING (a vendor clock; names the time and the resume set).

---

## 1. Problem and goal

**Problem**
- Since 2026-10-06, 2,509 sales emails to 1,184 people got 1 interested reply. Luka on 20 random email 1s: "this is absolutely garbage".
- The listing-fact opener reads like a listing alert, and the fixed body under it is unrelated.
- Sales stopped on 2026-10-25 (planner rows to Planning, 721 old leads paused, a HOLD banner on both batch systems); the 4 old campaigns were paused on 10-26.

**The new idea, from the prospect's view**
- **Hook** = "why are you writing this email to me?" **Lead magnet** = "why would I reply?"
- Email 1 = one hook line written per person by a subscription agent, plus one magnet line sent word for word from the sheet.
- The sheet decides which hooks and magnets are Live, which pairs make sense, and who each suits. Emails 2-3 are pre-written per magnet and filled by code.

**Goal of phase 1:** build the plumbing end to end, prove it with test content, ship it to production: sheet, validated YAML, both batch systems, Luka's approval in Attio, one dispatch per batch into 4 new campaigns, replies, magnet delivery.

**Why plumbing first:** Luka edits the sheet 2-3 times a month. He must be able to swap hooks and magnets with no code change and no redeploy.

**Success:** every criterion passes, the three test stages pass, Luka gives final approval. Reply rates are a phase-2 measure (engaged replies per person sent).

---

## 2. Scope

- **In (phase 1, plumbing only):** every link of the chain above, in both batch systems, proven on TEST rows, plus deploy, rollback, kill switches, test aids and loop evidence (F1 to F26).
- **Out (phase 2, after Luka is happy in production):** the final hooks, magnets, matrix and copy; lifting the HOLD; real daily totals (P). See §10.

---

## 3. Users and journeys

**Who:** Luka (launches, approves every email 1, delivers magnets); the loop (builds and tests, owns the TEST rows); the Claude Code batch agent; Grok Bot (one Cursor agent per round, most prod rounds); the reply agent Lambda (the only API model use); a property-management prospect, L1 to L4.

- **J1 · Sheet edit and export.** Edit when no rounds run; never delete a row, set it Dropped. A dry `outreach_copy export` prints counts, pairs, coverage and a diff, or a fix table. `--apply` commits the YAML and uploads it to S3; the reply agent picks it up within 5 minutes. A forgotten export makes every batch refuse with the command to run.
- **J2 · Claude Code round.** Luka writes `Luka launches round <label>`. The usual stages run (`--accounts 10` for a test round; hiring only if a Live hook needs it). Code picks one pair per sales pick, the writer writes the hook line, a fresh verifier passes, fixes or holds, code re-checks, Attio gets a draft. On "approved": `set-magnet` for any swap he names, `approve_drafts --apply`, the gate, one `dispatch.sh` per batch with every lane, each sales push read back at once.
- **J3 · Grok round.** One Cursor agent, Luka's line at the top of its prompt, runs the same stages to WAITING FOR APPROVAL. His approval returns as today's one strict `round.py dispatch --approval '...' --apply` line.
- **J4 · Luka approves.** Each draft shows a header (Campaign, Pair, Verifier note), `Subject:`, the body. He edits any word (no code checks), rejects what he doesn't want, names any magnet swap, gives one verdict per round. Nothing expires; re-renders keep his edits; "scrap round <L>" sends nothing. After his first approved dispatch, the loop activates the 4 campaigns.
- **J5 · A prospect replies.** Email 1 day 0, email 2 in thread day 3, email 3 day 8. A magnet yes gets "on it" about 3 minutes later with call times from the date the magnet's Reply context allows, goes on "Magnet needed", and shows in the lead's existing Slack thread, whose parent card names the hook and magnet. A second yes, a question or a hook reaction becomes a draft. A referred colleague keeps the magnet.
- **J6 · Luka delivers.** Around day 3 the chase drafts the delivery email with `[MAGNET LINK]`. Send is refused until he Edits in a link (never an attachment). Deadline day 5. Nudges then count from delivery.

```
sheet (SALES tabs) -> export --apply -> YAML on main + S3
-> round: check -> pick -> find, bank -> [hiring] -> plan, listings, final plan
-> prepare (code picks pair) -> WRITER (hook line) -> VERIFIER -> code re-check -> Attio draft
-> Luka approves round -> approve_drafts -> gate -> one dispatch per batch (+ per-push read-back)
-> 4 magnet campaigns (day 0, 3, 8) -> reply agent -> "on it" or draft -> Magnet needed
-> chase day-3 delivery draft -> Luka pastes link, Sends -> nudges from delivery
```

---

## 4. Features and acceptance criteria

### A · Safe base, retirement, HOLD

#### F1 · Safe starting point
- Commit the 10-23 LinkedIn fixes as-is (no Convex deploy), then the 10-24 prod WIP as-is (`<base sha>`), before any deploy.
- Record prod's exact tree as branch `pre-loop-prod` (`<prod-0 sha>`) for hard rollback; save both prod zips outside git; list the origin/main code prod has never run (dev smoke first, F21.8).
- Commit the loop folder; create `../gtm-hub-live`.
- Retire cursor-oct23a whole: archived, drafts cleared, picks unqueued, old Cursor agent stopped, firms re-pickable.

| Id | Must hold | Check | Evidence |
|---|---|---|---|
| F1.1, F1.9 | Both as-is commits on main before the first deploy; LinkedIn fixes below base | git log, diff, merge-base; LAMBDA | shas; empty diff; `below-base`; Lambda LastModified later |
| F1.2 | The commit matches prod | unzip prod zip and `diff -rq`; the first-deploy delta list | packaging-only lines; the 7-file delta list |
| F1.3, F1.10 | Rollback zips outside git; prod tree is a commit | ls local and S3; `origin/pre-loop-prod` against `prod-0-sha.txt` | 2 and 2 zips, 0 in git; equal shas |
| F1.5 | Nothing from cursor-oct23a can send | DRY_ONLY dispatch and approve_drafts per batch; `reject_drafts.py --apply` | `REFUSED: ... is archived`, exit 2; `cleared now <n>` with read-back |
| F1.6 | All its picks off the Campaign queue | `reject_drafts.py --unqueue`, dry then apply | `Email 0 of n · LinkedIn 0 of n` |
| F1.8 | Its old agent can't act on an approval | (a) Luka or Grok stops it; (b) `cmd_dispatch` pulls first (`test_round.py`) | quoted stop; pass line; state `{} None` |

#### F24 · Retired and scrapped rounds can't send
- dispatch.sh, `dispatch execute --batch`, round_dispatch and approve_drafts refuse an archived batch before any Attio or Smartlead call.
- `reject_drafts.py` sets `hook_status` to `none` (never `rejected`, Luka's permanent verdict), guarded to that batch's own picks; `--unqueue` clears its queue entries.
- Scrap = archive, reject, unqueue, in the same turn, nothing else (ruled 10-26). The unqueue is part of rejecting: content picks have no draft, so only leaving the queue stops a whole-queue dispatch. After a dispatch, `unpush` on his word.

| Id | Must hold | Check | Evidence |
|---|---|---|---|
| F24.1 | Archived batches refused everywhere | dispatch_scope, round_dispatch, approve_drafts, dispatch_sh tests | pass lines; fake dispatch never called |
| F24.2, F24.3 | Only the right people cleared; they stay pickable; unqueue is narrow | `test_reject_drafts.py`; planner case | re-picked person reaches `hook_pending`, never `hook_rejected` |

#### F25 · The HOLD is a banner; test rounds run on Luka's own line
- Banner only, in 8 files, each with one exception line: a test round Luka launches himself, quoted in the chat that runs it. No HOLD file, no code gate.
- **Go-live keeps every banner** and adds a `Phase 1 live <date>` line. Lifting the HOLD is phase 2.

| Id | Must hold | Check | Evidence |
|---|---|---|---|
| F25.1 | All 8 banners carry the exception line | grep each on origin/main | 8 lines ending `2` |
| F25.2 | Each test round ran under his line | his message quoted before the pick | his words, earlier than `started` |
| F25.3 | Go-live keeps all 8 and adds the line | same grep plus `Phase 1 live`; the commit's stat | 8 lines ending `3`; no commit removed a HOLD line |

### B · Config: sheet, export, loader, freshness

#### F2 · Sheet structure and TEST content
- Append (never insert) `Signal` on Hooks and `Link` on Follow-up assets, plus five How-it-works rules.
- **Dedicated TEST rows** (coordinator decision 2026-10-26, inside "Claude creates the test rows" and "2 hooks and 2 magnets"): the loop drafts, writes, flips Live and exports them without stopping for Luka. Ids H90+, 90+, assets 90+; names start `TEST · `; under a second `SALES` section row below Luka's rows. Code treats them as ordinary rows.
- **Luka's rows (H1-H8, magnets 1-24, his assets) are never edited**, the new Signal and Link cells on them included.

**Test set: exactly 2 TEST hooks and 2 TEST magnets Live at any time; every level always has a pair needing no signal.**

| Row | Name | Role | Signal, criteria | Levels | Live |
|---|---|---|---|---|---|
| H90 | TEST · Direct | no signal; carries coverage through stage 2 | none | L4-L1 | Step 1 to stage 2 |
| H91 | TEST · Slow listing | with a signal | listing, `listing_days: 30-69` | L4-L2 | Step 1 to stage 2 |
| H92 | TEST · Hiring leasing agents | hiring, swapped in for H91 | hiring, 30 days, leasing agent or consultant | L4-L2 | stage 3 |
| H93 | TEST · Who I am | who-I-am, no signal, Subject `leasing calls`; swapped in for H90, carries coverage | none | L4-L1 | stage 3 (Idea until the swap) |
| 90 | TEST · Walkthrough link | yes needs no work | none | L4-L1 | Step 1 on |
| 91 | TEST · Custom after-hours check | yes promises work, a link within 5 days | none | L4-L1 | Step 1 on |
| asset 90 | TEST · Demo walkthrough | Link `https://naironai.com/demo` | | | Step 1 on |

- Rows to create at Step 1, all as Idea first: H90 to H93, magnets 90 and 91, asset 90. Step 1 flips H90, H91, 90, 91 and asset 90 Live; H92 and H93 stay Idea until the swap.
- H93's Subject is `leasing calls`. Its example hook line, in Luka's voice and without the word "ai": "I run a small property management company for my family's units, and a company that answers leasing calls and books tours for other property managers."
- Pairs: stages 1-2 `H90x90`, `H90x91`, `H91x90`, `H91x91`; stage 3 `H93x90`, `H93x91`, `H92x90`, `H92x91`. All 8 ticks are written at creation; Idea rows make no Live pair.
- The swap before stage 3 flips H90 -> H93 and H91 -> H92 (two hooks out, two in, one write). Never more than 2 hooks and 2 magnets Live; H93 holds coverage on all 4 levels.
- Why this rotation (newest 10-26 ruling, "test some other, more compatible combinations"): across the stages it exercises the listing signal, the hiring signal, a no-signal direct hook and a who-I-am hook, each with a no-work and a work-promising magnet; each pair is chosen so hook and magnet read as one email.
- Each TEST magnet's Reply context names `[asset 90]` and says "offer call times from the deliver-by date on" (timing in the sheet, never code). Subjects never name the listing (ruled 10-26, rule 11).

| Id | Must hold | Check | Evidence |
|---|---|---|---|
| F2.1, F2.2 | Headers end in Signal and Link; Signal filled on TEST hooks only | gsheets reads | arrays against 10-26 headers; `H90 none`, `H91 listing`, `H92 hiring`, `H93 none`; Luka's blank |
| F2.3 | Test set exports clean with full coverage | dry export | `live: 2 hooks · 2 magnets`; `coverage: L4 ok · L3 ok · L2 ok · L1 ok`; the 4 pair lines; asset lines; `exit=0` |
| F2.4 | The loop flipped its TEST rows Live, visibly | status reads around the write; STALE; `export --apply` | Idea then Live (H92 and H93 Idea); export commit |
| F2.6 | The swap (H90 -> H93 and H91 -> H92, two out and two in, one write) keeps 2 and 2 and coverage | reads, compare, export | `live: 2 hooks · 2 magnets`; pair lines `H93x90`, `H93x91`, `H92x90`, `H92x91`; coverage ok on all 4 levels (H93); FRESH. H90 and H91 stay in the YAML as Idea |
| F2.7 | No cell of Luka's ever edited | `sheet_compare.py` (keyed by id and header) after every sheet write | `Luka's cells changed: 0`; changes only in TEST rows, section rows, new headers |

#### F3 · Export: sheet to validated YAML in git and S3
- `python3 -m tools.ingest.outreach_copy export [--apply]` validates every Live row (spec §2.2 to §2.4) and writes `context/strategy/outreach-copy.yaml`.
- `--apply` uploads the same bytes to S3 `dev/` and `prod/`, then commits and pushes. Upload failure stops before the commit. Guard: HEAD equals origin/main and the paths are clean.
- Frozen additions: `[asset <id>]` errors, the `parse_criteria` shape, `oc:row_removed` (Idea and Dropped rows stay so in-flight leads resolve), warnings for promises over 5 days and listing windows outside 30-69.

| Id | Must hold | Check | Evidence |
|---|---|---|---|
| F3.2 | A Live-row error blocks and writes nothing | export a bad fixture | `oc:em_dash` table with fix; `exit=1`; no file (2026-10-28: oc:says_ai is a warning on Live rows now, never this blocker) |
| F3.3 | Git and both S3 copies byte-equal | 3 sha256 hashes | three equal hashes, commit `outreach copy export oc-...` |
| F3.6 | Apply refuses when behind or dirty | fake-git tests; live run against a nonexistent bucket | refusal with `git pull --ff-only`; S3 unchanged |
| F3.5, F3.7, F3.9, F3.10 | Hand edit caught; version and fingerprint rules; asset tokens; deleted-row refusal | `check --path` on an edited copy; the two outreach_copy suites | `ERROR config:tampered`; both pass lines |

#### F4 · Loader and agent contract
- One stdlib, Lambda-safe reader `outreach_copy.load()`, and a one-page contract doc for agents (never edit the YAML or read the sheet; Live rows only; code hands over the ids).

| Id | Must hold | Check | Evidence |
|---|---|---|---|
| F4.1, F4.2 | Loads offline; imports no planner or research code | `env -i ... show --level L4`; import probe | L4 pairs; `[]` |
| F4.4 | No agent reads the sheet | grep the sheet id in agent files and prompts | no output |

#### F5 · Staleness gate, in both batch systems
- Before any spend a round compares the sheet's fingerprint with the export; STALE refuses and prints the command. Claude Code: runbook step 0 and `pick.py --apply`. Cursor: `batch.py check` and pick. A checkout merely behind gets `git pull --ff-only` instead.

| Id | Must hold | Check | Evidence |
|---|---|---|---|
| F5.1 | FRESH, both S3 copies match | `check --s3` | `FRESH oc-...`, `s3 dev: match`, `s3 prod: match` |
| F5.2 | Edit without export reads STALE (live, during F2.4) | `check`; `batch.py check` | `STALE`, `exit=2`, Cursor bad; FRESH after |
| F5.3 | pick refuses before Attio or money | `test_pick.py` | `test_stale_config_refuses_apply` |

### C · Picking and pairing

#### F6 · Picker: past firms re-pickable, the 90-day rule protects people
- "Never re-pick" goes; people still screened by the 90-day rule and "never two sequences".
- A round waiting for approval holds its firms until it has an applied dispatch report or is archived. Ranking uses the real day. Re-picked firms reuse the bank. Canaries never picked.
- Pick files pushed to main from the live worktree. `--accounts N` sets a test round's size (10 = 5 + 5).

| Id | Must hold | Check | Evidence |
|---|---|---|---|
| F6.1 | Used firms re-pickable; waiting rounds hold firms; rank by today; no re-search | `test_pick.py` | `all pick tests passed` |
| F6.4 | No pick contacted in 90 days or in a sequence | ENROLL for every pick | `0 picks contacted inside 90 days` |
| F6.5 | cursor-oct23a firms not held | `pick.py --pool-only` | `held back as in an unsent round: 0` |
| F6.8 | A Claude Code pick reaches GitHub | test; stage-2 pick output | `pick files committed and pushed to main` |
| F6.9 | A test round picks the number given | test_pick, test_round; each stage's pick | `b1: 10 accounts (51-250: 5 · 11-50: 5 ...)` |

#### F7 · Coverage preflight
- Before spend, each level of every Live sales magnet row needs a Live pair that needs no signal, or the round refuses with the gap and fix.

| Id | Must hold | Check | Evidence |
|---|---|---|---|
| F7.1, F7.3 | A gap is refused before any paid call, with exact text | test_pick, test_pairs | `pairs preflight: REFUSED`, the `Fix:` line, exit 2 |
| F7.2 | The live config has no gaps | `outreach_copy check`; stage picks | full coverage line; no preflight line |

#### F8 · Pair selection
- Code, never a model, picks one pair per sales pick: Live pairs for the level; signal met, placeholders fillable, magnet never sent; even split across hooks, then magnets; colleagues differ when possible; deterministic.
- No fit means the head row's Fallback chain, inside the planner walk (`magnet_fit`). Share % still sets how many go to sales.

| Id | Must hold | Check | Evidence |
|---|---|---|---|
| F8.1, F8.2 | Fit rules (45 fits 30-69; 29 and 70 don't); even, deterministic split | `test_pairs` | checks printed, `exit=0` |
| F8.3 | Real batches split evenly | `email1_tables.py --batch <B>` | pair table by level |
| F8.4 | Same magnet never twice | pairs, sales_dispatch, sales_chain tests | `push:magnet_already_sent` |
| F8.5 | No fit means Fallback | planner fixture, two cases | landed rows, `fill:fell_back` |
| F8.6 | Lane volumes unchanged | test_planner, test_channels | only the pinned FAIL label |

#### F9 · Listing signal (TEST hook H91)
- The hook line names the listing and its age, never rent or a price cut; L1 and L2 get no day counts.
- Research uses the union of the Live listing hooks' `listing_days` (30/70 when none). Agent rules hold no window. The pre-approval auto-reject uses the hook's window, not a fixed 70.

| Id | Must hold | Check | Evidence |
|---|---|---|---|
| F9.2, F9.3 | H91 emails name a listing in range; L1 and L2 carry no day counts | `email1_tables.py` plus facts | `Email 1 rules: 0 hits`; 3-row excerpt |
| F9.4, F9.5 | Research follows the sheet; no hard-coded window | `test_listings`; grep agent files | pass line; no grep output |
| F9.6 | Auto-reject follows the pair | `test_round_report.py` | pass line |

#### F10 · Hiring signal (TEST hook H92, stage 3)
- `python3 -m tools.research hiring --cohort ... --cap-usd X [--apply]`, once per round, only when a Live hook has signal hiring. LinkedIn by company page plus Indeed by exact employer name, on treg PAYG, dry by default, price first, stops at the cap.
- Empty never means "not hiring"; a known-hiring canary runs each time; the posted date never appears in copy.

| Id | Must hold | Check | Evidence |
|---|---|---|---|
| F10.1 | Dry run shows the price, spends nothing | dry run; treg balance | `estimate $x, cap $0.05`; balance unchanged |
| F10.2, F10.3 | At most $0.05 per batch; both sources and canary ran | run report `cost`; output | `canary indeed ok, linkedin ok` |
| F10.5 | No Live hiring hook costs $0 | stage 1-2 config | `hiring: off` |
| F10.7 | No date or "still open" in hiring emails | grep each H92 email | 0 matches |

### D · Writing and approval

#### F11 · Writer and verifier as subscription agents
- The writer writes only the hook line, seeing the email as it will arrive (subject, greeting, `{{hook}}` slot before the fixed magnet line, sign-off). A fresh verifier reads it as the recipient: pass, fix the hook line, or hold. Code re-checks.
- Where a hook line says how we found them, it uses the plain provenance style Luka prefers ("I was googling...", "chatgpt...", 10-25), per the human-copy rule the writer reads; discovery verbs stay banned.
- No API models in prospecting, and no new API usage anywhere without Luka (the finder's existing OpenRouter calls stay).
- `email1 prepare --batch B` is required; the chunk number is renamed `prompt_n`.

| Id | Must hold | Check | Evidence |
|---|---|---|---|
| F11.1 | No model API call, no new API usage | git grep of new modules; LOOPDIFF grep | no output |
| F11.3 | Magnet line word for word; subject from the hook | state-vs-verified script; `email1_tables.py` | `bad 0`; 0 rule hits |
| F11.4 | Hard rules: no "ai", no em or en dash, at most 25 words and 2 sentences, no `?` or ask, short firm name, no invented number, signal named | `email1_tables.py`; check 7 | 0 hits; check 7 = 0 |
| F11.5 | Writer and verifier are different agents | run log ids (Claude Code); round-state waves and commit times (Cursor) | distinct agents; every rendered person `verified` |
| F11.10 | The batch label reaches send_vars | tests; verified `batch`; PERSON | both equal `<B>` |

#### F12 · Both batch systems run the same chain
- Claude Code v5: `email1-write` then a fresh `email1-verify`, parallel to the hooks pipeline; `openers` removed. Cursor: job kinds `email1` and `verify1` on `batch-email1-writer` and `batch-email1-verifier` (`grok-4.7[fast=false]`). Same verified file, render and report.

| Id | Must hold | Check | Evidence |
|---|---|---|---|
| F12.1, F12.2 | Both paths pass; no openers | suites; grep; `model:` lines | pass lines, `0`, two model lines |
| F12.3 | Same artifact shape | key-set compare, stage 2 and 3 | `True [] True True` |

#### F13 · Attio approval of the whole email 1
- Render writes `review_email` (header, Subject, body), `send_vars` (hidden ids plus 4 texts, no expiry) and `hook_status = draft`.
- Luka's approved text goes out as written; code only splits the Subject. Nothing expires. A re-render keeps his edits (`review:luka_edit_kept`, a flag).
- Emails use the short firm name; a leftover `{{` stops the person. The review report is always written (`partial: true` after a crash).
- **`set-magnet`** (ruled 2026-10-26): when Luka says he swapped a magnet line, `sales_campaigns set-magnet --person <RID> --magnet <id> [--apply]` moves the stored ids, emails 2-3 and Pair line, never his Subject, body or approval. After dispatch it also moves the enrollment ids and thread cache.

| Id | Must hold | Check | Evidence |
|---|---|---|---|
| F13.1 | Fields have the right shape | PERSON per pair | `hook_status: draft`; the 9 send_vars keys (§5); header then `Subject:` |
| F13.2 | Every verified person rendered | `report newest --kind review --print review.renders` | count equals verified; `partial: false` |
| F13.4 | His edit goes out as written | READBACK after dispatch | a `luka_edit: yes` line, all equal |
| F13.5 | The only refusal is structural | sales_send, sales_dispatch tests | `push:per_lead_invalid` only on a broken Subject |
| F13.8 | Re-render keeps his edits | test_review | pass; `luka_edit_kept` list |
| F13.12 | set-magnet moves the lead everywhere | selftest; live in stage 1 (before dispatch) and 2a (after) | new ids, emails 2-3, Pair line; READBACK equal |

#### F23 · One approval, one dispatch per batch (same as today)
- Ruled 2026-10-26: "all dispatch is done by approving. same as it is now."
- `approve_drafts --apply` flips every fresh draft, sales included; never a stale one (`_batch` must match and the person must be in the review report); refuses archived batches and a missing or partial review report.
- Then the DRY_ONLY gate and one dispatch. One report resolver (`report.newest`, `report.all`), applied only, ordered by `started`. Dispatch keeps `per_lead` and `pushed_by_lane` under the nested `report` key.
- The Cursor gate counts per-lead picks and lists expected holds; anything else fails. Stragglers go by an explicit rerun on his word.

| Id | Must hold | Check | Evidence |
|---|---|---|---|
| F23.1 | One approval flips every fresh draft, nothing stale | `test_approve_drafts.py` | pass line |
| F23.2, F23.3 | One dispatch carries every lane, both systems | dispatch_scope, sales_dispatch, dispatch_sh, round_dispatch | pass; podcast payload byte-identical |
| F23.6 | Live: one dispatch per batch with every lane | `report newest --kind dispatch`; read `per_lead`, `pushed_by_lane` | one applied report holding both |
| F23.7 | One way to find a report | `test_report` | pass (`-10` newer than `-9`, dry never counts) |
| F23.11 | Missing or partial review report stops the batch loudly | review, approve_drafts, dispatch_sh, round_dispatch tests | `REFUSED: <B> has per-lead drafts but no matching review report` |

### E · Sending

#### F14 · Four per-level Smartlead campaigns and their planner rows
- `sales/Leasing/L4/C-suite/11-250/magnet`, `.../L3/Head/...`, `.../L2/Manager/...`, `.../L1/Agent/...`. Day 0 `{{subject_1}}`/`{{email_1}}`, day 3 `{{email_2}}` in thread, day 8 `{{email_3}}`. Plain text, tracking off, opt-out and footer as today. Created DRAFTED; never edited when copy changes.
- **The loop activates** (2026-10-26), only via `sales_campaigns activate`: the 4 names only, READBACK all equal, and proof of Luka's first approved magnet dispatch (an applied non-`e2e-` report with a `per_lead` send). Skips 0-lead campaigns; re-runnable.
- Legacy campaigns 4086413, 4091651, 4091654, 4091659 stay paused with their leads (F14.8).
- Planner: 4 rows, Share % copied from the legacy rows. One D8 step flips them Live and archives the 5 legacy rows.

| Id | Must hold | Check | Evidence |
|---|---|---|---|
| F14.1 | The 4 campaigns are right | `sales_campaigns inspect --env prod` | 4 lines: DRAFTED, delays `[3, 5, 0]`, the variables, senders 138; ACTIVE after 2a |
| F14.3 | Legacy untouched (except an F14.8 resume) | inspect diff against baseline | empty diff; 721 still paused |
| F14.4 | Code can start only the 4, only after READBACK and approval | selftest; live negative on id 999999999 only | `selftest: all checks passed`; `REFUSED: ... not found` |
| F14.6 | Sequence threads one step at a time | dev twin to a `+e2e-d1-` seed, InboxKit | 3 messages in one thread |
| F14.7 | Planner rows set (D8) | `sales_campaigns rows`; dry plan | 9 row lines; 0 `fill:held_planning` on sales |
| F14.8 | Paused old leads' replies still reach us, and ours reach them | Step 0 probe | `PROBE-0.md` line 4 verdict |

- **F14.8 probe:** `dev-e2e/` campaigns with Google and Microsoft senders. Leg A copies today's state (campaign and lead paused), Leg B pauses only the lead, plus a control and an outbound leg. Proof is the S3 webhook marker (15 minutes Google, 75 Microsoft). PASS changes nothing. If only the campaign pause fails, resume the 4 legacy campaigns with leads still paused and dispatch nothing until the `push:campaign_retired` fence merges. Any other failure: BLOCKED for Luka.

#### F15 · Dispatch: the per-lead path
- Triggered as today, one batch at a time, every lane together. Sends exactly 4 lead variables: the approved `review_email` split into subject and body, plus `email_2`, `email_3`.
- Writes the ids on the enrollment. Never the same magnet twice, never stale; late approvals go; a held colleague never blocks. `--batch B` required.
- **Retired campaigns fenced:** a push into the 5 legacy sales campaigns is held `push:campaign_retired`.
- **Per-push read-back** (ruled 2026-10-26): right after each push, re-read the lead's 4 fields against the approved text; one retry, then fail closed. A mismatch pauses that one lead (`push:readback_paused`) and the batch goes on. A failed pause prints `!!!` and stops further sales pushes. **No send-window rule.**
- **Repair:** `sales_campaigns unpush [--fix [--resume]] [--active-ok]`, on Luka's word for real prospects (D18).

| Id | Must hold | Check | Evidence |
|---|---|---|---|
| F15.1 | Every sales pick routes to the new campaigns, same run as other lanes | `DRY_ONLY=1 dispatch.sh` after approve_drafts | `PER-LEAD n would push · rejected r · invalid 0 · magnet repeat 0 · stale 0 · campaign_retired 0`; legacy 0 |
| F15.2 | Smartlead holds exactly the approved text | READBACK `<B>` | every lead `keys 4 · subject equal · email_1/2/3 equal · _keys none`; `paused: 0`; "not in" counts 0 |
| F15.3 | Enrollment carries the ids | ENROLL | ids equal PERSON's |
| F15.4 | Step 1 goes out after activation | HISTORY after the WAITING stop | a `SENT` row |
| F15.6 | Dispatch only after Luka said so | his quote (or round state) against `started` and enrollment times | approval earlier |
| F15.10 | READBACK gates activation | the activate turn | READBACK and activate output together |
| F15.11 | A mismatch pauses only that lead | tests; dev `render-test --force-mismatch`; live summary | dev `PER-LEAD paused 1`, no SENT, then `fixed · resumed`; live `paused 0` |
| F15.12 | Retired campaigns get no push | `test_sales_dispatch` | pass; live `campaign_retired 0` |
| F15.15 | READBACK never reads an empty batch as equal | selftest | pass; dev `unpushed (Never sent): 1 · paused: 0 · all equal` |

### F · Replies and delivery

#### F16 · Reply agent: magnet-aware replies
- Finds the pair (enrollment ids, then send_vars) and loads the YAML from S3 (5-minute cache, no redeploy). The prompt gets the Reply context, Reply notes, named assets with links, level and dates.
- **Clean magnet yes:** "on it" about 3 minutes later with a call offer. The only link is the sales calendar in the code-built times block.
- **Call times follow the Reply context** (ruled 2026-10-26): the model returns `times_from`; code holds no timing rule and offers times from that day only. Missing or past means a draft.
- **Drafts:** yes plus question, hook reactions, doubt, an unflagged yes, a time before `times_from`, a repeat yes (dates unchanged), any leftover asset token. L1 and L2 yeses get "on it". A missed yes registers on `replay`.
- **The parent card names the pair** (ruled 2026-10-26): `Hook: <id> · <name>` and `Magnet: <id> · <name>`, sheet names. Leads without ids: as today.
- Referrals keep the magnet. Kill switch `MAGNET_REPLY=off`; the `[MAGNET LINK]` refusal and "no ref: draft only" stay on.

| Id | Must hold | Check | Evidence |
|---|---|---|---|
| F16.1 | New export picked up without redeploy | invoke `{"kind":"outreach_copy"}`; LAMBDA | new version; LastModified unchanged |
| F16.2 | Every dispatched lead resolves | `reply_agent magnet-check --campaign <4 ids>` | `0 missing · 0 unknown magnet` |
| F16.3, F16.4 | A yes to magnet 90 or 91 auto-sends "on it" on time, with Reply-context times | HISTORY, THREAD, SLACK, receipt log (dev, then prod canary) | SENT at `max(REPLY + 180 s, receipt + 30 s)` within 60 s; `times_from` = deliver_by, first offered not earlier; only the calendar link; `auto_sends: 1` |
| F16.5 | Questions and hook reactions become drafts | THREAD and SLACK per dev reply | draft-card line each |
| F16.7 | Failures fail safe | `test_magnet_reply`; LAMBDA | pass; `magnet: on` |
| F16.12 | No timing rule in code | tests; grep; PROBE-0 line 5 | pass; empty grep; dated link opens on that date |
| F16.16 | Parent card has Hook and Magnet sections | tests (no-id leads byte-identical); SLACK first line live | e.g. `Hook: H90 · TEST · Direct`, `Magnet: 91 · TEST · Custom after-hours check`, matching ENROLL |
| F16.18 | A repeat yes never gets a second "on it" | tests; a live second yes | `auto_sends: 1`; dates unchanged; a draft |

#### F17 · "Magnet needed" list in Attio
- Every magnet yes adds the person (8 attributes, stages Needed and Draft in Slack); delivery or cancel removes them. Deletes only via `magnet_list.remove`, plus two fenced sites (`canary-clean`, `reject_drafts --unqueue`).

| Id | Must hold | Check | Evidence |
|---|---|---|---|
| F17.2 | A canary yes adds an entry within a minute | `magnet_list show` | 8 values, `deliver_by` = yes + 5 |
| F17.4 | Delivery or cancel removes it | show before and after | person gone |
| F17.5 | Deletes are fenced | selftests; LOOPDIFF grep | only the 3 named sites added |

#### F18 · Chase magnet track
- No nudges while a magnet is owed. On `draft_due` (last workday on or before yes + 3) the chase drafts the delivery email in the thread with `[MAGNET LINK]`, dates inside the card; it supersedes an older open draft and answers its question.
- Send is refused while the placeholder is left (`delivery_refusal`, its own check, on even with the switch off, so the draft stays in the morning digest). Edit plus Send = delivered; nudges 2/5/10/20 from delivery. `deliver_by` = yes + 5.

| Id | Must hold | Check | Evidence |
|---|---|---|---|
| F18.2 | No nudges while open | dry `chase --as-of <yes + 1 workday>` | `Waiting on the magnet` |
| F18.3 | Draft lands on the due date | dev `chase --apply --as-of`; prod canary 2 via `magnet-draft` | SLACK card with `[MAGNET LINK]`; THREAD `drafted` |
| F18.4 | Send refused with the placeholder | send invoke, dev and canary 2 | `magnet_link_missing`; no new SENT |
| F18.6 | Edit plus Send delivers and re-anchors | link replaced, Send | `sent`; THREAD `via send`; entry gone |
| F18.9 | Existing chase plans unchanged | dry chase on base vs live | empty diff (or canary lines) |

#### F19 · No new Slack messages
- No new channels, DMs, digests, alerts or top-level posts, and no extra in-thread lines. Only the thread's existing kinds (draft card, scheduled notice, refusal warning). The one changed message is the parent card (F16.16). `reply_agent thread` reads it back.

| Id | Must hold | Check | Evidence |
|---|---|---|---|
| F19.1 | No new post sites, channels or DMs | LOOPDIFF grep | no output (or existing `thread_ts` only) |
| F19.2 | Every canary message sits in its thread | SLACK per canary; top-level listing | only parent cards; other prod posts listed, not counted |

### G · Safety, deploy, test aids, evidence

#### F20 · Other lanes unchanged
- Podcast, advice, content and LinkedIn keep today's copy, code, payloads and dispatch. The 721 old leads stay paused; the 11 mid-sequence people keep running.

| Id | Must hold | Check | Evidence |
|---|---|---|---|
| F20.1 | Non-sales payloads byte-identical | review, sales_chain, sales_dispatch tests | pass (chain check 9) |
| F20.3 | LinkedIn engine green and untouched | `npx vitest run`; LOOPDIFF | 0 failed; no loop diff |
| F20.4 | Non-sales picks dispatch in the same dispatch | report per lane; HISTORY for a podcast lead | counts equal allocation; a SENT row |

#### F21 · Deploy and kill switches
- Both Lambdas (one zip) deploy only via `deploy-clean.sh <pushed sha> prod|dev` from a fresh worktree. Prod: sha on origin/main, both dev functions on the same shipped tree, call-prep present; `--rollback` takes only `<prod-0 sha>`.
- Saves both prod zips first, private zip, stamps `GTM_COMMIT`, checks both functions' commit and code hash after. deploy.sh refuses outside deploy-clean.
- Switches survive deploys (off to on needs `--switch-on`). Soft rollback `MAGNET_REPLY=off`; hard rollback supersedes open delivery drafts, then deploys prod-0 with autosend off.

| Id | Must hold | Check | Evidence |
|---|---|---|---|
| F21.3 | Prod runs the pushed commit on both, call-prep kept | LAMBDA both | same `commit` as dev, on origin/main; hash equals zip; `magnet: on`; `call_prep: on` |
| F21.5 | All green, no new failures | `tools.test_all`, `test_sales_chain` | `ALL GREEN: ... 0 new failed ...`; `9 checks passed` |
| F21.7 | Prod refuses unmerged or dev-unrun code | three dry deploys | `not on origin/main`; `has not run in dev`; then `ok` |
| F21.9 | Hard rollback rehearsed in dev | dev run of the order, then restore | drafts superseded; dev on prod-0 with `autosend: off`, `magnet: off`; restored |
| F21.10 | An off switch stays off | dev deploys | `kept: live value`; refusal without `--switch-on` |

#### F22 · Test aids
- **Canaries:** permanent test people under `Nairon E2E Canary`, own inboxes, frozen values that pass the real gates, a new person per stage; never picked, never in the north star, cleaned off lists. **Canary command** pushes exactly one, only after Luka's approved magnet dispatch, using a donor's verified email of the same pair. **Dev seeds are never Attio people.**
- **Free seed check** only. **Test-day P** on the month tab, restored at go-live.
- **Pair exerciser** `exercise-plan --stage s1|s3`: one canary per Live pair with synthetic facts and a pinned pair (honoured only for canaries under `e2e-` labels), through the real writer, verifier, render, a seed thread and a reply.

| Id | Must hold | Check | Evidence |
|---|---|---|---|
| F22.1 | Canaries fenced and pass the real gates | Attio query; test_preflight | frozen values; pass line |
| F22.6 | Test-day P set and restored | P-CELLS around each change; `P-changes.md` | at go-live every cell back to its old value |
| F22.7 | The canary command pushes one, after approval | selftest; live per canary | `PER-LEAD 1 would push · 0 other` |
| F22.10 | Every Live pair exercised | `email1_tables.py --batch e2e-s1-x` (and s3) | 1 verified row, a thread and a yes per pair; a gap blocks go-live unless Luka accepts |
| F22.11 | Canaries never inflate the north star | tests; digest line before and after | same count |
| F22.13 | Dev sends never reach the prod reply agent | selftest; prod log since stage 1 | 0 `+e2e-` lines |

#### F26 · Loop evidence, Luka gates and the digest
- Evidence in the conversation; read-only verifier re-checks (no `--apply`, deploy, Send or door); a fixed VERIFY return; each one-way guard mutation-checked; `digest.sh` read-only, tagging criteria repeatable or recorded, with a deploy-drift line; one /goal per rollout step.

| Id | Must hold | Check | Evidence |
|---|---|---|---|
| F26.1 | Digest read-only and complete | grep for `--apply` etc.; run it | `0`; drift PASS; `PASS n · FAIL 0 · GATED g · WAITING w · RECORDED r` |
| F26.4 | Each guard fails its test when switched off | scratch worktree, one-line edit, test | failing case, non-zero; then clean pass |
| F26.5 | Every flipped box has the VERIFY block | the pasted block | `VERIFY F#.n · verifier <label> (not worker W<k>) · at <UTC>` |

---

## 5. Canonical contracts (summary; `spec/engineering-spec.md` §2 is the source)

| Contract | Spec § | What to know | prd-full delta |
|---|---|---|---|
| Names, frame, placeholders, signals | §2.1 | Frame `Hi {{first_name}},` / hook + magnet in one paragraph / `Best,` / `Luka`, no opt-out line | A13 |
| Sheet columns | §2.2 | 4 tabs, SALES rows only, headers matched by name. Hooks gain **signal**, Follow-up assets gain **link** (both appended). Magnets: copy, email 2, email 3, reply context, levels, criteria. A section row may repeat (the TEST block) | A21, A125 |
| YAML | §2.3 | Stdlib grammar; version `oc-<10 hex>` over content; fingerprint over read cells only; `config:tampered`; magnets gain derived `assets` | A21, A30 |
| Loader API | §2.4 | `load()`; `hook(id)`, `magnet(id)` any status; `coverage()`; frozen `parse_criteria` shape | A22 |
| Facts | §2.5 | Hiring facts new; `hiring_category` needs no source URL; taken as one set | A20 |
| Fit, assign; plan picks | §2.6, §2.7 | Fit rules, even split, tie-break; `tried_magnets` skips `Never sent` | A23 |
| Writer and verifier I/O | §2.8 | Writer `{"prompt_n", "people":[{record_id, hook_line, facts_used, hold}]}`; verifier adds `stage`, `verdict`, `reasons`; verified file top-level `batch` = the label. The spec's chunk key `batch` is renamed `prompt_n` | A78, A106 |
| review_email | §2.9 | Header, blank, `Subject:`, blank, body; parser returns None without Subject or body | A26, A45 |
| Attio | §2.10 | send_vars keys exactly `_batch, _campaign, _config_version, _hook_id, _magnet_id, email_1, email_2, email_3, subject_1`; enrollment gains `hook_id`, `magnet_id`, `config_version`; list `magnet_needed` | A101, A105 |
| Smartlead | §2.11 | Custom variables exactly `subject_1, email_1, email_2, email_3`; HTML only in `lead_body`. Activation is the loop's via `activate`, not "Luka in the UI" | A95, A99, A111 |
| Reason codes | §2.12 | Plus `review:luka_edit_kept`, `review:campaign_mismatch`, `push:per_lead_stale`, `push:campaign_retired`, `push:readback_paused`, `email1:bad_input` | A15, A68, A79 |
| Reply thread state | §2.13 | `magnet_ref`, `magnet` record; plus `times_from` | A77, A113 |

**READBACK:** lists a batch's sales leads from the systems (send_vars `_batch` = B in a magnet campaign), joins enrollments and Smartlead leads, and cross-checks every applied dispatch report. Fields compare byte for byte with `html_field` of the approved text. "All equal" needs at least one lead line, every line equal, and `paused`, `enrolled, not in Smartlead` and `in Smartlead, not in any report` all 0. `Never sent` rows are skipped.

---

## 6. Rollout

One /goal per step; each ends with the digest, BLOCKED or WAITING.

| Step | Entry | Work | Exit (key criteria) |
|---|---|---|---|
| **Step 0 · Base** | Rulings in | The as-is commits, `pre-loop-prod`, rollback zips, cursor-oct23a archived, live worktree, BASE-0 pin, banner lines; PROBE-0 by hand (per-lead sequence, InboxKit threading, treg under $0.01, the F14.8 probe, the dated calendar link) | F1.1 to F1.4, F1.9 to F1.11, F3.8, F25.1, the pin, `PROBE-0.md` with 5 lines. No dispatch before F24 and the fence |
| **Step 1 · Build and integrate** | Step 0 exit | Up to 6 workers build against spec §2 and prd-full, merged in spec §4 order. Coordinator setup: schema and list (add-only), the sheet work and export, planner rows (not Live), 4 campaigns DRAFTED, legacy baseline, dev deploy and smoke, dev campaigns, cursor-oct23a closed | F21.5 green on sha C; F2.1 to F2.5, F2.7; F3.3, F5.1, F7.2; F14.1, F14.4, F14.6, F14.8; F1.5, F1.6, F1.8b; F15.9, F15.11 to F15.15; F21.8 to F21.13; F23, F24 tests; F26.1, F26.4 |
| **Stage 1 · Dev, Claude Code, 1 batch of 10, nothing sent** | Step 1 exit; dev on C; test P; one BLOCKED stop for D8, the launch line and stopping the old agent | Batch to Attio drafts; seed threads; the exerciser; `set-magnet` part 1; dev replies (yes per magnet, one L1 or L2; a question; `Who are you?` on H90; `That's not our listing.` on H91; a second yes); chase with `--as-of` | F8.3, F9.2, F11.2 to F11.10, F13.1 to F13.3, F13.12, F16.3 to F16.5, F16.12, F16.14, F16.16, F16.18, F18.3 to F18.7, F22.10, F22.13; Luka's quality read; batch and `e2e-s1-x` closed |
| **Stage 2a · Prod, Claude Code, 10 accounts** | Stage 1 exit; prod deploy of the dev sha; F16.1, F16.9; launch line; test P | Real round. Luka's one verdict (edits at least one email 1). approve_drafts, gate, dispatch with read-back, writeback; campaigns still DRAFTED, other lanes send. READBACK. Canaries for empty levels and uncovered magnets, plus the swap canary. The loop activates. WAITING for the window | F6.2 to F6.4, F6.8, F13.4, F13.12, F15.1 to F15.3, F15.6, F15.7, F15.10, F15.11, F20.4, F22.1, F22.7, F23.6, F14.1 ACTIVE |
| **Stage 2b · Prod canary leg** | 2a exit; window reached | Step 1 HISTORY; seed placement; canary yeses (one twice); canary 2 delivery draft, refused Send, Edit plus Send; one canary kept for its day-3 draft; canary-clean | F15.4, F16.2 to F16.4, F16.14, F16.16, F16.18, F17.2 to F17.4, F18.2 to F18.4, F18.6, F18.12, F19.2, F22.2 to F22.5, F22.11 |
| **Swap before stage 3** | 2b exit | H90 -> H93 and H91 -> H92 (H90 and H91 to Idea, H93 and H92 Live, one write; two out, two in; never more than 2 and 2 Live); compare; export; `exercise-plan --stage s3` (H93x90, H93x91, H92x90, H92x91); archive `e2e-s3-x` | F2.6, F2.7, F5.1, F14.5, F16.1, F22.10 (s3) |
| **Stage 3 · Prod, Grok, 10 accounts** | Stage 2 dispatched; swap exercised; TREG secrets in Cursor; launch line to Grok, quoted | One Cursor agent, `--batches 1 --accounts 10`, to WAITING FOR APPROVAL (hiring runs). Coordinator posts rule hits. Luka's relayed approval dispatches every lane. Writeback, READBACK | F5.4, F8.8, F10.1 to F10.3, F10.6, F10.7, F11.4, F11.5, F12.2, F12.3, F15.2, F15.6, F15.11, F16.2, F23.6; `System: Cursor round v3`; pairs only `H93x90`, `H93x91`, `H92x90`, `H92x91` (2 hooks, 2 magnets Live); every pair exercised or accepted |
| **Go-live (HOLD stays)** | All stages passed; Luka's final approval in chat | `check --s3` and dry export pasted; F2.7 compare; 8 banners reworded (none removed); status line; decisions entry; test P restored. Nobody tells Grok rounds are back | The done statements (§7) |

**If Luka rejects every sales email in 2a:** other lanes still dispatch, F15.2 to F15.4 are proven on the canaries, and F13.4 waits for stage 3.

---

## 7. Phase-1 done statements

1. F5.1 FRESH with S3 dev and prod matching at go-live.
2. F21.5 all green, 0 new failed, plus the chain test.
3. F14.1 and F14.3: the 4 campaigns ACTIVE (loop-activated after READBACK); legacy as recorded.
4. F15.2 READBACK all equal for stage 2, with at least one `luka_edit: yes` line across stages 2 and 3.
5. F21.3 and F16.2: both prod Lambdas on one origin/main sha that runs in dev; 0 missing.
6. F18.6 in dev: delivered via Send, with `auto_sends 1` from F16.3.
7. F15.2 for the stage-3 round, with `System: Cursor round v3`.
8. Banners up and reworded: F25.3 prints 8 lines ending `3`; status.md reads `Phase 1 live <date>`; full coverage at go-live.
9. F16.16: the parent card's Hook and Magnet sections on the prod canaries and dev seeds, unchanged for leads without ids.

---

## 8. One-way doors and who decides

The loop may on its own: everything marked Loop, dev deploys, merge and push after each verified item, and test-day P. Every other door needs the decider's line quoted in the same turn as the command.

| # | Door | Decider |
|---|---|---|
| D1 to D6 | As-is commits; sheet structure, TEST rows, flips, exports, swap; Attio fields and list (add-only); canaries; 4 campaigns DRAFTED | Loop (Luka's rows never edited) |
| D7 | Activate the 4 campaigns | Loop, only via `activate`, after READBACK and Luka's first approved dispatch |
| D8 | Planner rows Live, legacy rows Archived | Luka |
| D9 | Run a test round despite the HOLD | Luka's launch line |
| D10 | Any dispatch to real prospects; a straggler rerun | Luka, per round; a rerun needs its own word |
| D11 | Archive and clear a round | Loop for stage 1 and exerciser; else "scrap round <L>" |
| D12 | Paid spend | Covered by the launch line; hiring shows its price first |
| D13 | Prod deploy of both Lambdas | Loop, after dev passes, zips saved |
| D14 | Unsubscribe leads or edit a live campaign | Luka (except the F14.8 legacy resume and the read-back pause) |
| D15 | Prod list deletes beyond the fenced sites | Loop for canaries and retired batches; else Luka |
| D16, D17 | Remove the HOLD; real P totals | Luka, phase 2 |
| D18 | `unpush`, `--fix`, `--resume` of real prospects | Luka; loop for canaries and dev |

**Rollback map:** replies per F21 (soft switch, or hard rollback to prod-0); sales = pause the 4 campaigns and set rows to Planning (Luka), `unpush` unsent leads; config = re-export.

---

## 9. Risks and mitigations

| Risk | Mitigation |
|---|---|
| Replies to paused legacy campaigns are lost | F14.8 probe; campaign-only resume; `push:campaign_retired` fence |
| Smartlead holds text other than what Luka approved | Per-push read-back pauses that lead before it sends (F15.11); READBACK before activation |
| A crashed render sends stale drafts or closes a batch silently | `push:per_lead_stale`; review report always written; missing or partial report refused loudly (F23.11) |
| Wrong or early campaign start | `activate` takes 4 names only and needs his approved dispatch |
| cursor-oct23a sends old copy | Archive refusal in 4 places; drafts cleared; unqueued; old agent stopped |
| A deploy ships untested code, or there is no way back | deploy-clean only (on main, run in dev, hash check); `pre-loop-prod`, saved zips, rehearsed rollback |
| Dev tests leak into prod | Seeds are never Attio people (F22.13) |
| Reply agent auto-sends something wrong | Tokens guarded; repeat yes is a draft; `times_from` from the sheet; doubt means draft |
| A delivery draft goes out without the link | `delivery_refusal` on every send path, even with the switch off |
| Luka's sheet rows get damaged | TEST rows only; keyed compare after every write |
| Hiring overspend or empty-result errors | PAYG, price first, cap, canary |
| Test content runs at volume after go-live | The HOLD stays until phase 2; only ~10-account rounds Luka launches |

---

## 10. Non-goals

- Phase 2 content: final hooks, magnets (which 3 go Live, about 6 pairs Luka judges), matrix, copy, next steps per persona.
- Other lanes (podcast, advice, content, LinkedIn), researched hooks, Jev; the firm-level reply rule (deferred).
- Auto-scoring, dashboards, Smartlead analytics; making magnets; automated delivery detection.
- The 721 paused old leads; lane volumes (still Share % and P); opt-out and postal address (as today).
- Re-touch after 90 days, paid placement tests, a code-enforced HOLD, a send-window rule, Hive-side work.

---

## 11. Open items

**O1 · Newest ruling block, after prd-full revision 5** (last block of the rulings file; later entries win). Applied 2026-10-26 in this file and in prd-full (A129).
- **Q5 settled:** subject lines never use the listing name (rule 11). It was already prd-full's default.
- **Q8 settled:** the dev test batch is 10 accounts plus the pair exerciser. It was already prd-full's default.
- **Rotation:** "test some other, more compatible combinations". H93 `TEST · Who I am` (signal none, L4 to L1, Subject `leasing calls`) is created as Idea with the other TEST rows. In the swap before stage 3, H90 -> H93 and H91 -> H92 (two out, two in). Stage 3 runs H93x90, H93x91, H92x90, H92x91; the s3 exerciser runs those four. Never more than 2 and 2 Live; H93 keeps coverage on all 4 levels.
- **Q13 settled by Luka's 10-26 ruling** (prd-full §7): dedicated TEST rows, never more than 2 test hooks and 2 test magnets Live, and the rotation covers the listing signal, the hiring signal, a no-signal direct hook and a who-I-am hook.

**O2 · Luka's lines the loop will stop for:** D8, the launch line and stopping the old agent (one stop at stage 1 entry); launch line and approval per stage; TREG secrets before stage 3; any real-prospect `unpush`; final approval.

**O3 · Needs eyes:** every TEST copy cell and his quality read of stage-1 drafts.

**O4 · Coordinator housekeeping:** patch `spec/engineering-spec.md` from prd-full Appendix A. `spec/done-statements-draft.md` (revision 4's withdrawn pairs `H3x11`, `H1x11`, `H1x24`, `H2x11` and `evidence/sheet-overwrites.md`) is marked SUPERSEDED by `spec/done-statements.md` (revision 5), which uses the TEST pairs, the H93 swap and the F2.7 compare.

**O5 · Watches (never blocking):** steps 2 and 3 on day 3 and 8; the kept canary's day-3 draft; REPLY-to-SENT within 180 to 330 seconds; seed placement.

**O6 · Parked for phase 2:** the Live set and matrix; the HOLD and real P; magnets over 5 days; the firm-level reply rule; re-touch after 90 days.
