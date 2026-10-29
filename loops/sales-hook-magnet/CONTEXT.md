# CONTEXT: sales hook x magnet, phase 1 build loop

The kickoff briefing for the build loop. The coordinator (W0, the main Claude Code session) and every worker (W1 to W7) read it first. Written 2026-10-26, after PRD revision 5.

- **Authority, highest first:** `spec/rulings-2026-10-24-26.md` (later entries win) > `spec/prd-full.md` (revision 5) > `spec/engineering-spec.md` §2 as patched in §3 below > the summaries in this file. If this file disagrees with prd-full.md, prd-full.md wins and the coordinator fixes this file.
- **Ids.** F1 to F26 and the criteria F#.n are prd-full.md's. Deliverable ids (BASE-0, PROBE-0, CFG-2, PLN-3, WV-1, DS-5, RA-2, ORC-CUR, SIG-H2, TEST-1, DOCS, INT-1) are engineering-spec.md §4's. Doors D1 to D18 are prd-full.md §6. A-numbers are prd-full.md Appendix A.
- **Line anchors.** Function names are authoritative; line numbers are hints. Lines are on origin/main `4c51b412` unless marked **base**. A **base** line is in a file that holds the 10-24 prod WIP (attio.py, schema.py, events.py, reply_agent.py, deploy/*): those lines are the shared checkout's, which become the F1.1 base commit. Find every anchor again by name in your own worktree.
- **Plain words, no em or en dashes,** in this file and in everything the loop writes.

## Contents

1. Where everything is, and the reading order
2. System overview and data flow
3. Canonical contracts (spec §2 with the revision-5 patches applied, plus the PRD-frozen interfaces)
4. Module map: files to create or change, and the patterns to mirror
5. Environments, commands, worktrees, deploys
6. Tests and the suite pin
7. Work breakdown: waves, deliverables, file ownership, merge order
8. Known traps from the code
9. Luka's hard rules for the build
10. Rollout at a glance, and the stop formats
11. Open items and answered questions

---

## 1. Where everything is, and the reading order

### 1.1 The loop folder: `/Users/lukaeric/.superset/projects/gtm-hub/loops/sales-hook-magnet/`

| Path | What it is | Use |
|---|---|---|
| `CONTEXT.md` | This briefing | Read first |
| `spec/rulings-2026-10-24-26.md` | Luka's rulings, verbatim from decisions.md. Later entries win; the 2026-10-26 entries at the end are newest | Read in full |
| `spec/prd-full.md` | PRD revision 5, the one full document: §1 problem, §2 journeys J1 to J6, §3 features F1 to F26 with criteria, §4 non-goals, §5 rollout, §6 doors, §7 open questions, Appendix A (A1 to A129, every delta against the spec) | The build target |
| `spec/engineering-spec.md` | §1 overview, §2 frozen contracts, §3 per-module notes, §4 deliverables, §5 DAG and ownership, §6 test plan, §7 safety, §8 traps, §9 DEC-0 (answered), §10 old done statements (replaced) | Contracts and deliverable verify lines |
| `spec/done-statements-draft.md` | Draft of the 9 phase-1 done statements (DS1 to DS9), the revised 3-wave plan and merge order, and the /goal condition | Read with the substitutions in §1.4 |
| `spec/gap-log.json` | 155 gaps from the gap hunts, all fixed into prd-full.md. Round 4 is the last ~35 entries | History only |
| `spec/critiques.json`, `spec/sections.json` | Earlier design rounds | History only |
| `spec/luka-questions-from-gap-hunt.json` | Questions the 10-26 rulings answered | History only |

To be created by W0 (F1.11, F2.7, F26):
- `evidence/` with `BASE-0/` (`base-sha.txt`, `prod-0-sha.txt`, `first-deploy-delta.txt`, `baseline-chase-prod.txt`), `PROBE-0.md`, `sheet-before/`, `sheet-after/`, `INT-1/inspect-before.txt`, `E2E-1/`, `E2E-2/`, `E2E-3/`, `approvals.md`, `deploys.txt`, `P-changes.md`, and one text file per criterion or deliverable (`F#.n.txt`, `<ID>.txt`).
- `digest.sh` (read-only, F26.1), `sheet_compare.py` (read-only, F2.7), a GOAL file, and a `.gitignore` for `*.zip`.

The loop folder is untracked in the shared checkout until F1.11 commits it to main. A worktree made from origin/main before that commit does not have it. Commit F1.11 before creating worker worktrees.

### 1.2 Repo docs the build touches or reads

- `context/process/decisions.md`. origin/main holds the 10-25 entries (commit 4c51b412). The 10-26 entries are only in the shared checkout's uncommitted copy; the loop folder's rulings file is the copy agents read.
- `context/process/batch-runbook.md`, `context/process/box-batch-prompt.md`, `context/process/workflows/batch/` (Claude Code system), `context/process/workflows/batch-cursor/` (Cursor system: `AGENT-round.md`, `AGENT.md`, `README.md`, `prompt-for-grok-round.md`).
- `context/strategy/campaign-copy-2026-10.md` (the copy doc; W5 appends the per-lead section), `context/strategy/outreach-copy-principles.md`.
- `context/process/19-firm-reply-rule.md`: the deferred firm-reply design. origin/main also has `19-exa-cost-trim.md`; the spec's rename to 21 stands (A11). Out of scope otherwise.
- `tools/ingest/CLAUDE.md`, `tools/planner/CLAUDE.md`, `tools/research/CLAUDE.md`; `tools/ingest/docs/fast-reply.md`, `tools/ingest/docs/webhooks.md`.
- `.claude/skills/human-copy/SKILL.md` and `.claude/skills/outreach-hooks/SKILL.md`: the repo copies. The writer prompt points at the repo copy, never at `~/.claude`.
- `context/reply-agent/` (voice, playbooks, `assets.json`): must stay unchanged by the loop (F16.8).
- `tools/linkedin/convex/_generated/ai/guidelines.md`: only if someone touches Convex code. Nobody should; the 10-23 LinkedIn fixes are committed as-is with no Convex deploy (F1.9).

### 1.3 Research directories

All of these are untracked in the shared checkout `/Users/lukaeric/.superset/projects/gtm-hub` and are not on origin/main. A worker in a fresh worktree must read them by absolute path in the shared checkout.

| Directory | What it holds | Who needs it |
|---|---|---|
| `context/research/pm-job-sources-2026-10-25/` (`recommendation.md`, `verified-findings.md`) | Where PMs post leasing jobs: Indeed 83%, LinkedIn 59%, both 98%. The H2/H92 source decision | W3 (SIG-H2) |
| `context/research/sales-drawing-board-2026-10-25/` (`brief.md`, `critic.md`, `verified-findings.md`) | The redesign brief | W0 |
| `context/research/sales-hooks-2026-10-25/`, `sales-magnets-2026-10-25/` (`shortlist.md`, `all-candidates.json`, `critic-scores.json`) | Hook and magnet candidates. The research hook variants (talk, news quote, post, award) were rejected as forced | W0 for TEST copy |
| `context/research/hook-magnet-migration-audit-2026-10-25/` (`brief.md`, `verified-risks.md`) | Migration risks | W0 |
| `context/research/outbound-system-map-2026-10-25/` (`system-map.md`, `gaps.md`) | The whole outbound system mapped | All |
| `context/research/firm-stop-2026-10-25/` | Firm-level reply rule research (deferred) | Nobody in phase 1 |
| `context/research/muse-keylead-2026-10-24/` | Tim's Muse data: a cheap first yes and proof inside the message work | W0 for TEST copy |
| `context/research/research_notes/Warm reply sales playbook/reply-queue-findings-2026-10-24.md` | Reply-queue findings (6 of 19 sales repliers took us for a renter) | W3 (verifier task), W6 |

### 1.4 Superseded: do not build from these

- The scratchpad PRDs (`prd-r3.md`, `prd-fix-r1.md` to `prd-fix-r4.md`, `prd_r2.md`): replaced by `spec/prd-full.md` revision 5.
- `spec/done-statements-draft.md` is marked SUPERSEDED by `spec/done-statements.md` (revision 5), which already uses the pairs below. Its test content is revision 4; if it is read for history, substitute:
  - pair lines `H3x11, H1x11, H1x24` (stages 1-2) become `H90x90, H90x91, H91x90, H91x91`;
  - `H3x11, H2x11` (stage 3) become `H93x90, H93x91, H92x90, H92x91`;
  - "N3:N7 reads listing, hiring, none, none, listing" becomes "Signal is set on H90 none, H91 listing, H92 hiring, H93 none only; Luka's rows keep a blank Signal" (F2.2);
  - `cat evidence/sheet-overwrites.md` becomes the F2.7 compare (`Luka's cells changed: 0`);
  - "the H1→H2 swap" becomes "H90 and H91 out, H92 and H93 in" (F2.6).
  - PRD §5 lists done statement 9 (F16.16, the Slack card sections) on its own; the draft folds it into DS6 and DS7. The coordinator reconciles the numbering before writing the GOAL file.
- engineering-spec.md places that prd-full.md overrides (the full list is Appendix A):
  - §1.2 and RA-2/RA-4b "🧲" thread lines (`🧲 Magnet needed …`, `🧲 Magnet delivered by …`, `🧲 <hook> → magnet <id>` on the parent card): withdrawn. No extra Slack lines at all (F19.3). The parent card gets Hook and Magnet sections instead (F16.16).
  - §2.11 "created DRAFTED. Luka activates in the UI, never code": the loop activates through `sales_campaigns activate` only (F14.4, D7).
  - DS-8 `activate --campaign-id ID --apply` for dev only: replaced by the F14.4 activate contract.
  - CFG-1 "fill H1=listing, H2=hiring, H3=none, H4=none, H5=listing" and COPY-0 (Luka's H1/H3/H4, magnet 24's shifted row, magnet 10): withdrawn. The loop writes only its own TEST rows (A103, A125).
  - BASE-0 banner text: keep origin/main's existing headline (it carries the grep key `HOLD (Luka, 2026-10-25)`) and add the exception line (F25.1).
  - RA-4b gate and refusal texts that mention an attachment: a delivered magnet is a link, never an attachment (A6).
  - §6.2 to §6.4 (stages), §9 (DEC-0, all answered), §10 (done statements): replaced by PRD §5 and §7.
- The cached sheet dumps in the scratchpad (`sheet-*.json`, `Hooks.json`, `Lead magnets.json`, …) are from 2026-10-25 17:11 and stale. Read the live sheet.

### 1.5 Memory files

Folder: `/Users/lukaeric/.claude/projects/-Users-lukaeric--superset-projects-gtm-hub/memory/`. The index is `MEMORY.md`.

| File | Why it matters here |
|---|---|
| `sales-redesign-design.md` | The 10-25 design, the two phases, "dont overcomplicate", criteria live in the sheet |
| `lead-magnet-rules.md` | A magnet earns a reply first; one concrete line, then a clear yes; the sheet id |
| `no-api-models.md` | Writer and verifier are subscription agents only; Jev and the reply agent are the exceptions |
| `two-batch-systems.md` | Keep both systems working; one round at a time; the strict Cursor relay line |
| `deploy-from-clean-worktree.md` | deploy.sh zips the working tree; deploy from a clean worktree of the commit |
| `sheet-no-delete.md` | Never delete a sheet row or cell; "drop" means Status Dropped |
| `short-company-names-in-copy.md` | Never a company's full name in any email; enforce in code |
| `followups-no-opt-out.md` | No opt-out line in any email (2026-10-21) |
| `falsify-contract-by-hand-first.md` | One cheap live call before building on a vendor contract (PROBE-0) |
| `lead-eye-check-before-ship.md` | Read every outbound path as the recipient before prod |
| `no-new-process-without-luka.md` | Build only what is specified; ask for anything new |
| `gsheets-crm-helper.md` | Sheet writes go through `~/bin/gsheets` as crm@naironai.com, never the Drive MCP |
| `outreach-copy-voice.md`, `problem-first-copy.md`, `five-step-hamburger-copy.md` | Voice rules for the TEST copy |
| `instantly-step-delay-semantics.md` | `delay` is the wait after a step: [3,5,0] means day 0/3/8; seed-test every new sequence |
| `claude-code-batch-failure-modes.md`, `batches-run-as-workflow.md`, `batches-tab.md` | Batch-system facts for the stages |
| `fast-reply-system.md`, `chase-system.md`, `booked-conversations.md` | Reply agent, chase and booking facts |
| `delegate-execution-to-cheaper-models.md` | Sonnet/Opus workers execute; the main session orchestrates |

### 1.6 Reading order

**Coordinator (W0):**
1. This file, all of it.
2. The rulings, in full.
3. prd-full.md in full. Start with "How to read the acceptance criteria" and the shared checks (PERSON, ENROLL, HISTORY, THREAD, SLACK, READBACK, P-CELLS, LAMBDA, LOOPDIFF), then §5, §6, Appendix A44 and A125.
4. engineering-spec.md §2 to §8.
5. The memory files in §1.5.
6. done-statements-draft.md, with the §1.4 substitutions.

**Worker W<n>:**
1. This file: §0 to §3, your row in §7, §8, §9.
2. The rulings: the 2026-10-25 build entries and every 2026-10-26 entry.
3. prd-full.md: "How to read", the features for your W-id (the §7.2 tables here), and A44 and A127 (ownership).
4. engineering-spec.md §3 notes for your modules and §4 for your deliverables (use §3 of this file for the contracts, since it carries the revision-5 patches).
5. The anchor files named for your modules in §4.

**Verifier agents:** prd-full.md "How to read" (Re-checks are read-only; the VERIFY return form, F26.5), then the one criterion under check. Never `--apply`, never a deploy, never a Send, and never a Lambda invoke except `{"kind":"outreach_copy"}` and `{"kind":"health"}`.

---

## 2. System overview and data flow

### 2.1 What changes and what doesn't

| Area | Change |
|---|---|
| Sales email lane (L1 to L4) | Fully new. Email 1 = one hook line written per person by a subscription agent, plus one magnet line sent word for word from the sheet, inside a fixed frame. A second, fresh agent verifies it. Luka approves every email 1 in Attio. Emails 2-3 are pre-written per magnet in the sheet and filled by code. 4 new Smartlead campaigns (one per level) carry 4 per-lead variables |
| Config | New. The Outreach Copy sheet is exported to a validated YAML in git and S3. Batches refuse to start on a stale export |
| Planner | Still chooses the lane (Share %, Fallback). Magnet rows ask for listing research when a Live pair needs it. Picks carry `tried_magnets`. A person with no fitting pair takes the Fallback in the walk (`magnet_fit`) |
| pick.py | Any past firm can be picked again (the 90-day rule protects each person). Firms in a round waiting for approval are held. Ranking uses the real day. Re-picked firms are not searched again. Freshness gate and coverage preflight run before any spend. `--accounts N` sizes test rounds |
| Dispatch | One approval, one dispatch per batch, all lanes together, as today. New per-lead path: the exact approved text, 4 Smartlead variables, never the same magnet twice, ids written on the enrollment, each push read back at once and a mismatched lead paused. Approved emails never expire |
| Reply agent | Magnet-aware replies: a clean magnet yes auto-sends "on it" plus a call offer after 3 minutes, times start on or after the date the magnet's Reply context allows; a "Magnet needed" Attio list; a chase magnet track (day-3 delivery draft with `[MAGNET LINK]`, Send refused until it is replaced). The parent Slack card gains Hook and Magnet sections |
| Podcast, advice, content, LinkedIn, the 721 paused old-sales leads | No change. Same copy, code paths, payloads and prompts (regression tests pin it) |
| Firm-level reply rule | Deferred, out of scope |
| The batch HOLD | A banner only, no code gate. It stays up after phase 1 goes live, until phase 2 content is final |

### 2.2 Data flow

```
Outreach Copy sheet (1wXhVf7yY5whP6cWdYVqyMYGA09vVfwzip6xINK9RON8)
  tabs read: Hooks, Lead magnets, Hook x magnet, Follow-up assets (SALES sections only)
  phase 1: the loop edits only its TEST rows (H90+, 90+); Luka's rows are never edited
     |
     |  python3 -m tools.ingest.outreach_copy export --apply      (from ../gtm-hub-live)
     v
context/strategy/outreach-copy.yaml (committed to main)  ==  s3://<bucket>/{dev,prod}/outreach-copy/latest.yaml
     |                                                             |
     | outreach_copy.load()                                        | magnet_context.load() via store.get_text (5-min cache)
     v                                                             v
BATCH (Claude Code v5 | Cursor round.py + batch.py)          gtm-reply-agent(-dev)
 1 outreach_copy check -> FRESH  (pick.py --apply enforces it again)
 2 pick.py: freshness gate, pairs preflight, open_ids hold, real-day rank, --accounts N,
   find.txt = never-searched firms only; pick files committed and pushed to main
 3 find.sh -> bank.py --apply -> [hiring --cohort, once per round, only if a Live hook has signal hiring]
 4 per batch: plan p2 (magnet rows ask listing facts) -> listings R1 -> contact rounds -> frozen final plan
   (the hiring facts file is in every planner plan --facts call; magnet_fit drives the Fallback)
 5 email1 prepare --batch B  (code: pairs.fit + pairs.assign -> one (hook, magnet) per sales pick; prompts)
 6 WRITER agent (hook line only)                       || hooks pipeline (podcast/advice/LinkedIn) unchanged
 7 email1 ingest -> verify-prepare -> VERIFIER agent (pass / fix / hold) -> verify-ingest (code re-check gates)
   -> tools/research/runs/<RUN>-email1-verified.json
 8 review render ROUTING --vars <verified> --apply -> Attio person: send_vars (hidden ids), review_email, hook_status=draft
 9 report: hook x magnet table, Config line, check 7 "Email 1 rules", then the two required tables
     v
Luka reviews in Attio "To approve", edits or rejects, names any magnet swap (-> set-magnet), says "approved"
  -> approve_drafts.py <PD> <B> --apply -> DRY_ONLY=1 dispatch.sh -> dispatch.sh <PD> <B> (every lane, once)
     v
dispatch per-lead path: parse review_email -> {subject_1, email_1} + send_vars {email_2, email_3}
  -> smartlead.lead_body (email_1..3 through html_field) -> 1 of 4 campaigns sales/Leasing/L{4,3,2,1}/<persona>/11-250/magnet
  -> read back at once (GET /leads/?email=); mismatch -> pause_lead (fenced), outcome Paused, push:readback_paused
  -> Attio campaign_enrollments row + hook_id, magnet_id, config_version
     v
READBACK <B> all equal -> the loop runs sales_campaigns activate (after Luka's first approved magnet dispatch)
     v
Smartlead: step 1 {{subject_1}}/{{email_1}} day 0 · step 2 {{email_2}} day 3 (same thread) · step 3 {{email_3}} day 8
     v reply webhook (account-wide) -> gtm-ingest -> gtm-reply-agent
reply agent: magnet_ref = enrollment ids, else send_vars -> thread cache; prompt block (Reply context + Reply notes + named assets)
  clean magnet yes -> "on it" + call times from times_from, auto-sent at +180 s; thread `magnet` record; Attio "Magnet needed"
  question / hook reaction / doubt -> draft in the lead's thread for Luka (Edit, Send)
  chase (weekdays 13:00 UTC): on draft_due, delivery draft with [MAGNET LINK] -> Send refused while it is there
  -> Luka Edit (pastes the link) + Send -> delivered -> list entry removed -> 2/5/10/20 nudges counted from delivery
```

### 2.3 Batch stage order (the same on both systems)

1. `python3 -m tools.ingest.outreach_copy check` prints FRESH. Cursor: inside `batch.py check`. Claude Code: runbook step 0. `pick.py --apply` enforces it again in code.
2. `pick.py --apply`: freshness gate, then pairs preflight, then open_ids hold, then real-day ranking, then pre-check, then cohorts, then find.txt (never-searched firms only). Commit and push to main.
3. `find.sh` and `bank.py --apply`, unchanged.
4. Hiring, once per round, only when a Live sales hook has signal `hiring`. Otherwise it prints `hiring: off` at $0.
5. Per batch: plan p2, then listings, presence and contact rounds, then the frozen final plan. Unchanged, except that magnet rows add listing names to facts-needed and the hiring facts join every plan call.
6. `email1 prepare --batch B`, then the writer job (parallel with identify), then `email1 ingest` and `email1 verify-prepare`, then the verifier job (parallel with the hook writer), then `email1 verify-ingest`.
7. Hook judge, hooks stamp, then `review render --vars <verified> --apply`, then batch_index, then the report.
8. After the batch: Luka's one verdict, then `set-magnet` for any swap he names, then approve_drafts, then the DRY_ONLY gate, then one dispatch per batch, then writeback, then READBACK.

### 2.4 The phase-1 test content (coordinator decision 2026-10-26, applied in F2)

Inside Luka's "Claude creates the test rows in the sheet, flips them Live and runs the export during the build, without stopping for Luka" and "Test content: 2 hooks and 2 magnets", plus the newest 10-26 entry ("test some other, more compatible combinations": across the stages, rotate TEST combinations that naturally fit, together exercising the listing signal, the hiring signal, a no-signal direct hook and a who-I-am hook, plus a no-work and a work-promising magnet, never more than 2 hooks and 2 magnets Live, all 4 levels covered; prd-full A129):

- **Dedicated TEST rows only.** Hook ids H90+, magnet ids 90+, asset ids 90+. Every TEST name starts `TEST · `. Luka's rows (hooks H1 to H8, magnets 1 to 24, his follow-up assets) are never edited, not one cell, the new Signal and Link cells on his rows included. They stay Idea through phase 1.
- **Placement.** On each tab, the TEST rows go below Luka's last row, under a new section row (column A blank, column B `SALES`), so no existing row moves. On Hook x magnet, the TEST hook rows go at the bottom and the TEST magnet columns at the right, with `SALES` in row 1 above them.
- **Exactly 2 TEST hooks and 2 TEST magnets Live at any time.** Every level L4 to L1 always has an always-fit pair.
- **Rows to create** at Step 1, all as Idea first: hooks H90, H91, H92, H93; magnets 90, 91; asset 90. The Step-1 flip makes H90, H91, 90, 91 and asset 90 Live; H92 and H93 stay Idea until the swap.

| Row | Name | Status by stage | Settings |
|---|---|---|---|
| H90 | `TEST · Direct` | Live from Step 1 through stage 2; Idea after the swap | Signal none, levels L4, L3, L2, L1, no criteria. The always-fit hook through stage 2; it carries coverage for every level then |
| H91 | `TEST · Slow listing` | Live from Step 1 through stage 2; Idea after the swap | Signal listing, `listing_days: 30-69`, levels L4, L3, L2 |
| H92 | `TEST · Hiring leasing agents` | Idea until the swap before stage 3; then Live | Signal hiring, `posted_within_days: 30`, `title_has: leasing agent, leasing consultant`, levels L4, L3, L2 |
| H93 | `TEST · Who I am` | Idea until the swap before stage 3; then Live | The who-I-am hook. Signal none, levels L4, L3, L2, L1, no criteria. Subject `leasing calls`. Example hook line, in Luka's voice and without the word "ai": "I run a small property management company for my family's units, and a company that answers leasing calls and books tours for other property managers." The always-fit hook in stage 3; it carries coverage for every level then |
| 90 | `TEST · Walkthrough link` | Live | The yes that needs no work: what they get already exists (asset 90's link). Levels L4 to L1, no criteria, placeholders only from {first_name, company} |
| 91 | `TEST · Custom after-hours check` | Live | The yes that promises work, delivered as a link within 5 days. Its Copy and Reply context state the 5-day delivery. Levels L4 to L1, no criteria, placeholders only from {first_name, company} |
| asset 90 | `TEST · Demo walkthrough` | Live, SALES | Link `https://naironai.com/demo` (the link F18.6 pastes) |

- **Ticks**, written at creation: H90 x 90, H90 x 91, H91 x 90, H91 x 91, H92 x 90, H92 x 91, H93 x 90, H93 x 91. While a hook is Idea its ticks make no Live pair. Each pair is chosen so the hook and the magnet read naturally as one email.
  - Stages 1-2 run 4 pairs: `H90x90`, `H90x91` (L4 to L1), `H91x90`, `H91x91` (L4 to L2).
  - Stage 3 runs 4 pairs: `H93x90`, `H93x91` (L4 to L1), `H92x90`, `H92x91` (L4 to L2).
- **The swap before stage 3:** H90 -> H93 and H91 -> H92, two hooks out and two in: H90 and H91 to Idea, H93 and H92 to Live (four Status cells, one write, so never more than 2 hooks and 2 magnets Live), then the F2.7 compare, STALE, `export --apply` (F2.6). Coverage on all 4 levels holds through H93. H90 and H91 stay in the YAML as Idea, so stage-1 and stage-2 leads still resolve. The s3 exerciser then runs H93x90, H93x91, H92x90 and H92x91.
- Every TEST hook has a Subject and Reply notes; no Subject names the listing. Every TEST magnet has Copy, Email 2, Email 3, and a Reply context that names `[asset 90]` and says to offer call times from the deliver-by date on (the timing rule lives in the sheet, never in code).
- Code treats TEST rows like any other SALES row. Nothing in code looks at the `TEST · ` prefix or the 90+ ids. The prefix lives only in name cells, which prospects never see. No copy cell says "test".
- The copy cells are Claude's drafts and "needs eyes" for Luka. The plumbing never depends on their wording.

**AMENDMENT (2026-10-28, Luka).** Stage 2a in fact ran on a narrower, different test set than the table above, per `context/process/decisions.md` 2026-10-28 ("stage-1 quality read of the hook x magnet test"):
- "TEST set (phase 1): H90 Direct (L4, L3 only), H91 Slow listing (L4-L2), H92 Direct hiring (stage 3), magnet M92 Direct pitch + video (\"If we don't make you money, we don't get paid.\"). Pairs H90xM92, H91xM92, later H92xM92. Production gets more hooks/magnets later." — H90's levels narrow to L4/L3 only here (the table above still shows L4-L1), and the magnets that actually ran were 92 and 93, not 90/91.
- Luka 2026-10-28 ~15:30Z: M93 "TEST · Direct Question + Video" is in the test with M92; M92's copy is allowed to say "ai" ("the sheet's own words win"), and the writer still never adds "ai" itself.
- Luka 2026-10-28, AskUserQuestion: "moving forward maximum of 10 drafts. no need for more" (a 10-draft cap per round); "L4 + L3 only" (no L1/L2 test accounts or canaries for this round). M92's yes auto-reply was first answered "Auto-reply sends the link" — superseded the same day (~16:10Z) by "Draft in Slack, I send (Recommended)": no reply on a magnet thread auto-sends, a yes included; every one goes out as a Slack draft Luka sends. See the §3.13/§3.14 amendment below.
- H92 x M92 is named "Stage 3" (not stage 2a).

**AMENDMENT (2026-10-29, Luka, AskUserQuestion, "DS9 stage 3").** The swap described above (H90 -> H93, H91 -> H92) never ran; H93 "stays Dropped". The actual stage-3 ruling: "H92 + H90 (Recommended)" (H92 hiring for firms hiring a leasing agent, H90 Direct for everyone else; H91 back to Idea; H93 stays Dropped). Magnets stay M92 + M93. Stage-3 pairs are H90x92, H90x93, H92x92, and H92x93 only if Luka ticks it (he has named only H92xM92 so far; LEDGER.md W5t). Round size: "8 accounts, cap 10 drafts (Recommended)". Lanes: "Sales only (Recommended)" (other lanes' Campaigns rows to Planning for the round, as in sm-s2).

### 2.5 Phases and stages

- **Phase 1 (this loop):** the plumbing end to end, proven with TEST content, shipped to production. The done statements are phase 1 only.
- **Phase 2 (after Luka is happy in production):** the final hooks, magnets and a matrix that covers every persona. Lifting the HOLD (D16) and the real P totals (D17) are phase 2.
- **Rollout:** Step 0 (base) → Step 1 (build and integrate, live setup) → Stage 1 (dev, Claude Code, 1 batch of 10 plus the pair exerciser, nothing sent to prospects, then archived) → Stage 2a (prod, Claude Code, 10 accounts, full lanes, one dispatch after Luka's approval, activation) → Stage 2b (prod canary leg) → the TEST hook swap → Stage 3 (prod, Grok/Cursor, 10 accounts) → go-live (banners reworded, HOLD stays). Details in §10.

---

## 3. Canonical contracts

This is engineering-spec.md §2, copied, with every revision-5 clarification from prd-full.md applied inline. Lines starting **Rev 5** are the patches, each with its feature or A-number. **Rev 6** lines are Luka's 2026-10-28 rulings (says_ai downgraded to a warning; magnet ids accept an optional leading M/m, dropped on input). §3.14 adds the interfaces prd-full.md freezes outside spec §2. Build against this section.

### 3.1 Single-source names (spec §2.1)

| Name | Value | Owner module |
|---|---|---|
| Config module | `tools/ingest/outreach_copy.py` (stdlib only, relative imports only, never imports tools.planner/tools.research) | W1 |
| Config CLI | `python3 -m tools.ingest.outreach_copy export\|check\|show` (impl `outreach_copy_cli.py`) | W1 |
| `YAML_PATH` | `context/strategy/outreach-copy.yaml` (env `OUTREACH_COPY_PATH` overrides) | outreach_copy |
| `CONTRACT_DOC` | `context/strategy/outreach-copy-contract.md` | outreach_copy |
| `S3_LATEST` | `outreach-copy/latest.yaml` under prefix `dev/` or `prod/` (no versions/ keys) | outreach_copy |
| `EMAIL_1_FRAME` | `'Hi {{first_name}},\n\n{{hook}} {{magnet}}\n\nBest,\nLuka'` (in the version hash). **Rev 5:** confirmed by Luka 2026-10-26: hook line and magnet line in one paragraph, no opt-out line | outreach_copy |
| `MAGNET_PLACEHOLDERS` | `{'first_name','company','listing_name'}`; aliases firstName/firstname→first_name, companyName/company_name→company | outreach_copy |
| `SUBJECT_PLACEHOLDERS` | `{'first_name','company'}` | outreach_copy |
| `SIGNALS` | `('none','listing','hiring')` | outreach_copy |
| `LEVELS` | `('L4','L3','L2','L1')` | outreach_copy |
| `MAGNET_TOKEN` | `'magnet'`; `is_magnet_campaign(name)` = raw last `/` token, lowercased, == 'magnet' (never via use_case_token) | `tools/ingest/sales_send.py` (W4) |
| `models.MAGNET_USE_CASE` | `'magnet'`: a copied constant, with a test pinning it equal to `sales_send.MAGNET_TOKEN` | W2 |
| `PER_LEAD_VARS` | `('subject_1','email_1','email_2','email_3')`. `copy_doc.PER_LEAD_TOKENS` is pinned equal | sales_send |
| Hidden send_vars keys | `SV_HOOK='_hook_id'`, `SV_MAGNET='_magnet_id'`, `SV_CONFIG='_config_version'`, `SV_BATCH='_batch'`; existing `dispatch.SV_CAMPAIGN='_campaign'` | sales_send |
| Enrollment fields | `hook_id`, `magnet_id`, `config_version` (Attio text, create-only) | W5 schema |
| `E2E_ADDRESS_RE` | `^[a-z.]+\+e2e-[a-z0-9-]{1,48}@(naironapp\|naironteam\|naironworks\|getnairon)\.com$`, `is_e2e(email)` | sales_send |
| Prod campaigns | `sales/Leasing/L4/C-suite/11-250/magnet`, `sales/Leasing/L3/Head/11-250/magnet`, `sales/Leasing/L2/Manager/11-250/magnet`, `sales/Leasing/L1/Agent/11-250/magnet` | W5 |
| Dev campaigns | `dev-e2e/sales/magnet` (3 steps), `dev-e2e/sales/render-check` (1 step). **Rev 5:** also `dev-e2e/sales/unpush-check` (never activated, F15.9), `dev-e2e/sales/readback-check` (ACTIVE, 24/7, F15.11), and the hand-made probes `dev-e2e/sales/probe` (PROBE-0 line 1) and `dev-e2e/sales/probe-paused-g`, `-paused-m`, `probe-active-g`, `-active-m` (F14.8) | W5 (probes: W0) |
| Writer/verifier CLI | `python3 -m tools.research email1 prepare\|ingest\|verify-prepare\|verify-ingest`. **Rev 5:** `prepare --batch B` is required (F11.10) | W3 |
| Prompt/response files | `tools/research/runs/<run_id>/prompts/email1-NN.md`, `responses/email1-NN.json`, `prompts/verify1-NN.md`, `responses/verify1-NN.json` | W3 |
| Verified file | `tools/research/runs/<run_id>-email1-verified.json` | W3 |
| Cursor job kinds → subagents | `email1`→`batch-email1-writer`, `verify1`→`batch-email1-verifier`, both `model: grok-4.7[fast=false]` | ORC-CUR (W1) |
| Attio list | slug `magnet_needed`, name `Magnet needed`, parent `people` | W7 |
| Dev overlay | `s3://<bucket>/dev/e2e/leads.json`, env `DEV_FIXTURES_OVERLAY_KEY` (dev Lambda only) | W6 |
| Kill switch | Lambda env `MAGNET_REPLY=on\|off` (default on). **Rev 5:** a switch's live value survives later deploys; off to on needs `--switch-on` (F21.10). `GTM_COMMIT` env stamps the deployed sha | W6/W7 |
| **Rev 5** `RETIRED_SALES_CAMPAIGNS` | `4086413, 4091651, 4091654, 4091659, 4086417` (the 5 legacy email sales campaigns); any Email push into one is held `push:campaign_retired` (F15.12) | sales_send (W4) |
| **Rev 5** Canary helper | `tools/ingest/canary.py` `is_canary(email, company_name)`: True only when `is_e2e(email)` AND the company is `Nairon E2E Canary` (F22) | W5 |
| **Rev 5** Delivery slot | `chase.MAGNET_SLOT = '[MAGNET LINK]'`; Send refusal is its own check `delivery_refusal`, never inside `send_refusal` (F18) | W7 (const), W6 (check) |
| **Rev 5** Report resolver | `tools/ingest/report.py` `newest(kind, batch)`, `all(kind, batch)`, kind ∈ {review, dispatch} (F23.7) | W4 |

### 3.2 Sheet contract (spec §2.2)

**Tabs read:** `Hooks`, `Lead magnets`, `Hook x magnet`, `Follow-up assets`.
**Tabs not read:** `How it works`, `Interested replies`.

**Header row** is the first row whose column A is `#`. Headers are matched by name, never by position:
- lowercase the text;
- drop any `(...)`;
- collapse spaces, `_` and `-`;
- strip.

This is the same rule as `tools/planner/sheet.py` (`_norm_header`, :419). A header that is read but missing is an error; a header that appears twice is an error.

**Section rows:** column A blank and column B one of SALES, PODCAST, CONTENT, ADVICE. The section sets the approach for the rows below it. Rows above the first section are guidance and are never exported (today: magnet #15 "HOW WE ASK"). Only SALES rows are exported (`EXPORTED=('sales',)`). Every exported row carries `approach: "sales"`.
- **Rev 5 (F3, F2.7):** a section row may appear twice in a tab (Luka's SALES block, then the TEST block under a second `SALES` row at the bottom). Each row takes the section above it. A test_outreach_copy case covers rows under a second SALES row.

**Hooks**

| Normalised header | Field | Rule |
|---|---|---|
| `#` | id | `^H\d+$` |
| `hook` | name | |
| `subject` | subject | Required on Live rows. Placeholders ⊆ SUBJECT_PLACEHOLDERS. No "ai". |
| `approach` | must equal the section | |
| `status` | idea / live / dropped | case-insensitive |
| `signal research must find` | signal_text | prose, given to agents |
| `levels` | tuple in LEVELS order | Live: non-empty, tokens in L1-L4 |
| `criteria` | criteria_text, parsed into criteria | grammar below |
| `how to write it` | how_to_write | Required on Live rows |
| `example` | example | |
| `reply notes` | reply_notes | Blank on a Live row is a warning |
| `signal` (**NEW**, appended after `Luka call`) | signal ∈ SIGNALS | Required on Live rows. Dropdown: none, listing, hiring. |

Ignored: Evidence, Luka call.

**Lead magnets**

| Normalised header | Field | Rule (Live rows) |
|---|---|---|
| `#` | id | `^\d+$` |
| `lead magnet` | name | |
| `status` | | |
| `what they get` | what_they_get | |
| `copy` | copy | Required, single line, sent word for word, no "ai" |
| `email 2` | email_2 | Required, ≥40 chars, ends in `.`, `?` or `!` |
| `email 3` | email_3 | same as email 2 |
| `reply context` | reply_context | Required |
| `levels` | levels | non-empty |
| `criteria` | criteria | only the `listing_days` key |

`placeholders` is derived from copy + email_2 + email_3, and must be ⊆ MAGNET_PLACEHOLDERS after aliases.

**Rev 6 (2026-10-28, Luka):** a Lead magnets `#` id (and a Hook x magnet column id) also accepts one optional leading `M`/`m`, dropped on input (`M92` -> `92`; Luka renamed the sheet's TEST magnets 90-93 to M90-M93). Output is unaffected: the stored id, the YAML and every downstream reference stay unprefixed, so the output contract is unchanged.

**Rev 5 · asset references (F3, A21).**
- A Reply context names an asset with the token `[asset <id>]`: case-insensitive, regex `\[asset\s+(\d+)\]`, any number of times, placed where the prose says when to use the asset. Bare numbers ("5 days", "18 units") are never read as ids.
- Each magnet gains a derived `assets: ["12", …]`.
- Errors on a Live magnet: `oc:asset_unknown` (no such id), `oc:asset_not_sales` (not in the SALES section), `oc:asset_dropped`, `oc:asset_no_link`.
- A named asset may have any status except Dropped. A status outside idea/live/dropped (today asset 5's `Only after a pilot`) gives the warning `oc:asset_status_unknown`, never an error, and the asset can still be named.

**Hook x magnet**
- Row 1 holds the approach group labels, forward-filled.
- In the `#` row, columns C onward are headed `<id> · <name>`. The id is the leading digits. A name that doesn't match is a warning.
- Hook rows: column A is the hook id; each cell is TRUE, FALSE or blank (case-insensitive).
- A tick between a sales and a non-sales row is the error `oc:tick_cross_approach`.
- **Rev 5:** the TEST magnet columns sit at the right with `SALES` in row 1 above them; the TEST hook rows sit at the bottom under a second `SALES` section row.

**Follow-up assets** (SALES section)

| Header | Field |
|---|---|
| `#` | id |
| `follow-up asset` | name |
| `what it is` | what |
| `when we send it` | when |
| `who it's for` | who |
| `status` | status |
| `link` (**NEW**, optional, appended) | link |

Ignored: Evidence, Source, Luka call.

**Criteria grammar.** The cell is blank, or holds `key: value` lines (separated by newline or `;`):
- `listing_days: MIN-MAX`: integers, 1 ≤ MIN ≤ MAX ≤ 365. Required on Live hooks with signal listing. Allowed on magnets.
- `posted_within_days: N`: 1-90. Required on Live hiring hooks.
- `title_has: a, b`: required on Live hiring hooks.
- `title_not: a, b`: optional on hiring hooks.
- Hooks with signal `none` must have no keys.
- Any other key or format on a Live row is the error `oc:criteria_bad`. On an Idea or Dropped row it is a warning.

**Rev 5 · criteria value shape (frozen, F3, A22).** `parse_criteria` returns exactly `{'listing_days': [min, max] (ints), 'posted_within_days': int, 'title_has': [lowercased str], 'title_not': [lowercased str]}`. A key that isn't set is absent. The values are written into the YAML as JSON scalars and lists. test_pairs and test_hiring use builder output, never hand-made dicts.

**Rev 5 · rows are never deleted (F3, A30).** The error `oc:row_removed` fires when a sales hook, magnet or follow-up asset id that is in the committed YAML is missing from the sheet. Fix text: `put the row back with Status Dropped (never delete a row: leads already sent it still need it)`. Dropped and Idea rows stay in the YAML, so in-flight leads still resolve.

**Rev 5 · two warnings (F3, A29, A54).**
- `oc:promise_over_5_days`: a Live magnet's copy or Reply context names a period over 5 days (`\b([6-9]|[1-9]\d)[- ]?days?\b`, `\bweeks?\b`).
- `oc:listing_window_outside_default`: a Live listing hook's `listing_days` goes outside 30-69. Only a warning: the sheet's range wins and the research follows it (F9).

**Sheet edits (spec CFG-1). Rev 5 (D2, F2, A125):** the loop does these itself as crm@ through `~/bin/gsheets`, with no Luka stop:
- Append `Signal` after `Luka call` on Hooks, as a ONE_OF_LIST dropdown (read the numeric sheetId with `gsheets sheet-id`). Fill it on the TEST hooks only: H90 none, H91 listing, H92 hiring, H93 none. Luka's hooks keep a blank Signal (required only on Live rows, so his Idea rows export clean).
- Append `Link` after `Luka call` on Follow-up assets.
- Append five rules after the last existing How-it-works rule: run the export after editing (batches refuse otherwise); what Signal means; the Criteria grammar; how to name assets in a Reply context (`[asset <id>]`) and that the Reply context says when call times may start; never delete a row (set it to Dropped).
- Nothing is inserted between existing columns, and no existing row moves.
- Then record the fixture `tools/ingest/fixtures/outreach_copy/live-2026-10-26.json` (FixtureSheet format, `tools/planner/sheet.py:104-151`).

### 3.3 YAML file (spec §2.3)

**Grammar.** dumps writes only these shapes and loads accepts only these:
- `#` comment lines at column 0, and blank lines;
- `key: <json scalar>`;
- `key: |-` plus a block indented 2 more. Used only for multi-line text where no line starts with whitespace or holds a tab; otherwise the text is a JSON string.
- `key:` plus a nested map or list;
- `- key: value` list-of-map items, with siblings at +2;
- `- <json scalar>`.

Indentation is 2 spaces. Every scalar is `json.dumps(ensure_ascii=False)`, so the file is valid YAML 1.2. PyYAML is absent on the laptop, in the Lambda and on the Cursor VM, so the stdlib parser is mandatory.

**Key order:**
1. a GENERATED banner (never edit; edit the sheet and re-export; contract = CONTRACT_DOC);
2. `schema: 1`;
3. `version: "oc-<10 hex>"`;
4. `exported_at: "YYYY-MM-DDTHH:MM:SSZ"`;
5. `source: {sheet_id, fingerprint: "sha256:<hex>"}`;
6. `email_1_frame`;
7. `hooks: [{id, name, approach, status, subject, signal, signal_text, levels, criteria, criteria_text, how_to_write, example, reply_notes}]`;
8. `magnets: [{id, name, approach, status, what_they_get, copy, email_2, email_3, reply_context, levels, criteria, criteria_text, placeholders}]`. **Rev 5:** plus the derived `assets` (F3). Its position is not frozen by the PRD; W1 places it right after `placeholders` and pins that order in the round-trip test;
9. `follow_up_assets: [{id, name, approach, status, what, when, who, link}]`;
10. `ticks: [["H1","24"], ...]`;
11. `live_pairs: [{key, hook, magnet, levels, always}]` (derived);
12. `coverage: {L4: {always: [...], with_facts: [...]}, ...}` (derived);
13. `warnings: [...]`.

**Hashes.** `canon = json.dumps(sort_keys=True, separators=(',',':'), ensure_ascii=False)`.
- `version` = `'oc-' + sha256(canon({schema, email_1_frame, hooks, magnets, follow_up_assets, ticks}))[:10]`. It is stored on every email.
- `source.fingerprint` = sha256 of the sheet cells the code reads only: the read columns of each row plus the whole matrix, right-stripped, with trailing blanks dropped. Edits to Evidence or Luka call don't change it.
- There is no integrity hash. `loads()` recomputes `version` from the content, and a mismatch raises `config:tampered`. That catches hand edits.

**Normalisation at export:**
- CRLF, CR, U+2028, U+2029 and U+0085 become `\n`.
- Lines are right-stripped; leading and trailing blank lines are dropped.
- Alias placeholders are rewritten to canonical names.
- Statuses and approaches are lowercased.
- Ids are strings; rows are sorted by id number.

### 3.4 outreach_copy Python API (spec §2.4)

```python
SCHEMA=1; SHEET_ID='1wXhVf7yY5whP6cWdYVqyMYGA09vVfwzip6xINK9RON8'
RANGES={'hooks':"'Hooks'!A1:Z300",'magnets':"'Lead magnets'!A1:Z300",
        'matrix':"'Hook x magnet'!A1:AZ300",'assets':"'Follow-up assets'!A1:Z100"}
class ConfigError(Exception): code, detail
  # codes: config:missing config:unparseable config:tampered config:schema config:invalid
  #        config:stale config:sheet_unreadable config:missing_value
@dataclass(frozen=True) Hook(id,name,approach,status,subject,signal,signal_text,levels,criteria:dict,
                             criteria_text,how_to_write,example,reply_notes)
@dataclass(frozen=True) Magnet(id,name,approach,status,what_they_get,copy,email_2,email_3,reply_context,
                               levels,criteria:dict,criteria_text,placeholders:tuple)
@dataclass(frozen=True) Asset(id,name,approach,status,what,when,who,link)
@dataclass(frozen=True) Pair(hook_id,magnet_id,levels:tuple,always:bool)   # .key -> 'H1x24'
@dataclass(frozen=True) Problem(severity,code,tab,row,column,message)
class OutreachCopy: version, exported_at, fingerprint, email_1_frame, hooks:dict, magnets:dict,
                    assets:dict, ticks:frozenset, warnings:tuple
  hook(id)->Hook|None; magnet(id)->Magnet|None          # any status
  live_pairs(level=None)->list[Pair]   # ticked, both live, level ∈ hook.levels ∩ magnet.levels; sort H#, then magnet #
  coverage()->{'L4':{'always':[keys],'with_facts':[keys]},...}
     # always = hook.signal=='none' and not hook.criteria and set(magnet.placeholders)<= {'first_name','company'}
     #          and not magnet.criteria
  live_signals()->set[str]               # signals of Live sales hooks that have >=1 live pair
  live_assets()->list[Asset]
read_sheet(client)->{'hooks','magnets','matrix','assets'}   # client has .get(a1)
fingerprint(raw)->str; build(raw, exported_at)->(OutreachCopy|None, list[Problem])
dumps(cfg)->str; loads(text)->OutreachCopy; load(path=None)->OutreachCopy
require_fresh(client, path=None)->OutreachCopy      # load, then read_sheet; fingerprint differs -> config:stale
placeholders(text)->list[str]; fill(text, values)->str   # strict: unknown/missing/blank -> config:missing_value
parse_criteria(text)->dict; validate_criteria(signal_or_None, c, *, magnet: bool)->list[str]
```

**Rev 5:** `Magnet` carries the derived `assets` tuple (F3). `parse_criteria` returns the frozen shape in §3.2.

**Validation codes.**

Errors on Live rows. The same check on an Idea or Dropped row is only a warning:
- `oc:tab_unreadable`, `oc:range_full`, `oc:header_missing`, `oc:header_repeated`
- `oc:id_bad`, `oc:id_duplicate`, `oc:status_bad`, `oc:approach_bad`
- `oc:levels_bad`, `oc:criteria_bad`, `oc:signal_bad`
- `oc:subject_missing`, `oc:subject_placeholder`
- `oc:says_ai`: regex `(?i)\b(ai|a\.i\.)\b`, checked on the subject and the copy
- `oc:em_dash`: U+2014 or U+2013 in subject, copy, email_2 or email_3
- `oc:copy_missing`, `oc:copy_multiline`
- `oc:email_missing`, `oc:email_looks_like_note`
- `oc:reply_context_missing`
- `oc:placeholder_unknown`, `oc:placeholder_syntax`
- `oc:matrix_header_bad`, `oc:matrix_unknown_hook`, `oc:matrix_unknown_magnet`
- `oc:tick_bad`, `oc:tick_cross_approach`
- **Rev 5:** `oc:asset_unknown`, `oc:asset_not_sales`, `oc:asset_dropped`, `oc:asset_no_link` (Live magnets); `oc:row_removed` (always an error, compared with the committed YAML)
- **Rev 6 (2026-10-28, Luka):** `oc:says_ai` (listed above) is a warning now, on every row including Live, never an error — "the sheet's own words win"; the email 1 writer still never adds "ai" itself. Output contract unchanged.

Warnings:
- `oc:no_section`, `oc:row_no_id`
- `oc:live_hook_unpaired`, `oc:live_magnet_unpaired`, `oc:pair_no_level`
- `oc:coverage_gap`: a level with no `always` pair
- `oc:reply_notes_blank`, `oc:matrix_name_mismatch`
- **Rev 5:** `oc:asset_status_unknown`, `oc:promise_over_5_days`, `oc:listing_window_outside_default`

**CLI (spec CFG-3), with the rev-5 patches (F3, F5, A28):**
- `export [--apply] [--label L] [--fixtures DIR --out PATH]`. On any error: a table (tab, row, column, code, message, fix), the run report, exit 1, nothing else touched. Summary: `outreach copy <v> · sales hooks N (live a · idea b · dropped c) · sales magnets M (...) · ticks T · live pairs P`, **Rev 5:** plus `live: <h> hooks · <m> magnets`, one line per pair, one asset line per Live magnet (`90 assets: 90`), `coverage: L4 ok|GAP · L3 … · L2 … · L1 …`, warnings, and a diff against the committed file by id and field. Dry run ends `DRY RUN: would write context/strategy/outreach-copy.yaml (new|changed|unchanged) and upload s3://<bucket>/{dev,prod}/outreach-copy/latest.yaml`.
- `--apply`, guarded. **Rev 5:** the guard is HEAD == origin/main after a fetch plus the 2 target paths clean; there is no branch-name check (the live worktree is on branch `live`); `commit_and_push` pushes `HEAD:main`. Order: S3 first (dev/ and prod/, `aws s3api put-object --content-type application/yaml`, get-object, sha256 compare; failure exits 4 with the repo file untouched), then an atomic write and a re-load, then `commit_and_push([yaml, report])` with message `outreach copy export <v>` (a push failure prints `!!! OUTREACH COPY NOT ON GITHUB`, exit 3). Unchanged version and fingerprint: re-check S3, print `up to date (<v>): nothing written`. Bucket = `$INGEST_BUCKET`, else `gtm-hub-ingest-` + the `aws sts get-caller-identity` account. Report `tools/ingest/runs/<date>-outreach-copy-<label>.json`.
- `check [--path P] [--s3] [--json P]`: first line `outreach copy: FRESH oc-… (exported …)` exit 0, `STALE …` exit 2, or `ERROR <code>: <detail>` exit 1; then `live sales pairs: N (keys)` and the coverage line; never refuses on coverage. `--json` writes `{status, version, exported_at, fingerprint, error_code, live_pairs, coverage, live_hooks:[{id, signal}]}`. `--s3` adds `s3 dev: match|differs|missing` and `s3 prod: …`; differs or missing exits 2. **Rev 5 (F5.6):** before printing STALE, check whether origin/main holds a newer export than the local checkout; if so print `your checkout is behind origin/main: git pull --ff-only` and exit 2, with no STALE line.
- `show [--path P] [--level L] [--version-only]`: offline.

### 3.5 Facts (spec §2.5; R1 account facts; scope account; `expires_at = found_at + 2 days`)

| Family | Names | Values | Producer |
|---|---|---|---|
| listing (existing) | `listing_category`, `listing_name`, `listing_days` | category ∈ with_days / no_days / none | `tools/research/listings.py` |
| hiring (new) | `hiring_category`, `hiring_title`, `hiring_board`, `hiring_city` (optional), `hiring_posted` | category ∈ hiring / none; board ∈ LinkedIn / Indeed; posted is YYYY-MM-DD | `tools/research/hiring.py` |

`tools/planner/models.py` gains `HIRING_CATEGORY`, `HIRING_FACT_NAMES` (the tuple above) and `MAGNET_USE_CASE`. Hook-line facts such as `listing_days` and `hiring_title` appear only in the model-written hook line, never in copy cells. `hiring_posted` never appears in any copy.

**Rev 5 (F10, A20):**
- `tools/research/facts.py` moves to W3's files. `hiring_category` joins `DERIVED_NAMES`, so it needs no source_url (most of all for `none`). The other hiring facts carry the job post's URL.
- `facts_for` takes the hiring facts as ONE set, like the listing facts: the winning `hiring_category` (latest found_at) decides, and title, board, city and posted are taken only with that same found_at.
- The hiring facts file joins every `tools.planner plan --facts` call of the round (f1, final, final2), in both systems (F8.8).
- **Rev 5 (F9, A54):** "listings.py unchanged" is withdrawn. `listings prepare` reads the union of the Live listing hooks' `listing_days` from `outreach_copy.load()` as its MIN and MAX (keep or refuse `with_days`, "too old means none", the prompt text and `_METHOD`). With no Live listing hook it keeps today's 30/70, byte for byte. Agent rules carry no window of their own (v5 `LISTING_RULES`, `.cursor/agents/batch-listings.md` say "the window in your prompt").

### 3.6 Fit and assignment (spec §2.6; `tools/planner/pairs.py`, pure, stdlib, imports outreach_copy only)

```python
@dataclass(frozen=True) Fit(options: tuple[tuple[str,str],...], unknown: tuple[str,...], why: str)
@dataclass(frozen=True) PairItem(record_id, account_id, level, options)
@dataclass(frozen=True) Gap(persona, level, row, name, detail)
fit(cfg, level, facts: Mapping[str,str], tried_magnets: frozenset[str], today: date) -> Fit
assign(items: list[PairItem]) -> dict[record_id, (hook_id, magnet_id)]
preflight_gaps(cfg, rows) -> list[Gap]   # rows: planner CampaignRow (duck-typed)
pair_label(cfg, h, m) -> 'H1 Slow listing x 24 Get your listings leased quicker'
```

**Fit rules.** A pair (h, m) fits a person when every one of these holds:
1. The pair is in `cfg.live_pairs(level)`.
2. `m` is not in `tried_magnets`.
3. The hook signal is met:
   - `none`: always met.
   - `listing`: `listing_category == 'with_days'`, `listing_name` is non-blank, and MIN ≤ int(listing_days) ≤ MAX from the hook's `listing_days` criterion.
   - `hiring`: `hiring_category == 'hiring'`, `hiring_title` is non-blank, and `hiring_posted >= today - posted_within_days`.
4. The magnet's placeholders are available: `listing_name` needs listing_category ∈ {with_days, no_days} and a non-blank name. first_name and company are always available.
5. Any magnet `listing_days` criterion holds.

A family whose category fact is absent is "unknown". Pairs needing it are not offered, and the family is listed in `unknown` (the flag `email1:pair_partial`).

**assign.**
- Items are processed in the given order (the final plan's best-first order).
- Hook choice = the minimum, over the person's hooks, of the tuple:
  1. a colleague at the same account in this call already has this hook;
  2. the count already assigned in the group (level, sorted set of hooks);
  3. `sha256(f'{rid}|{h}')`.
- Magnet choice = the same tuple over that hook's fitting magnets: colleague has the magnet; group (level, h, sorted set of magnets); `sha256(f'{rid}|{h}x{m}')`.
- The result is deterministic, and shuffled input gives the same output.

**preflight_gaps.** For each row with `channel=='Email'`, `use_case==MAGNET_USE_CASE`, `status==Live` and `share>0`: each of its target levels must have a non-empty `cfg.coverage()[level]['always']`. Otherwise it returns `Gap(persona, level, row.row, row.name, 'no Live hook x magnet that needs no signal')`.

**Rev 5 · Fallback interface (frozen; F8, A23).**
- `run.plan` builds `magnet_fit(cand) -> bool` = `bool(pairs.fit(cfg, cand.level, facts_for(cand.account_id), cand.tried_magnets, today).options)`, using the facts files the plan was given. It passes `magnet_fit` to `allocate` (default None, which never skips).
- In the walk: when the row is Live, Email and use_case `magnet`, and `magnet_fit(cand)` is False, the row counts as exhausted for that person and the walk takes the row's Fallback (the existing `fill:fell_back`).
- Before listing research (the p2 plan) an unknown family is not offered, so only always-fit and hiring pairs count. At the frozen final plan the check is exact.
- A missing or invalid config passes None, so the walk never skips because of the config.
- `email1 prepare` takes its facts only from the final plan's `facts_paths`. `email1:no_pair_fits` stays in prepare as a safety net that should never fire.

### 3.7 Final-plan pick additions (spec §2.7)

`PersonPick.tried_magnets: frozenset[str] = frozenset()` (trailing default). `to_dict` adds `'tried_magnets': sorted(...)` only when the set is non-empty, so other picks serialise byte for byte as today. `fill.tried_magnets(person_id, enrollments)`:
- reads `str(Attio.value(enr,'magnet_id')).strip()` from that person's own enrollment rows;
- skips outcome `Never sent`;
- returns empty until the DS-2 fields exist.

`allocate()` gains `magnet_fact_names: Sequence[str] = ()` (spec §3) and **Rev 5** `magnet_fit=None` (§3.6). `run.plan()`: `magnet_fact_names = ACCOUNT_FACT_NAMES if 'listing' in cfg.live_signals() or any Live pair's magnet uses listing_name else ()`; a missing or invalid config uses ACCOUNT_FACT_NAMES and prints `WARNING outreach copy: <code>; listing research requested for magnet rows`. The plan never refuses on config.

### 3.8 Writer and verifier I/O (spec §2.8)

**email1 state.json** (`tools/research/runs/<T>-<B>-email1/state.json`, kind `email1`). `people[rid]` holds:
- `{record_id, account_id, name, first_name, job_title, level, persona, domain, company_full, company_short, campaign_id, campaign_name, batch, hook_id, magnet_id, config_version, pair_label, hook:{name, signal, how_to_write, example, criteria}, magnet:{name, what_they_get}, facts:{name: row}, allowed_numbers:[...], listing_name, hiring_title, subject_1, magnet_line, frame, email_2_template, email_3_template, values:{listing_name?}, status, verdict, email_1, stop:{reason, detail}|null}`
- `status` ∈ prompted / written / verified / stopped.
- `frame` = EMAIL_1_FRAME with the magnet line filled, the company filled with the short name, and `{{first_name}}` and `{{hook}}` kept.
- **Rev 5 (F11.10, A106):** the batch label B comes from the required flag `--batch B` and is written as the state's top-level `batch` (a string). It is never derived from `--label`, the plan file name or a prompt chunk. The prompt chunk number is named `prompt_n` everywhere (state, prompt headers, schemas).
- **Rev 5 (F11, A51) · prepare inputs:**
  - company names are read once with `Attio(dry_run=True).by_ids('companies', account_ids)`: `company_full` is the Attio name, `company_short` = `reply_text.short_company_name(company_full)`;
  - facts only from the final plan's `facts_paths`; a `--facts` file absent from `facts_paths` stops with `email1:bad_input`;
  - `campaign_id` = `pick.campaign_ids[0]`; an empty list stops the person with `email1:bad_input`;
  - `campaign_name` comes from the final plan's `allocation.groups[].rows[]`, matched on `pick.campaign_row`;
  - **fill split (F13.11, A78):** prepare fills `{{company}}` (company_short) and `{{listing_name}}` (from `values`) in `subject_1` and the magnet line, and keeps every `{{first_name}}`. state's `subject_1` and `magnet_line` are that filled text.
- **Rev 5 (F22.12, A55) · `pin_pair`:** a synthetic pick may carry `pin_pair: '<hook>x<magnet>'`. Prepare honours it only when the label starts `e2e-` AND `canary.is_canary` holds, and only when the pin is among the person's `pairs.fit` options (else `email1:no_pair_fits`). A pin on a real person or a non-`e2e-` label is ignored.

**Writer prompt** `prompts/email1-NN.md` (up to 10 people), in this order:
1. The skills line: read `.claude/skills/human-copy/SKILL.md` and CONTRACT_DOC in full. Repo copies only; never `~/.claude`.
2. The header `# Sales email 1 · hook lines · prompt n of N · run <id> · config <v>` (**Rev 5:** "batch n of N" renamed to "prompt n of N").
3. WRITER_TASK.
4. Per person:
   - recipient name, title, level, persona;
   - firm short name, plus "never write the full name <full>";
   - hook id, name, how_to_write, example (an illustration, never to copy) and criteria;
   - signal facts with evidence and source;
   - magnet id, name, what_they_get, marked "sent word for word";
   - a quote block of the email exactly as it will arrive: `Subject: <subject_1>` then the frame with `{{hook}}` in place.
5. The count assertion.
6. The schema.
7. `Write the JSON to: <run>/responses/email1-NN.json`, then `Write that JSON file and nothing else.`

**WRITER_TASK rules** (the only copy of these rules; agent files just say "follow the prompt"):
- Write one hook line per person.
- Never change or repeat the fixed text.
- Use only the listed facts; every number must come from a fact.
- It must read as one email with the magnet line, in Luka's voice.
- No `?` and no ask.
- 1-2 sentences, 25 words at most.
- Never "ai" in any form.
- No em or en dashes, no discovery verbs, no AI tells.
- Short firm name only.
- No greeting and no sign-off.
- Never read rent or a price cut back to them.
- L1 and L2: no day or week counts and no "since <month>".
- Vary sentence shapes across the batch.
- `hold` with a reason when: the person left or is deceased; the listing is gone, not theirs, or commercial; the role is not residential leasing; or the firm is out of ICP.

```json
{"prompt_n": 1, "people": [{"record_id": "", "hook_line": "", "facts_used": ["listing_name"], "hold": ""}]}
```

(**Rev 5:** the spec's `"batch": 1` key is `"prompt_n": 1`.)

**check_email1(hook_line, person) → (line_after_company_fix, findings[(code,detail)], flags[(code,detail)])**. It is pure and never short-circuits.

Findings:
- `em_dash`
- `says_ai`: whole-word ai, a.i. or "artificial intelligence" in subject plus assembled email. 'said', 'aim', 'email' and 'Thai' never match.
  - **Rev 6 (2026-10-28, Luka):** counts only ai/a.i./artificial intelligence the writer added beyond the sheet text (`_count(_SAYS_AI, final) > _count(_SAYS_AI, sheet)`, `tools/research/email1.py`); Luka's own sheet copy saying "ai" (e.g. a magnet's name) is never this finding.
- `full_company_name`: checked after `reply_text.fix_company_names`, which also flags `email1:company_shortened`.
- `unfilled_variable`: any `{{x}}` other than first_name/firstName.
- `subject`: empty, or names the listing.
- `too_long`: more than 25 words or more than 2 sentences.
- `discovery_verb`: `openers._DISCOVERY_START`, `openers._CAUGHT_MY`.
- `banned_tell`: `judge.BANNED_TELLS`.
- `invented_number`: a digit not in the fact values or evidence. Allowed extras: listing_days//7 and round(listing_days/7).
- `missing_signal`:
  - listing: `openers.names_listing(line, listing_name)`;
  - hiring: every non-generic word of hiring_title.
- `bad_join`: a `?`; an ask phrase (would you, want me to, interested in, just say yes, let me know, can i); a leading greeting; a `best,` or `luka` sign-off; no ending `.` or `!`; or 5+ consecutive words shared with the magnet line.
- `level_detail`: L1/L2 with a listing signal and `openers._HOW_LONG`.

Flags only: `email1:same_shape`, `email1:long_email` (over 80 words).

**email1 ingest:**
- A response whose people list is shorter or longer than its prompt chunk stops every person in that chunk with `email1:not_in_response`.
- Per row: `email1:no_response`, `email1:bad_shape`, `email1:held_by_writer`.
- Every other row passes, and its findings are recorded for the verifier as "required fixes" (the judge.py pattern).

**Verifier prompt** `prompts/verify1-NN.md`, in this order:
1. The skills line.
2. The header `# Sales email 1 · verifier · prompt n of N · run <id>` (**Rev 5** rename).
3. VERIFIER_TASK. You are the last reader before Luka and did not write these. Read each email as that person, in their inbox, and judge:
   1. Who is writing and why me is clear by the end of the hook line.
   2. Renter or job-applicant confusion: 6 of 19 past sales repliers took us for a renter, and a hiring hook can read as an applicant.
   3. One email: grammar, tense, "I" throughout, no repeated idea, no second ask, and the subject fits.
   4. True and fair: every claim is in the facts, no dig at their team, never explaining their business to them.
   5. Would Luka send it from his own account?

   Every required fix must be fixed. Verdicts:
   - `pass`: never while a required fix is still open;
   - `fix`: rewrite ONLY `hook_line`; the subject, greeting, magnet line and sign-off never change;
   - `hold`: the person gets no email.

   Always give reasons, including on a pass.
4. Per person: recipient, hook, facts, magnet, the writer's facts_used, `required fixes:` (or `none`), and the email exactly as it will arrive.
5. The count assertion, the schema and the path.

```json
{"stage": "verify1", "prompt_n": 1, "people": [{"record_id": "", "verdict": "pass", "reasons": [""], "hook_line": ""}]}
```

**verify-ingest:**
- A length mismatch stops the chunk with `verify1:not_in_response`.
- Per row: `verify1:no_response`, `verify1:bad_shape`, `verify1:hold`.
- `final` = the verifier's hook_line on `fix`, else the writer's line. Then `check_email1(final)`; any finding stops the person with `verify1:fix_failed` (detail = codes).
- A `pass` while findings are open is also `verify1:fix_failed`.
- Flag `verify1:fixed` when the line changed.
- No requeue and no lane drop.
- **Rev 5 (F11, A26) · `verifier_note`:** one line: the verdict, then the reasons joined with `; `, newlines collapsed to spaces, capped at 200 characters.

**Verified file** `tools/research/runs/<run_id>-email1-verified.json`. It is always written, with `people: {}` when nothing passed. The only per-lead input review render takes. **Rev 5:** top-level `batch` is the `--batch` string; person rows carry no batch.

```json
{"run_id": "2026-10-26-loop-oct26-b1-email1", "batch": "loop-oct26-b1", "config_version": "oc-3f9a1c2e7d",
 "people": {"<rid>": {"campaign_id": "4123456", "campaign_name": "sales/Leasing/L4/C-suite/11-250/magnet",
   "subject_1": "leasing at Atrium", "email_1": "Hi {{first_name}},\n\n<hook line> <magnet line>\n\nBest,\nLuka",
   "email_2_template": "{{first_name}}, one more thing...", "email_3_template": "...",
   "values": {"listing_name": "234 Happy Day Rd"}, "hook_id": "H1", "magnet_id": "24",
   "config_version": "oc-3f9a1c2e7d", "pair_label": "H1 Slow listing x 24 Get your listings leased quicker",
   "verifier_note": "pass"}}}
```

### 3.9 review_email format and parser (spec §2.9; `tools/ingest/sales_send.py`)

```
format_review_email(campaign, pair_label, verifier_note, subject, body) ->
"Campaign: <name>\nPair: <label>\nVerifier: <note>\n\nSubject: <subject>\n\n<body>"
parse_review_email(text) -> (subject, body) | None
```

- **Rev 5 (F13):** `format_review_email` flattens any newline in campaign, pair and note to a space.
- CRLF becomes LF and lines are right-stripped.
- Skip every leading line matching `^(campaign|pair|verifier|variant [a-z])\s*:` (case-insensitive), and blank lines.
- The next line must match `^subject:\s*(.+)$`.
- body = the remaining lines, leading blanks dropped, stripped. The words are never changed.
- Returns None when there is no Subject line, the subject is empty or the body is empty.
- A round-trip test covers: format, then a Luka-style edit, then parse. **Rev 5 (F13.9):** plus a 3-reason note holding a newline.

### 3.10 Attio (spec §2.10)

**People** (no new fields): `send_vars`, `review_email`, `hook_status`. For a per-lead campaign, `send_vars` is:

```json
{"_campaign": "sales/Leasing/L4/C-suite/11-250/magnet", "_hook_id": "H1", "_magnet_id": "24",
 "_config_version": "oc-3f9a1c2e7d", "_batch": "loop-oct26-b1",
 "subject_1": "leasing at Atrium", "email_1": "Hi Bob,\n\n...\n\nBest,\nLuka",
 "email_2": "Bob, one more thing...", "email_3": "..."}
```

There is no `_expires_at`. `subject_1` and `email_1` in send_vars are the render-time text and are used only for change detection. Dispatch sends from `review_email`.
- PERSON reads exactly the keys `['_batch', '_campaign', '_config_version', '_hook_id', '_magnet_id', 'email_1', 'email_2', 'email_3', 'subject_1']` (F13.1).
- **Rev 5:** `_batch` comes from the verified file's top-level `batch` (F13). `hook_status` values in play: `draft`, `approved`, `rejected` (Luka's own, permanent: the planner reads it as `research:hook_rejected`), and `none` (an existing option, written only by `reject_drafts.py` on archived batches, F24).
- **Rev 5 (F13, A45, A50, A79) · render rules:** see §3.14 "Review render".

**campaign_enrollments** (new, create-only, text):

| api_slug | title | description |
|---|---|---|
| `hook_id` | Hook id | Outreach Copy hook id of the per-lead sales email this enrollment sent |
| `magnet_id` | Magnet id | Lead magnet id this enrollment offered; never sent twice to a person |
| `config_version` | Config version | Outreach Copy YAML version the email was written from |

- The existing `outcome` options already include `Paused` and `Never sent` (`tools/ingest/schema.py`, campaign_enrollments). **Rev 5:** a per-push read-back mismatch sets `Paused` (F15.11); `unpush` sets `Never sent` with an ended_date (F15).
- **Rev 5 (F16.10):** a referral enrollment made from a magnet thread carries X's `hook_id`, `magnet_id` and `config_version` (`referrals.bank_referral`).

**List `magnet_needed`** ("Magnet needed", parent people). Attributes:
- `magnet` (text, e.g. `24 · Get your listings leased quicker`)
- `hook` (text)
- `said_yes_at` (timestamp)
- `draft_due` (date)
- `deliver_by` (date)
- `stage` (select: Needed, Draft in Slack)
- `campaign` (text)
- `slack_thread` (text)

`magnet_list.remove` is the only Magnet-needed delete in the codebase. It resolves the list by slug, asserts the slug is `magnet_needed` and the entry's parent is the expected person, and takes no default slug. **Rev 5 (F17, A19):** this phase adds exactly two other delete sites, both fenced: `sales_campaigns canary-clean` (canaries only) and `reject_drafts.py --unqueue` (archived batches only). The three existing delete sites stay unchanged: dispatch queue removal, the qualify sweep, the reply-agent unsubscribe path.

### 3.11 Smartlead (spec §2.11)

**4 prod campaigns**, built from a new copy-doc section by `campaign_reconcile --only`:

| Step | Subject | Body | Delay after (our after-semantics) |
|---|---|---|---|
| 1 | `{{subject_1}}` | `{{email_1}}` | 3 |
| 2 | (empty: threads as a reply) | `{{email_2}}` | 5 |
| 3 | (empty) | `{{email_3}}` | 0 |

Day 0, 3 and 8. Other settings:
- one variant per step;
- plain text, tracking off, bcc crm@naironai.com;
- daily_limit 10000, email_gap 12;
- window 10:00-18:00 America/Detroit (EN dash in the copy doc);
- start offsets L4 10:00, L3 10:05, L2 10:10, L1 10:15;
- tab required vars `subject_1, email_1, email_2, email_3`;
- senders = `referrals.prod_senders(provider)` at create (138 today);
- **Rev 5 (F14):** signature, unsubscribe and footer settings equal those of legacy 4086413; only the name, steps and status differ. No opt-out line in any copy.
- created DRAFTED. **Rev 5 (F14.4, D7, A95):** "Luka activates in the UI, never code" is replaced. The loop activates them through `sales_campaigns activate` only, after READBACK all equal and after Luka's first approved magnet dispatch (§3.14). Smartlead can't put an ACTIVE campaign back to DRAFTED.

**Per-lead payload** (built only by `dispatch.lead_payload(..., per_lead=True)`):

```json
{"email": "bob@acme.com", "first_name": "Bob", "last_name": "Smith", "company_name": "Acme Property Management",
 "custom_variables": {"subject_1": "...", "email_1": "<plain text>", "email_2": "<plain>", "email_3": "<plain>"}}
```

- Exactly 4 custom keys, plain text, no flatten() set, no `_` keys.
- `smartlead.lead_body` converts `email_1`, `email_2` and `email_3` with `html_field` (the 2026-10-08 Gmail-proven referrals rule). `subject_1` stays raw.
- HTML conversion happens in that one place only.
- **Rev 5 (F15.11, A99):** right after each `add_lead`, `sales_send.readback_lead` re-reads the lead and pauses it on a mismatch (§3.14).

**Dev:**
- `dev-e2e/sales/magnet`: the same 3 steps; delays from PROBE-0, either [0,0,0] or the fallback [1,1,0].
- `dev-e2e/sales/render-check`: 1 step, subject `{{subject_1}}`, body `{{email_1}}\n\n--- email 2 ---\n\n{{email_2}}\n\n--- email 3 ---\n\n{{email_3}}`.
- **Rev 5:** `dev-e2e/sales/unpush-check` (never activated) and `dev-e2e/sales/readback-check` (ACTIVE, 24/7).
- Schedule 24/7 Etc/GMT, gap 3, 50/day.
- Sender: `referrals.DEV_SENDER` (`luka.e@getnairon.com`, outside the pool) or `--sender`.
- Names start `dev-`, so prod events keeps unmatched replies quiet. Names keep `sales` as a `/` segment for `lane_of`.

### 3.12 New reason codes (spec §2.12)

| Registry | Codes |
|---|---|
| tools/research/reasons.py `email1` | stops: `email1:bad_input`, `email1:duplicate`, `email1:not_email`, `email1:no_email`, `email1:no_pair_fits`, `email1:config_copy`, `email1:not_in_response`, `email1:no_response`, `email1:bad_shape`, `email1:held_by_writer`. Flags: `email1:says_ai`, `email1:em_dash`, `email1:full_company_name`, `email1:company_shortened`, `email1:unfilled_variable`, `email1:subject`, `email1:too_long`, `email1:discovery_verb`, `email1:banned_tell`, `email1:invented_number`, `email1:missing_signal`, `email1:bad_join`, `email1:level_detail`, `email1:same_shape`, `email1:long_email`, `email1:pair_partial`. **Rev 5:** `email1:bad_input` also covers a missing `--batch`, an empty `campaign_ids` and a `--facts` file outside `facts_paths` |
| `verify1` | stops: `verify1:not_in_response`, `verify1:no_response`, `verify1:bad_shape`, `verify1:hold`, `verify1:fix_failed`. Flags: `verify1:fixed`, `email1:long_email` |
| `hiring` | stops: `hiring:bad_input`, `hiring:duplicate`, `hiring:signal_off`, `hiring:no_identity`, `hiring:cap_reached`, `hiring:treg_refused`. Flags: `hiring:linkedin_differs`, `hiring:no_linkedin`, `hiring:indeed_unknown`, `hiring:name_dropped`, `hiring:stale_only`, `hiring:title_rejected`, `hiring:canary_failed` |
| tools/ingest/reasons.py | review: `review:no_email1`, `review:campaign_mismatch`. **Rev 5:** flag `review:luka_edit_kept` in `REVIEW_FLAGS` (a pass with a flag, never in `REVIEW_REASONS`). push: `push:per_lead_invalid`, `push:magnet_already_sent`, **Rev 5:** `push:per_lead_stale`, `push:campaign_retired`, `push:readback_paused`. outreach_copy (local vocab in outreach_copy_cli, registered at merge if a vocabulary test requires it): `outreach_copy:not_sales`, `outreach_copy:no_section` |

Existing codes the new paths reuse: `push:review_pending`, `push:review_rejected`, `push:already_enrolled`, `review:missing_variable`, `review:no_campaign_copy`, `review:reset_to_draft`, `fill:fell_back`, `fill:held_planning`, `research:hook_rejected`, `research:hook_pending`.

### 3.13 Reply thread state additions (spec §2.13; S3 `<prefix>reply-threads/<urlquoted email>.json`)

```json
"magnet_ref": {"hook_id":"H1","magnet_id":"24","config_version":"oc-…","source":"enrollment|send_vars|thread",
               "campaign_id":"4123456","at":"…"},
"magnet": {"id":"24","name":"…","hook_id":"H1","hook_name":"…","config_version":"oc-…","source":"enrollment",
           "yes_at":"…","yes_message_id":"…","draft_due":"2026-10-29","deliver_by":"2026-10-31",
           "status":"needed|drafted|delivered|cancelled","draft_id":null,"drafted_at":null,
           "delivered_at":null,"delivered_via":"send|manual","delivered_by":null,"cancelled_at":null,"cancel_reason":null},
"magnets_done": []
```

**Rev 5 (F16.12):** `magnet` also holds `times_from` (`"YYYY-MM-DD"`), the earliest call day the Reply context allows.

`chase.magnet_dates(yes_day)` returns:
- `draft_due = prev_workday(yes+3)`, but never earlier than `next_workday(yes)`;
- `deliver_by = yes + 5` calendar days. This is Luka's 5-day promise; the cron runs weekdays only for drafting.

**Rev 5 (F19, A7):** no 🧲 lines anywhere. The magnet dates ride inside the scheduled-send notice and the day-3 draft card. The only message change is the parent card's Hook and Magnet sections.

### 3.14 Interfaces prd-full.md freezes outside spec §2

Each bullet names its feature. The exact output strings below are what criteria grep for; keep them byte for byte.

**Batch identity and reports (F15, F23, A46, A47, A105)**
- `dispatch execute <routing> --batch B --label L [--apply]`. `--batch` is required when the routing holds per-lead picks: `REFUSED: routing has per-lead picks: pass --batch`, before Attio is built. dispatch.sh, round_dispatch and the canary command always pass it.
- `per_lead_hold(person, send_vars, campaign_name, *, sent_magnets, batch, rendered_ids)`. First true wins: no send_vars for this campaign → `push:review_pending`; rejected → `push:review_rejected`; not approved → `push:review_pending`; blank `_hook_id`/`_magnet_id`/`_config_version` → `push:per_lead_invalid`; parse returns None → `push:per_lead_invalid`; (**Rev 5, A5:** spec item 6, "a body line matching `^(campaign|pair|verifier|subject):` or holding `{{`/`}}`", is dropped: no code checks on Luka's approved body, only the structural Subject split, 2026-10-25 "No code checks on Luka's own Attio edits"); `followup_problems` on email_2/3 (empty, leftover braces, em dash) → `push:per_lead_invalid`; `_magnet_id` in sent_magnets → `push:magnet_already_sent`. **Rev 5** adds `push:per_lead_stale` when send_vars `_batch` ≠ `batch` or the person is not in `rendered_ids` (F15, F23.5); the PRD does not fix its place in the order, so W4 puts it after the structural checks and pins the full order in test_sales_send. It never reads `_expires_at` and never compares against a render. No content checks on Luka's edit (A5).
- `rendered_ids = {r['record_id'] for r in d['report']['review']['renders']}`, `d` = the file `report.newest('review', batch)` returns, loaded once per dispatch.
- `report.newest(kind, batch)` / `report.all(kind, batch)`, kind ∈ {review, dispatch}: only `applied: true` counts (`--dry` picks the dry-check reports); the label stem is exactly `<batch>-<kind>` plus an optional `-retry` and an optional `-N` suffix (`-dry`, `-dry-check` never count as an apply); ordered by `started`, then N, never mtime. CLI `python3 -m tools.ingest.report newest --kind K --batch B [--since <epoch>] [--dry] [--print <key>]` prints the path; `--print` prints `d['report'][<dotted key>]` (a list prints its length) and the top-level `partial`; a missing key exits non-zero.
- Report names: dispatch `<T>-<B>-dispatch.json` (dry `-dispatch-dry-check`, retry `-dispatch-retry`, a rerun `-2`); review label `<B>-review`.
- Persisted fields: a run report keeps tool data under the nested `report` key. Dispatch adds to its whitelist `per_lead: {sends: [{record_id, email, campaign_id, campaign, hook_id, magnet_id, config_version, subject_1}], held: {<code>: n}, paused: [{email, field}]}` and `pushed_by_lane: {<lane>: n}`. Every reader reads `d['report'][…]`, never the top level.

**Dispatch per-lead path (F15)**
- `use_case_token` returns None when the resolved token == `sales_send.MAGNET_TOKEN`.
- `Dispatcher._history` skips enrollment rows whose outcome is `Never sent` (`account_state.NEVER_SENT_OUTCOME`) for both `campaign_ids` and use-case tokens; `out[pid]['magnets']` = the set of `enrollment_magnet(row)`.
- `lead_payload(..., per_lead=True)`: custom_variables = `sales_send.per_lead_vars(review_email, send_vars)` exactly.
- `preflight.judge_campaign`: `out['per_lead_copy'] = not is_linkedin and sales_send.uses_per_lead_copy(copy_required_vars)`.
- Lead-build loop: a per-lead pick uses `per_lead_hold` in place of `cannot_go`, so an unapproved person never takes a company slot from an approved colleague.
- Push loop, per-lead: no sv → held_review; per_lead_hold → its code; payload; missing_required; already_enrolled; magnet repeat; `_enroll_and_push(..., extra_values=sales_send.enrollment_values(sv))`. `push_hold` and `fact_expired` are never called.
- Retired fence: any Email push into `RETIRED_SALES_CAMPAIGNS` is held `push:campaign_retired`, approved or not. Read-only; edits no campaign.
- **Per-push read-back and pause (ruled 2026-10-26):** inside `_enroll_and_push`, right after each `add_lead`, `sales_send.readback_lead` re-reads the lead (`GET /leads/?email=`) and compares its 4 custom fields with the approved text (`custom_fields[email_k] == smartlead.html_field(plain_k)`, `subject_1` raw). Not visible or a failed read: one retry after 5 s, then fail closed. On a mismatch: `pause_lead`, fenced to the 4 magnet names and `dev-e2e/` names; enrollment outcome `Paused`; hold `push:readback_paused`; `per_lead.paused: [{email, field}]`; summary `PER-LEAD paused <n>`. The rest of the batch, every lane, goes on. A failed pause call prints a line starting `!!!` naming the lead, pushes no further per-lead lead, and exits non-zero. Dispatch has no window rule and no window flag; neither has round.py.
- Report and summary: `held_per_lead_invalid`, `held_magnet_repeat`; main() prints `PER-LEAD <n> pushed|would push · held review <a> · invalid <b> · magnet repeat <c>`, and the DRY_ONLY gate line reads `PER-LEAD n would push · rejected r · invalid 0 · magnet repeat 0 · stale 0 · campaign_retired 0`.
- `review.push_hold` (legacy gate, DS-6): no sv → pending; rejected → rejected; not approved → `fact_expired` if past, else pending; approved → render-equality check only. An approved email never expires.

**approve_drafts, dispatch.sh, the Cursor gate (F23)**
- `approve_drafts.py <PD> <B>... [--apply]` flips every remaining draft of the batch to approved, per-lead included; rejected stays rejected. It never flips a stale per-lead draft (`_batch` must equal B and the person must be in `rendered_ids`). It refuses an archived batch, and a batch with per-lead drafts of `_batch` == B but no complete applied review report: `REFUSED: <B> has per-lead drafts but no matching review report: re-run review render --apply`. The existing output line keeps its shape (round_dispatch parses it); a second line follows: `per-lead: approved fresh, not enrolled <n> · rejected <r> · stale <s>`.
- `dispatch.sh` always passes `--batch $b`; refuses the missing or partial review report case before the dry run; after each apply finds its report with `report newest --kind dispatch --batch $b --since <this apply's start>`, else runs the `-retry`, else prints `NO REPORT, see /tmp/gtm-disp-$b.log` and never an older report's summary. The one-dry-run gate reuses a `-dispatch-dry-check` report from the last 60 minutes only when it is newer than the batch's newest review report. No window check.
- Cursor: `round.py dispatch --approval 'Luka approved round <L>, batches b1,b2: "<words>"' --apply` is the one form; the negation check stays. Round state keeps `approval {text, at}` and `dispatch[b] {status, report, runs: [{at, report}]}`; the first dispatch is `runs[0]`, a rerun appends. Gate: per-lead picks join today's counts; `approved` includes fresh approved per-lead picks. Listed classes: `push:per_lead_invalid` and `push:readback_paused` are Luka holds (listed for him); `push:magnet_already_sent`, `push:campaign_retired` and `push:per_lead_stale` with `_batch` ≠ B are expected and listed. A same-batch stale pick or a missing or partial review report fails the gate. `--rerun` runs the gate with resumed=True (earlier `already_enrolled` count as pushed; the push-count check reads `report.all('dispatch', B)`).
- Stragglers: a `push:per_lead_invalid` email Luka fixes after dispatch goes out on an explicit rerun on his word (Claude Code: `dispatch.sh <PD> <B>` again after approve_drafts and a fresh DRY_ONLY; Cursor: `--rerun`). A read-back-paused lead is not a straggler; it is fixed with `unpush --fix --resume`.

**Archive and scrap (F24)**
- dispatch.sh, `dispatch execute --batch`, `round_dispatch.dispatch` and `approve_drafts.py` refuse any batch that is a key of `context/process/workflows/batch/archived-batches.json`, before any Attio or Smartlead call: `REFUSED: <B> is archived (<reason>); nothing read or sent`, exit 2. A call naming several batches is refused whole.
- `reject_drafts.py <PD> <B>... [--apply]` (archived batches only): sets `hook_status` to `none` for the batch's picks (Email hook-only, per-lead, LinkedIn, approved ones included). Ownership guard: rid in B's final-routing `people` (or B's LinkedIn picks), no enrollment created after B's candidates file started, AND (hook-only or LinkedIn pick, OR send_vars `_campaign` == the plan row name for the pick's `campaign_row`, plus `_batch` == B for per-lead). Line: `<B> cleared now <n> (hook_status -> none) | read-back {...}`.
- `reject_drafts.py --unqueue <PD> <B>... [--apply]` (archived only): candidates = every Email and LinkedIn pick in B's final plan; prints `<B> picks on Campaign queue: Email k of n · LinkedIn k of n`; apply removes their campaign_queue entries the way `dispatch._remove_entry` does, skips ids that are picks of a non-archived batch, reads back.
- Scrapping a round ("scrap round <L>") = archive + `reject_drafts --apply` + `reject_drafts --unqueue --apply`, in the same turn. Nothing else. After a dispatch, `unpush` on his word (D18).

**Picker (F6, F7, F22)**
- `OPEN_SINCE='2026-10-26'`. `open_ids()` holds batch B (candidates `started >= OPEN_SINCE`) until B has an applied dispatch report (`report.newest('dispatch', B)`) or is archived; it adds the UUIDs of `*-{B}-cohort.txt`, or `doc['refill_accounts']` while no cohort exists. main() `bands = fresh_bands(ranked_all, open_ids())`.
- `--today` (default `date.today()`) replaces `plan_date` in `rank`. `fresh_bands` rows gain `'searched': bool(p.people_found_at)`; find_lines writes only unsearched rows; the cohort keeps all.
- `--accounts N`: N accounts in place of 25, split evenly between 51-250 and 11-50 (odd N gives the extra one to 11-50). No flag: 12 and 13 as today. `round.py init --accounts N` stores it and passes it to every pick.
- Gate, right after the `--batches` check and before `Attio(...)`, skipped for `--pool-only`: `require_fresh`, `read_campaigns`, `preflight_gaps`. With `--apply`: ConfigError prints `REFUSED: outreach copy <code>: <detail>. Luka runs: python3 -m tools.ingest.outreach_copy export --apply`, exit 2; gaps print `pairs preflight: REFUSED`, one line per gap (persona, level, row, name), then `Fix: tick a Live pair that needs no signal for that level, or set that magnet row to Planning`, exit 2. A dry run prints the same lines prefixed `WARNING (dry run continues): `. Success prints `outreach copy: FRESH <v>` and sets `cdoc['outreach_copy_version']`.
- Prints `re-pick: any past firm (Luka 2026-10-25); held back as in an unsent round: <n>` and per batch `bN: <N> accounts (51-250: a · 11-50: b …; <k> re-picked: bank reused, not searched again)`.
- `commit_pick` commits when HEAD's upstream is origin/main and pushes `HEAD:main` through `commit_and_push(target='main')`; `cursor/…` branches stay excluded. Output `git: pick files committed and pushed to main`; commit `<B>: accounts picked`.
- The pool and fill drop the canary company and every `is_e2e` email.

**Review render v2 (F13, RV-1)**
- CLI `render ROUTING [--vars FILE]... [--apply] [--label L]`. The branch runs when `sales_send.uses_per_lead_copy(copy_vars)`, BEFORE the `researched` branch. More than one step-1 variant → `review:no_campaign_copy`; missing row → `review:no_email1`; `row.campaign_id != cid` or `campaign_name` ≠ the provider's `campaign.name` → `review:campaign_mismatch`.
- Fill values: `first = dispatch._names(person)[0]`, `company = reply_text.short_company_name(Attio.value(company_record, 'name'))`, `values = {**row.values, 'first_name': first, 'company': company}` for all four texts. In `subject_1` and `email_1` fill only `{{first_name}}`. `build_send_vars` fills `{{first_name}}`, `{{company}}`, `{{listing_name}}` in email_2/3 from `values` only. Never `dispatch.lead_payload` for these texts; `company_name` (the full name) is never a fill source. Any `{{` left → `review:missing_variable`.
- Approved with the same `_batch` → `approval_kept`, no write. Luka edited (parsed stored review_email ≠ send_vars `subject_1`/`email_1` after `review._norm`; headers never compared) with the same `_batch` → keep everything, `outcome: luka_edit_kept`, flag `review:luka_edit_kept`, the person stays in `renders`. `stored == sv` and draft or rejected → `unchanged`. Else write `{send_vars, review_email, hook_status: draft}` (flag `review:reset_to_draft` when it was decided before). A changed verifier note alone is never an edit. Never writes `_expires_at`.
- Every render row carries `outcome` ∈ rendered, unchanged, approval_kept, reset_to_draft, luka_edit_kept. The report is written in a `finally` block; a crash after some writes leaves an applied report with `partial: true`.

**set-magnet (F13.12, ruled 2026-10-26)**
- `python3 -m tools.ingest.sales_campaigns set-magnet --person <RID> --magnet <id> [--hook <id>] [--apply]`. Dry by default; prints every field before and after; refuses a magnet id unknown to the config and a magnet already sent to that person.
- Before dispatch: rewrites send_vars `_magnet_id` (and `_hook_id` with `--hook`) and `_config_version`, refills email_2 and email_3 through `build_send_vars`, rewrites the `Pair:` header line. Never touches the Subject or the body, never changes `hook_status`, keeps `_batch` and the `rendered_ids` entry.
- After dispatch: also updates the enrollment's `magnet_id`/`hook_id`, clears the S3 thread `magnet_ref` cache, updates any thread `magnet` record and Magnet needed entry, and prints that Smartlead's email_2/3 still hold the old text (fixed with `unpush --fix`, D18 for a real prospect). Reads every field back.

**Campaigns, activation, repair (F14, F15)**
- `sales_campaigns rows [--apply]`: appends the 4 rows by header name; copies persona, Department, Share %, Employee_range and sub-niche from the same-level legacy row (Share % from L4 `…/L4/C-suite/11-250/slow-listing`, L3 `…/L3/Head/11-250/slow-listing`, L2 `…/L2/Manager/11-250/slow-listing`, L1 `…/L1/Agent/11-250/intro`); sets `target_level` from the name's level token and `niche` from the legacy row (`Property Management`); Status Planning, Approach sales, copy-angle magnet, Offer magnet, required vars `subject_1, email_1, email_2, email_3`, channel Email; Fallbacks L4 → `content/Leasing/L4/C-suite/11-250/advice`, L3 → `podcast/Leasing/L3/Head/11-250/guest-invite`, L2 → `content/Leasing/L2/Manager/11-250/advice`, L1 → `content/Leasing/L1/Agent/11-250/advice`. Refuses existing names, reads back.
- `status --to Live|Planning [--archive-legacy] [--apply]`: one D8 step flips the 4 rows Live and the 5 legacy rows to Archived. Never runs sort_tab.
- `inspect [--env prod|dev] [--legacy] [--lead E]`: read-only; per campaign `status · delays · subjects · bodies · senders N (diff vs 4086413: k) · bcc · plain_text · tracking · window`; legacy lead status counts; `--lead` prints the lead's campaign, ACTIVE or PAUSED, and the 4 field-equal lines.
- `activate --env prod --batch <B> [--batch <B2>] [--apply]`: exact-name resolution; refuses any name other than the 4 magnet names and any unknown id before building a status call (`REFUSED: campaign 999999999 not found` for the live negative `--campaign-id 999999999`); runs READBACK for every named batch and refuses unless each is all equal; refuses unless an applied dispatch report of a non-`e2e-` batch started after the 4 campaigns' `created_at` holds at least one `per_lead` send into a magnet campaign id; skips a 0-lead campaign with `skipped <name>: 0 leads (Smartlead refuses an empty start)`; prints `already active` on a re-run. Dry by default. In dev it starts only `dev-e2e/` names.
  - **AMENDMENT (2026-10-29, W5s).** The dry lead-count check above read `raw['lead_count']` from Smartlead's campaign GET, which never returns that field, so every campaign showed `lead_count 0` and activate skipped every campaign as `skipped <name>: 0 leads` even with real leads enrolled (sm-s2-b1 had L4 3, L3 5). Fixed: lead count now comes from the leads listing's `total_leads` (and analytics), never the campaign GET's `lead_count` field.
- `readback (--email ADDR | --batch LABEL) [--env prod|dev]`: enumerates from the systems (persons with send_vars `_batch` == B and a magnet `_campaign`, joined with their enrollments in the 4 campaigns and with Smartlead's leads there, cross-checked against `report.all('dispatch', B)`). Per lead `<email> · <campaign> · keys 4 · subject equal · email_1 equal · email_2 equal · email_3 equal · _keys none · luka_edit: yes|no`, or `paused · <field>`. Then `not pushed (rejected or held): <n>`, `unpushed (Never sent): <n>`, `paused: <n>`, `enrolled, not in Smartlead: <n>`, `in Smartlead, not in any report: <n>`. "All equal" = at least one lead line, every line equal, and the last three counts 0.
- `unpush --batch <B> [--lead E] [--fix [--resume]] [--active-ok] [--apply]` (and `--email E --env dev`): without `--fix` deletes the lead and sets the enrollment `Never sent` with an ended_date; `--fix` rewrites the 4 fields from Attio through `html_field` and reads back; `--fix --resume` resumes a read-back-paused lead after a matching read-back (`SmartleadProvider.resume_lead`, new) and sets the outcome back from `Paused`. On an ACTIVE campaign it refuses unless `--active-ok` (or `--resume` on a read-back-paused lead); only leads with no SENT row; real prospects only on Luka's word (D18).
- `campaigns --env dev [--apply] [--sender E]`: creates the dev campaigns; prints `SALES_DEV_CAMPAIGNS_JSON={...}`.
- `render-test (--person RID | --fixture F) --to ADDR [--campaign magnet|render-check|unpush-check|readback-check] [--allow-draft] [--no-activate] [--force-mismatch] [--apply]`: payload via `dispatch.lead_payload(..., per_lead=True)` with only email and names swapped; refuses unless `per_lead_hold` is None (or review_pending with `--allow-draft`); refuses an ADDR failing `E2E_ADDRESS_RE` (checked on the final payload right before add_lead) and any ADDR that is an Attio person: `REFUSED: <address> is an Attio person (<rid>): use a +e2e-d1-… seed`; `--force-mismatch` (dev only) alters email_2 between push and read-back; `--apply` also writes the dev overlay entry `{email, first_name, last_name, title, level, company, send_vars, enrollment:{campaign_name, smartlead_campaign_id, lane:'sales', outcome:'Active', hook_id, magnet_id, config_version}}` to `dev/e2e/leads.json` (merged by email).
- `canary`, `canary-clean`, `exercise-plan`: see Canaries below. `--selftest`: `sales_campaigns selftest: all checks passed`.

**Reply agent (F16, F18, F19, RA-1/2/4b)**
- Stores read text: `S3Store` (reply_handler.py), `AwsCliStore` (chase.py) and the in-memory test store gain `get_text(key) -> str | None` (raw UTF-8, None for a missing key, other errors raise). `magnet_context.load(store, key)` calls it with `config.prefix + 'outreach-copy/latest.yaml'`, 5-min cache (`CACHE_TTL_S=300`), returns `(cfg|None, error)`, stale copy with `stale: <why>` on a failed refresh.
- `magnet_context.ref_from_records(person_raw, enrollment_raw, campaign_name)`: enrollment ids first; else send_vars ids only when `_campaign == campaign_name`. RAW records (flatten caps at 1500 chars). `_magnet_ref` resolves enrollment ids for any sales-lane campaign (referral campaigns included); logged `kind=magnet_ref`.
- `block(ref, magnet, hook, *, level, deliver_by, status_line, assets)`: the spec RA-1 text, with each `[asset N]` replaced by `<asset name> (<Link>)` before the prompt; today's date and the deliver-by date included. `text_guards` also flags `(?i)\[asset\s*\d+\]` so a leftover token makes a draft.
- `MAGNET_OUTPUT_SCHEMA` = OUTPUT_SCHEMA plus required `magnet_yes: boolean`, `magnet_promised_by: string|null`, `times_from: "YYYY-MM-DD"|null`. `parse_output` defaults magnet_yes to False.
- Clean magnet yes: intent yes, auto_send_ok true, 1-2 lines (thanks, on it, when), offer a short call, offer_times true, no link from the model, never "attached". Auto-send needs `magnet_yes == true` and a registration created THIS turn (thread `magnet`, Magnet needed, `draft_due`). Intent yes without magnet_yes: draft with the note `yes without magnet_yes: check what they said yes to`. Failed registration: draft, log `magnet_register_failed`. Yes plus a question: draft, still registered.
- Times: `Cal.days(..., not_before=times_from)` fetches from the later of today and times_from; `pick_days` drops anything before the later of now + 20 h and times_from. A missing, unparseable or past times_from, or an empty window, makes a draft. In a magnet thread with times_from the calendar link carries `?month=<YYYY-MM>&date=<times_from>` and the block leaves out `HOSPITABLE_LINE`. Outside magnet threads the block is byte-identical to today. A Cal.com booking before times_from is noted inside the existing booking card. No code computes times_from.
- A named or picked time before times_from is never auto-booked (draft); a later one may auto-book; the next-step asset is always the sales calendar; the magnet is registered on every yes path, autobook and Book it included.
- Repeat yes: when a `magnet` record exists (needed, drafted, delivered), any yes is a draft with the note `magnet already <status> (deliver by <date>)`; dates unchanged; the block shows the registered deliver_by (or delivered_at).
- L1/L2: the `level` pointer ask is skipped for magnet leads (every level gets "on it", no pointer research, no INTRO_ASK_NOTE); `wrong_person` stays.
- `links(m, h, assets)` = exactly `calendars.sales` from `assets.json` plus the Links of the assets the Reply context names. The tour video only where a Reply context says so.
- Parent card: `parent_blocks` (reply_agent.py, base :963) gains two sections `Hook: <id> · <name>` and `Magnet: <id> · <name>` with the sheet names, from the thread `magnet_ref` and the exported config. No ids → the card exactly as today. Unreadable config → ids alone, never a failure. The code stays inside `parent_blocks`; `events.py` is not edited.
- Referrals: when a referral card comes from a thread with a `magnet_ref`, `referrals.bank_referral` copies the ids onto Y's referral enrollment (W5 builds it; W6 passes the ids at its call site).
- Replay: `reply_agent replay --lead <E> --apply` on a magnet-campaign yes registers the magnet from the original reply time; the replay reply stays a draft.
- Kill switch `MAGNET_REPLY=off` turns off the new content, the auto "on it" and the card sections. Always on regardless: the `[MAGNET LINK]` Send refusal, and "magnet campaign with no ref: draft only" (note `magnet campaign: no hook/magnet id found`, log `magnet_ref_failed`). An unreadable config gives a draft and logs `magnet_config_failed`.
- Chase: `chase.MAGNET='Waiting on the magnet'`, `MAGNET_SLOT`, `prev_workday`, `magnet_dates`, `magnet_open`, `magnet_stage`, `magnet_due`, `magnet_cancel_reason`, `mark_magnet_delivered(state, at, *, via, by)` (sets `chase_answer_at = at`), `plan()` returns MAGNET after WAITING_ANSWER and before NO_ANSWER (Stopped, Booked, Closed keep precedence; a booking doesn't cancel), `MAGNET_DELIVERY_INSTRUCTIONS`, `MAGNET_DELIVERY_SCHEMA={reply_text, offer_times, why}`, `finish_delivery` (exactly one slot line). `lead_lists.CHASE_TO_ATTIO[MAGNET]='Waiting on Luka'`.
- `_magnet_step` reconciles first: delivery draft `sent` while `drafted` → delivered via `send` (delivered_at = sent_at), list entry removed; superseded `ANSWERED_IN_SMARTLEAD` → delivered via `manual`; only `REPLACED_BY_REPLY` re-opens to `needed`. Then cancel, re-open, draft. The delivery draft supersedes an older open draft and its prompt carries the open question.
- `delivery_refusal`: called in `_handle_action` and every other send path, outside `send_refusal`. A delivery draft still holding the slot returns `{ok: True, action: 'noop', status: 'magnet_link_missing'}` and posts the in-thread warning telling Luka to add the link (no attachment wording). The morning digest keeps listing it.
- CLIs: `reply_agent magnet-draft --env dev|prod --lead E [--apply]`; `magnet-delivered --env dev|prod --lead E --apply`; `magnet-check --env dev|prod (--lead E… | --campaign CID…) [--supersede-delivery-drafts --apply]` (summary `N leads · N resolved (enrollment a / send_vars b) · m missing · u unknown magnet`; the supersede prints `superseded <n> delivery drafts`); `chase --env <env> [--as-of D] [--apply]` (a dry `--as-of` runs in both envs; `--as-of` with `--apply` in prod exits 2); `thread --env dev|prod --lead E [--top-level-since <ms>]` (one line per message `ts · thread_ts · kind · first 120 chars · buttons`; the first line is the parent card).
- reply_handler kinds: `outreach_copy` (read-only probe returning `{ok, key, version, live_pairs, live_magnets_missing_reply_context}`), `magnet_draft`; kind `chase` honours `as_of` only when `DEV_FIXTURES=='1'`. dev_fixtures merges the S3 overlay when `DEV_FIXTURES_OVERLAY_KEY` is set (60 s cache).
- Canary guards: `sales_send.is_e2e(email)` → reply sheet row to the `Dev tests` tab; `_call_prep` returns early with log `call_prep skipped:e2e`.

**AMENDMENT (2026-10-29, Luka, W5o).** "Draft in Slack, I send (Recommended)" overrides the auto-send behaviour described above for the whole magnet-thread chain: no reply on a magnet thread auto-sends or auto-books, a clean magnet yes included. Every reply becomes a Slack draft card naming the Hook and the Magnet, which Luka sends (`manual_sends`, not `auto_sends`); DS7/DS8's "on it" / `auto_sends: 1` checks now read `draft card, Send, SENT, manual_sends 1` instead. Link magnets (M92, M93) carry exactly their Reply-context URL(s) and nothing else — "Auto-reply sends the link" (2026-10-28) names which link goes in the draft, not permission to send it unprompted; the magnet counts as delivered once Luka's Send goes out. See done-statements.md DS8's amendment for which old DS8 legs (the delivery-draft / `[MAGNET LINK]` leg) this drops for link magnets, and why.

**Magnet needed list (F17, RA-3):** `tools/ingest/magnet_list.py`: `entry_values`, `sync`, guarded `remove`, CLI `schema [--apply]` (`{'list': 'present', 'created': [] …}`), `show`, `--selftest`. `bookings.py` gains slug/name/attributes keyword params whose defaults reproduce today's calls exactly.

**Deploy (F21, RA-6)**
- `tools/ingest/deploy/deploy-clean.sh <sha> prod|dev [--dry] [--rollback] [--switch-on]`; see §5.6 for the rules.
- deploy.sh: reply-role GetObject on `arn:aws:s3:::$BUCKET/${REPLY_STATE_PREFIX}outreach-copy/*`, that prefix in the ListBucket list; `MAGNET_REPLY` and `GTM_COMMIT` in the env and keys of both Lambdas; builds into `$(mktemp -d)/gtm-ingest.zip` (removed first, in the EXIT trap, exported as `GTM_ZIP`); refuses unless `GTM_COMMIT` is set, equals `git -C $ROOT rev-parse HEAD`, and the shipped paths are clean (`REFUSED: deploy.sh runs only from deploy-clean.sh …`); `--unsafe-tree` is the loud escape with a banner. deploy-dev.sh: `MAGNET_REPLY`, `GTM_COMMIT`, `DEV_FIXTURES_OVERLAY_KEY=dev/e2e/leads.json` on the dev reply Lambda.

**Canaries, exerciser, P (F22)**
- Company `Nairon E2E Canary`: domain `e2e-canary.naironai.com`, niche `Property Management`, employee_range `11-50`, icp_status `In ICP`. Each person: single-word first name and a last name; title per level (L4 CEO, L3 Head of Leasing, L2 Leasing Manager, L1 Leasing Agent); persona (L4 `C-suite`, L3 `Head of leasing`, L2 `Leasing manager`, L1 `Leasing agent`); target_level; a distinct slice; email_verification `Verified`; an email matching `E2E_ADDRESS_RE`. A new person per stage (`+e2e-s1-…`, `+e2e-s2-…`, `+e2e-s3-…`); never reused. At least one stage-2 canary is L1 or L2.
- Labels: batch `e2e-s<k>-canary`, review `e2e-s<k>-canary-review`, dispatch `e2e-s<k>-canary-dispatch`. Exerciser labels `e2e-s1-x`, `e2e-s3-x`. `e2e-` labels have no candidates file, so they never count as open rounds.
- `sales_campaigns canary --stage s2 --magnet <id> --level <L> [--apply]`: needs the same after-approval proof as activate; donor = a verified row from the stage batch's own verified file first, then the newest exerciser verified file, same pair (same level where possible), refuse with no donor; steps: create the person, render the donor row with `_batch` = the canary label, write the `-review` report, set approved, enqueue, routing with `people=[<rid>]`, dry dispatch with `--batch e2e-s2-canary` that must show exactly `PER-LEAD 1 would push`, 0 other pushes and an e2e address, then `dispatch execute --batch e2e-s2-canary --label e2e-s2-canary-dispatch --apply` (read back like every push). Output `dry: PER-LEAD 1 would push · 0 other`, then `canary <email> → <campaign> enrolled <enrollment id>`.
  - **AMENDMENT (2026-10-29, W5p/W5q/W5r).** This dry dispatch was refused twice in prod before it worked: first `REFUSED: dry dispatch: could not parse ... PER-LEAD` because `cmd_canary` built dispatch a people-only routing instead of the full one-person final-routing shape (`person_campaign`/segment->campaigns), so dispatch routed nothing (`route:campaign_failed_preflight 'no campaigns routed'`; fixed in W5p); then the same message again because `_run_dispatch`'s dry timeout (60 s) was shorter than a live one-canary dispatch (measured 120 s; fixed in W5q, tests added in W5r — timeouts pinned at 900 s dry / 1800 s live). A dispatch-subprocess refusal now names the real cause (its return code) instead of a generic parse failure. No L1/L2 canary was donated for magnets 92/93 in the sm-s2 round (Luka "L4 + L3 only"; L2/L1 rows stayed Planning).
- Preflight exemption, narrow: a canary skips only slice_active, slice_collision, batch_account_cap, account_cap (Email 4) and account_state. Person rules stay (already_enrolled, in_campaign, the 90-day rule).
- Never counted: `daily_review.attio_conversations`/`attio_enrolled` and batch_log's Daily counts skip canaries.
- `canary-clean [--apply]`: dry by default; deletes list entries only when `canary.is_canary` holds, across Magnet needed, replied_leads, interested_leads, Booked conversations and the Campaign queue; prints `0 canary entries` when clean.
- `exercise-plan --stage s1|s3 [--apply]`: one canary person per Live pair; a synthetic final plan, routing and facts fixture under `e2e-s1-x` (or `e2e-s3-x`) with listing days in the middle of H91's range and a 3-day-old hiring post whose title comes from H92's `title_has`; each pick carries `pin_pair`; passes `--batch e2e-s<k>-x` to `email1 prepare`; then the real writer, verifier, render (canaries only), a render-test to a `+e2e-d…` seed and a reply.
- Test-day P: P lives on the planner month tab (`'Oct 2026'`, row 2, P and E per day), read through `sheet.read_demand`; `python3 -m tools.planner.sheet demand --day <T>` prints `<T> · tab '<Mon YYYY>' · P cell <A1> = <n> · E cell <A1> = <n>`. The `Daily` tab has no P. Every change is logged in `evidence/P-changes.md` and restored at go-live.

**HOLD banner (F25)**
- 8 files: `AGENTS.md`, `context/process/batch-runbook.md`, `context/history/status.md`, `context/process/box-batch-prompt.md`, and the batch-cursor `AGENT-round.md`, `AGENT.md`, `README.md`, `prompt-for-grok-round.md`. origin/main has the banner in 6 (not in box-batch-prompt.md or prompt-for-grok-round.md) and the exception line in none.
- Each banner keeps its headline (with the key `HOLD (Luka, 2026-10-25)`) and carries this exception line, word for word: `Exception: a test round Luka launches himself ("Luka launches round <label>"), quoted in the chat that runs it.`
- Go-live adds under each banner: `Phase 1 live <date>: hook x magnet plumbing in production. The HOLD stays until phase 2 content is final; only ~10-account test rounds Luka launches himself run, on test content.` status.md's top line becomes `Phase 1 live <date>: hook x magnet plumbing; rounds held until phase 2 content`. Nothing is removed. No HOLD file and no code gate anywhere.

---

## 4. Module map: files to create or change, and the patterns to mirror

Line numbers are on origin/main 4c51b412 unless marked **base** (§0). "Mirror" names the existing code to copy the shape from. The owner column matches §7.4.

### 4.1 Patterns to read before writing anything

| Pattern | Where | Mirror for |
|---|---|---|
| Model tail: prepare writes prompt files, an agent writes JSON responses, ingest reads them; Python never calls a model | `tools/research/openers.py` `prepare` :284, `ingest` :546 (imports :46-50: `write_report`, `facts_for_files`, `ledger`, `open_run`, `SKILLS_INSTRUCTION`); `tools/research/judge.py` `prepare` :279, `ingest` :338 (findings become required fixes), `BANNED_TELLS` :55; `tools/research/state.py` `open_run` :122; `tools/research/reasons.py` `ledger` :153; `tools/ingest/report.py` `write_report` :105, `build_report` :42 | email1.py, email1_verify.py |
| Research CLI subparsers | `tools/research/__main__.py` subparsers :477, `listings` :515, `openers` :528, `cmd_openers` :457 | the `email1` and `hiring` subparsers |
| Opener checks to reuse, never copy | `openers.py` `_person` :83, `listing_rows` :160, `allowed_numbers` :183, `_DASHES` :401, `_DISCOVERY_START` :409, `_CAUGHT_MY` :414, `sentences` :421, `names_listing` :438, `LIGHT_LEVELS` :461, `_HOW_LONG` :462, `shape_key` :495, `_collect` :517 | check_email1 |
| Company names | `tools/ingest/reply_text.py` `short_company_name` :253, `fix_company_names` :285, `has_full_company_name` :301 | prepare, RV-1 fill |
| Per-lead Smartlead variables | `tools/ingest/referrals.py` `sequence` :331, `campaign_config` :339, `prod_senders` :361, `to_field` :374 (the html branch), `DEV_SENDER` :82, `cmd_campaigns` :688 | campaigns, html_field |
| Paid read with a cap | `tools/finder/presence.py` (dry by default, `--cap-usd`), `tools/finder/treg.py` `TregClient` :62, `from_env` :81 | hiring.py |
| Attio list create and sync | `tools/ingest/bookings.py` `LIST_SLUG` :30, `list_id` :123, `ensure_list` :130, `sync_booking` :176, `main` :288 | magnet_list.py |
| Queue membership | `tools/ingest/queue.py` `Queue` :50, `_already_queued` :80, `enqueue` :99; `dispatch.py` `_remove_entry` :2711 | reject_drafts --unqueue |
| Sheet reads and fixtures | `tools/planner/sheet.py` `DEFAULT_SHEET_ID` :29, `GsheetsCLI` :63 (`get` :81), `FixtureSheet` :104-151, `read_demand` :213, `read_daily_totals` :291, `_norm_header` :419, `read_campaigns` :463 | outreach_copy client, fixtures, `sheet demand` |
| Git commit and push from a script | `context/process/workflows/batch-cursor/batch.py` `commit_and_push` :1018; loaded by path as `pick.py` `git_mod` :111 does | export --apply, commit_pick |
| Test module pattern (`FAILURES` list + `check()` + `main()`, run with `python3 -m` or as scripts) | `tools/ingest/test_review.py` `FAILURES` :27, `check` :30, `main` :460; `context/process/workflows/batch/test_pick.py` `FAILURES` :29, `check` :33 (`sys.argv` + `pk.main()`) | every new test |
| Selftest pattern | `tools/ingest/chase.py` `selftest` :1080, `main` :1091; `tools/ingest/dev_relay.py` `selftest` :309 | magnet_context, magnet_list, sales_campaigns |

### 4.2 Files by owner

**W1 · config, then the Cursor system**

| File | New/changed | What (features) | Mirror |
|---|---|---|---|
| `tools/ingest/outreach_copy.py` | new | §3.2 to §3.4; stdlib, relative imports; `__main__` hands off to `outreach_copy_cli.main` (F3, F4) | planner `sheet._norm_header` :419 for headers |
| `tools/ingest/outreach_copy_cli.py` | new | export/check/show; `default_client()` lazily imports `tools.planner.sheet.GsheetsCLI(sheet_id=SHEET_ID, dry_run=True)`; the guard; the pull hint (F3, F5) | `batch.py commit_and_push` :1018, `pick.py git_mod` :111 |
| `tools/ingest/test_outreach_copy.py`, `test_outreach_copy_cli.py` | new | spec CFG-2 tests 1-15 plus F2.7 second-SALES case, F3.9, F3.10, F3.11, F5.6 | `test_review.py` pattern |
| `tools/ingest/fixtures/outreach_copy/{live-2026-10-26.json, builder.py, <bad-ai fixture>}` | new | builder makes synthetic sheets; every other fixture YAML comes from `outreach_copy.dumps()`, never hand-written | `FixtureSheet` :104-151 |
| `context/strategy/outreach-copy-contract.md`, `tools/ingest/docs/outreach-copy.md` | new | CFG-4 (F4.3 needs ≥2 "never edit/read … yaml/sheet" lines) | |
| Wave 2: `context/process/workflows/batch-cursor/batch.py` | changed | ORC-CUR: `prep_writes` :708 (email1 prepare `--batch` replaces openers :720-735), `round_outputs_missing` :744, `stage_hooks_write` :875, `stage_hooks_judge` :899, `stage_finish` :917 (drop openers :930-938, render `--vars`), `cmd_check` :1474 (outreach_copy check, TREG line), `SheetReader` :1324 optional sheet_id; `REQUIRED_ENV` :1243 unchanged; hiring facts in every plan call (F8.8, F11.10, F12) | `sh_prepare` :215, `prompt_paths` :333 |
| `…/batch-cursor/round.py` | changed | `SUBAGENTS` :81, `PRIORITY` :83 (`SPLITTABLE` :84 unchanged), `step_check` :1131 pulls first, `step_pick` :1165 `--today` and `--accounts`, `cmd_init` :877 `--accounts`, new `step_hiring` after `step_bank` :1248 in `PREP_STEPS` :1257, `cmd_prepare_bg` :1261 commits after hiring, `cmd_dispatch` :1405 runs `git_pull` :499 then re-execs before loading round_dispatch (F1.8b, F6.9) | |
| `…/batch-cursor/round_dispatch.py` | changed | single-dispatch gate with per-lead counts, listed classes, `--rerun`, `dispatch[b].runs`, archive refusal, missing/partial review refusal (F23.3, F24.1); `LUKA_HOLDS` :80, `APPROVAL_HOLDS` :83, `REVIEW_PASS_THROUGH` :87, `NEGATION` :305, `gate` :412, `already_done` :579, `dispatch` :584, `dispatch_one` :696 | |
| `…/batch-cursor/round_report.py` | changed | hook x magnet round table before `### Listing groups (round)`, check 7 via `email1_tables.rule_hits`, Config line, H2 row, `LISTING_GROUPS` :63 label 3 `3 · No listing of their own`, `rule_checks` :566 follows the pair, never `LISTING_MAX_DAYS` :85 for listing-hook drafts (F9.6) | |
| `…/batch-cursor/cursor_cost.py` | changed | phases email1 and verify1, weights marked ESTIMATE | |
| `…/batch-cursor/{AGENT-round.md, AGENT.md, README.md, prompt-for-grok-round.md}` | changed | rule 6 lists six subagents; NEXT stop lines for STALE/ERROR and TREG; checks 1-7; the set-magnet and activate lines; prompt-for-grok keeps the single relay form. Never touch the HOLD banner block (W0's) | |
| `…/batch-cursor/test_batch.py`, `test_round.py`, `test_round_report.py`, `test_cursor_cost.py` (changed); `test_round_dispatch.py`, `test_agents_docs.py` (new) | | the ORC-CUR, F1.8b, F6.9, F9.6, F11.10, F23.3, F23.9, F23.11 cases | scripts, never pytest |
| `.cursor/agents/batch-email1-writer.md`, `batch-email1-verifier.md` (new); `batch-openers.md` (description starts `RETIRED 2026-10-26: never launch.`); `batch-listings.md` (window lines only, F9.5) | | `model: grok-4.7[fast=false]`; point only at the prompt files | `batch-listings.md`, `batch-hook-writer.md` |

**W2 · planner and pick, then the Claude Code workflow**

| File | New/changed | What (features) | Mirror |
|---|---|---|---|
| `tools/planner/pairs.py`, `test_pairs.py` | new | §3.6 (F7, F8) | |
| `tools/planner/models.py` | changed | after `WALK_FACT_NAMES` :177: `MAGNET_USE_CASE`, `HIRING_CATEGORY`, `HIRING_FACT_NAMES`; `PersonPick` :396 `tried_magnets`, `to_dict` :440 | `ACCOUNT_FACT_NAMES` :174 |
| `tools/planner/allocate.py` | changed | `allocate` :384 gains `magnet_fact_names` and `magnet_fit` (walk loop near :415-447) (F8, F9.1) | |
| `tools/planner/fill.py` | changed | `tried_magnets` beside `tried_use_cases` :308; carry through `_candidate` :424, `_pick` :609, `fill` :659 (`fill:fell_back` :706, `fill:held_planning` :714); canary exclusion | |
| `tools/planner/run.py` | changed | `plan` :115: config load after `read_campaigns` :244, `magnet_fact_names`, `magnet_fit`, the WARNING line | |
| `tools/planner/sheet.py` | changed | `sheet demand --day <T>` CLI (P-CELLS, F22.6) | `read_demand` :213 |
| `tools/planner/daily_review.py` | changed | canary exclusion in `attio_conversations` :982, `attio_enrolled` :1004 (F22.11) | |
| `tools/planner/test_allocate.py`, `test_accounts_fill.py`, `test_sheet_writeback.py`, `test_planner.py`, `test_daily_review.py` | changed | PLN-2 cases, F8.5, F8.8, F22.8, F22.11, F24.2 planner case | |
| `context/process/workflows/batch/pick.py` | changed | PLN-3 plus rev 5: `main` :236, `used_ids` :163 (unchanged), `rank` :174 (`plan_date` at :179 → `--today`), `fresh_bands` :185, `pool` :206, `commit_pick` :135 (branch rule :146 → upstream rule), `open_ids`, `--accounts`, canary exclusion (F5.3, F6, F7, F22.8, F23.4) | |
| `…/batch/test_pick.py` | changed | the seven PLN-3 tests plus `test_commit_pick_live_branch`, `test_accounts_flag_splits_evenly` | `test_rank_uncapped` :83 |
| Wave 2: `…/batch/batch-to-review-v5.js` | changed | ORC-CC: `S_PREP` :54 required keys, prep step 2 :146 becomes `email1 prepare --batch ${B}`, remove `OPENER_RULES` :152 and `openers()` :154-160, `parallel([email1, hooks])` at :180, render `--vars`, report 5c/5g/5f; `LISTING_RULES` :81 loses its window numbers (F9.5); hiring facts in plan calls | |
| `…/batch/batch_log.py`, `test_batch_log.py` | changed | email1 progress; find counts; canary exclusion; reads reports through `report.newest` | `ARCHIVE_PATH` :129, `sync` :2281, `verify` :2568 |
| `…/batch/email1_tables.py`, `test_email1_tables.py` | new | `load_rows`, `pair_table`, `person_table`, `rule_hits` (imports `email1.check_email1`, no copied regexes); exit 1 `no email1 run for <B>` | |
| `…/batch/test_batch_hooks.py` | changed | v5 harness labels (`prep-writes`, `email1-write`, `email1-verify`, no `openers`), `--vars`, `--batch`, the window grep | |

**W3 · research: writer, verifier, hiring, facts, listings**

| File | New/changed | What (features) | Mirror |
|---|---|---|---|
| `tools/research/email1.py`, `test_email1.py`, `fixtures/email1/*` | new | WV-1 plus rev 5 prepare inputs, `--batch`, `prompt_n`, fill split, `pin_pair` (F11, F13.11, F22.12) | openers.py `prepare` :284 / `ingest` :546 |
| `tools/research/email1_verify.py`, `test_email1_verify.py`, `fixtures/email1/responses/verify1-01.json` | new | WV-2 plus the one-line note (F11.6, F11.8) | judge.py `ingest` :338 |
| `tools/research/hiring.py`, `test_hiring.py`, `fixtures/hiring/*`, `docs/hiring.md` | new | SIG-H2 (F10) | presence.py + `TregClient` |
| `tools/research/facts.py` | changed | `DERIVED_NAMES` :36 gains `hiring_category`; `facts_for` :148 takes hiring as one set; `facts_for_files` :187, `load_facts` :119, `write_facts` :216 (F10.8) | listing set handling in `facts_for` |
| `tools/research/listings.py`, `test_listings.py` | changed | `MIN_DAYS` :51 / `MAX_DAYS` :54 from the sheet's union, `_METHOD` :140 window text (F9.4, F9.5) | |
| `tools/research/__main__.py` | changed | `email1` and `hiring` subparsers beside `openers` :528 | |
| `tools/research/reasons.py` | changed | the `email1`, `verify1`, `hiring` registries (§3.12) | |

**W4 · send path, approval, dispatch, reports**

| File | New/changed | What (features) | Mirror |
|---|---|---|---|
| `tools/ingest/sales_send.py`, `test_sales_send.py` | new | DS-1 plus `readback_lead`, `RETIRED_SALES_CAMPAIGNS`, `per_lead_hold(…, batch, rendered_ids)`. Imports only `.attio` and `.reply_text` (Lambda-safe, no cycle) (F13, F15) | `dispatch.read_send_vars` :451 |
| `tools/ingest/review.py`, `test_review.py`, `test_person_vars.py` | changed | DS-6 `push_hold` :129; RV-1 in `render` :159 (new branch before `researched` :246), `run` :335, `main` :373; `_norm` :69 | |
| `tools/ingest/dispatch.py`, `test_sales_dispatch.py` (new), `test_ingest.py`, `test_dispatch_scope.py` | changed | DS-5 plus rev 5: `use_case_token` :814, `_history` :1223, `lead_payload` :604, lead-build and push loops (~:1960-2420), `_enroll_and_push` :2603, report whitelist, `main` :2866 (`--batch`, archive refusal); `SV_CAMPAIGN` :436; `_names` :522; `assign` :899 | |
| `tools/ingest/preflight.py`, `test_preflight.py` | changed | `_blank` :256, `judge_campaign` :287 (`per_lead_copy`); the canary exemption (F22.8) | |
| `tools/ingest/reasons.py` | changed | the ingest codes in §3.12 (`REVIEW_REASONS` :600, `REVIEW_FLAGS` :610) | |
| `tools/ingest/report.py`, `test_report.py` (new) | changed | `newest`, `all`, the CLI (F23.7) | `write_report` :105 |
| `context/process/workflows/batch/approve_drafts.py`, `test_approve_drafts.py` (new) | changed | stale rule, `per-lead:` line, archive and review-report refusals (F23.1, F23.11); `main` :90, output line :122 | |
| `…/batch/reject_drafts.py`, `test_reject_drafts.py` | new | F24.2, F24.3 | approve_drafts.py; `Queue._already_queued` :80 |
| `…/batch/dispatch.sh`, `test_dispatch_sh.py` | changed | `--batch`, time-scoped lookup, dry-check freshness, archive and review-report refusals (F23.8, F24.1); today's lines: routing :41, dry :48-49, gate :58-59 | |

**W5 · Smartlead, schema, operator CLI, test runner, docs**

| File | New/changed | What (features) | Mirror |
|---|---|---|---|
| `tools/ingest/canary.py` | new (its first commit, merged before W4) | `is_canary` (F22) | |
| `tools/ingest/schema.py`, `test_schema.py` | changed | DS-2: the 3 enrollment fields in `DESIRED['campaign_enrollments']` (base :200) | existing create-only attributes |
| `tools/ingest/smartlead.py`, `test_smartlead.py` | changed | DS-4: `html_field`, `HTML_CUSTOM_FIELDS`, applied in `lead_body` :486; `resume_lead` beside `pause_lead` :1569 (`_resolve_lead_id` :1565, `add_lead` :1543, `_request` :1045) | referrals `to_field` :374 html branch, byte for byte |
| `tools/ingest/referrals.py` | changed | `to_field(...,'html')` delegates to `smartlead.html_field`; `bank_referral` :518 copies X's ids (F16.10) | |
| `tools/ingest/copy_doc.py`, `test_copy_doc.py` | changed | DS-3: `PER_LEAD_TOKENS` in `KNOWN_TOKENS` :80, `uses_per_lead_copy(spec)` | |
| `context/strategy/campaign-copy-2026-10.md` | changed | append `## Sales campaigns, per-lead copy (from 2026-10-26)` with 4 `###` sections | existing sections |
| `tools/ingest/campaign_reconcile.py` | changed | DS-7 `--only NAME` (repeatable) in `reconcile` :2200, `apply_actions` :1603, `main` :4403; per-lead create gets the sender pool | |
| `tools/ingest/sales_campaigns.py` | new | DS-8 plus every rev-5 subcommand in §3.14 | referrals `cmd_campaigns` :688 |
| `tools/ingest/fixtures/sales_render.json`, `fixtures/e2e/*` | new | render-test fixture; TEST-1 chain fixtures | |
| `tools/test_all.py` | new | TEST-0 with the pin (F21.5) | |
| `tools/ingest/test_sales_chain.py` | new | TEST-1, 9 checks | |
| DOCS (wave 3): `context/process/batch-runbook.md`, `context/process/box-batch-prompt.md`, `AGENTS.md`, `tools/ingest/CLAUDE.md` (Deploy and Rollback lines name deploy-clean.sh), `tools/planner/CLAUDE.md`, `tools/research/CLAUDE.md` | changed | runbook rules, step 0, round row 3b, `hiring_facts`, check 7, the gate line, the auto-reject line naming the hook's `listing_days` max (F9.6), set-magnet and activate lines. Never touch the HOLD banner block (W0's) | runbook reject line :457-458 |

**W6 · reply agent**

| File | New/changed | What (features) | Mirror (base lines) |
|---|---|---|---|
| `tools/ingest/reply_agent.py` | changed | RA-2 and RA-4b plus rev 5 (§3.14 reply agent). New code goes in a section `# lead magnets (Luka, 2026-10-25)`; new modules imported lazily inside the magnet path, wrapped so any failure gives a draft-only turn. Anchors (base): `OUTPUT_SCHEMA` :205, `Config` :332 (`REPLY_SEND_DELAY_SECONDS` default 180 at :402), `lane_asset` :481, `compose` :621, `lane_of` :655, `_PLACEHOLDER` :675, `text_guards` :834, `parent_blocks` :963, `send_refusal` :1322, `INTRO_ASK_NOTE` :1630, `complete_json` :2068, `parse_output` :2236, `build_messages` :2318, `flatten_record` :2390 (1500 cap :2400), `attio_crm` :2406, `fixture_crm` :2424, `_handle_reply` :2716, `_call_prep` :3038, `_objection_model` :3270, `digest_items` :3686, `_chase_thread` :4152, `_chase_turn` :4332, `_chase_on_reply` :4476, `_pointer_ask` :5308, `_answer` :5397, `_deliver` :5788, `_post_in_thread` :6195, `_handle_action` :7206, `cmd_replay` :14680, `cmd_health` :14833, `cmd_digest` :14861, `cmd_chase` :14896 | |
| `tools/ingest/deploy/reply_handler.py` | changed | `S3Store.get_text` (base `S3Store` :88, `_read` :109); kinds `outreach_copy`, `magnet_draft`; `chase` `as_of` only with `DEV_FIXTURES=='1'` (kinds at base :176-228) | existing kinds |
| `tools/ingest/dev_fixtures.py`, `fixtures/dev_reply_leads.json` | changed | S3 overlay merge (`load` :47, `match` :52, `lookup` :68); fixture leads `lukaeric+e2e-ra-l4@naironapp.com` (enrollment source), `lukaeric+e2e-ra-l2@naironapp.com` (send_vars source) | |
| `tools/ingest/test_magnet_reply.py` | new | spec RA-2 tests 1-11 (test 1 now asserts no 🧲) plus F16.10 to F16.19, F18.5, F18.8, F18.10 to F18.12, F19.5 | reply_agent selftest fakes |

**W7 · reply plumbing modules and deploy**

| File | New/changed | What (features) | Mirror |
|---|---|---|---|
| `tools/ingest/magnet_context.py` | new | RA-1 plus asset-token replacement, `get_text` load (F16) | |
| `tools/ingest/magnet_list.py` | new | RA-3 (F17) | bookings.py :123-176 |
| `tools/ingest/bookings.py` | changed | keyword params with today's defaults | |
| `tools/ingest/chase.py` | changed | RA-4a: constants beside :93-97, `next_workday` :240, `plan` :331, `next_step` :558, `finish_text` :648, `AwsCliStore` :754 gains `get_text` (`get` :762), selftest :1080 date table incl. Thanksgiving | |
| `tools/ingest/lead_lists.py` | changed | `CHASE_TO_ATTIO` :90 gains MAGNET | |
| `tools/ingest/cal.py` | changed | `Cal.days` :467 `not_before`, `pick_days` :284 floor, the date-floored link and no `HOSPITABLE_LINE` :74 in magnet threads; `block_text` :331, `first_offered_start` :356 unchanged outside magnet threads (F16.12) | |
| `tools/ingest/deploy/deploy.sh` | changed | RA-6 plus rev 5 (§3.14 Deploy). Base anchors: `BUCKET` :62, `REPLY_STATE_PREFIX` :68, `REPLY_AUTOSEND` :78, zip :165-166, reply role policy :231-248, reply env :259-287, updates :310-325 | |
| `tools/ingest/deploy/deploy-dev.sh` | changed | `MAGNET_REPLY`, `GTM_COMMIT`, `DEV_FIXTURES_OVERLAY_KEY`; note `REPLY_AUTOSEND="on"` hard-coded at :160 | |
| `tools/ingest/deploy/deploy-clean.sh`, `test_deploy_guard.sh`, `test_deploy_clean.sh` | new | §5.6 (F21) | |
| `tools/ingest/docs/fast-reply.md` | changed | RA-5: `## Lead magnets (2026-10-26)` with the flow, state, list, dates, CLIs, `MAGNET_REPLY=off`, switches kept across deploys, the hard-rollback order, the replay command | |

**W0 · coordinator only:** Outreach Copy sheet writes, planner sheet writes (rows, D8 flip, P), Attio live writes, S3, Smartlead live writes, Lambda deploys, git main, `context/process/decisions.md`, `context/history/status.md` top line, the HOLD banner blocks in the 8 files, `archived-batches.json`, `tools/test_known_failures.json`, `context/strategy/outreach-copy.yaml` (only through `export --apply`), everything in `loops/sales-hook-magnet/`.

**Nobody edits:** `tools/ingest/events.py` (no owner; the card sections stay in `parent_blocks`), `context/reply-agent/*`, `tools/linkedin/*`, `tools/finder/*`, `tools/ingest/deploy/lambda_handler.py`, `tools/ingest/attio.py`, `tools/ingest/segment.py`, `tools/ingest/account_state.py`, `tools/ingest/queue.py`, `tools/ingest/reply_text.py`, `.cursor/agents/batch-hook-writer.md`, `batch-hook-judge.md`, `batch-identify.md`. A change needed there goes to the coordinator as a spec.

---

## 5. Environments, commands, worktrees, deploys

### 5.1 Dev vs prod

| | Prod | Dev |
|---|---|---|
| Lambdas (us-east-1) | `gtm-ingest` (webhooks, `lambda_handler.handler`), `gtm-reply-agent` (`reply_handler.handler`). One zip ships both | `gtm-ingest-dev` (`DEV_FIXTURES=1`), `gtm-reply-agent-dev` (300 s, 512 MB, async retries 0) |
| Deploy script | `deploy.sh`, only under `deploy-clean.sh <sha> prod` | `deploy-dev.sh --no-vercel`, only under `deploy-clean.sh <sha> dev` |
| Log groups | `/aws/lambda/gtm-ingest`, `/aws/lambda/gtm-reply-agent` | `/aws/lambda/gtm-ingest-dev`, `/aws/lambda/gtm-reply-agent-dev` |
| Bucket | `gtm-hub-ingest-<account>` (`$INGEST_BUCKET` wins when set) | same bucket, `dev/` prefix only |
| Reply state | `prod/reply-threads/`, `prod/reply-drafts/`, `prod/referrals/`, `prod/reply-categories/`, `prod/reply-edits/`, `prod/reply-digest/` | the same under `dev/` |
| Config copy | `prod/outreach-copy/latest.yaml` | `dev/outreach-copy/latest.yaml` |
| Webhook dedupe markers | `webhook-seen/` (no env prefix) | `dev/webhook-seen/` |
| Inbox check | `inbox-check/` | `dev/inbox-check/` |
| Dev overlay | none | `dev/e2e/leads.json` (`DEV_FIXTURES_OVERLAY_KEY`) |
| Rollback zips | `$HOME/gtm-hub-rollback/<UTC stamp>/` and `s3://<bucket>/rollback/<UTC stamp>/` (`BASE-0/` for the first pair) | same |
| CRM | Attio | no Attio: `fixtures/dev_reply_leads.json` plus the S3 overlay |
| Slack | lead threads in #alerts (`C0C3ZNSAL91`); buttons work | the bot's DM with Luka (`D0C49NXN9UL`); buttons are dead (interactivity points at prod), so Send and Edit go through `aws lambda invoke` with minimal `slack_action` payloads |
| Reply sheet (`1lmqrTyC8lY5zuK_Le3rF7MsioZdEZ6jtYEtHe_fH8fU`) | prod tab | `Dev tests` tab (canary rows too) |
| Smartlead campaigns | the 4 new magnet campaigns; the 5 legacy (paused); podcast/advice/content/referral campaigns | `dev-e2e/sales/*` (§3.11), `dev-referral/L1..L4` |
| Reply delivery | the account-wide Smartlead webhook → Vercel proxy → `gtm-ingest` | Smartlead never delivers dev-campaign events to campaign-level webhooks: `dev_relay` polls dev campaigns (`--interval` 45 s) and posts to the dev ingress. The account-wide webhook also reaches prod `gtm-ingest`, which keeps `dev-` names quiet |

Read-only identity check: LAMBDA (prd-full shared checks) prints `mod, sha, magnet, autosend, commit, call_prep`. Never print a Lambda's env values.

### 5.2 Sheets

- **Outreach Copy:** `1wXhVf7yY5whP6cWdYVqyMYGA09vVfwzip6xINK9RON8` (crm@ owns it). Tabs: How it works, Lead magnets, Hooks, Hook x magnet, Follow-up assets, Interested replies.
- **Planner:** `1kQGmoW1n1RA4n_nzf9867MzVTI272-hhx_TMU48no90`. Campaigns tab (rows, Share %, Fallback, Status), month tab `'Oct 2026'` (row 2: P and E per day), `Daily` (batch_log dashboard, no P), `Batches`.
- Writes go only through `~/bin/gsheets` as crm@naironai.com (`get`, `update`, `append`, `sheet-id`, `tabs`). Never the Drive MCP for content, never a personal token or a service account.

### 5.3 Test inboxes, addresses, canaries

- **Seed inboxes (ours):** Google `lukaeric@naironteam.com`, `lukaeric@naironapp.com`; Microsoft `luka@naironworks.com`; `getnairon.com` (the dev sender `luka.e@getnairon.com`; pulled from prod sending for spam, fine for our own inboxes; spam placement there is expected and reported, never failed).
- **Read them** with InboxKit `mcp__inboxkit__list_email_threads` / `get_email_thread`; reply with `mcp__inboxkit__send_email` action reply. Never `run_inbox_placement_test` (free seed check only).
- **Every test address** matches `E2E_ADDRESS_RE` (§3.1), checked on the final payload right before `add_lead`.
- **Tags by use** (fresh tags every run, because Smartlead refuses a lead it already holds):
  - PROBE-0: `lukaeric+e2e-probe1@naironapp.com`; F14.8 `+e2e-d0-pp-g`, `-pp-m`, `-lp-g`, `-lp-m`, `-ctl-g`, `-ctl-m`;
  - stage-1 seeds: `+e2e-d1-…` (smoke `lukaeric+e2e-d1-smoke@naironapp.com`, read-back leg `lukaeric+e2e-d1-rb@naironapp.com`, per pair `lukaeric+e2e-d1-<lvl>-<pair>@naironapp.com`); stage-3 exerciser seeds `+e2e-d3-…`;
  - canaries (prod Attio people): `+e2e-s1-…`, `+e2e-s2-…` (for example `<getnairon local>+e2e-s2-<lvl>-m<id>@getnairon.com`, `luka+e2e-s2-…@naironworks.com`, the swap canary `+e2e-s2-swap-…`), `+e2e-s3-…`;
  - W6 fixture leads `lukaeric+e2e-ra-l4@naironapp.com`, `lukaeric+e2e-ra-l2@naironapp.com`.
- **Seeds are never Attio people** (F22.13): a dev send to a canary's address would reach the prod reply agent. `render-test` refuses an Attio person.
- **Canary company** `Nairon E2E Canary` (§3.14). Clean lists after each test with `canary-clean`; keep one canary for its real day-3 draft (a non-blocking watch).

### 5.4 Worktrees and branches

| Path | What | Rules |
|---|---|---|
| `/Users/lukaeric/.superset/projects/gtm-hub` | The shared checkout. Local `main` at d89255df: 1 commit ahead, 690 behind origin/main, about 56 dirty paths from other sessions, plus the 10-24 prod WIP and the untracked research and loop folders | Never build, test-as-truth, deploy, pick or dispatch here. Read-only, except the Step-0 copies of the WIP and LinkedIn files into temp worktrees |
| `/Users/lukaeric/.superset/projects/gtm-hub-live` | The live worktree (does not exist yet; Step 0 creates it: `git worktree add --track -b live ../gtm-hub-live origin/main`, then symlink `.env`) | Every live command, from here only, after `git pull --ff-only`. A manual push is always `git push origin HEAD:main` (a plain `git push` from branch `live` is refused; push.default is unset) |
| `../gtm-hub-W<n>` on branch `sm/W<n>` | One per worker, `.env` symlinked | Commit only owned paths, never `git add -A`, never `--apply`, never touch a live system |
| branch `sales-magnet` | Integration branch; W4 merges into it in the §7.3 order | Merged to main after the offline gate |
| branch `pre-loop-prod` | The exact tree prod ran before the loop (F1.10); `<prod-0 sha>` | The only sha `deploy-clean.sh --rollback` accepts |
| `$TMPDIR/deploy-<sha>` | deploy-clean.sh's detached worktree | Removed by its trap |
| `/tmp/mut-<n>` | Verifier's mutation-check worktrees (F26.4) | Never committed; removed after |

`<base sha>` = the F1.1 commit, read with `git show origin/main:loops/sales-hook-magnet/evidence/BASE-0/base-sha.txt`. `<prod-0 sha>` is in `evidence/BASE-0/prod-0-sha.txt`.

### 5.5 Commands

- **ENV, before every live command:** `cd ../gtm-hub-live && git pull --ff-only -q && set -a && . ./.env && set +a`. Never print `.env` values, Lambda env values or Unipile links.
- **Export (J1):** `cd ~/.superset/projects/gtm-hub-live && git pull --ff-only -q && set -a && . ./.env && set +a && python3 -m tools.ingest.outreach_copy export` (dry), then the same with `export --apply`.
- **Shared checks** (defined in prd-full.md "How to read"): PERSON `<RID>`, ENROLL `<RID>`, HISTORY `<CID> <E>`, THREAD `<env> <E>`, SLACK `<env> <E>`, READBACK `<B>`, P-CELLS `<T>`, LAMBDA `<fn>`, LOOPDIFF `<paths>`. Use them verbatim.
- **Read-only invokes** (the only ones a Re-check may run): `aws lambda invoke --function-name gtm-reply-agent --cli-binary-format raw-in-base64-out --payload '{"kind":"outreach_copy"}' /dev/stdout`, and the `{"kind":"health"}` that `python3 -m tools.ingest.reply_agent health --env prod` sends.
- **Dev Slack actions:** `aws lambda invoke --function-name gtm-reply-agent-dev --cli-binary-format raw-in-base64-out --payload '{"kind":"slack_action","payload":{"action":"send","draft_id":"<id>","user_name":"dev-e2e"}}' /dev/stdout`, plus the minimal `view_submission` for Edit.
- **Dev relay:** `python3 -m tools.ingest.dev_relay --once --lookback-minutes 20 --campaigns <dev campaign id>`, or loop mode in the background (45 s interval) during stage-1 replies.
- **Placeholders:** `<bucket>` = `gtm-hub-ingest-$(aws sts get-caller-identity --query Account --output text)`; `<B>` batch, `<L>` round, `<PD>` plan date in planner file names, `<T>` today, `<RID>`, `<CID>`, `<E>`, `<RUN>`, `<v>`.
- **Commit trailers:** every loop commit after the base carries `Loop: sales-hook-magnet` (LOOPDIFF depends on it), and ends with `Co-Authored-By: Claude Opus 5.5 (1M context) <noreply@anthropic.com>`. Merge resolutions are separate commits with the trailer.

### 5.6 Deploys: `tools/ingest/deploy/deploy-clean.sh <sha> prod|dev [--dry] [--rollback] [--switch-on]`

The only way to deploy (D13: the loop may deploy both Lambdas from a clean main commit after dev passes, rollback zips saved first).
1. **Prod gate:** `git fetch`, then `git merge-base --is-ancestor <sha> origin/main`; a sha only on a worker or `sales-magnet` branch is refused (`not on origin/main`). Dev accepts any sha on a remote branch.
2. **Ran in dev, both functions:** for prod, read `GTM_COMMIT` of both `gtm-ingest-dev` and `gtm-reply-agent-dev`; refuse unless each equals `<sha>` or `git diff --quiet <dev sha> <sha> -- tools/ingest tools/observe.py tools/finder context/reply-agent` holds: `REFUSED: <sha> has not run in dev (<fn> runs <dev sha>; shipped paths differ)`. Pass lines: `gtm-ingest-dev runs <sha>: ok`, `gtm-reply-agent-dev runs <sha>: ok`.
3. **Call-prep kept:** refuse a tree without `tools/ingest/call_prep.py` or without the `CALL_PREP` env in deploy.sh, except under `--rollback`.
4. **`--rollback`** accepts only `<prod-0 sha>`. It removes `/tmp/gtm-ingest.zip` first (prod-0's deploy.sh still uses it), runs the old script, then merges `GTM_COMMIT=<prod-0 sha>`, `MAGNET_REPLY=off` and the caller's `REPLY_AUTOSEND` into each function's live env (get-function-configuration, merge, one update; values never printed), then the post-check.
5. Prints `NOT SHIPPING:` with the shared checkout's dirty paths under tools/ and context/reply-agent, and the switch values it will keep.
6. `git worktree add --detach $TMPDIR/deploy-<sha> <sha>`, symlink `.env`.
7. Builds the zip (deploy.sh's private `GTM_ZIP`), runs the import smoke from the zip root: `python3 -c 'import ingest.reply_agent, ingest.events, lambda_handler, reply_handler'`.
8. Saves both current zips to `$HOME/gtm-hub-rollback/<UTC stamp>/` and `s3://<bucket>/rollback/<UTC stamp>/` (prod).
9. **Switches survive:** reads the live `MAGNET_REPLY` and `REPLY_AUTOSEND`, keeps them unless the caller sets them, prints `MAGNET_REPLY kept off (live value)` or the like; off to on needs `--switch-on` (`MAGNET_REPLY is off live: pass --switch-on to turn it on`).
10. Runs deploy.sh (prod) or `deploy-dev.sh --no-vercel` (dev) with `GTM_COMMIT=<sha>`.
11. **Post-check:** both functions report `GTM_COMMIT=<sha>` and `CodeSha256` equal to `openssl dgst -sha256 -binary <zip> | base64`; otherwise exit non-zero with the re-run and rollback commands. Append the sha to `evidence/deploys.txt`.
12. A trap removes the worktree. `--dry` prints the NOT SHIPPING list, the switch values and the planned steps with no AWS write.

Rollback map: soft `MAGNET_REPLY=off ./tools/ingest/deploy/deploy-clean.sh <sha> prod`; hard, in order: `reply_agent magnet-check --env prod --supersede-delivery-drafts --apply`, then `REPLY_AUTOSEND=off ./tools/ingest/deploy/deploy-clean.sh <prod-0 sha> prod --rollback`, then only if the deploy path is broken pause the 4 magnet campaigns and `aws lambda update-function-code --zip-file fileb://<saved zip>` per Lambda.

---

## 6. Tests and the suite pin

### 6.1 How tests run

- **No pytest.** `python3` is 3.14.5 and `python3 -m pytest` is not installed. Tests are module mains (`python3 -m tools.ingest.test_x`) or scripts (`PYTHONPATH=. python3 path/test_x.py`), using the `FAILURES` + `check()` + `main()` pattern. Selftests are `python3 -m tools.ingest.<module> --selftest`.
- **batch-cursor tests run as scripts only.** `PLAN_LOCK_PATH` and `DISPATCH_LOCK_PATH` are set only in their `main()`; under pytest they KeyError.
- **PyYAML is absent** (laptop, Lambda, Cursor VM). Nothing may import `yaml`; test 13 of CFG-2 cross-checks with PyYAML only if importable, else skips and prints.
- **No network in unit tests.** `tools/test_all.py` clears the env (`env -i PATH HOME`) and blocks sockets with a `sitecustomize` in a temp dir.
- **macOS has no `timeout`** (`gtimeout` is absent too).

### 6.2 Suites (spec §6.1 plus the PRD additions)

| Area | Command | Pass line |
|---|---|---|
| everything | `python3 -m tools.test_all` (full mode gates; `--fast` skips vitest and finder and never gates) | `ALL GREEN: <N> passed, 0 new failed, <k> known (BASE-0 pin) across <S> suites (report …)` |
| config | `python3 -m tools.ingest.test_outreach_copy`; `python3 -m tools.ingest.test_outreach_copy_cli` | `all outreach_copy tests passed`; `all outreach_copy_cli tests passed` |
| pairs, planner | `python3 -m tools.planner.test_pairs; echo exit=$?`; `python3 -m tools.planner.test_planner`; `python3 -m tools.planner.test_daily_review` | `exit=0`; the OK lines (test_channels FAIL is pinned) |
| pick | `PYTHONPATH=. python3 context/process/workflows/batch/test_pick.py` | `all pick tests passed` |
| writer, verifier | `python3 -m tools.research.test_email1`; `python3 -m tools.research.test_email1_verify` | `all email1 tests passed`; `all email1 verify tests passed` |
| hiring, listings | `python3 -m tools.research.test_hiring`; `python3 -m tools.research.test_listings` | `all N hiring tests passed`; pass |
| send path | `python3 -m tools.ingest.test_sales_send`; `…test_sales_dispatch`; `…test_review`; `…test_person_vars`; `…test_preflight`; `…test_ingest`; `…test_dispatch_cap`; `…test_dispatch_scope`; `…test_enroll_unconfirmed`; `…test_report` | `all sales_send tests passed`; `all sales dispatch tests passed`; `all review (R7) tests passed`; `all report tests passed`; pass lines |
| batch scripts | `PYTHONPATH=. python3 context/process/workflows/batch/test_approve_drafts.py`; `…/test_reject_drafts.py`; `…/test_dispatch_sh.py`; `…/test_batch_hooks.py`; `…/test_email1_tables.py`; `…/test_batch_log.py`; `bash -n context/process/workflows/batch/dispatch.sh` | `all approve_drafts tests passed`; pass lines |
| Cursor | `for t in test_batch test_round test_round_dispatch test_round_report test_cursor_cost test_agents_docs; do python3 context/process/workflows/batch-cursor/$t.py \| tail -1; done` | six pass lines |
| Smartlead, schema | `python3 -m tools.ingest.test_smartlead`; `…referrals --selftest`; `…campaign_reconcile --selftest`; `…sales_campaigns --selftest`; `…copy_doc --validate context/strategy/campaign-copy-2026-10.md`; `…test_copy_doc`; `…test_schema` | `SELFTEST PASSED`; `sales_campaigns selftest: all checks passed`; `clean`; pass lines |
| reply | `python3 -m tools.ingest.test_magnet_reply`; `…reply_agent --selftest`; `…magnet_context --selftest`; `…magnet_list --selftest`; `…bookings --selftest`; `…chase --selftest`; `…lead_lists --selftest`; `…cal --selftest`; `…events --selftest`; `…dev_relay --selftest` | `all N magnet reply tests passed`; `all reply_agent checks passed`; `all magnet_context checks passed`; pass lines |
| deploy | `bash tools/ingest/deploy/test_deploy_guard.sh`; `bash tools/ingest/deploy/test_deploy_clean.sh`; `bash -n` on the three scripts | `deploy guard: all checks passed`; `deploy-clean: all checks passed`; `syntax-ok` |
| chain | `python3 -m tools.ingest.test_sales_chain` | `sales chain: 9 checks passed` (red until every wave-1 item is merged: the integration goal) |
| regressions | `cd tools/linkedin && npx vitest run` | 0 failed |

`tools/test_all.py` runs every suite in its correct mode, at most 6 at a time; `--selftest` for reply_agent, events, chase, referrals, cal, lead_lists, dev_relay, pointer, inbox_check, campaign_reconcile, sweep_completed, bookings, jev, cutover, enrollment_repair, sort_tab, magnet_list, magnet_context, sales_campaigns; `copy_doc --validate`; vitest unless `--fast`; report `tools/ingest/runs/<date>-test-all.json`.

### 6.3 The suite pin (F21.5)

- At Step 0, in a worktree of `<base sha>`, run every suite above in full mode (vitest and finder included) and record each failing (suite module, exact FAIL label as printed) in `tools/test_known_failures.json`. Commit it as a test-only commit. It changes no LinkedIn code and no planner row.
- Known today: `tools.planner.test_channels` with 'the row names are the approved copy sections, one to one', plus the 4 LinkedIn-count FAIL labels in `tools.ingest.test_copy_doc`, each by name.
- `test_all` parses every FAIL line, runs test_channels directly, prints each pinned label as KNOWN, fails on any label outside the pin (a new failure inside a pinned module counts as new), and fails on a pinned label that no longer prints while the pin is not updated (`pin stale`).
- Once TEST-0 merges, test_all in full mode on a `<base sha>` worktree (with test_all.py copied in) must print exactly the pinned labels as KNOWN.

### 6.4 Evidence and verification (F26)

- A box flips only in a turn that pastes the exact command and its trimmed output. `evidence/F#.n.txt` on main is the record, never the proof. Workers return evidence text to the coordinator, which writes and commits the files from `../gtm-hub-live`.
- A deliverable is done only when its verify command's output is in the evidence. Missing evidence means not done.
- A fresh verifier agent, never the worker that built the code, re-runs the Re-check and returns exactly:
  ```
  VERIFY F#.n · verifier <agent label> (not worker W<k>) · at <UTC time>
  cmd: <exact command>
  exit: <n>
  output:
  <raw trimmed output>
  ```
- Mutation checks (F26.4): per one-way-door guard, `git worktree add /tmp/mut-<n> origin/main`, switch the guard off with a one-line edit printed as a diff, run its named test (it must fail non-zero), `git worktree remove --force /tmp/mut-<n>`, then the unmodified run passes. Guards: the archive refusal; activate's name, READBACK and after-approval guard; `delivery_refusal`; `push:per_lead_stale`, `push:campaign_retired`, the per-push read-back pause and its fence; the missing or partial review report refusal; set-magnet's refusals; the canary one-lead and after-approval rules, the canary-clean fence and the render-test Attio-person refusal; `magnet_list.remove`'s slug fence; reject_drafts' ownership guard; the deploy-clean prod gates and the deploy.sh guard.
- Copy quality of rendered emails is parked as "needs eyes": Luka judges it; it is never auto-passed.

---

## 7. Work breakdown: waves, deliverables, file ownership, merge order

This follows the revised 3-wave plan in `spec/done-statements-draft.md` (it applies the A44/A127 ownership moves), with the engineering-spec deliverable ids. Up to 6 workers in parallel (2026-10-25 leash). W4 and W6 (send-path risk) run on Opus; the others may run on Sonnet. The orchestrator runs each wave as one Workflow script exactly as `WAVES.md` defines (load the `workflow-authoring` skill first); the orchestrator alone merges, in §7.3 order.

### 7.1 Step 0 · W0 alone (before any worker starts)

In order, each commit from a temp worktree of origin/main with the files copied in as-is, pushed with `git push origin HEAD:main`:
1. The 10-23 LinkedIn engine fixes (F1.9): `tools/linkedin/convex/{alerts.ts, alerts.test.ts, control.ts, errors.ts, livefix.test.ts, send.ts}`, `tools/linkedin/docs/known-fixes.md`. No Convex deploy.
2. The 10-24 prod WIP (F1.1), whose sha is `<base sha>`: `tools/ingest/call_prep.py`, `phone_find.py`, `linkedin_find.py` and their tests; the hunks in attio.py, schema.py, events.py, reply_agent.py, deploy/deploy.sh, deploy/lambda_handler.py, deploy/reply_handler.py; `tools/web-uploader/api/phone-find.ts`, `linkedin-find.ts`. Then the F1.2 a/b/c checks and `first-deploy-delta.txt`.
3. The loop folder with `base-sha.txt`, plus `tools/ingest/runs/2026-10-25-pause-old-sales.json` and `2026-10-26-pause-old-sales-campaigns.json` (F1.11). From here on every loop commit carries `Loop: sales-hook-magnet`.

Then: the `pre-loop-prod` branch and `prod-0-sha.txt` (F1.10); the rollback zips outside git (F1.3); the cursor-oct23a archive entry on origin/main (F1.4); `../gtm-hub-live` (F3.8); the suite pin (§6.3); the chase baseline `reply_agent chase --env prod > evidence/BASE-0/baseline-chase-prod.txt` (a record only); the HOLD banner in `box-batch-prompt.md` and `prompt-for-grok-round.md` and the exception line in all 8 (F25.1); PROBE-0 lines 1 to 5 into `evidence/PROBE-0.md` (§10). Then the integration branch `sales-magnet` and the worker worktrees.

### 7.2 Waves

**Wave 1 · six workers; W3 waits so it builds on the real config and pairs modules**

| Worker | Deliverables | Features to read |
|---|---|---|
| W1 | CFG-2 → CFG-3 → CFG-4 | F2.7 (test case), F3, F4, F5 |
| W2 | PLN-1 → PLN-2 → PLN-3 (plus `sheet demand`, daily_review exclusion) | F5.3, F6, F7, F8, F9.1, F22.6, F22.8, F22.11, F23.4, F24.2 (planner case) |
| W4 | DS-1 (with `readback_lead`) → DS-6 → RV-1 → DS-5; report.py; approve_drafts, reject_drafts, dispatch.sh and tests; canary preflight exemption | F11.9 (render case), F13, F15, F22.8, F23, F24 |
| W5 | `canary.py` first (W5a), `html_field` (W5a), then DS-2, DS-3, DS-4 (with `resume_lead`), DS-7, the core of DS-8 (rows, status, inspect, campaigns, render-test, readback, unpush, activate), `bank_referral` carry, TEST-0 | F14, F15.9, F15.15, F16.10 (referrals side), F20.5, F21.5, F22 (canary.py) |
| W6 | RA-2 (the reply turn, card sections, `thread`, `replay`, repeat yes, times_from, get_text on S3Store) | F16, F19 |
| W7 | RA-1 → RA-3 → RA-4a (with `AwsCliStore.get_text`) → cal.py → RA-6 (deploy-clean, guards, tests) | F16.12, F16.17, F17, F18.1, F21 |

**Wave 2 · six workers; W7 is done**

| Worker | Deliverables | Features |
|---|---|---|
| W1 | ORC-CUR (batch-cursor/*, `.cursor/agents/*`, round_dispatch and its test) | F1.8b, F5.4, F6.9, F9.5, F9.6, F10.6, F11.5, F11.10, F12.2, F23.3, F23.9 |
| W2 | ORC-CC (v5, batch_log, email1_tables and tests) | F8.8, F9.5, F11.10, F12.1, F12.4 |
| W3 | WV-1 → WV-2, plus facts.py and listings.py | F8.8, F9.4, F9.5, F10.8 (facts side), F11, F13.11, F22.12 |
| W4 | fixes only its own files after the orchestrator's wave-1 merges (the ORCHESTRATOR merges, see WAVES.md) | |
| W5 | the rest of `sales_campaigns.py` (canary, canary-clean, exercise-plan, set-magnet, activate guards, readback counts), then TEST-1 | F13.12, F14.4, F15.10, F15.15, F22.7, F22.9, F22.10, F22.13 (selftest) |
| W6 | RA-4b (magnet-draft, supersede, `delivery_refusal`, reconcile, digest listing, magnet-check, chase CLIs) | F18, F19.5, F21.9 (supersede) |

**Wave 3 · up to four workers**

| Worker | Deliverables |
|---|---|
| W3 | SIG-H2 (`hiring.py`, `test_hiring.py`, `docs/hiring.md`, the hiring fact set in facts.py) (F10) |
| W5 | DOCS (runbook, box prompt, AGENTS.md, the 3 tool CLAUDE.md files) |
| W7 | RA-5 (`docs/fast-reply.md`) (F21.6, F16.19 doc line) |
| (orchestrator) | merges wave 3, then `sales-magnet` → main sha C (WAVES.md step 4) |

Then W0 runs the Step-1 live setup alone (§10).

### 7.3 Merge order into `sales-magnet`

1. W1 config
2. W5a (`canary.py` and `html_field` only)
3. W4
4. the rest of W5
5. W2 planner
6. W7
7. W6 RA-2
8. W3 WV
9. W2 ORC-CC
10. W1 ORC-CUR
11. W6 RA-4b
12. W5 TEST-1
13. W3 SIG-H2
14. W5 DOCS
15. W7 RA-5

`python3 -m tools.test_all --fast` after each merge; the full `test_all` plus `test_sales_chain` before main (the INT-1 offline gate). W5a goes before W4 because W4's preflight imports `canary.py` and dispatch uses `html_field`, while W5's sales_campaigns imports W4's sales_send. Merging to main is safe while the HOLD banner is up: every new path is per-lead-campaign-only or behind the freshness gate, and no Lambda changes until a deploy.

### 7.4 File ownership (no worker edits a file it doesn't own)

| Owner | Files |
|---|---|
| W1 | `tools/ingest/outreach_copy.py`, `outreach_copy_cli.py`, `test_outreach_copy.py`, `test_outreach_copy_cli.py`, `tools/ingest/fixtures/outreach_copy/*`, `context/strategy/outreach-copy-contract.md`, `tools/ingest/docs/outreach-copy.md`; wave 2: everything under `context/process/workflows/batch-cursor/` and `.cursor/agents/` (except the HOLD banner blocks) |
| W2 | `tools/planner/*`, `context/process/workflows/batch/pick.py`, `test_pick.py`; wave 2: `batch-to-review-v5.js`, `test_batch_hooks.py`, `batch_log.py`, `test_batch_log.py`, `email1_tables.py`, `test_email1_tables.py` |
| W3 | `tools/research/email1.py`, `email1_verify.py`, `hiring.py`, `facts.py`, `listings.py`, `__main__.py`, `reasons.py`, their tests (`test_email1.py`, `test_email1_verify.py`, `test_hiring.py`, `test_listings.py`), `tools/research/fixtures/email1/*`, `fixtures/hiring/*`, `tools/research/docs/hiring.md` |
| W4 | `tools/ingest/sales_send.py`, `dispatch.py`, `preflight.py`, `review.py`, `reasons.py`, `report.py`, `test_sales_send.py`, `test_sales_dispatch.py`, `test_review.py`, `test_person_vars.py`, `test_ingest.py`, `test_preflight.py`, `test_dispatch_scope.py`, `test_report.py`; `context/process/workflows/batch/approve_drafts.py`, `reject_drafts.py`, `dispatch.sh`, `test_approve_drafts.py`, `test_reject_drafts.py`, `test_dispatch_sh.py` |
| W5 | `tools/ingest/canary.py`, `schema.py`, `smartlead.py`, `referrals.py`, `copy_doc.py`, `campaign_reconcile.py`, `sales_campaigns.py`, `test_smartlead.py`, `test_schema.py`, `test_copy_doc.py`, `test_sales_chain.py`, `tools/ingest/fixtures/sales_render.json`, `tools/ingest/fixtures/e2e/*`, `context/strategy/campaign-copy-2026-10.md`, `tools/test_all.py`; wave 3 DOCS: `context/process/batch-runbook.md`, `context/process/box-batch-prompt.md`, `AGENTS.md`, `tools/ingest/CLAUDE.md`, `tools/planner/CLAUDE.md`, `tools/research/CLAUDE.md` (except the HOLD banner blocks) |
| W6 | `tools/ingest/reply_agent.py`, `deploy/reply_handler.py`, `dev_fixtures.py`, `fixtures/dev_reply_leads.json`, `test_magnet_reply.py` |
| W7 | `tools/ingest/magnet_context.py`, `magnet_list.py`, `bookings.py`, `chase.py`, `lead_lists.py`, `cal.py`, `deploy/deploy.sh`, `deploy/deploy-dev.sh`, `deploy/deploy-clean.sh`, `deploy/test_deploy_guard.sh`, `deploy/test_deploy_clean.sh`, `docs/fast-reply.md` |
| W0 | the sheets, Attio, S3, Smartlead, Lambdas, git main, `decisions.md`, `status.md` top line, the HOLD banner blocks in the 8 files (Step 0 and go-live only, when no worker holds those files), `archived-batches.json`, `tools/test_known_failures.json`, `context/strategy/outreach-copy.yaml` (only via `export --apply`), `loops/sales-hook-magnet/*` |

Cross-owner seams, resolved (A44, A127): `sales_send.readback_lead` is W4's; the `bank_referral` id carry is W5's (`referrals.py:518`) and W6 only passes the ids at its call site; `AwsCliStore.get_text` is W7's (`chase.py:754`) and `S3Store.get_text` is W6's (`reply_handler.py`, base :88); `events.slack_alert_blocks` (base :574, origin :461) has no owner, so the card sections stay in `parent_blocks` (W6); `HOSPITABLE_LINE` is in W7's `cal.py:74`. A worker that needs a change in someone else's file writes the change as a spec to the coordinator, who routes it to the owner. Stub other workers' modules by the §3 contracts until they merge.

### 7.5 The worker brief (what the coordinator hands each worker)

- its W-id, worktree path (`../gtm-hub-W<n>`), branch (`sm/W<n>`) and owned files (§7.4);
- its deliverable ids (§7.2) and the PRD features they serve;
- the instruction: "Build against CONTEXT.md §3. Stub other workers' modules by contract. Run each deliverable's verify command and return its exact output as evidence text. Commit only owned paths with the `Loop: sales-hook-magnet` trailer. Never `--apply`, never touch a live system, never `git add -A`, never print `.env`."
- for any `tools/ingest` module that ships in the Lambda zip: relative imports only, no top-level import of `tools.planner` or `tools.research`, stdlib only.
- a `claude-md-lines.md` note (module rows and gotchas) returned with the evidence, for W5's DOCS pass.

---

## 8. Known traps from the code

**Checkouts and git**
- **Stale shared checkout.** Local main is 690 behind origin/main and lacks the 11-250 size rule and the dispatch silent-failure alarms. pick.py run from there would pick out-of-ICP firms. Build only in worktrees of origin/main; run live only from `../gtm-hub-live`.
- **Untracked context.** The research folders, the loop folder and the 10-26 decisions entries exist only in the shared checkout. A fresh worktree doesn't have them.
- **`commit_pick` branch rule** (`pick.py:146`): it commits only on a branch named `main`. The live worktree is on branch `live`, so without the F6.8 upstream rule the Cursor side never sees the Claude Code round's firms.
- **Pushing from `live`:** always `git push origin HEAD:main`.
- **Never `git add -A`.** Other sessions' edits sit in the shared checkout and in shared files.
- **Shell:** in zsh, `"$VAR:tools/..."` is parsed as a `:t` modifier; write `"${VAR}:tools/..."` or `"origin/main:path"`. No `timeout` on macOS.
- **The never-truncating-append idiom** `open(p,'w').write(open(p).read()+row)` wipes the file. Read first, or use append mode.

**Lambda and deploy**
- **Prod runs uncommitted code** (call_prep, phone_find, linkedin_find, the TREG env, events.py +315 lines, reply_agent +216). A clean deploy without the F1.1 commit removes it. A tree with the reply_agent hunks but no `call_prep.py` crashes every sales yes at the lazy import.
- **First clean deploy ships code prod never ran:** `tools/ingest/{dispatch.py, icp.json, qualify.py, report.py, size_rule.py}`, `tools/observe.py`, `tools/finder/config.json`. Smoke it in dev on both functions first (F21.8).
- **deploy.sh replaces each Lambda's whole env** and ships both Lambdas from one zip. A var survives only if the keys list names it. Every merged tools/ingest change reaches gtm-ingest at once.
- **deploy.sh zips into `/tmp/gtm-ingest.zip` with `zip -qr`** (base :165), which adds to an existing archive and is deleted only on success. A failed deploy leaves a stale archive; another session can write the same path. Fixed by the private `GTM_ZIP` (F21.13).
- **deploy-dev.sh hard-codes `REPLY_AUTOSEND="on"`** (:160), and prod-0's scripts know nothing of `GTM_COMMIT` or `MAGNET_REPLY`. Hence the rollback env merge.
- **The zip root package is `ingest`, not `tools.ingest`.** Lambda modules use relative imports only; never import tools.planner or tools.research at top level; stdlib only (no PyYAML).
- **Never deploy from a batch session or the shared checkout** (deploy-from-clean-worktree).

**Config and YAML**
- **PyYAML is missing everywhere.** Only `outreach_copy.loads` reads the YAML.
- **Every reply-agent store reads JSON only** (`S3Store._read`, `AwsCliStore.get`). A YAML body raises and every magnet reply falls to `magnet_config_failed`. Hence `get_text`.
- **`oc:promise_over_5_days` matches `\bweeks?\b` anywhere** in a Live magnet's copy or Reply context. "next week" or "this week" in TEST copy trips it. F2.3 requires no such warning.
- **Header matching drops `(...)`**: today's headers read `Subject (per hook)` and `Criteria (set later)`, which normalise to `subject` and `criteria`.
- **Magnet 24's row is shifted** (its copy sits in What they get, Levels holds a note, Criteria holds `Idea`, Email 3 holds a note). It only warns while Idea. The loop never repairs it (A103).

**Picker and planner**
- **pick.py never re-picks a used firm** (`used_ids` :163, `fresh_bands` :185) and **ranks by `plan_date`** (`rank` :174-179): every firm touched after 10-06 reads In sequence forever. Both fixed in PLN-3.
- **pick.py always takes 25 accounts** (12 at 51-250, 13 at 11-50) with no flag. Hence `--accounts N`.
- **A Planning row keeps its Share % and banks it** (`fill:held_planning`). Leaving the 5 legacy rows on Planning would bank about half the sales allotment; they go to Archived in the D8 step.
- **campaign_reconcile treats Planning rows as build targets.** Hence `--only`. `sort_tab` renumbers rows; never run it during the build.
- **`python3 -m tools.planner.test_planner` already fails on origin/main** (`test_channels`), and `test_copy_doc` has 4 failures. Both are pinned; "0 new failed" is the bar.
- **`facts.DERIVED_NAMES = {'listing_category'}`.** Every other fact needs an http(s) `source_url`; `hiring_category: none` has no page, hence the DERIVED change.
- **`listings.py` hard-codes `MIN_DAYS = 30`, `MAX_DAYS = 70`** (:51, :54) and v5's `LISTING_RULES` hard-codes "UNDER 70" and "30-69" (:81). The window must come from the sheet (F9).
- **E (executed) is counted by enrolled_date.** Canary sends must be subtracted with `writeback.py <T> --adjust Email:sales=-<N> --note 'e2e canaries' --apply`.
- **P lives on the month tab** (`'Oct 2026'`, row 2), never on `Daily` (rebuilt on every sync).

**Writer, verifier, Cursor**
- **batch.py `prompt_paths()` treats every printed `.md` as a prompt.** prepare and verify-prepare print only prompt paths. 0 prompts means exit 1 plus `0 prompts written`, the shape `sh_prepare` accepts.
- **Cursor early exits.** prep_writes with no identify prompts, and the given-up paths, jump to finish. Every email1 branch needs its own test so the verifier is never skipped.
- **Cursor subagents must pin `model: grok-4.7[fast=false]`.** `model: inherit` is wrong.
- **round.py `cmd_dispatch` doesn't pull** before it loads round_dispatch, so a stale VM (the cursor-oct23a agent) would never see the archive refusal (F1.8).
- **round_dispatch orders review reports by mtime;** Cursor reports arrive by git pull, and `-10` sorts before `-9`. Use `report.newest`.
- **Nothing tells `email1 prepare` the batch label,** and `batch` already names the prompt chunk integer in the spec schemas. Hence `--batch` and `prompt_n`.
- **The writer prompt's skills line** must name the repo's `.claude/skills/human-copy/SKILL.md`, never `~/.claude`.

**Review, approval, dispatch**
- **review.render branch order.** The per-lead branch must come before `researched = dispatch.uses_pick_vars(copy_vars)` (`review.py:246`), or per-lead picks stop `review:not_personalized`.
- **`review.push_hold` holds approved emails once `_expires_at` passes** (:129). Approved must never expire (DS-6).
- **`review._norm`** handles Attio's `\r\n`. A Luka-deleted Subject line holds the email as `push:per_lead_invalid` (structural, not content).
- **`review.render` puts every passing person in `renders` with no outcome field** today; REVIEW_FLAGS holds unchanged, approval_kept, reset_to_draft and unfilled_variable. Add `outcome` and `review:luka_edit_kept`.
- **`write_report` adds `-2`, `-3` on a same-day label collision,** writes dry runs with `applied: false`, and nests tool data under `report`. Dispatch persists only a fixed whitelist; none of the 354 October dispatch reports has a `per_lead` section.
- **dispatch.sh finds its report with `ls -t … | grep -v dry | head -1`,** and its one-dry-run gate reuses any dry check from the last 60 minutes. Both are replaced (F23.8).
- **`approve_drafts.py` flips every Email pick whose review_email is a draft,** with no lane filter, and round_dispatch runs it with `--apply` on every batch.
- **Only `batch_log.py` reads `archived-batches.json`** (:129). dispatch.sh, dispatch.py, round_dispatch and approve_drafts never do, so archiving alone stops nothing. cursor-oct23a has 37 content Email picks with template copy and no approval gate.
- **`Queue.enqueue` posts `entry_values: {}`** (no batch on queue entries) and Queue has no remove method; unqueue uses `dispatch._remove_entry`'s way.
- **`use_case_token` re-touch** (`dispatch.py:814`) reads the last name token (`li/` names: the second token). It must return None for `magnet`, or the walk and dispatch treat every magnet as one offer. `is_magnet_campaign` must not be built on it.
- **`Dispatcher._history` adds campaign ids and tokens from every enrollment row, whatever its outcome** (:1223). It must skip `Never sent`.
- **Duplicate leads.** `smartlead.lead_body` sets `ignore_duplicate_leads_in_other_campaign: False` (:533): a person already in any campaign is refused. Use fresh `+tags` per dev run; canaries are new per stage.
- **Same-level re-touch after 90 days** hits `push:already_enrolled` (one lead per campaign) from about late January 2027; the fix is then a cycle-suffixed campaign (a non-goal).
- **`SmartleadProvider.pause_lead` exists (:1569); `resume_lead` does not.** `GET /leads/?email=` returns the lead's custom_fields.
- **Smartlead refuses to start a campaign with no leads,** and can't put an ACTIVE campaign back to DRAFTED. Hence activate's 0-lead skip, the per-level canaries in stage 2a, and the after-approval guard.
- **Smartlead delay semantics:** `delay` is the wait AFTER a step; [3,5,0] = day 0/3/8. Seed-test every new sequence (both Sep 2026 Instantly campaigns double-sent).
- **Campaign mailboxes are shared.** The 4 new campaigns share the 138 senders with the live podcast, advice and content campaigns; watch daily caps for 2 send days after activation (start stagger 10:00-10:15).

**HTML vs plain text in Smartlead**
- Custom fields go in as HTML: `referrals.to_field(text, 'html')` (`referrals.py:374`) makes `<p>` per paragraph, `<br>` per line, escapes `&` and `<`. The `text` format leaves `&` and `<` raw in the HTML part, so a `<b` in text would open a tag. The 2026-10-08 Gmail render test proved the html form.
- The conversion happens in exactly one place, `smartlead.lead_body`, through `html_field` on email_1..3 (`subject_1` stays raw). Attio keeps plain text. READBACK compares `custom_fields[email_k]` with `html_field(plain_k)`, byte for byte, never the plain text.
- The campaigns are plain-text sends (`plain_text True`); a visible `<p>`, `{{` or em dash in the inbox read is a FAIL. The readback selftest covers `&`, `<` and a triple blank line.

**Reply agent and chase**
- **`flatten_record` caps Attio values at 1500 chars** (base `reply_agent.py:2400`). Read send_vars from the raw record (a 2,400-char send_vars test exists).
- **The auto-send guard `_PLACEHOLDER`** (base :675) allows no digits inside brackets. It catches `[MAGNET LINK]` but not `[asset 12]`; hence the `text_guards` addition.
- **`send_refusal` has no placeholder rule** and refuses a `superseded` draft (the hard rollback relies on that). The morning digest leaves out every draft `send_refusal` refuses, so the slot check must be the separate `delivery_refusal`.
- **`_pointer_ask` returns `level` for any L1/L2 replier** (base :5308). Magnet leads skip it (except `wrong_person`).
- **`cal.pick_days` offers nothing before now + 20 h;** `Cal.days` fetches from today for `DAYS_AHEAD` (10) days with no not-before date; `cal.block_text` always ends `If not, grab any time here: <link>`; offered times live in thread state `offered` (`cal.first_offered_start`).
- **The reply agent auto-sends after `REPLY_SEND_DELAY_SECONDS` = 180,** scheduled at `max(reply_moment + 180 s, now + 30 s)`. Smartlead's detection lag moves SENT later; prod's 180-330 s window is a watch, not a gate.
- **`reply_agent chase --as-of` is refused only together with `--apply`.** A dry `--as-of` already runs against prod.
- **The chase cron runs weekdays only** (13:00 UTC). Outlook senders surface replies late (Smartlead reads Outlook every 30-60 min); use the Google sender for dev.
- **Dev Slack buttons are dead.** Use `aws lambda invoke` with minimal `slack_action` payloads.
- **The Smartlead webhook is account-wide,** so prod gtm-ingest also sees dev campaign events. Dev seeds must never be Attio people (F22.13). Prod gtm-ingest logs nothing that names a non-Attio seed or a `dev-` campaign, but every reply webhook leaves an S3 dedupe marker under `webhook-seen/` (`reply-t:webhook`; a `reply-t:inbox` marker is the inbox check and doesn't count).

**The old sales leads and campaigns**
- **The 721 paused leads.** All old sales leads are paused at lead level (10-25, `tools/ingest/runs/2026-10-25-pause-old-sales.json`: 719 in-progress leads paused across 4086413 (263), 4091651 (193), 4091654 (82), 4091659 (181); 4086417 had 0; the rulings say 721 and "0 left in sequence"). The check is always "0 in sequence", not the count. Never resume, unsubscribe or follow up on any of them (a non-goal and D14).
- **The paused-campaigns reply probe (F14.8).** The 4 legacy campaigns were also paused at campaign level on 2026-10-26 (`…/2026-10-26-pause-old-sales-campaigns.json`). Smartlead's docs don't say whether replies to a paused campaign still fire the reply webhook. PROBE-0 line 4 tests it by hand in Step 0, before any deploy: Leg A (campaign and lead paused), Leg B (lead paused in an ACTIVE campaign), an active control, each with one Google and one Microsoft sender (75-minute Microsoft window, a WAITING stop), plus an outbound leg. PASS needs both Leg A markers and both outbound messages. Only the campaign pause failing: resume the 4 legacy campaigns with leads still paused, count lead status before and after (0 in sequence), re-pause at once if any lead leaves paused, and dispatch nothing until the `push:campaign_retired` fence merges. The lead pause or the outbound failing: BLOCKED for Luka.
- **Retired campaigns can still be reached** through old queue entries: a sample of 2,000 of 3,538 queue entries shows 1 approved and 59 draft old-format sales people still queued. Hence the `push:campaign_retired` fence on all 5 legacy ids.
- **cursor-oct23a** (123 drafts since 10-24, plan date 2026-10-06) is retired whole: archived, drafts set to `none`, picks unqueued (164 of 167 Email picks queued, 35 of them content, plus 6 of b1's 8 LinkedIn picks), its Cursor agent stopped.

**The HOLD banner exception line**
- The HOLD is a banner only. There is no HOLD file and no HOLD gate in pick.py, batch.py or round.py, and none may be added (ruled 2026-10-26).
- origin/main has the banner in 6 of the 8 files (`box-batch-prompt.md` and `prompt-for-grok-round.md` lack it) and the exception line in none. Step 0 adds both.
- The exception line is exact: `Exception: a test round Luka launches himself ("Luka launches round <label>"), quoted in the chat that runs it.` F25.1 greps it with `HOLD (Luka, 2026-10-25)`: 8 lines ending `2`, then `3` after go-live adds the `Phase 1 live` line.
- The banner's headline already on origin/main ("do not run any batches, on either system …") stays word for word; the spec's alternative headline text is not used.
- Claude Code: the coordinator quotes Luka's launch message in the turn before the pick. Cursor: Grok puts Luka's exact line at the top of the agent's launch prompt, and Luka tells this conversation he launched it.
- Go-live removes no banner and never tells Grok rounds are back.

**Short company names**
- Never a company's full name in any email: prepare fills `{{company}}` with `reply_text.short_company_name`, check_email1 runs `fix_company_names` and flags `full_company_name`, RV-1 fills email_2/3 with the short name. `company_name` in the Smartlead payload (from `segment.flatten`) is the full Attio name and is never a fill source. A template naming `{{company_name}}` stops `review:missing_variable`.

**Never touch Instantly.** A campaign PATCH pauses an Instantly campaign. Sending runs on Smartlead.

---

## 9. Luka's hard rules for the build

### 9.1 Models and APIs
- **No API models in prospecting.** The email 1 writer and verifier run only as subscription agents inside the two batch systems: Claude Code subagents (v5, launched from an Opus session, no model param) and Cursor/Grok subagents (`grok-4.7[fast=false]`). Python never calls a model in the prospecting path.
- **The exceptions:** the reply agent keeps API model access (OpenRouter), and Jev (TypeSafe's reply classifier) stays. The finder's existing OpenRouter calls (persona, ICP, rank) stay as they are.
- **No new API usage anywhere without Luka's approval** (2026-10-26). F11.1 proves it with a grep and a LOOPDIFF. The only new paid calls approved are the H2/H92 hiring checks on treg (Indeed + LinkedIn, PAYG, price shown before spend, under $0.05 per batch) and the PROBE-0 treg calls (≤ $0.01). No new vendor, no subscription (PAYG only).
- **Inbox placement uses the free seed check only.** Never a paid placement test (`grep -c run_inbox_placement_test` over the evidence = 0).
- **Claude does all research,** never Luka.

### 9.2 Sheets
- **Never delete a sheet row, cell or tab** unless Luka says "delete". A hook, magnet or asset is retired by setting Status Dropped (`oc:row_removed` enforces it in the export).
- **Never edit Luka's rows** (H1 to H8, magnets 1 to 24, his follow-up assets), not one cell, including the new Signal and Link cells on his rows. The loop writes only: the appended Signal and Link columns, the five How-it-works rules, new section rows, and its own TEST rows (H90+, 90+, asset 90+). F2.7 proves it after every write: `Luka's cells changed: 0`.
- **Sheet writes go through `~/bin/gsheets` as crm@,** never the Drive MCP. Nothing is inserted between existing columns.
- **On the planner sheet** the loop may append the 4 rows (`sales_campaigns rows --apply`) and set test-day P on the month tab, logged and restored. The D8 flip (4 rows Live, 5 legacy rows Archived) waits for Luka. Real P totals are Luka's, in phase 2.

### 9.3 Voice rules for the TEST copy (Claude's drafts, "needs eyes")
- **Email 1 frame:** `Hi {{first_name}},` / blank / hook line + magnet line in one paragraph / blank / `Best,` / `Luka`. No opt-out line, in any email (2026-10-21).
- **Never "ai"** in a subject or magnet line (`(?i)\b(ai|a\.i\.)\b`), or anywhere in email 1. Emails 2-3 are not regex-checked for it; still keep them plain.
- **No em or en dashes anywhere.** Commas, periods, or nothing.
- **Subjects** use only `{{first_name}}` and `{{company}}` and never the listing name (ruled 2026-10-26).
- **Magnet line:** one line, sent word for word, concrete (a number, a place, a timeframe), with a clear yes ask in the "Just say yes and I'll send it" style. Placeholders only from {first_name, company} on the TEST magnets (they are always-fit). The work magnet (91) promises delivery as a link within 5 days; never name a period over 5 days and never use "week" or "weeks" (`oc:promise_over_5_days`). A delivered magnet is a link, never an attachment; never "attached".
- **Emails 2-3:** informational nudges per magnet, at least 40 characters, ending in `.`, `?` or `!`, no leftover braces beyond the allowed placeholders.
- **Reply context** (one cell per magnet): names `[asset 90]` where the asset fits, and says to offer call times from the deliver-by date on. All timing rules live here, never in code. **Reply notes** on every TEST hook, for replies that react to the hook ("who are you?", "not our listing").
- **Provenance style (Luka, 2026-10-25):** where a hook says how we found them, name the plain, real source the way human-copy's provenance rule shows ("I was googling...", "chatgpt..."); the discovery verbs below stay banned. The direct and who-I-am TEST hooks need no provenance.
- **The human-copy rules** (`.claude/skills/human-copy/SKILL.md`): no discovery verbs (saw, read, noticed, came across, caught my attention), no AI tells (leverage, unlock, seamless, "not just", tricolons, hedges), keep apostrophes, casual but not sloppy, one claim per sentence, never explain their own business to them, never name where proof came from, short firm names only, a level-fit message (L1/L2 run their people better; savings talk is L3/L4), problem first where we offer what we do. Read every email as the recipient before it ships (lead-eye check).
- **The `TEST · ` prefix** goes only in name cells. No copy cell says "test".

### 9.4 One-way doors (prd-full.md §6; each needs the decider's line quoted in the same turn as the command, recorded in `evidence/approvals.md`)

| # | Door | Decider |
|---|---|---|
| D1 | Commit the 10-24 live WIP and the 10-23 LinkedIn fixes to origin/main | Ruled yes; loop does it first |
| D2 | Outreach Copy structure edits and the loop's own TEST rows | Loop (crm@), never Luka's rows (F2.7) |
| D3 | Flip the TEST rows Live, the exports, the TEST hook swap | Loop |
| D4 | Attio schema creates (3 enrollment fields, Magnet needed list) | Loop, add-only |
| D5 | Canary company and people in prod Attio | Loop; cleaned off lists each test |
| D6 | Create the 4 prod campaigns as DRAFTED | Loop |
| D7 | Activate the 4 campaigns | Loop, only via `sales_campaigns activate`, after READBACK all equal in the same turn and after Luka's first approved magnet dispatch |
| D8 | Planner Campaigns tab: the 4 rows Live and the 5 legacy rows Archived (one step) | **Luka** |
| D9 | Run a test round despite the HOLD banner; two rounds on one day | **Luka's launch line per round** |
| D10 | Any dispatch to real prospects; a straggler rerun | **Luka approves the round** (a rerun needs its own quoted word) |
| D11 | Archive a round and clear its drafts | Loop for stage 1 and the exerciser labels; otherwise **Luka's "scrap round <L>"** |
| D12 | Paid spend (pick pre-check, find, bank, `hiring --apply`) | Covered by Luka's launch line; hiring prints its price first |
| D13 | Prod deploy of both Lambdas | Loop, after dev passes on both dev functions, rollback zips saved first |
| D14 | Anything that unsubscribes leads or edits a live campaign | **Luka.** Exceptions: the legacy resume after a failed F14.8 campaign-pause probe; dispatch's own pause of a lead it just pushed with a mismatch |
| D15 | Prod Attio list-entry deletes beyond Magnet needed delivery/cancel, canary cleanup and archived-batch unqueue | Loop only for canaries, the 10-26 retirement, the stage-1 and exerciser batches; otherwise **Luka** |
| D16 | Remove the HOLD banners for good | **Luka, phase 2.** Go-live only rewords them |
| D17 | Set real P totals | **Luka, phase 2** |
| D18 | `sales_campaigns unpush` of real prospects (any form), `--fix --resume` of a paused real lead, `unpush --fix` after a post-dispatch set-magnet | **Luka** for real prospects; loop for canaries and dev |

**The loop may do on its own:** everything marked Loop above; deploy to dev; merge to main and push after each verified item; set and restore test-day P; create Smartlead DRAFT campaigns; add-only Attio fields and lists; the TEST-row sheet work and exports.

### 9.5 Other standing rules
- **Dry run by default.** `--apply` only by the coordinator, after reading the dry output. Workers never write to a live system.
- **Never print or commit `.env` values, Lambda env values or Unipile links.**
- **Never run `tools.ingest.fleet_order` with `--apply`.**
- **Dispatch runs one batch at a time, from the main session** (or `round.py dispatch` on Cursor). One round at a time across both systems. Account lists are pushed the moment they are picked.
- **Both batch systems stay working** (two-batch-systems). Never retire or rewrite the Claude Code path while changing Cursor, or the reverse.
- **Other lanes unchanged:** podcast, advice, content (a template with no per-person approval) and LinkedIn (including the LinkedIn sales rows) keep today's copy and payloads; `context/reply-agent/` unchanged, the Carroll line included; the 11 people mid-sequence at firms where a colleague replied keep running.
- **No new Slack messages:** no new channels, DMs, digests, alerts, top-level posts or in-thread lines. Magnet dates ride inside the scheduled-send notice and the day-3 draft card. The only change to an existing message is the parent card's Hook and Magnet sections. A round's approval package goes back where Luka launched it.
- **No code checks on Luka's Attio edits.** His approved text goes out as written; the only refusal is structural (the Subject split).
- **Unapproved emails never change and never expire; approved emails dispatch even if late.** Calls and magnet work happen only after a yes.
- **Build only what is specified** (no-new-process-without-luka). Anything new or unclear goes in a BLOCKED stop with the one thing needed; never build from your own defaults. "Dont overcomplicate": pick the simplest mechanism.
- **Falsify vendor contracts by hand first** (PROBE-0) before building on them; if a vendor is unreachable, ship the change off.
- **Hive-side work and Convex deploys are out of scope.**
- **Deliverables Luka asked for are produced for review, never held for a go.**

---

## 10. Rollout at a glance, and the stop formats

One /goal per step, each with its own turn budget (80 turns per /goal, 2026-10-25). Each ends with the digest (`bash loops/sales-hook-magnet/digest.sh`, pasted in full), a BLOCKED stop at a Luka door, or a WAITING stop at a vendor clock.

| Step | Entry | Work | Exit (criteria pasted) |
|---|---|---|---|
| **Step 0 · Base** | the rulings | §7.1, plus PROBE-0: (1) Smartlead 3-step per-lead with delay 0 on `dev-e2e/sales/probe`; (2) InboxKit reply threading and `dev_relay` 200; (3) the 3 treg calls under $0.01 (raw bodies to `tools/research/fixtures/hiring/live-2026-10-26/`); (4) the F14.8 paused-campaign probe; (5) the sales calendar URL with `?month=YYYY-MM&date=YYYY-MM-DD` opens on that date (a Playwriter read). Nothing dispatches until F24 and the `push:campaign_retired` fence merge | F1.1 to F1.4, F1.9 to F1.11, F3.8, F25.1, the pin file, `evidence/PROBE-0.md` with five PASS or FAIL lines |
| **Step 1 · Build and integrate** | Step 0 exit | Waves 1 to 3 (§7), merges (§7.3), main sha C. Live setup by W0 alone, one step at a time, from `../gtm-hub-live`: (1) schema apply, add-only; (2) Magnet needed list; (3) the sheet: before-read, structure edits, TEST rows as Idea, status read, Live flip of H90, H91, 90, 91, asset 90 (H92 and H93 stay Idea), after-read and compare, STALE, `export --apply`; (4) planner rows appended (no flip); (5) `campaign_reconcile --only <4 names> --apply` (DRAFTED; run in the background, it can exceed 60 s); (6) legacy inspect baseline; (7) dev deploy, first-deploy smoke, switch-keep check; (8) dev campaigns incl. `unpush-check` and `readback-check`; (9) cursor-oct23a `reject_drafts --apply` and `--unqueue --apply` | F21.5 green on C; F3.3, F5.1; F14.1 DRAFTED; F14.6; F7.2; F1.5, F1.6, F1.8b; F2.1 to F2.5, F2.7; F6.9 (tests); F11.10 (tests); F13.12 (selftest); F14.4, F14.8; F15.9 (dev), F15.11 (tests, dev leg), F15.12 to F15.15; F16.17 to F16.19 (tests), F18.12 (tests); F21.8, F21.9 (dev), F21.10 to F21.13; F22.13 (selftest); F23.1 to F23.5, F23.7 to F23.11; F24.1 to F24.3; F25.1; F26.1; F26.4 |
| **Stage 1 · Dev, Claude Code** | Step 1 exit; both dev Lambdas on C; test-day P; one BLOCKED stop asking Luka for D8, his launch line (D9) and stopping the cursor-oct23a agent (F1.8a); his words quoted before the pick | 1 batch, `pick.py --apply --accounts 10`, the runbook and v5 up to the Attio render (drafts only; no `dispatch.sh`, no `linkedin_approve_queue --apply`); render-tests per (level, pair); `exercise-plan --stage s1`; `set-magnet` on one exerciser canary; `dev_relay` loop; replies (`Yes please` on 90 and on 91, one from L1/L2; `How much does this cost?`; `Who are you?` on H90; `That's not our listing.` on H91; a second `yes thanks!`); parent cards; the chase with `--as-of` incl. the open-draft case | F6.1, F6.9, F8.3, F9.2, F9.4, F11.2 to F11.10, F13.1 to F13.3, F13.12 (part 1), render-test threads, F16.3, F16.4, F16.5, F16.12, F16.14, F16.16, F16.18 (dev), F18.3 to F18.7 (dev), F19.4, F22.10, F22.12, F22.13, Luka's quality read (needs eyes), the batch and `e2e-s1-x` archived with reject and unqueue (F24.4) |
| **Stage 2a · Prod, Claude Code** | Stage 1 exit; prod deploy of both Lambdas from the dev sha (F21.3, F21.4, F21.7); F16.1, F16.9; Luka's launch line; test-day P | the full round (`--accounts 10`), pick pushed to main; Luka's one verdict (edits at least one email 1, rejects what he wants, names any swap → set-magnet, "approved"); approve_drafts, DRY_ONLY, one dispatch per batch with per-push read-back, writeback; READBACK all equal; canaries per empty level, per uncovered Live magnet (one L1/L2) and the swap canary (`set-magnet` + `unpush --fix`); READBACK `e2e-s2-canary`; the loop's `activate --batch <B> --batch e2e-s2-canary --apply`; WAITING until the send window opens | F6.2 to F6.4, F6.8, F6.9, F11.10, F12.4, F13.4, F13.12 (part 2), F15.1 to F15.3, F15.6, F15.7, F15.10, F15.11 (live), F20.4, F22.1, F22.7, F23.6, F23.10, F14.1 ACTIVE |
| **Stage 2b · Prod canary leg** | the WAITING time reached | HISTORY step 1 per campaign and canary; seed placement; canary yeses (incl. L1/L2 and a repeat yes); canary 2: `magnet-draft --apply`, dry digest, refused Send, Edit + Send; keep one canary for its real day-3 draft; `canary-clean`, writeback adjust, north-star line again | F15.4, F16.2 to F16.4, F16.14, F16.16, F16.18 (prod), F17.2 to F17.4, F18.2, F18.3, F18.4, F18.6, F18.12, F19.2, F22.2 to F22.5, F22.11 |
| **The swap** | stage 2 exit | H90 -> H93 and H91 -> H92 (H90 and H91 Idea, H93 and H92 Live, one write; never more than 2 and 2 Live); compare; export; `exercise-plan --stage s3` (H93x90, H93x91, H92x90, H92x91; seeds `+e2e-d3-…`); archive `e2e-s3-x` with reject and unqueue | F2.6, F2.7, F5.1, F14.5, F16.1, F22.10 (s3), F24.4 (s3-x) |
| **Stage 3 · Prod, Grok/Cursor** | stage 2 dispatched or archived (F12.5); TREG secrets in Cursor (Luka); Luka's `Luka launches round cursor-<date>a`, quoted; test-day P | Grok launches ONE Cursor agent (`round.py init --batches 1 --accounts 10`); `round.py next` to WAITING FOR APPROVAL (hiring runs); the coordinator pulls and posts email1_tables rule hits; Luka's relayed dispatch line; writeback; READBACK | F5.4, F6.9, F8.8, F10.1 to F10.3, F10.6, F10.7, F11.4, F11.5 (Cursor), F11.7, F11.10, F12.2, F12.3, F15.2, F15.6, F15.7, F15.11, F16.2, F23.6, `System: Cursor round v3` and Config lines, pairs only `H93x90`, `H93x91`, `H92x90`, `H92x91`, every Live pair exercised or accepted |
| **Go-live** | all three stages passed; Luka's final approval in chat | `check --s3` FRESH and the dry export pasted; the F2.7 compare once more; the 8 banners reworded (nothing removed); status.md top line; a decisions.md entry quoting Luka; commit only those files; restore test-day P; tell Grok nothing | PRD §5 done statements 1 to 9 |

**AMENDMENT (2026-10-29, Luka):** the "The swap" row and the "Stage 3" row's pairs above never ran as written. Luka's 2026-10-29 DS9 stage-3 ruling ("H92 + H90 (Recommended)" with "H91 back to Idea; H93 stays Dropped"; magnets stay M92 + M93; pairs H90x92, H90x93, H92x92, +H92x93 only if ticked; round size "8 accounts, cap 10 drafts (Recommended)"; lanes "Sales only (Recommended)") replaces both rows in full. See §2.4's 2026-10-29 amendment and done-statements.md DS9's amendment.

**Stop formats**
- **BLOCKED** (a Luka door): `## BLOCKED: waiting on Luka for D<n>`, the exact line or action needed from him, what is done, and what runs next. When it comes from a failure: what was tried and why each attempt failed, the best theory, and the one thing needed. No Slack ping. A valid stop, not a failed turn.
- **WAITING** (a vendor clock, never Luka): `## WAITING: <system> until <UTC time> (<criteria>)`, how the time was computed (for step 1's first send, the `sales_campaigns inspect` schedule line; for the PROBE-0 Microsoft leg, the REPLY time plus 75 minutes), and the resume set (a CronCreate id or a Monitor) and what runs on resume. Dispatch itself never waits for a send window.
- **On a stage FAIL:** fix, then re-run from the write phase (`resume_from 'contact'`) under the same label. Luka's edits survive (F13.8).

---

## 11. Open items and answered questions

**Answered by the newest rulings (2026-10-26), now applied in prd-full.md §7 and A129**
- **Q5 · subjects and the listing name:** answered, "Subject lines never use the listing name (rule 11)".
- **Q8 · stage-1 size:** answered, "The dev test batch is 10 accounts, plus the pair exerciser so every Live pair runs at least once."
- **The rotation:** "test some other, more compatible combinations". Applied as H93 `TEST · Who I am` (signal none, L4 to L1), created as Idea with the other TEST rows and swapped in for H90 before stage 3, together with H92 for H91 (§2.4). A who-I-am hook is signal none like H90, so it adds no new plumbing path and no worker builds anything for it.

**Settled by Luka's 10-26 ruling** (first a coordinator decision; the last block of the rulings file now settles it)
- **Q13 · test content:** dedicated TEST rows (H90+, 90+), never more than 2 test hooks and 2 test magnets Live at a time, Luka's rows never edited; before stage 3, H90 -> H93 and H91 -> H92 (§2.4).
- **AMENDMENT (2026-10-29, Luka):** the swap this settled (H90 -> H93, H91 -> H92) was superseded before it ran. The actual stage-3 swap, from `context/process/decisions.md` 2026-10-29: "H92 + H90 (Recommended)" (H92 hiring, H90 Direct; "H91 back to Idea; H93 stays Dropped"); magnets stay M92 + M93. See §2.4 and done-statements.md DS9's amendment.

**Things that are records, not repeatable checks** (the digest prints them `RECORDED`): F1.2b, F6.5, F17.3, F18.2, F18.9 once real magnet yeses exist.

**Non-goals (prd-full.md §4), in short:** phase-2 content and the final matrix; other lanes' copy and code; the firm-level reply rule; auto-scoring, dashboards and Smartlead analytics; making magnets; automating delivery (no Smartlead-sent detection, no overdue alerts, no digest labels); resuming or unsubscribing the 721 old leads; lane volumes; the opt-out line and postal address; same-level re-touch after 90 days; paid placement tests; a code-enforced HOLD; a dispatch send-window rule; Hive work.
