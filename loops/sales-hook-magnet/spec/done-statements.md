# Phase-1 done-statements: sales hook x magnet (revision 5)

- **Date:** 2026-10-26. **Replaces:** `spec/done-statements-draft.md` (written against revision 4).
- **Matches:** `spec/prd-full.md` revision 5 and its core `PRD.md`, Luka's rulings in `spec/rulings-2026-10-24-26.md` (later entries win), and the coordinator decision on test content (dedicated TEST rows).
- **Scope:** phase 1 only, the plumbing. 10 statements (DS1 to DS10). Every one of prd-full's 219 criteria (all 162 ids named in PRD.md included) maps to a statement in the coverage map below.

**What changed from the draft**
- Test content is the loop's own TEST rows: hooks H90, H91, H92, H93, magnets 90 and 91, asset 90, all named `TEST · …`. The swap before stage 3 flips H90 -> H93 and H91 -> H92 (Luka's 10-26 rotation ruling). Luka's rows (H1-H8, magnets 1-24, his assets) are never edited. The draft's pairs `H3x11`, `H1x11`, `H1x24`, `H2x11` and `evidence/sheet-overwrites.md` are gone; the keyed compare `sheet_compare.py` (F2.7) replaces them.
- One dispatch per batch after Luka's one approval, all lanes together. No second pass, no send-window rule.
- Each sales push is read back at once; a mismatch pauses only that lead (F15.11). READBACK stays the batch check and the activation gate.
- The loop activates the 4 campaigns itself, only via `activate`, after READBACK all equal and Luka's first approved dispatch.
- The HOLD stays after go-live: the 8 banners gain a `Phase 1 live` line and none is removed.
- The Slack reply alert (the lead thread's parent card) names the hook and magnet with sheet names (F16.16). No other Slack change.
- Dev tests use new `dev-e2e/` campaigns. Stage 2a and stage 2b are separate statements, because a WAITING stop sits between them.

---

## How a statement passes (applies to every statement)

- **Evidence is pasted, never pointed to.** The /goal evaluator can't read files or follow links. A statement holds only in a turn that pastes, for each check, the exact command and its trimmed output. A copy goes to `loops/sales-hook-magnet/evidence/` on main for the record only.
- **The verifier's block is pasted too.** For every criterion a statement flips, a fresh verifier (never the worker that built the code) runs the prd-full Re-check, read-only, and returns the fixed form, pasted word for word (F26.5):
  ```
  VERIFY F#.n · verifier <agent label> (not worker W<k>) · at <UTC time>
  cmd: <exact command>
  exit: <n>
  output:
  <raw trimmed output>
  ```
- **Suites:** 0 new failures against the BASE-0 pin (F21.5).
- **Copy quality is "needs eyes".** Luka judges it in his own words; it is never auto-passed.
- **Valid stops.** BLOCKED (a Luka door: `## BLOCKED: waiting on Luka for D<n>`, the exact line needed, what is done, what runs next). WAITING (a vendor clock: `## WAITING: <system> until <UTC> (<criteria>)`, how the time was computed, the resume set). Every /goal's final turn pastes `bash loops/sales-hook-magnet/digest.sh` in full (F26.2).
- **Doors:** every door that runs has the decider's words quoted in the same turn, timed before the command (F26.3).
- **ENV** = `cd ../gtm-hub-live && git pull --ff-only -q && set -a && . ./.env && set +a`. Never print `.env` or Lambda env values.
- **Shared checks** PERSON, ENROLL, HISTORY, THREAD, SLACK, READBACK, P-CELLS, LAMBDA and LOOPDIFF are the scripts in prd-full ("Shared checks").
- **Placeholders:** `<B>` batch, `<L>` round, `<PD>` plan date, `<T>` today, `<RID>` Attio person, `<CID>` campaign, `<E>` lead email, `<v>` config version `oc-…`, `$B` = `<base sha>` (`git show origin/main:loops/sales-hook-magnet/evidence/BASE-0/base-sha.txt`), `<P0>` = `<prod-0 sha>` (`…/prod-0-sha.txt`), `<C>` = the origin/main sha after the last Step-1 merge, `<bucket>` = `gtm-hub-ingest-$(aws sts get-caller-identity --query Account --output text)`.

## The test set the checks name

Exactly 2 TEST hooks and 2 TEST magnets are Live at any time, and every level has a pair that needs no signal.

| Row | Name | Signal, criteria | Levels | Live |
|---|---|---|---|---|
| H90 | `TEST · Direct` | none | L4-L1 | Step 1 to stage 2 (carries coverage then) |
| H91 | `TEST · Slow listing` | listing, `listing_days: 30-69` | L4-L2 | Step 1 to stage 2 |
| H92 | `TEST · Hiring leasing agents` | hiring, `posted_within_days: 30`, `title_has: leasing agent, leasing consultant` | L4-L2 | stage 3 (Idea until the swap) |
| H93 | `TEST · Who I am` | none; Subject `leasing calls` | L4-L1 | stage 3 (Idea until the swap; carries coverage then) |
| 90 | `TEST · Walkthrough link` | none; the yes needs no work | L4-L1 | Step 1 on |
| 91 | `TEST · Custom after-hours check` | none; the yes promises work, a link within 5 days | L4-L1 | Step 1 on |
| asset 90 | `TEST · Demo walkthrough` | Link `https://naironai.com/demo` | | Step 1 on |

- H93's example hook line, in Luka's voice and without the word "ai": "I run a small property management company for my family's units, and a company that answers leasing calls and books tours for other property managers." Its copy is needs eyes like every TEST cell.
- Stage 1 and 2 pairs: `H90x90`, `H90x91`, `H91x90`, `H91x91`. Stage 3 pairs: `H93x90`, `H93x91`, `H92x90`, `H92x91`.
- The swap before stage 3 flips H90 -> H93 and H91 -> H92 (two hooks out, two in, one write). Never more than 2 hooks and 2 magnets Live; coverage on all 4 levels holds through H93.
- Each TEST magnet's Reply context names `[asset 90]` and says to offer call times from the deliver-by date on. Subjects never name the listing (Q5).
- **Dev campaigns** (all `dev-e2e/`): `probe-paused-g`, `probe-paused-m`, `probe-active-g`, `probe-active-m` (Step 0, F14.8); `sales/magnet` (the dev twin, F14.6 and the stage-1 seed threads); `sales/unpush-check` (never activated, F15.9); `sales/readback-check` (ACTIVE, 24/7, F15.11).
- **Applied (Luka's 10-26 rotation ruling, PRD.md O1, prd-full A129; Q13 settled):** the rotation covers a who-I-am hook. DS3 writes H93 `TEST · Who I am` as Idea (`H93 none` in F2.2); the DS9 swap sets H90 and H91 to Idea and H93 and H92 Live; stage-3 pairs and the s3 exerciser are `H93x90`, `H93x91`, `H92x90`, `H92x91`.

---

## DS1 · The safe base is on origin/main (Step 0)

- **Claim:** prod's uncommitted code and the 10-23 LinkedIn fixes are committed as-is below the base, prod's exact tree and both prod zips are saved, the loop folder and live worktree exist, the suite pin is made, the 8 banners carry the exception line, and PROBE-0 has 5 lines.
- **Depends on:** nothing.
- **Doors:** none (D1 is ruled). BLOCKED only if PROBE-0 line 4's lead-pause or outbound leg fails (D14). WAITING: the PROBE-0 Microsoft leg, up to 75 minutes (F26.6).
- **Check:**
  1. `git fetch -q origin; B=$(git show origin/main:loops/sales-hook-magnet/evidence/BASE-0/base-sha.txt); echo $B; git log origin/main --format='%h %cI %s' -- tools/ingest/call_prep.py | tail -1`
  2. `L=$(git log origin/main -1 --format=%h -- tools/linkedin/convex/send.ts); git log -1 --format='%h %cI %s' $L; git diff $L -- tools/linkedin/convex/{alerts.ts,alerts.test.ts,control.ts,errors.ts,livefix.test.ts,send.ts} tools/linkedin/docs/known-fixes.md | wc -l; git merge-base --is-ancestor $L $B && echo below-base` (shared checkout)
  3. F1.2: (a) the prd-full prod-zip `diff -rq` plus the zip-root diffs; (b) `git diff $B -- <the F1.1 paths>`; (c) `cat loops/sales-hook-magnet/evidence/BASE-0/first-deploy-delta.txt`.
  4. `ls -l $HOME/gtm-hub-rollback/BASE-0/*.zip; aws s3 ls s3://<bucket>/rollback/BASE-0/; git ls-tree -r --name-only origin/main loops/sales-hook-magnet | grep -c '\.zip$'`
  5. `git rev-parse origin/pre-loop-prod; git show origin/main:loops/sales-hook-magnet/evidence/BASE-0/prod-0-sha.txt`, then the F1.2a diff in a temp worktree of that sha.
  6. The F1.4 archive read (`… archived-batches.json … startswith('cursor-oct23a')`).
  7. `git ls-tree --name-only origin/main loops/sales-hook-magnet/; git log -1 --format=%h origin/main -- tools/ingest/runs/2026-10-26-pause-old-sales-campaigns.json`
  8. `git -C ../gtm-hub-live rev-parse --abbrev-ref --symbolic-full-name @{u}; test -L ../gtm-hub-live/.env && echo env-linked`
  9. `git show origin/main:tools/test_known_failures.json`
  10. The F25.1 loop over the 8 banner files (grep `HOLD (Luka, 2026-10-25)` and `Exception: a test round Luka launches himself`).
  11. `git show origin/main:loops/sales-hook-magnet/evidence/PROBE-0.md`, plus for line 4: HISTORY for the 6 probe leads, the 6 `webhook-seen/reply-t%3Awebhook%3A…` listings, and InboxKit `get_email_thread` for the 2 outbound sends.
- **Paste:**
  - the base sha, and the call_prep line carrying that same sha;
  - the LinkedIn commit line, `0`, `below-base`, and the statement that no `convex deploy` ran;
  - F1.2a only the packaging lines (`bench_models.py`, `deploy`, `docs`, `fleet_credentials.csv`); F1.2b empty; F1.2c the list `tools/ingest/{dispatch.py, icp.json, qualify.py, report.py, size_rule.py}`, `tools/observe.py`, `tools/finder/config.json` (plus non-shipped CLAUDE.md files and tests);
  - 2 zips local, 2 in S3, then `0`;
  - two equal prod-0 shas, and packaging-only diff lines;
  - `['cursor-oct23a-b1', 'cursor-oct23a-b2', 'cursor-oct23a-b3', 'cursor-oct23a-b4']`;
  - the loop folder listing and the pause report's commit;
  - `origin/main` and `env-linked`;
  - the pin: `tools.planner.test_channels` 'the row names are the approved copy sections, one to one', the 4 `tools.ingest.test_copy_doc` LinkedIn-count labels, and any other label the full-mode run printed;
  - 8 banner lines, each ending `2`;
  - PROBE-0's 5 lines, each PASS or FAIL: (1) a 3-step per-lead sequence with delay 0; (2) InboxKit reply threading; (3) 3 treg calls under $0.01; (4) the F14.8 verdict; (5) the sales calendar URL with `?month=YYYY-MM&date=YYYY-MM-DD` opens on that date;
  - for line 4: the senders (address and type per campaign), a REPLY row per probe lead, each marker's LastModified within 15 minutes (Google) or 75 minutes (Microsoft) of its REPLY, both outbound messages in their threads, and the verdict. On a campaign-leg FAIL also: the before and after lead counts showing 0 in sequence, the 4 legacy status lines PAUSED to ACTIVE, and the note that nothing dispatches until the `push:campaign_retired` fence merges (DS2).
- **Covers:** F1.1 (commit part), F1.2, F1.3, F1.4, F1.9, F1.10, F1.11, F3.8 (worktree part), F14.8, F16.12 (PROBE-0 line 5), F21.5 (pin), F25.1, F26.6 (Microsoft leg), the chase baseline record.

## DS2 · All phase-1 code is on origin/main sha C, green against the pin, and every guard and invariant is proven (Step 1 build)

- **Claim:** the 6-worker build is merged to main sha C; test_all and the chain test pass with 0 new failures; each one-way guard fails its own test when switched off; no loop diff adds an API call, a Slack post site, a delete site or a change to the reply facts, the hooks pipeline or the LinkedIn engine. This statement is also the fence: nothing dispatches until it holds.
- **Depends on:** DS1 (the base sha and the pin).
- **Doors:** none.
- **Check:**
  1. In a fresh worktree of `<C>`: `python3 -m tools.test_all && python3 -m tools.ingest.test_sales_chain`.
  2. In a worktree of `$B` with `tools/test_all.py` copied in, full mode: `python3 -m tools.test_all`.
  3. F26.4, per guard in the list below: `git worktree add /tmp/mut-<n> origin/main`, a one-line edit that switches the guard off (printed as a diff), the named test, then `git worktree remove --force /tmp/mut-<n>`. Guards: the archive refusal (test_dispatch_scope, test_approve_drafts, test_dispatch_sh); activate's name, READBACK and after-approval guards (sales_campaigns selftest); `delivery_refusal` (test_magnet_reply); `push:per_lead_stale`, `push:campaign_retired`, the per-push read-back pause and its fence (test_sales_dispatch); the missing or partial review report refusal (test_approve_drafts, test_dispatch_sh); set-magnet's refusals (sales_campaigns selftest); the canary one-lead and after-approval rules, the canary-clean fence and the render-test Attio-person refusal (sales_campaigns selftest); `magnet_list.remove`'s slug fence (magnet_list selftest); reject_drafts' ownership guard (test_reject_drafts); the deploy-clean prod gates and the deploy.sh guard (test_deploy_clean, test_deploy_guard).
  4. Greps and loop diffs:
     - F11.1: `git grep -n -i -E 'anthropic|openrouter|api\.openai|complete_json|messages\.create' origin/main -- tools/research/email1*.py tools/research/hiring.py tools/planner/pairs.py tools/ingest/outreach_copy*.py tools/ingest/sales_send.py`, and LOOPDIFF `tools context/process/workflows` piped through the F11.1 `^\+.*(…|OPENROUTER_|ANTHROPIC_)` grep;
     - F16.8 LOOPDIFF `context/reply-agent/`; F17.5 LOOPDIFF `tools/ingest context/process/workflows` through the delete-site grep; F19.1 the same through the post-site grep; F20.2 LOOPDIFF on the 3 hook agents, then on `batch-listings.md`; F20.3 `cd tools/linkedin && npx vitest run` and LOOPDIFF `tools/linkedin/convex`;
     - F9.5 `grep -n -E 'UNDER 70|70\+|30-69|30 to 69' .cursor/agents/batch-listings.md context/process/workflows/batch/batch-to-review-v5.js tools/research/listings.py`; F9.6 `grep -n 'listing over' context/process/batch-runbook.md`;
     - F12.1 `grep -c 'openers prepare' context/process/workflows/batch/batch-to-review-v5.js`; F12.2 `grep -c "'openers', 'prepare'" context/process/workflows/batch-cursor/batch.py; grep -h '^model:' .cursor/agents/batch-email1-*.md`;
     - F16.12 `grep -n -E 'deliver_by.*(days|timedelta)|times_from *= ' tools/ingest/reply_agent.py tools/ingest/cal.py`;
     - F21.1 `bash -n` on the 3 deploy scripts `&& echo syntax-ok && grep -c 'outreach-copy' tools/ingest/deploy/deploy.sh`; F21.6 `grep -c '^## Lead magnets' tools/ingest/docs/fast-reply.md`; F16.19 `grep -n 'replay' tools/ingest/docs/fast-reply.md`; F21.11 `grep -n 'deploy' tools/ingest/CLAUDE.md`;
     - F4.2 the import probe; F4.3 `test -s context/strategy/outreach-copy-contract.md && grep -c -i -E 'never (edit|read).*(yaml|sheet)' context/strategy/outreach-copy-contract.md`;
     - F26.1 `grep -c -E -- '--apply|lambda invoke|deploy-clean' loops/sales-hook-magnet/digest.sh`.
  5. F3.2: `python3 -m tools.ingest.outreach_copy export --fixtures tools/ingest/fixtures/outreach_copy/<bad-ai-fixture> --out /tmp/oc-bad.yaml; echo exit=$?; ls /tmp/oc-bad.yaml`.
  6. F18.9: dry `python3 -m tools.ingest.reply_agent chase --env prod --as-of <T>` in a worktree of `$B` and in `../gtm-hub-live`, then `diff` of the two outputs.
- **Paste:**
  - `ALL GREEN: <N> passed, 0 new failed, <k> known (BASE-0 pin) across <S> suites (report …)`, with k equal to the pin's length, and test_all's per-suite lines, each a pass or KNOWN line (this names every suite the covered criteria cite);
  - `sales chain: 9 checks passed`;
  - from the `$B` worktree: exactly the pinned labels printed as KNOWN, nothing else;
  - per guard: the diff line, the failing case name and a non-zero exit, then the unmodified run passing;
  - no output from the F11.1 greps, no loop diff on `context/reply-agent/`, the 3 hook agents and `tools/linkedin/convex`; on `batch-listings.md` only the window lines, quoted; added delete sites only in `magnet_list.remove`, `sales_campaigns canary-clean` and `reject_drafts --unqueue`; no added post site except lines passing an existing `thread_ts`, each quoted; other sessions' commits listed as "other sessions, not ours" and never counted;
  - `0 failed` from vitest;
  - no F9.5 output; the runbook line naming the hook's `listing_days` max instead of 70;
  - `0`, then `0` and two `model: grok-4.7[fast=false]` lines;
  - an empty F16.12 grep;
  - `syntax-ok` and a count of at least 2; `1`; the fast-reply.md replay line; the CLAUDE.md Deploy and Rollback lines naming deploy-clean.sh;
  - `[]`; a count of at least 2;
  - `0` for the digest grep;
  - an `oc:em_dash` error table (tab, row, column, fix), `exit=1`, and `No such file` (2026-10-28: oc:says_ai is a warning on Live rows now, never this blocker);
  - an empty chase diff (or only canary lines).
- **Covers:** F1.8 (b), F3.2, F3.6 (fake-git), F3.7, F3.9, F3.10, F3.11, F4.2, F4.3, F5.3, F5.4, F5.5, F5.6, F6.1, F6.6 (withdrawn, nothing to prove), F6.7, F6.8 (test), F6.9 (tests), F7.1, F7.3, F8.1, F8.2, F8.4, F8.5, F8.6, F8.7, F8.8 (tests), F9.1 (PLN-2 cases), F9.4, F9.5, F9.6, F10.4, F10.8, F11.1, F11.6, F11.8, F11.9, F11.10 (tests), F12.1, F12.2, F13.5, F13.6, F13.7, F13.8 (tests), F13.9, F13.10, F13.11, F13.12 (selftest), F14.4 (selftest), F15.5, F15.8, F15.9 (selftest), F15.11 (tests), F15.12, F15.13, F15.14 (tests), F15.15 (selftest), F16.6, F16.7 (tests), F16.8, F16.10, F16.11, F16.12 (tests, grep), F16.13, F16.14 (tests), F16.15, F16.16 (tests), F16.17 (tests), F16.18 (tests), F16.19, F17.5, F18.1, F18.5, F18.8, F18.9, F18.10 (test), F18.11, F18.12 (tests), F19.1, F19.3, F19.5, F20.1, F20.2, F20.3, F21.1, F21.5, F21.6, F21.11, F21.12, F21.13 (tests), F22.1 (tests), F22.7 (selftest), F22.8, F22.9, F22.11 (tests), F22.12 (tests), F22.13 (selftest), F23.1, F23.2, F23.3, F23.4, F23.5, F23.7, F23.8, F23.9 (tests), F23.10 (tests), F23.11, F24.1, F24.2, F24.3, F26.1 (grep), F26.4.

## DS3 · The config chain is FRESH on TEST rows only, and Luka's cells are untouched (Step 1 live setup, the sheet)

- **Claim:** the sheet has the Signal and Link columns and the How-it-works rules, the loop's TEST rows are written and flipped Live by the loop, the export is validated and byte-equal in git and both S3 copies, every level has an always-fit pair, and no cell of Luka's changed.
- **Depends on:** DS2 (the config code and `sheet_compare.py` on main), DS1 (the live worktree).
- **Doors:** D2 and D3 are the loop's (ruled 2026-10-26). No Luka stop.
- **Check** (ENV first; sheet id `1wXhVf7yY5whP6cWdYVqyMYGA09vVfwzip6xINK9RON8`):
  1. `~/bin/gsheets get <sheet> "'Hooks'!A1:N1"` and `"'Follow-up assets'!A1:J1"`.
  2. `~/bin/gsheets get <sheet> "'Hooks'!A1:N60"`, printing column A and column N per row.
  3. F2.4: the Status and tick reads (Hooks, Lead magnets, Follow-up assets, Hook x magnet) before the flip, the flip write as crm@ (quoted), the same reads after.
  4. After every sheet write (structure, TEST rows, flip): `python3 loops/sales-hook-magnet/sheet_compare.py evidence/sheet-before evidence/sheet-after`.
  5. Between the flip and the export: `python3 -m tools.ingest.outreach_copy check; echo exit=$?`, then `python3 context/process/workflows/batch-cursor/batch.py check`.
  6. `python3 -m tools.ingest.outreach_copy export; echo exit=$?; git status --porcelain context/strategy/outreach-copy.yaml; aws s3api head-object --bucket <bucket> --key prod/outreach-copy/latest.yaml --query LastModified`
  7. `export --apply`, then `git log -1 --format=%s origin/main -- context/strategy/outreach-copy.yaml; git show origin/main:context/strategy/outreach-copy.yaml | shasum -a 256; for p in dev prod; do aws s3 cp s3://<bucket>/$p/outreach-copy/latest.yaml - | shasum -a 256; done`, then `export --apply` once more.
  8. `python3 -m tools.ingest.outreach_copy check --s3; echo exit=$?`
  9. `env -i PATH="$PATH" HOME="$HOME" python3 -m tools.ingest.outreach_copy show --level L4`
  10. F3.5: the `sed 's/Best,/Best./'` copy, then `check --path /tmp/x.yaml; echo exit=$?`.
  11. F3.6 live: in a scratch worktree one commit behind origin/main, `INGEST_BUCKET=gtm-hub-oc-guard-test-nonexistent python3 -m tools.ingest.outreach_copy export --apply; echo exit=$?`, then the real prod LastModified.
- **Paste:**
  - the Hooks header: the 13 headers of 2026-10-26 ending `Luka call`, then `Signal`; the Follow-up assets header: the 9 ending `Luka call`, then `Link`;
  - `H90 none`, `H91 listing`, `H92 hiring`, `H93 none`, and a blank Signal on every H1-H8 row;
  - the first read with the TEST rows at Idea, the write, and the second read with H90, H91, 90, 91 and asset 90 Live and H92 and H93 Idea;
  - after each write: `Luka's cells changed: 0 · new TEST rows: <n> · new section rows: <k> · new header cells: 2 (Signal, Link) · new matrix cells: <m>`, and the changed-cell list, each cell in a TEST row, a TEST matrix row or column, a new section row or a new header;
  - `outreach copy: STALE …`, `exit=2`, and the Cursor check printing it as bad;
  - the dry export: `live: 2 hooks · 2 magnets` naming only H90, H91, 90 and 91; `coverage: L4 ok · L3 ok · L2 ok · L1 ok`; pair lines `H90x90`, `H90x91`, `H91x90`, `H91x91`; `90 assets: 90` and `91 assets: 90`; no `oc:promise_over_5_days`; `DRY RUN: would write context/strategy/outreach-copy.yaml (new|changed) …`; `exit=0`; an empty git status; LastModified unchanged;
  - the subject `outreach copy export oc-…`, three equal hashes, then `up to date (<v>): nothing written` with `git log -1` unchanged;
  - `outreach copy: FRESH oc-… (exported …)`, `s3 dev: match`, `s3 prod: match`, `exit=0`;
  - the L4 pairs `H90x90`, `H90x91`, `H91x90`, `H91x91`, with no credential error;
  - `ERROR config:tampered …`, `exit=1`;
  - a refusal naming the cause and `git pull --ff-only`, a non-zero exit, and the prod LastModified unchanged.
- **Covers:** F2.1, F2.2, F2.3, F2.4, F2.5, F2.7 (Step 1), F3.1, F3.3, F3.4, F3.5, F3.6 (live), F3.8 (dry export), F4.1, F5.1 (Step 1), F5.2, F7.2 (check).
- **Needs eyes (Luka):** every TEST copy cell (subjects, magnet lines, emails 2-3, Reply context, Reply notes). The plumbing never depends on their wording.

## DS4 · Prod structures and dev legs are in place, and cursor-oct23a is closed (Step 1 live setup, the rest)

- **Claim:** the Attio fields and the Magnet needed list exist, the 4 magnet campaigns exist DRAFTED with the right steps and settings, the 4 planner rows are appended (not Live), the legacy baseline is recorded, the dev campaigns prove threading, unpush and the per-push read-back pause, and nothing from cursor-oct23a can send.
- **Depends on:** DS1 (the F14.8 verdict), DS2.
- **Doors:** D4, D6 and the dev legs are the loop's. The cursor-oct23a unqueue is covered by the 2026-10-26 retirement ruling, quoted in the same turn (D15).
- **Check** (ENV first):
  1. `python3 -m tools.ingest.schema apply` (dry, after the apply); `python3 -m tools.ingest.magnet_list schema`.
  2. `python3 -m tools.ingest.campaign_reconcile --only <the 4 names> --apply`, then `python3 -m tools.ingest.sales_campaigns inspect --env prod`.
  3. `python3 -m tools.ingest.sales_campaigns inspect --env prod --legacy` (F14.2 settings, F20.5 counts), saved as `evidence/INT-1/inspect-before.txt`.
  4. `python3 -m tools.ingest.sales_campaigns rows` (dry read-back after `rows --apply`).
  5. `python3 -m tools.ingest.sales_campaigns activate --env prod --campaign-id 999999999 --apply; echo exit=$?`
  6. `python3 -m tools.ingest.sales_campaigns campaigns --env dev` (dry list after the apply).
  7. F14.6: `sales_campaigns render-test --fixture tools/ingest/fixtures/sales_render.json --to lukaeric+e2e-d1-smoke@naironapp.com --campaign magnet --apply`, then InboxKit `list_email_threads` / `get_email_thread`.
  8. F15.9: `render-test … --campaign unpush-check --no-activate --apply`, `unpush --email <e2e> --env dev --apply`, a re-push, `unpush --fix`, then READBACK on that address.
  9. F15.11 dev leg: `sales_campaigns render-test --fixture tools/ingest/fixtures/sales_render.json --to lukaeric+e2e-d1-rb@naironapp.com --campaign readback-check --force-mismatch --apply`; `sales_campaigns inspect --env dev --lead <that address>` and HISTORY; `sales_campaigns unpush --env dev --lead <that address> --fix --resume --apply`; `inspect --lead` again.
  10. cursor-oct23a: `DRY_ONLY=1 context/process/workflows/batch/dispatch.sh 2026-10-06 cursor-oct23a-b<k>` for k = 1 to 4; `approve_drafts.py 2026-10-06 cursor-oct23a-b1`; `reject_drafts.py 2026-10-06 cursor-oct23a-b1 cursor-oct23a-b2 cursor-oct23a-b3 cursor-oct23a-b4 --apply`; `reject_drafts.py --unqueue 2026-10-06 <the 4>` dry, then `--apply`; the F1.8 round-state read; `pick.py --pool-only --today <T>`.
- **Paste:**
  - `no_changes`; `{'list': 'present', 'created': [] …}`;
  - 4 lines `… · status DRAFTED · delays [3, 5, 0] · subjects [{{subject_1}}, '', ''] · bodies [{{email_1}}, {{email_2}}, {{email_3}}] · senders 138 (diff vs 4086413: 0) · bcc crm@naironai.com · plain_text True · tracking off · window <days> <hours> <tz> …`;
  - signature, unsubscribe and footer fields side by side, equal to 4086413; the legacy lead counts with 0 in sequence;
  - the 4 magnet rows appended and not Live (target_level, niche `Property Management`, required vars, Share % copied, Fallbacks), and the 5 legacy rows unchanged;
  - `REFUSED: campaign 999999999 not found`, non-zero;
  - the dev campaigns `dev-e2e/sales/magnet`, `dev-e2e/sales/unpush-check` (DRAFTED) and `dev-e2e/sales/readback-check` (ACTIVE, 24/7);
  - the dev twin thread: 3 messages in step 1's thread, with timestamps and bodies, no visible `<p>`, `{{` or em dash, spacing matching the dev delays;
  - `removed`, `re-pushed`, `fixed`, then `keys 4 · … all equal` with `unpushed (Never sent): 1 · paused: 0 · all equal`;
  - `PER-LEAD paused 1` with `push:readback_paused`, the lead `status PAUSED`, HISTORY with no SENT row, then `fixed · resumed` and all four fields equal;
  - 4 lines `REFUSED: cursor-oct23a-b<k> is archived (<reason>); nothing read or sent`, exit 2, and the same for approve_drafts;
  - per batch `<B> cleared now <n> (hook_status -> none) | read-back {'none': N}`;
  - per batch before `picks on Campaign queue: Email k of n · LinkedIn k of n (would remove k)`, after `removed <k> · read-back on queue: Email 0 of n · LinkedIn 0 of n`, with the retirement ruling quoted;
  - `{} None`;
  - `held back as in an unsent round: 0`.
- **Covers:** F1.5, F1.6, F1.7, F1.8 (state), F6.5, F14.1 (DRAFTED), F14.2, F14.3 (baseline), F14.4 (live negative), F14.6, F14.7 (rows appended), F15.9 (dev), F15.11 (dev leg), F15.14 (dev), F15.15 (dev), F17.1, F20.5, F24.4 (cursor-oct23a).

## DS5 · Deploys are guarded and rehearsed in dev, then both prod Lambdas run the dev-proven origin/main sha

- **Claim:** (5a, Step 1) both dev functions run C, the never-run code is smoke-tested, the prod gates refuse unmerged and dev-unrun code, a switch stays off, and the hard rollback is rehearsed and undone. (5b, stage 2a entry) both prod functions run one origin/main sha whose shipped tree ran in dev, with call-prep kept and the magnet path on.
- **Depends on:** 5a on DS2. 5b on DS6.
- **Doors:** D13 is the loop's, after dev passes, zips saved first.
- **Check 5a:**
  1. `./tools/ingest/deploy/deploy-clean.sh <C> dev --dry`, then `deploy-clean.sh <C> dev`.
  2. LAMBDA gtm-ingest-dev and LAMBDA gtm-reply-agent-dev.
  3. F21.8: replay one recorded Smartlead webhook fixture to gtm-ingest-dev; from the built zip root, import `ingest.qualify`, `ingest.size_rule` and `observe`, the size band on 5, 40 and 300 staff, and `observe.report` in no-op mode.
  4. F21.7: `deploy-clean.sh <an sm/W* sha> prod --dry; echo exit=$?`; `deploy-clean.sh <an origin/main sha whose shipped tree differs from dev's GTM_COMMIT> prod --dry; echo exit=$?`; `deploy-clean.sh <dev's GTM_COMMIT> prod --dry`.
  5. F21.10: `MAGNET_REPLY=off ./tools/ingest/deploy/deploy-clean.sh <C> dev`, then `deploy-clean.sh <C> dev --dry`, then `MAGNET_REPLY=on deploy-clean.sh <C> dev` without `--switch-on`, LAMBDA, then restore with `--switch-on`.
  6. F21.9 in dev: register a delivery draft; `reply_agent magnet-check --env dev --supersede-delivery-drafts --apply`; `REPLY_AUTOSEND=off ./tools/ingest/deploy/deploy-clean.sh <P0> dev --rollback`; a send invoke; the rolled-back zip's shipped paths diffed against the F1.2a tree; `deploy-clean.sh <C> dev --switch-on`.
  7. `ls $HOME/gtm-hub-rollback/*/; aws s3 ls s3://<bucket>/rollback/ --recursive`
- **Check 5b:**
  1. `python3 -m tools.ingest.reply_agent health --env prod` (before), then `./tools/ingest/deploy/deploy-clean.sh <dev's GTM_COMMIT> prod`.
  2. LAMBDA gtm-ingest, gtm-reply-agent, gtm-ingest-dev, gtm-reply-agent-dev; `unzip -l <saved new zip> | grep -c call_prep.py`; the rollback listing again.
  3. `aws lambda invoke --function-name gtm-reply-agent --cli-binary-format raw-in-base64-out --payload '{"kind":"outreach_copy"}' /dev/stdout` and `python3 -m tools.ingest.outreach_copy show --version-only`.
  4. `python3 -m tools.ingest.reply_agent health --env prod` (after); the digest's deploy-drift line.
- **Paste:**
  - 5a: the dry run's NOT SHIPPING list, the kept switch values and planned steps; both dev functions with `commit` = C; HTTP 200 and the event in the dev log; the bands (5 out, 40 and 300 in), the no-op line, and the F1.2c list next to them; a refusal naming `not on origin/main`, then `has not run in dev`, both non-zero with no AWS write, then `gtm-ingest-dev runs <sha>: ok` and `gtm-reply-agent-dev runs <sha>: ok`; `MAGNET_REPLY off (kept: live value)`, `MAGNET_REPLY is off live: pass --switch-on to turn it on`, `magnet: off`, then restored; `superseded <n> delivery drafts`, gtm-reply-agent-dev with `autosend: off`, `magnet: off` and `commit` = `<P0>`, the post-check passing, the existing `superseded` refusal, packaging-only diff lines, and dev back on C with `magnet: on`; two zips per deploy, timed before it, none in git.
  - 5b: on both prod functions today's LastModified, `commit` equal on both, on origin/main and equal to both dev functions' commit (or a sha with the same shipped tree), `sha` equal on both and equal to the built zip's hash, `magnet: on`, `call_prep: on`; a call_prep count of at least 1; the new rollback zips; `"ok": true` with a version equal to `show`; no new `*_failed` kind against the pre-deploy health run; deploy-drift PASS; and gtm-reply-agent's LastModified later than the F1.1 commit time.
- **Covers:** F1.1 (Lambda part), F16.1 (prod invoke), F16.7 (`magnet: on`), F16.9 (after deploy), F16.17 (live invoke), F21.2, F21.3, F21.4, F21.7, F21.8, F21.9, F21.10, F21.13 (live rehearsal).

## DS6 · Stage 1: one dev Claude Code batch of 10 ran the whole chain, nothing went to a prospect, every Live pair was exercised, and the batch was archived

- **Claim:** a real batch of 10 accounts went from pick to Attio drafts on the 4 TEST pairs; every Live pair got a verified email 1, a 3-message dev thread and a reply; "on it", the Hook and Magnet card, the drafts, the repeat yes and the whole delivery track worked in dev; nothing reached the prod reply agent; the batch and the exerciser label were archived and cleared.
- **Depends on:** DS3, DS4, DS5a.
- **Doors:** one BLOCKED stop at entry asking for three things at once: D8 (`sales_campaigns status --to Live --archive-legacy --apply`), D9 (`Luka launches round <label>`), and F1.8 (a) (Luka, or Grok on his word, stops the cursor-oct23a agent). One BLOCKED stop at exit asking for his confirmation of the To approve count (F13.3) and his quality read; it is shared with DS7's launch stop. D11 and D15 for the archive are the loop's (ruled "dev with 1 batch (nothing sent)").
- **Check and paste:**
  - **Entry:** Luka's three answers quoted with their times, before the pick; after D8, `sales_campaigns rows` printing 9 row lines (the 4 magnet rows Live with target_level L4/L3/L2/L1, niche `Property Management`, required vars `subject_1, email_1, email_2, email_3`, Share % copied, Fallbacks L4 content advice, L3 podcast guest-invite, L2 and L1 content advice; the 5 legacy rows Archived), and a dry plan with 0 `fill:held_planning` on sales rows and a sales pick count on each magnet row the day allows; P-CELLS `<T>` before and after the test-day change.
  - **Pick:** `pick.py --apply --accounts 10` printing `outreach copy: FRESH <v>`, no `pairs preflight` line, `re-pick: any past firm (Luka 2026-10-25); held back as in an unsent round: <n>`, `b1: 10 accounts (51-250: 5 · 11-50: 5 …)` and `git: pick files committed and pushed to main`. The hiring step prints `hiring: off`.
  - **Facts:** an excerpt of `tools/planner/runs/<PD>-<B1>-p2-facts-needed.json` naming `listing_category`, `listing_name` and `listing_days`.
  - **Writer and verifier:** `sed -n '1,80p' tools/research/runs/<RUN>/prompts/email1-01.md` showing the repo's `.claude/skills/human-copy/SKILL.md` and the contract doc on line 1, per person a `Subject: …` with the short firm name and no `{{company}}`, `Hi {{first_name}},`, the `{{hook}}` slot right before the magnet line, and "never write the full name"; the F11.3 script printing `people N bad 0`; two distinct agent ids for `email1-write` and `email1-verify`; the status Counter (every rendered person `verified`, every other `stopped` with a reason); `balanced: true`; the verified file's top-level `batch` equal to `<B1>`; the F4.4 grep (`grep -rl 1wXhVf7y .cursor/agents context/process/workflows tools/research/runs/<RUN>/prompts`) printing nothing.
  - **Tables:** `PYTHONPATH=. python3 context/process/workflows/batch/email1_tables.py --batch <B1>` printing the pair table (Hook | Magnet | L4 | L3 | L2 | L1 | Total) with hook counts in each (level, fitting hooks) group differing by at most 1, the person table, and `Email 1 rules: 0 hits`; check 7 = 0; a 3-row H91 excerpt (person, listing_name, listing_days inside 30-69).
  - **Attio:** PERSON for one person per Live pair present: `hook_status: draft`, send_vars keys exactly `['_batch', '_campaign', '_config_version', '_hook_id', '_magnet_id', 'email_1', 'email_2', 'email_3', 'subject_1']`, the 3 header lines, then `Subject:`, then `Hi <First>,`, and `_batch` = `<B1>`; `report newest --kind review --batch <B1> --print review.renders` printing the path, `review.renders: <n>` and `partial: false`, n equal to the verified count; the `luka_edit_kept` list if anything was re-run.
  - **Seed threads:** per (level, Live pair) present, `sales_campaigns render-test --person <RID> --campaign magnet --to lukaeric+e2e-d1-<lvl>-<pair>@naironapp.com --allow-draft --apply` and its InboxKit thread: 3 messages whose text equals send_vars.
  - **Exerciser:** `exercise-plan --stage s1 --apply`, then `email1_tables.py --batch e2e-s1-x` with exactly 4 rows `H90x90`, `H90x91`, `H91x90`, `H91x91`, each equal to its `pin_pair`, and 0 hits; per pair a 3-message thread and a yes reply line, at least one on an L1 or L2 seed. A pair it can't run is listed "not exercised".
  - **set-magnet, before dispatch:** on one exerciser canary, the dry run, then `--apply`, then PERSON with the new `_magnet_id`, new emails 2-3 and new `Pair:` line, and `hook_status` unchanged.
  - **Dev replies** (with `python3 -m tools.ingest.dev_relay --campaigns <dev magnet id>` running in loop mode):
    - `Yes please` on a magnet-90 seed and on a magnet-91 seed, one of them L1 or L2. For each: HISTORY with REPLY, then SENT at `max(REPLY + 180 s, receipt + 30 s)` within 60 s; THREAD with `times_from` equal to `deliver_by` and `first offered` on or after it, and `auto_sends: 1`; the SENT text with no link except the sales calendar carrying `month=` and `date=`, no "whenever works best" line, no "attached"; SLACK with `Scheduled · goes out ~<t> (3 min after their reply)` and a thread_ts.
    - SLACK dev's first line for one seed per Live magnet: the parent card holding `Hook: <id> · TEST · …` and `Magnet: <id> · TEST · …`, matching the dev overlay.
    - `How much does this cost?`, a yes plus a question, `Who are you?` on an H90 seed and `That's not our listing.` on an H91 seed: a draft-card line each (kind draft, Send and Edit), THREAD magnet `needed` for the yes plus question and none for the hook reactions.
    - A second `yes thanks!` on one yes thread: a draft-card line, THREAD still `auto_sends: 1` with the same `yes`, `due` and `by` values.
  - **Chase, dev:** `reply_agent chase --env dev --apply --as-of <draft_due>` printing `magnet: drafted <id>`, the SLACK draft card holding `[MAGNET LINK]` with Send and Edit, THREAD `drafted`; the open-draft case: the older draft superseded and the delivery prompt holding its question; the send invoke on gtm-reply-agent-dev printing `"status": "magnet_link_missing"`, HISTORY with no new SENT, and the SLACK in-thread warning with no attachment wording; Edit with `https://naironai.com/demo`, then Send, printing `sent`, the email in the same thread, THREAD `magnet: <id> delivered … via send`, `answer==delivered: True` and `auto_sends: 1`; `chase --env dev --as-of <delivery + 2 workdays>` printing `touch 1 due …` on that date.
  - **Reader:** SLACK dev printing one line per message (ts, thread_ts, kind, buttons).
  - **Isolation:** `aws logs filter-log-events --log-group-name /aws/lambda/gtm-reply-agent --filter-pattern '"+e2e-"' --start-time <stage-1 start ms>` returning 0 lines, and gtm-ingest showing only `events:unknown_person` (or the quiet path) for the dev-e2e campaigns.
  - **Archive:** `<B1>` and `e2e-s1-x` in `archived-batches.json` on origin/main; `reject_drafts.py … --apply` printing `cleared now <n> (hook_status -> none) | read-back {'none': N}`; `--unqueue --apply` printing `Email 0 of n · LinkedIn 0 of n`; DRY_ONLY on `<B1>` printing `REFUSED: … is archived`, exit 2; the statement that no real `dispatch.sh` and no `linkedin_approve_queue --apply` ran.
  - **Exit:** Luka's confirmation that the To approve view showed n drafts, and his quality read, both in his words.
- **Covers:** F1.8 (a), F4.4, F6.9 (live s1), F8.3, F9.1 (real file), F9.2, F9.3, F10.5, F11.2, F11.3, F11.4 (s1), F11.5 (Claude Code), F11.7 (s1), F11.10 (live s1), F13.1, F13.2, F13.3, F13.8 (live), F13.12 (live part 1), F14.7 (Live flip), F16.3 (dev), F16.4 (dev), F16.5, F16.12 (live), F16.14 (dev), F16.16 (dev), F16.18 (dev), F18.3 (dev), F18.4 (dev), F18.6 (dev), F18.7, F18.10 (live), F19.4, F22.6 (set, s1), F22.10 (s1), F22.12 (live), F22.13 (live), F24.4 (stage 1), F25.2 (s1).
- **Needs eyes (Luka):** his quality read of the drafts.

## DS7 · Stage 2a: a prod Claude Code round of 10 accounts dispatched once, every lane together, after Luka's one approval; Smartlead holds exactly the approved text; the loop activated the 4 campaigns

- **Claim:** the round ran on real prospects to Attio drafts; Luka gave one verdict with at least one edit; one dispatch per batch pushed every lane, each sales push read back at once with 0 paused; READBACK is all equal; the canaries filled every empty level and uncovered magnet; the loop activated all 4 campaigns.
- **Depends on:** DS6, DS5b.
- **Doors:** D9 (launch line), D10 (his verdict, "approved"). D18 only for a paused real lead, a READBACK mismatch, or a scrap after dispatch.
- **Check and paste:**
  - **Entry:** the DS5b lines; Luka's launch line quoted with its time; P-CELLS `<T>` before and after.
  - **Pick:** `pick.py --apply --accounts 10` printing `re-pick: any past firm (Luka 2026-10-25); held back as in an unsent round: <n>`, `b1: 10 accounts (51-250: 5 · 11-50: 5 …; <k> re-picked: bank reused, not searched again)`, `outreach copy: FRESH <v>` with no `pairs preflight` line, and `git: pick files committed and pushed to main`; `git log -1 --format='%h %s' origin/main -- tools/planner/runs/<PD>-<B>-*` showing `<B>: accounts picked`; `wc -l < tools/planner/runs/<PD>-<B>-find.txt` equal to 10 − k; the ENROLL script printing `0 picks contacted inside 90 days` and the ledger's `fill:contacted_recently`, `fill:in_sequence` and `fill:replied` counts.
  - **Waiting for him:** PERSON for one sales pick with `hook_status: draft`; `pick.py --pool-only --today <T>` counting `<B>` as held; the batch report greps for `Config: outreach copy oc-`, the hook x magnet table header and `Email 1 rules`, and its last two tables (listing groups, plan by campaign); the verified `batch` equal to `<B>` and to PERSON's `_batch`.
  - **His verdict:** quoted with its time; at least one email 1 edited; for any magnet swap he names, `sales_campaigns set-magnet --person <RID> --magnet <id>` dry, then `--apply`, then PERSON.
  - **One dispatch:** `approve_drafts.py <PD> <B> --apply` printing its usual line and `per-lead: approved fresh, not enrolled <n> · rejected <r> · stale 0`; `DRY_ONLY=1 dispatch.sh <PD> <B>` printing the lane lines and `PER-LEAD n would push · rejected r · invalid 0 · magnet repeat 0 · stale 0 · campaign_retired 0`, n + r equal to the rendered sales picks; the final plan Counter with every `('sales','Email',…)` key on use_case `magnet` and 0 for the legacy campaigns; `dispatch.sh <PD> <B>` printing `PER-LEAD paused 0`; `writeback.py <T> --apply && batch_log.py verify --day <T>` printing `0 mismatch(es)`.
  - **The report:** `report newest --kind dispatch --batch <B>` (the path), then the F23.6 print: the per-lead send count, `[]` paused, and `pushed_by_lane` with the podcast, advice, content and LinkedIn counts equal to their allocation; HISTORY for one podcast lead with a SENT row in today's podcast copy.
  - **Order:** his quote's time earlier than the report's `started`, earlier than every sales ENROLL `created_at`.
  - **READBACK `<B>`:** every lead `keys 4 · subject equal · email_1 equal · email_2 equal · email_3 equal · _keys none · luka_edit: yes|no`, at least one `luka_edit: yes`, `paused: 0`, `enrolled, not in Smartlead: 0`, `in Smartlead, not in any report: 0`; PERSON showing his edit; ENROLL ids equal to PERSON's ids for each sent sales lead.
  - **Canaries:** the Attio query of canary people with every frozen value; `render-test --to someone@example.com …` refused; per canary `dry: PER-LEAD 1 would push · 0 other`, then `canary <email> → <campaign> enrolled <id>`, one for each level with no real lead and each Live magnet not yet covered, at least one at L1 or L2, plus the `+e2e-s2-swap-…` canary; on the swap canary `set-magnet --apply`, `unpush --batch e2e-s2-canary --lead <E> --fix --apply`, ENROLL with the new ids, and `reply_agent magnet-check --env prod --campaign <its id>` resolving to the new magnet; the digest line `north-star conversations <T>: <n>`.
  - **Activation, one turn:** READBACK `<B>` and READBACK `e2e-s2-canary` both all equal, then `sales_campaigns activate --env prod --batch <B> --batch e2e-s2-canary --apply`, then `inspect --env prod` printing the 4 lines with `status ACTIVE` and no `skipped … 0 leads` (if one appears, push that canary and re-run).
  - **WAITING:** `## WAITING: Smartlead until <UTC> (F15.4)`, the time taken from inspect's window line, and the resume set.
- **If he rejects every sales email:** the other lanes still dispatch and the report keeps its `per_lead` section; F15.2 to F15.4 are proven on READBACK `e2e-s2-canary`; activate runs with both batches; F13.4 moves to DS9.
- **Covers:** F6.2, F6.3, F6.4, F6.8 (live), F6.9 (live s2), F7.2 (live s2), F11.10 (live s2), F12.4 (s2), F13.4, F13.12 (live part 2), F14.1 (ACTIVE), F14.4 (live activation), F15.1, F15.2 (s2), F15.3, F15.6 (s2), F15.7 (s2), F15.10, F15.11 (live s2), F15.12 (live line), F20.4 (s2), F22.1, F22.6 (s2), F22.7 (live), F23.6 (s2), F23.9 (live, only if a rerun happens), F23.10 (live), F25.2 (s2), F26.6 (window).
- **Needs eyes (Luka):** the round's email 1s; his approval is the quality gate.

- **AMENDMENT (2026-10-28/29, Luka; LEDGER.md "DS7 plan change").** Stage 2a actually ran as round `sm-s2`: sales only, not every lane together (other lanes' Campaigns rows went Planning for the round and back after dispatch; Luka: "if it sllows then then sales only i dont mind"); `--accounts 4` (max 10 drafts), not 10 (Luka: "moving forward maximum of 10 drafts. no need for more"); and no L1/L2 canary (Luka: "L4 + L3 only"; L2/L1 rows stayed Planning, so there was no L1/L2 donor for magnets 92/93). Luka's one verdict on the round (LEDGER.md "DS7 verdict + dispatch", 2026-10-28T17:54:08Z) carried no email-1 edit, so the `luka_edit: yes` proof this statement expects (and F13.4) carries to DS9, by this statement's own "If he rejects every sales email" path.

## DS8 · Stage 2b: step 1 went out, the canary yeses got "on it" under a card naming the hook and magnet, the Magnet needed and delivery legs worked in prod, and the canaries were cleaned

- **Claim:** after activation, step 1 sent in every campaign used; each canary yes got the on-time "on it"; the parent card shows the Hook and Magnet sections; the list, the delivery draft, the refused Send and the delivered Send work in prod; no new Slack post; every dispatched lead resolves; the canaries are cleaned and never counted.
- **Depends on:** DS7 and the WAITING time reached.
- **Doors:** none (canaries are the loop's).
- **Check and paste:**
  - **Step 1:** HISTORY for one real lead per campaign used and for each canary: a `SENT` row with `subject_1` and the start of `email_1`.
  - **Seeds:** a table of campaign × seed (Google lukaeric@naironteam.com or lukaeric@naironapp.com, Microsoft luka@naironworks.com) × folder, reported and never a fail; `grep -r -c run_inbox_placement_test loops/sales-hook-magnet/evidence` totalling 0.
  - **Canary yeses:** for the magnet-90 canary and the magnet-91 canary, the DS6 reply evidence in prod: HISTORY REPLY then SENT at `max(REPLY + 180 s, receipt + 30 s)` within 60 s (the 180 to 330 s gap reported as a watch), THREAD `times_from` = `deliver_by` with `first offered` on or after it and `auto_sends: 1`, only the sales calendar link with `month=` and `date=`, no "whenever works best", no "attached", and SLACK `Scheduled · goes out ~<t>` with a thread_ts; the L1 or L2 canary's SENT row.
  - **The card:** SLACK prod's first line per canary holding `Hook: <id> · <name>` and `Magnet: <id> · <name>` with the TEST names it got (for example `Hook: H90 · TEST · Direct`, `Magnet: 91 · TEST · Custom after-hours check`), matching ENROLL.
  - **The list and the pause:** `magnet_list show` with the canary's 8 values and `deliver_by` = yes + 5; a dry `reply_agent chase --env prod --as-of <yes + 1 workday>` printing `Waiting on the magnet` and no touch due.
  - **Repeat yes:** a second `yes thanks!` on one canary: a draft-card line, THREAD `auto_sends: 1` with unchanged `yes`, `due` and `by`.
  - **Canary 2:** `reply_agent magnet-draft --env prod --lead <c2> --apply` printing `magnet: drafted <id>`; `magnet_list show` with stage `Draft in Slack`; the SLACK draft card holding `[MAGNET LINK]`; a dry `reply_agent digest --env prod` listing it; the send invoke on gtm-reply-agent printing `"status": "magnet_link_missing"`, with no new SENT and the in-thread warning; Edit with `https://naironai.com/demo` and Send printing `sent`, the email in the same thread, THREAD `via send` and `answer==delivered: True`; `magnet_list show` before and after, the person gone.
  - **Slack:** SLACK per canary with every non-parent line carrying a thread_ts; `reply_agent thread --env prod --top-level-since <test start ms>` with no magnet-kind post and no canary post beyond its parent card, other lines labelled "not ours, not counted".
  - **Guards:** the reply sheet's Dev tests tab rows; one `call_prep skipped:e2e` log line per canary reply.
  - **Health and resolution:** `reply_agent health --env prod` with no new `*_failed` and 0 `magnet_config_failed`; `reply_agent magnet-check --env prod --campaign <L4 id> <L3 id> <L2 id> <L1 id>` printing `N leads · N resolved (enrollment N / send_vars 0) · 0 missing · 0 unknown magnet`.
  - **Cleanup:** `canary-clean` dry (entries listed), `--apply`, `magnet_list show`, dry again printing `0 canary entries` (the kept canary excepted, named); `writeback.py <T> --adjust Email:sales=-<N> --note 'e2e canaries' --apply`, then `batch_log.py verify --day <T>` printing `0 mismatch(es)`; the north-star line equal to DS7's.
- **Covers:** F15.4, F16.2 (s2), F16.3 (prod), F16.4 (prod), F16.6 (live texts), F16.9 (after canaries), F16.14 (prod), F16.16 (prod), F16.17 (live), F16.18 (prod), F17.2, F17.3, F17.4, F18.2, F18.3 (prod), F18.4 (prod), F18.6 (prod), F18.12 (live), F19.2, F22.2, F22.3, F22.4, F22.5, F22.11 (live).
- **Needs eyes (Luka):** the "on it" wording and the seed folders.

- **AMENDMENT (2026-10-28, Luka: "Draft in Slack, I send (Recommended)"; W5o).** A canary yes (or any reply on a magnet thread) no longer auto-sends "on it": it becomes a Slack draft card naming the Hook and Magnet and the M92/M93 link, which Luka sends; the send shows as `SENT` in HISTORY, "delivered ... via send" in THREAD, and `manual_sends 1` (never `auto_sends: 1`). Legs of this statement that no longer apply as written, because M92/M93 are link magnets delivered by a draft of the auto-reply, not custom work:
  - the auto-sent "on it" + call-offer leg (the 180-330 s gap, `auto_sends: 1`) — replaced by the draft-card-then-Send leg above;
  - Canary 2's delivery-draft leg (`magnet-draft`, the `[MAGNET LINK]` placeholder, the `magnet_link_missing` refusal, Edit-then-Send) — a link magnet's link is already in the Reply context, so the yes-reply draft carries the real link from the start; there is no placeholder leg to replace;
  - the `deliver_by = yes + 5` / "Magnet needed" wait for custom work — a link magnet counts as delivered once Luka's Send goes out on the yes reply itself, not on a later day-3 draft.
  The parent-card Hook/Magnet sections, the Magnet-needed list entry up to delivery, Slack thread-ts checks, and the cleanup/health/resolution legs are unchanged.

## DS9 · The TEST hook swap kept 2 and 2 with full coverage, and a prod Grok round of 10 accounts ran the same chain with the treg hiring check and dispatched once, exactly as approved

- **Claim:** (9a) the swap flipped H90 -> H93 and H91 -> H92 in one write (H90 and H91 to Idea, H93 and H92 Live; two hooks out, two in), the config is FRESH everywhere with never more than 2 hooks and 2 magnets Live and coverage on all 4 levels held by H93, the reply agent picked it up with no redeploy, no campaign changed, and the 4 stage-3 pairs (H93x90, H93x91, H92x90, H92x91) were exercised in dev. (9b) one Cursor agent ran a 10-account round with the hiring check under its cap, the writer and verifier were separate agents, and Luka's relayed approval dispatched every lane once, with READBACK all equal.
- **Depends on:** 9a on DS8. 9b on 9a and on stage 2 being dispatched (F12.5).
- **Doors:** 9a none. 9b: TREG_TOKEN and TREG_ORG in Cursor Secrets (Luka); D9 (`Luka launches round cursor-<date>a` to Grok, and his word here that he launched it); D10 (his approval relayed through Grok as the one `round.py dispatch --approval …` line). D18 only for a paused real lead or a mismatch.
- **Check and paste, 9a:**
  - the F2.4 reads before and after (H90 and H91 Live to Idea, H93 and H92 Idea to Live, four Status cells), the one write quoted, `Luka's cells changed: 0 …`, `STALE` with `exit=2` and the Cursor check bad;
  - the dry export: `live: 2 hooks · 2 magnets` naming only H92, H93, 90 and 91, `coverage: L4 ok · L3 ok · L2 ok · L1 ok`, pair lines `H93x90`, `H93x91`, `H92x90`, `H92x91`, `exit=0`, and H90 and H91 still in the YAML as Idea;
  - `export --apply`, the commit `outreach copy export oc-…`, three equal hashes, `check --s3` FRESH with both S3 matches;
  - within 5 minutes: the `{"kind":"outreach_copy"}` invoke with the new version equal to `show --version-only`, and LAMBDA gtm-reply-agent's LastModified unchanged;
  - `sales_campaigns inspect --env prod` before and after, with an empty diff;
  - `exercise-plan --stage s3 --apply`, then `email1_tables.py --batch e2e-s3-x` with exactly 4 rows `H93x90`, `H93x91`, `H92x90`, `H92x91` (no H90 or H91 row), each equal to its `pin_pair`, and 0 hits; per pair a render-test thread to a `+e2e-d3-…` seed and a yes reply line;
  - `e2e-s3-x` archived, `reject_drafts --apply` and `--unqueue --apply` printing `Email 0 of n · LinkedIn 0 of n`.
- **Check and paste, 9b:**
  - **Entry:** `batch_log.py verify --day <T>` printing `0 mismatch(es)` and no two open rounds on the Batches tab; `pick.py --pool-only --today <T>` printing `held back as in an unsent round: 0`; Luka's line quoted, with the round state's `created` later; P-CELLS before and after.
  - **Run:** `batch.py check` printing FRESH and no `treg: TREG_TOKEN MISSING (a hiring hook is Live)` line; the round state holding `accounts: 10` and the pick line `b1: 10 accounts (51-250: 5 · 11-50: 5 …)`.
  - **Hiring:** the dry first line `hiring: N accounts, estimate $x, cap $0.05 (treg PAYG)` with the treg balance unchanged; the real run's `cost` at or under $0.05 with a matching balance delta; `hiring: N checked -> hiring H, none M …; canary indeed ok, linkedin ok`; the final plan's `facts_paths` including `<T>-<L>-hiring-facts.json`; 0 matches for any `hiring_posted` date or `still open` in the H92 emails; the H92 pair rows in the round report.
  - **Writer and verifier:** the round state's `email1` and `verify1` jobs in different waves (verify1 higher) on `batch-email1-writer` and `batch-email1-verifier`; the verify1 prompt's commit time later than the email1 response's; the status Counter; `balanced: true`; `email1_tables.py` with `Email 1 rules: 0 hits` and check 7 = 0; the verified `batch` equal to PERSON's `_batch`; the F12.3 compare of the stage-2 and stage-3 verified files printing `True [] True True`.
  - **Waiting for approval:** the round at WAITING FOR APPROVAL with the tables and checks 1 to 7; the coordinator's posted rule hits; the round report greps (`Config: outreach copy oc-`, the hook x magnet header, `Email 1 rules`, the last two tables).
  - **Dispatch:** `git show origin/main:tools/planner/runs/<D>-<L>-round-state.json` with `approval {text, at}` earlier than `dispatch[b1].runs[0].at`, earlier than every sales enrollment's `created_at`; `PER-LEAD paused 0`; writeback and `0 mismatch(es)`; READBACK `<B>` all equal (with `luka_edit: yes` if he edited, which carries F13.4 if stage 2 had none); one dispatch report holding `per_lead` and `pushed_by_lane` equal to the allocation; magnet-check on the 4 campaigns with `0 missing · 0 unknown magnet`; the round report's `System: Cursor round v3` and `Config:` lines.
  - **All pairs:** every Live pair of stages 1 to 3 exercised, or Luka's quoted acceptance for each "not exercised" pair.
  - **Watch, never blocking:** the kept prod canary's real day-3 draft, reported if it landed.
- **Covers:** F2.6, F2.7 (swap), F3.3 (swap), F5.1 (swap), F6.9 (live s3), F8.8 (live), F10.1, F10.2, F10.3, F10.6, F10.7, F11.4 (s3), F11.5 (Cursor), F11.7 (s3), F11.10 (live s3), F12.3, F12.4 (s3), F12.5, F13.4 (only if stage 2 had no edit), F14.5, F15.2 (s3), F15.6 (s3), F15.7 (s3), F15.11 (live s3), F16.1 (swap), F16.2 (s3), F18.3 (watch), F20.4 (s3), F22.6 (s3), F22.10 (s3), F23.6 (s3), F23.9 (live, only if a rerun happens), F24.4 (s3-x), F25.2 (s3).
- **Needs eyes (Luka):** the Grok round's emails, and his acceptance of any pair listed "not exercised".

- **AMENDMENT (2026-10-29, Luka, AskUserQuestion "DS9 stage 3").** The swap claimed above (H90 -> H93, H91 -> H92) did not run. The actual swap: H91 -> Idea and H92 -> Live, with H90 kept Live (not H90/H91 -> H93/H92; H93 "stays Dropped"). Pairs are H90x92, H90x93, H92x92, and H92x93 only if Luka ticks it (he has named only H92xM92 so far: LEDGER.md W5t). 9b's round is 8 accounts, not 10, with the 10-draft cap, sales only (Luka: "8 accounts, cap 10 drafts (Recommended)"; "Sales only (Recommended)"). Before Luka's relayed approval, the round also goes through his desk review (the Magnet Email Desk, full sequence) and a fingerprint-gate pass (DS7's `fingerprint set ... N same · 0 changed`), the same door stage 2a used — his desk review and the fingerprint gate are required ahead of the quoted approval line, not optional. The `luka_edit: yes` proof carried from DS7 (this statement's own dependency note) is satisfied here.

## DS10 · Go-live: phase 1 is live and recorded, and the HOLD stays

- **Claim:** after Luka's final approval, the config is FRESH with full coverage, the 8 banners stay and gain the `Phase 1 live` line, status.md says so, the test-day P cells are back to their old values, Luka's sheet cells are still untouched, and the digest shows FAIL 0 and GATED 0.
- **Depends on:** DS1 to DS9.
- **Doors:** Luka's final approval in chat. Nothing tells Grok that rounds are back; no real P totals are set (D16 and D17 are phase 2).
- **Check and paste:**
  - his final approval, quoted with its time;
  - `outreach_copy check --s3` printing FRESH with `s3 dev: match` and `s3 prod: match`; the dry export's `live: 2 hooks · 2 magnets`, the stage-3 pair lines and `coverage: L4 ok · L3 ok · L2 ok · L1 ok`;
  - the F2.7 compare run once more: `Luka's cells changed: 0`;
  - the F25.3 loop over the 8 files (grep `HOLD (Luka, 2026-10-25)`, `Exception: a test round Luka launches himself`, `Phase 1 live`) printing 8 lines each ending `3`;
  - `git show origin/main:context/history/status.md | head -1` printing `Phase 1 live <date>: hook x magnet plumbing; rounds held until phase 2 content`;
  - `git show --stat <go-live commit>` touching only the 8 banner files and `context/process/decisions.md`, and the decisions.md entry quoting Luka;
  - `git log $B..origin/main -G 'HOLD \(Luka, 2026-10-25\)' --format='%h %s'`, with each listed commit's diff adding HOLD lines only, none removing one;
  - P-CELLS for every changed day, each back to its old value, and the content of `evidence/P-changes.md` (date, cell, old value, new value);
  - the phase-1 done statements re-run or recorded: (1) the FRESH line above; (2) `python3 -m tools.test_all && python3 -m tools.ingest.test_sales_chain` on current origin/main, `ALL GREEN … 0 new failed …` and `sales chain: 9 checks passed`; (3) `inspect --env prod` with 4 `status ACTIVE` lines, and the legacy inspect diffed against `evidence/INT-1/inspect-before.txt`, empty (or only the F14.8 PAUSED to ACTIVE lines) with 0 leads in sequence; (4) READBACK of the stage-2 batch (or `e2e-s2-canary`) all equal with `paused: 0`, and a `luka_edit: yes` line in stage 2 or 3; (5) LAMBDA on both prod functions with one commit on origin/main equal to the dev functions', and magnet-check `0 missing`; (6) `RECORDED` for the DS6 THREAD line (`delivered … via send`, `answer==delivered: True`, `auto_sends: 1`); (7) READBACK of the stage-3 batch all equal and `System: Cursor round v3`; (8) the banner and status lines above with the coverage line; (9) `RECORDED` for the DS6 and DS8 parent-card lines with both sections, and the DS2 test case that leads without ids get byte-identical cards;
  - `grep -c -E -- '--apply|lambda invoke|deploy-clean' loops/sales-hook-magnet/digest.sh` printing `0`, then `bash loops/sales-hook-magnet/digest.sh` pasted in full, its tail showing deploy-drift PASS and `PASS n · FAIL 0 · GATED 0 · WAITING w · RECORDED r`, the only WAITING lines being the kept-canary and step 2-3 watches, every RECORDED line naming its VERIFY time;
  - the content of `evidence/approvals.md`: one quoted line per door that ran, each timed before its command;
  - the list of flipped criteria, each with its VERIFY time from the transcript.
- **Covers:** F2.7 (final), F5.1 (go-live), F14.3 (final), F20.5 (final), F21.5 (final), F22.6 (restore), F25.3, F26.1, F26.2, F26.3, F26.5, and phase-1 done statements 1 to 9 (prd-full §5, PRD.md §7).
- **Needs eyes (Luka):** the final verdict.

---

## Coverage map: every criterion to a statement

Primary statement first; a `+` adds the statements that paste a live part.

| Feature | Criteria and statements |
|---|---|
| F1 | F1.1 DS1+DS5 · F1.2 DS1 · F1.3 DS1 · F1.4 DS1 · F1.5 DS4 · F1.6 DS4 · F1.7 DS4 (with F6.1, F24.2 in DS2) · F1.8 (a) DS6, (b) DS2, state DS4 · F1.9 DS1 · F1.10 DS1 · F1.11 DS1 |
| F2 | F2.1 DS3 · F2.2 DS3 · F2.3 DS3 · F2.4 DS3 · F2.5 DS3 · F2.6 DS9 · F2.7 DS3+DS9+DS10 |
| F3 | F3.1 DS3 · F3.2 DS2 · F3.3 DS3+DS9 · F3.4 DS3 · F3.5 DS3 · F3.6 DS2+DS3 · F3.7 DS2 · F3.8 DS1+DS3 · F3.9 DS2 · F3.10 DS2 · F3.11 DS2 |
| F4 | F4.1 DS3 · F4.2 DS2 · F4.3 DS2 · F4.4 DS6 |
| F5 | F5.1 DS3+DS9+DS10 · F5.2 DS3 · F5.3 DS2 · F5.4 DS2 · F5.5 DS2 · F5.6 DS2 |
| F6 | F6.1 DS2 · F6.2 DS7 · F6.3 DS7 · F6.4 DS7 · F6.5 DS4 · F6.6 DS2 (withdrawn) · F6.7 DS2 · F6.8 DS2+DS7 · F6.9 DS2+DS6+DS7+DS9 |
| F7 | F7.1 DS2 · F7.2 DS3+DS7 · F7.3 DS2 |
| F8 | F8.1 DS2 · F8.2 DS2 · F8.3 DS6 · F8.4 DS2 · F8.5 DS2 · F8.6 DS2 · F8.7 DS2 · F8.8 DS2+DS9 |
| F9 | F9.1 DS2+DS6 · F9.2 DS6 · F9.3 DS6 · F9.4 DS2 · F9.5 DS2 · F9.6 DS2 |
| F10 | F10.1 DS9 · F10.2 DS9 · F10.3 DS9 · F10.4 DS2 · F10.5 DS6 · F10.6 DS9 · F10.7 DS9 · F10.8 DS2 |
| F11 | F11.1 DS2 · F11.2 DS6 · F11.3 DS6 · F11.4 DS6+DS9 · F11.5 DS6+DS9 · F11.6 DS2 · F11.7 DS6+DS9 · F11.8 DS2 · F11.9 DS2 · F11.10 DS2+DS6+DS7+DS9 |
| F12 | F12.1 DS2 · F12.2 DS2 · F12.3 DS9 · F12.4 DS7+DS9 · F12.5 DS9 |
| F13 | F13.1 DS6 · F13.2 DS6 · F13.3 DS6 · F13.4 DS7 (or DS9) · F13.5 DS2 · F13.6 DS2 · F13.7 DS2 · F13.8 DS2+DS6 · F13.9 DS2 · F13.10 DS2 · F13.11 DS2 · F13.12 DS2+DS6+DS7 |
| F14 | F14.1 DS4+DS7 · F14.2 DS4 · F14.3 DS4+DS10 · F14.4 DS2+DS4+DS7 · F14.5 DS9 · F14.6 DS4 · F14.7 DS4+DS6 · F14.8 DS1 |
| F15 | F15.1 DS7 · F15.2 DS7+DS9 · F15.3 DS7 · F15.4 DS8 · F15.5 DS2 · F15.6 DS7+DS9 · F15.7 DS7+DS9 · F15.8 DS2 · F15.9 DS2+DS4 · F15.10 DS7 · F15.11 DS2+DS4+DS7+DS9 · F15.12 DS2+DS7 · F15.13 DS2 · F15.14 DS2+DS4 · F15.15 DS2+DS4 |
| F16 | F16.1 DS5+DS9 · F16.2 DS8+DS9 · F16.3 DS6+DS8 · F16.4 DS6+DS8 · F16.5 DS6 · F16.6 DS2+DS8 · F16.7 DS2+DS5 · F16.8 DS2 · F16.9 DS5+DS8 · F16.10 DS2 · F16.11 DS2 · F16.12 DS2+DS1+DS6 · F16.13 DS2 · F16.14 DS2+DS6+DS8 · F16.15 DS2 · F16.16 DS2+DS6+DS8 · F16.17 DS2+DS5+DS8 · F16.18 DS2+DS6+DS8 · F16.19 DS2 |
| F17 | F17.1 DS4 · F17.2 DS8 · F17.3 DS8 · F17.4 DS8 · F17.5 DS2 |
| F18 | F18.1 DS2 · F18.2 DS8 · F18.3 DS6+DS8 (+DS9 watch) · F18.4 DS6+DS8 · F18.5 DS2 · F18.6 DS6+DS8 · F18.7 DS6 · F18.8 DS2 · F18.9 DS2 · F18.10 DS2+DS6 · F18.11 DS2 · F18.12 DS2+DS8 |
| F19 | F19.1 DS2 · F19.2 DS8 · F19.3 DS2 · F19.4 DS6 · F19.5 DS2 |
| F20 | F20.1 DS2 · F20.2 DS2 · F20.3 DS2 · F20.4 DS7+DS9 · F20.5 DS4+DS10 |
| F21 | F21.1 DS2 · F21.2 DS5 · F21.3 DS5 · F21.4 DS5 · F21.5 DS2 (+DS1 pin, DS10 rerun) · F21.6 DS2 · F21.7 DS5 · F21.8 DS5 · F21.9 DS5 · F21.10 DS5 · F21.11 DS2 · F21.12 DS2 · F21.13 DS2+DS5 |
| F22 | F22.1 DS7 (+DS2 tests) · F22.2 DS8 · F22.3 DS8 · F22.4 DS8 · F22.5 DS8 · F22.6 DS6+DS7+DS9+DS10 · F22.7 DS2+DS7 · F22.8 DS2 · F22.9 DS2 · F22.10 DS6+DS9 · F22.11 DS2+DS8 · F22.12 DS2+DS6 · F22.13 DS2+DS6 |
| F23 | F23.1 DS2 · F23.2 DS2 · F23.3 DS2 · F23.4 DS2 · F23.5 DS2 · F23.6 DS7+DS9 · F23.7 DS2 · F23.8 DS2 · F23.9 DS2 (+DS7 or DS9 if a rerun happens) · F23.10 DS2+DS7 · F23.11 DS2 |
| F24 | F24.1 DS2 · F24.2 DS2 · F24.3 DS2 · F24.4 DS4+DS6+DS9 |
| F25 | F25.1 DS1 · F25.2 DS6+DS7+DS9 · F25.3 DS10 |
| F26 | F26.1 DS2+DS10 · F26.2 every /goal's last turn, audited in DS10 · F26.3 DS10 · F26.4 DS2 · F26.5 every statement, audited in DS10 · F26.6 DS1+DS7 |

219 criteria, F1.1 to F26.6, all mapped. F6.6 is withdrawn in prd-full and needs no evidence.

---

## Order and dependencies

```
DS1 (Step 0)
 └─ DS2 (build, main sha C)                 <- the fence: no dispatch before it
     ├─ DS3 (sheet, export)  ┐
     ├─ DS4 (structures, dev legs, cursor-oct23a closed)  ├─ run one at a time by the coordinator
     └─ DS5a (dev deploy, rehearsals)        ┘   from ../gtm-hub-live (shared live systems)
          └─ DS6 (stage 1, dev)              <- BLOCKED at entry: D8 + D9 + F1.8(a)
               └─ DS5b (prod deploy)
                    └─ DS7 (stage 2a)        <- BLOCKED: D9 launch, then D10 verdict
                         └─ WAITING (send window)
                              └─ DS8 (stage 2b, canaries)
                                   └─ DS9a (swap, s3 exerciser)
                                        └─ DS9b (stage 3, Grok)   <- BLOCKED: TREG secrets + D9, then D10
                                             └─ DS10 (go-live)    <- BLOCKED: final approval
```

- DS3, DS4 and DS5a don't depend on each other, but they share the live worktree, the sheet, Attio, Smartlead and the Lambdas, so the coordinator runs them in sequence, never in parallel.
- The only parallel work is the Step-1 build (the waves below). Every live step after it is the coordinator's, one at a time.
- One /goal per rollout step (Step 0 and Step 1, Stage 1, Stage 2a, Stage 2b, Stage 3 with the swap, Go-live), each ending with the digest, a BLOCKED stop or a WAITING stop.

---

## Build waves (at most 6 workers per wave, no file shared inside a wave)

Each worker has its own worktree `../gtm-hub-W<n>` and branch `sm/W<n>`, commits only its owned files, and returns evidence text to the coordinator. Owners follow spec §5.3, with the moves in prd-full A127.

**Wave 0 · coordinator only (DS1).** The Step-0 commits (F1.9, then F1.1, then the loop folder with `digest.sh` and `sheet_compare.py`), `pre-loop-prod`, the rollback zips, `tools/test_known_failures.json`, the banners and exception lines in the 8 files, the cursor-oct23a archive entry, the live worktree, the chase baseline and PROBE-0.

**Wave 1 · 6 workers (W3 waits for the real config and pairs modules).**

| Worker | Files |
|---|---|
| W1 config | `tools/ingest/outreach_copy.py`, `outreach_copy_cli.py`, `test_outreach_copy.py`, `test_outreach_copy_cli.py`, `fixtures/outreach_copy/`, `context/strategy/outreach-copy-contract.md`, `tools/ingest/docs/outreach-copy.md` |
| W2 planner | `tools/planner/*` (pairs, models, allocate, fill, run, sheet with the `demand` print, daily_review, their tests), `context/process/workflows/batch/pick.py`, `test_pick.py` |
| W4 send path | `tools/ingest/sales_send.py` (with `readback_lead`), `dispatch.py`, `preflight.py`, `review.py`, `reasons.py`, `report.py`, `test_sales_send.py`, `test_sales_dispatch.py`, `test_review.py`, `test_person_vars.py`, `test_ingest.py`, `test_preflight.py`, `test_report.py`; in `context/process/workflows/batch/`: `approve_drafts.py`, `reject_drafts.py`, `dispatch.sh`, `test_approve_drafts.py`, `test_reject_drafts.py`, `test_dispatch_sh.py` |
| W5 Smartlead and core | `tools/ingest/canary.py` (its first commit), `schema.py`, `smartlead.py` (`html_field`, `resume_lead`), `referrals.py` (the `bank_referral` id carry), `copy_doc.py`, `campaign_reconcile.py`, the core of `sales_campaigns.py`, the copy doc, `tools/test_all.py` |
| W6 reply turn | `tools/ingest/reply_agent.py` (RA-2, the parent-card sections inside `parent_blocks`, `thread`, `replay`, repeat yes, the canary Dev tests and call-prep skips), `deploy/reply_handler.py` (`S3Store.get_text`), `dev_fixtures.py`, `fixtures/dev_reply_leads.json`, `test_magnet_reply.py` |
| W7 magnet track and deploy | `tools/ingest/magnet_context.py`, `magnet_list.py`, `bookings.py`, `chase.py` (with `AwsCliStore.get_text`), `lead_lists.py`, `cal.py` (not_before, the date-floored link, the `HOSPITABLE_LINE` switch), `deploy/deploy.sh`, `deploy/deploy-dev.sh`, `deploy/deploy-clean.sh`, `deploy/test_deploy_guard.sh`, `deploy/test_deploy_clean.sh` |

**Wave 2 · 6 workers (W7 is done).**

| Worker | Files |
|---|---|
| W1 ORC-CUR | `context/process/workflows/batch-cursor/*` (batch.py, round.py with pull-then-re-exec and `init --accounts`, round_dispatch.py, round_report.py, AGENT-round.md set-magnet and activate lines, prompt-for-grok-round.md relay form, their tests), `.cursor/agents/*` (the email1 writer and verifier, the batch-listings window lines) |
| W2 ORC-CC | `context/process/workflows/batch/batch-to-review-v5.js`, `test_batch_hooks.py`, `batch_log.py`, `test_batch_log.py`, `email1_tables.py`, `test_email1_tables.py` |
| W3 WV-1, WV-2 | `tools/research/email1.py`, `email1_verify.py`, `facts.py`, `listings.py`, `reasons.py`, `__main__.py`, their tests and fixtures |
| W4 merge | merges wave 1 into `sales-magnet`; fixes only its own wave-1 files |
| W5 rest of sales_campaigns | `tools/ingest/sales_campaigns.py` (canary, canary-clean, exercise-plan, set-magnet, activate, readback, render-test `--force-mismatch`), `tools/ingest/test_sales_chain.py`, `tools/ingest/fixtures/e2e/`, `fixtures/sales_render.json` |
| W6 RA-4b | `tools/ingest/reply_agent.py` and `test_magnet_reply.py` (magnet-draft, supersede, `delivery_refusal`, the reconcile, the digest listing, magnet-check) |

**Wave 3 · 4 workers.**

| Worker | Files |
|---|---|
| W3 SIG-H2 | `tools/research/hiring.py`, `test_hiring.py`, `tools/research/docs/hiring.md`, the hiring fact set in `facts.py`, the `hiring` entry in `__main__.py` |
| W5 DOCS | `context/process/batch-runbook.md` (set-magnet, activate and `listing over` lines; not the banner), `context/process/box-batch-prompt.md`, `AGENTS.md`, `tools/ingest/CLAUDE.md`, `tools/planner/CLAUDE.md`, `tools/research/CLAUDE.md` |
| W7 RA-5 | `tools/ingest/docs/fast-reply.md` (`## Lead magnets (2026-10-26)`, the replay line, the hard-rollback order) |
| W4 merge | merges into `sales-magnet`, then `sales-magnet` to main sha C |

- **No shared file inside a wave.** Within each wave above, every path has one owner. A worker that owns a file in two waves (W5 `sales_campaigns.py`, W6 `reply_agent.py`, W3 `facts.py` and `__main__.py`) works on it in one wave at a time. The banner lines in AGENTS.md, the runbook and AGENT-round.md were written by the coordinator in wave 0; later workers edit other lines only.
- **Merge order** (into `sales-magnet`): W1 config, W5a (`canary.py` and `html_field` only), W4, the rest of W5, W2 planner, W7, W6 RA-2, W3 WV, W2 ORC-CC, W1 ORC-CUR, W6 RA-4b, W5 TEST-1, W3 SIG-H2, W5 DOCS, W7 RA-5. `test_all --fast` after each merge; the full `test_all` and `test_sales_chain` before main. W5a goes before W4 because W4's preflight imports `canary.py` and dispatch uses `html_field`, and W5's sales_campaigns imports W4's `sales_send`.
- **Ownership moves, checked on origin/main 4c51b412:** `readback_lead` sits in W4's `sales_send.py`; the referral id carry goes to W5 (`bank_referral` at `referrals.py:518`), and W6 only passes the ids at its call site; `AwsCliStore` is in W7's `chase.py:754`, while `S3Store` is in W6's `reply_handler.py:62`; `HOSPITABLE_LINE` is in W7's `cal.py:74`; the card sections stay inside `reply_agent.parent_blocks` (`:936` on origin/main) and `events.py` (`slack_alert_blocks` at `:461`) is not edited.
- **Facts checked that need no new work:** `writeback.py --adjust` exists (F22.4); `dev_relay` loops every 45 s by default and takes `--campaigns`; `SmartleadProvider.pause_lead` exists (`smartlead.py:1569`), `resume_lead` does not; `outreach_copy`, `pairs`, `email1`, `sales_send`, `sales_campaigns`, `canary`, `magnet_list`, `hiring`, `reject_drafts.py`, `test_all.py`, the pin file and the YAML don't exist yet; 6 of the 8 banner files carry the HOLD line, `box-batch-prompt.md` and `prompt-for-grok-round.md` carry none, and no file has the exception line yet.

---

## /goal condition (compressed, 925 characters)

```
Each: pasted cmd+output+VERIFY; no files/links:
1 Base: WIP+LinkedIn below base, pre-loop-prod, zips, pin, 8 banners end 2, PROBE-0 5 lines
2 Code main C: test_all 0 new failed, chain 9 passed, mutants fail, API/LOOPDIFF greps empty
3 Config: TEST rows only (Luka's cells changed: 0), FRESH, S3 match, 2 hooks·2 magnets, L4-L1 ok
4 Setup: 4 campaigns DRAFTED, legacy baseline, dev legs pass, cursor-oct23a cleared
5 Deploy: dev rehearsed; prod Lambdas on dev-run main sha
6 Dev CC: 4 pairs verified+threaded, auto_sends 1, delivered via send, archived, 0 prod +e2e
7 Prod CC: Luka-approved one dispatch, paused 0, READBACK equal, luka_edit yes, ACTIVE
8 Canaries: SENT, Hook/Magnet card, Magnet needed, Send refused then sent, cleaned
9 Swap H90->H93,H91->H92: 2 hooks·2 magnets, L4-L1 ok, FRESH; Grok: hiring<=$0.05, READBACK equal, Cursor round v3
10 Go-live: Luka OK, banners end 3, Phase 1 live, P restored, digest FAIL 0
```

---

## Luka doors: the BLOCKED stops

Planned stops, in order:
1. **Stage 1 entry (DS6):** D8, `sales_campaigns status --to Live --archive-legacy --apply` (the 4 magnet rows Live, the 5 legacy rows Archived); D9, his line `Luka launches round <label>`; F1.8 (a), the cursor-oct23a Cursor agent stopped (by him, or by Grok on his word). One stop for all three.
2. **Stage 1 exit, which is stage 2a entry (DS6, DS7):** his confirmation of the To approve count (F13.3), his quality read of the stage-1 drafts and the TEST copy (needs eyes, his words), and D9, the launch line for the prod Claude Code round.
3. **Stage 2a verdict (DS7):** D10, his one verdict for the round after editing at least one email 1, rejecting what he doesn't want, and naming any magnet swap.
4. **Stage 3 entry (DS9b):** TREG_TOKEN and TREG_ORG added to the Cursor agent's Secrets, and D9, his line `Luka launches round cursor-<date>a` given to Grok, with his word here that he launched it.
5. **Stage 3 verdict (DS9b):** D10, his approval relayed through Grok as the one `round.py dispatch --approval 'Luka approved round <L>, batches b1: "<words>"' --apply` line.
6. **Go-live (DS10):** his final approval in chat, plus his acceptance of any pair listed "not exercised".

Conditional stops:
- **PROBE-0 line 4 (DS1):** the lead-pause leg or the outbound leg fails (D14); or, during a campaign-leg resume, any legacy lead leaves paused (the loop re-pauses that campaign at once, then stops).
- **A paused or mismatched real lead (DS7, DS9b):** D18, his word per lead: `unpush --fix --resume`, or `unpush`.
- **A straggler (`push:per_lead_invalid`) he fixed after dispatch:** D10, its own quoted word for the rerun.
- **A scrap after dispatch:** D18, `unpush` on his word, before any activation. (A scrap before approval is his "scrap round <L>"; the loop archives, rejects and unqueues in the same turn and does not stop.)

Not Luka's (the loop acts): the TEST rows, their Live flip, the exports and the swap (D2, D3); Attio fields and the list (D4); canaries (D5); the 4 campaigns DRAFTED (D6) and their activation via `activate` after READBACK and his first approved dispatch (D7); dev and prod deploys after dev passes (D13); test-day P and its restore; the stage-1 and exerciser archives (D11, D15); the F14.8 legacy resume; dispatch's own pause of a mismatched lead.
