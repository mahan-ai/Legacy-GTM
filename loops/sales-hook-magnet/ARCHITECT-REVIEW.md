# Architect review: sales hook x lead-magnet system, phase 1

**What this is:** the plan for the biggest upgrade to Nairon's outbound system. It replaces the failed sales email (2,509 sent, 1 interested) with a config-driven "hook x lead magnet" email. An autonomous build loop (`/goal`, up to 6 parallel workers) builds it, and it's proven in 3 test stages before go-live. Phase 1 is plumbing only, proven with TEST content. Phase 2 (real hooks and magnets) comes after.

**What we want from you:** critique the design and the plan before the loop runs. Most useful: wrong contracts, unsafe prod steps, over-engineering, missing failure paths, and checks that don't really prove the claim.

## Reading order (about 1.5 hours)

1. `PRD.md` (50k chars). Problem, scope, journeys, features F1-F26 with acceptance criteria, rollout, doors, risks.
2. `LOOP.md` + `GOAL.txt` + `WAVES.md`. The loop's finish line (10 done-statements), evidence rules and boundaries. The main session only orchestrates: every build wave runs as a dynamic Workflow (one worker per item in its own worktree, a fresh adversarial verifier per item, one fix retry), and the orchestrator alone merges and touches live systems.
3. `spec/done-statements.md`. The exact check and pasted evidence for each statement, build waves, and Luka's stop points.
4. `CONTEXT.md` (the loop's briefing). Canonical contracts (§3), module map with file:line anchors (§4), environments and deploy rules (§5), file ownership (§7), known traps (§8).
5. For detail:
   - `spec/prd-full.md` (297k chars, 219 criteria; wins over PRD.md on detail)
   - `spec/engineering-spec.md` (§2 contracts)
   - `spec/rulings-2026-10-24-26.md` (Luka's rulings, verbatim; later ones win)
   - `spec/gap-log.json` (155 gaps found and fixed in 4 critic rounds)

## The design in one paragraph
- **Config.** Luka edits a Google Sheet ("Outreach Copy": Hooks, Lead magnets, Hook x magnet, Follow-up assets). A validating export writes one committed YAML file and copies it to S3.
- **Picking hook and magnet.** The planner still chooses the lane. Inside sales, pure code chooses a hook (even split over Live hooks whose signal exists: listing, hiring, or none) and then a magnet (even split over the Live magnets ticked for that hook, filtered by level).
- **Writing and checking.** Subscription agents only (Claude Code in dev, Grok in Cursor in prod; no API models). They write the hook line so it joins the word-for-word magnet line. A verifier reads the whole email as the recipient and fixes it.
- **Approval and sending.** Luka approves and edits in Attio. One dispatch per round pushes to 4 new per-level Smartlead campaigns: `{{subject_1}}` and `{{email_1}}` per lead, with `{{email_2}}` and `{{email_3}}` filled from magnet templates. Each push is read back and compared.
- **Replies.** The reply Lambda reads magnet and hook context from S3. A yes gets an "on it" reply, the lead goes on an Attio "Magnet needed" list, and the chase drafts the delivery email on day 3.

## Decisions most worth challenging
1. **Two batch systems, two writer models (Claude, Grok), one prompt set.** Quality parity is proven only by the stage-3 e2e.
2. **A hand-rolled strict YAML subset** (no PyYAML; the Lambda and the Cursor VM are stdlib-only). Three hashes: content version, integrity, sheet fingerprint.
3. **Per-lead email variables in Smartlead,** stored as HTML while Attio holds plain text. READBACK compares them after normalisation. A mismatch pauses that lead; the small send window is accepted (Luka 10-26).
4. **Deploying from clean origin/main only,** while prod today runs a stale checkout plus uncommitted work. Step 0 commits that work as-is first. The first clean deploy ships about 689 commits prod has never run.
5. **Paused legacy campaigns.** It's unverified whether a paused Smartlead campaign still fires the reply webhook. PROBE-0 tests it first; if replies are lost, the campaigns are resumed (leads stay paused) and fenced in code.
6. **The `/goal` evaluator only sees the transcript,** so every check pastes command output plus a VERIFY block from a fresh agent.
7. **Test content is dedicated TEST rows** (H90-H93, magnets 90-91), rotated so the listing, hiring, direct and who-I-am hooks and the no-work and work-promising magnets are all exercised, with 2 hooks x 2 magnets Live at a time.

## Known open risks
- The timeline (live today) depends on Luka's approval stops: 6 planned BLOCKED points, listed in done-statements.md.
- Grok round quality is untested until stage 3.
- treg's sign-in inside Claude had expired; research ran through the CLI with `TREG_TOKEN`.
- `TREG_TOKEN` and `TREG_ORG` must be in the Cursor agent's Secrets before stage 3.

## Where the code is
Repo `gtm-hub`, base `origin/main` 4c51b412 (it holds the HOLD banners and Luka's rulings). Main touch points:
- `tools/planner/{allocate,fill,route,pick}.py`
- `tools/research/{openers,judge,listings}.py`
- `tools/ingest/{dispatch,preflight,review,smartlead,referrals,reply_agent,chase,lead_lists,events}.py`
- `context/process/workflows/batch/batch-to-review-v5.js`
- `context/process/workflows/batch-cursor/{round,batch}.py`

New modules: `outreach_copy`, `pairs`, `email1`, `sales_send`, `sales_campaigns`, `hiring`, `magnet_list`, `canary`, `test_all`. Anchors are in CONTEXT.md §4.
