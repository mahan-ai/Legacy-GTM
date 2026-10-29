# Sales hook x magnet, phase 1 (plumbing): PRD

- **Date:** 2026-10-26 (revision 5: assembled 2026-10-26). **Readers:** Luka, and the build loop in `loops/sales-hook-magnet/`.
- **Sources, in order of authority:**
  1. `loops/sales-hook-magnet/spec/rulings-2026-10-24-26.md`: Luka's rulings. Later entries win.
  2. `loops/sales-hook-magnet/spec/engineering-spec.md`: its §2 contracts are canonical. "Spec §x" below means this file.
  3. Memory notes: sales-redesign-design, lead-magnet-rules, no-api-models, two-batch-systems, deploy-from-clean-worktree.
- **When this PRD and the spec disagree, the rulings decide.** Appendix A lists every delta so the coordinator can patch the spec.
- **What revision 5 changes** (details in each feature and in Appendix A99-A128):
  - **One full document again.** Revision 3's full text, revision 4's rewritten tail (§4 to Appendix A, A99-A124), and every round-4 gap fix written into F1-F26.
  - **Test content lives in dedicated TEST rows** (coordinator decision 2026-10-26, inside Luka's "Claude creates the test rows" and "Test content: 2 hooks and 2 magnets"). The loop creates hooks H90-H93, magnets 90-91 and asset 90, all named `TEST · …`. Luka's own rows (H1-H8, magnets 1-24) are never edited by the loop (F2.7). Revision 4's named overwrites of magnets 11 and 24 (A103) are withdrawn, and Q13 is settled (by Luka's 10-26 rotation ruling, §7).
  - **Per-push read-back and pause** replaces the send-window rule (Luka 2026-10-26, Q11 answered): F15.11, F15.15. Nothing waits for a send window.
  - **The HOLD stays after phase-1 go-live,** until phase 2 content is final. Go-live rewords the 8 banners and removes none (F25.3, A100).
  - **One dispatch per round, after approval** (2026-10-26). No two-pass dispatch exists anywhere in this PRD.
  - **The Slack reply alert names the hook and the magnet** the lead got, with the sheet names (F16.16). It is now phase-1 done-statement 9.
  - **Revision-4 criteria written out in full:** F2.7 (now "Luka's rows untouched"), F6.9, F11.10, F13.12 (`set-magnet`), F15.15, F16.17-F16.19, F18.12, F21.13, F23.10, F23.11, and the rewritten F14.4, F14.8, F19.2, F22.6, F25.3 and F26.1.
  - **Kept from revision 3:** one approval and one dispatch per batch, as today; the loop owns the test content and activates the 4 new campaigns after READBACK all equal; the HOLD is a banner only, with no HOLD file and no code gate.
- **Applied after assembly (2026-10-26, the last block of the rulings file, which is newer than revision 5):**
  - Q5 and Q8 are answered (§7): subject lines never use the listing name (rule 11); the dev test batch is 10 accounts plus the pair exerciser.
  - "Test some other, more compatible combinations": a who-I-am TEST hook H93 joins the rotation. Before stage 3, H90 and H91 go to Idea and H92 and H93 go Live, still 2 hooks and 2 magnets, every level covered. Across the stages the rotation exercises the listing signal, the hiring signal, a no-signal direct hook and a who-I-am hook, with a no-work magnet and a work-promising magnet (F2, F2.6, F22.10, §5, A129).
- **Checked against the real code and systems on origin/main 4c51b412 (2026-10-26):**
  - pick.py still never re-picks a used firm (`used_ids`, `fresh_bands`). It ranks by `plan_date`, not today.
  - `review.push_hold` still holds approved emails once `_expires_at` passes.
  - Dispatch re-touch memory still keys on the last token of the campaign name (`dispatch.use_case_token`).
  - The reply agent auto-sends after `REPLY_SEND_DELAY_SECONDS` = 180. Send refusals already post an in-thread warning (`send_refusal`, `_post_in_thread`).
  - None of the new modules exist yet: outreach_copy, pairs, email1, hiring, sales_send, magnet_context, magnet_list, sales_campaigns, reject_drafts.
  - The Outreach Copy sheet has no Signal column. Every hook and magnet is still Idea.
  - HOLD banners are on origin/main in 6 files.
  - cursor-oct23a-b1 has 6 LinkedIn picks queued (marker dated 2026-10-24).
  - The 10-24 call-prep and phone-find code is still uncommitted.
- **Also checked for revision 1 (read-only):**
  - `approve_drafts.py` flips every Email pick whose review_email is a draft. It has no lane filter. `round_dispatch.dispatch_one` runs it with `--apply` on every batch.
  - `round_dispatch.already_done` skips a batch whose dispatch is done. The NEGATION regex refuses `not|no|never|hold|wait|except|…`. The gate's hold lists are fixed: `LUKA_HOLDS`, `APPROVAL_HOLDS`, `REVIEW_PASS_THROUGH`.
  - Only `batch_log.py` reads `archived-batches.json`. dispatch.sh, dispatch.py, round_dispatch and approve_drafts never read it.
  - cursor-oct23a has 37 content Email picks (b1 11, b2 14, b3 5, b4 7). They are template copy with no approval gate. b1 has 8 LinkedIn picks (5 sales, 2 podcast, 1 mentorship), and 6 of them were queued.
  - Campaign queue entries carry no batch (`Queue.enqueue` posts `entry_values: {}`). Queue has no remove method.
  - `facts.DERIVED_NAMES = {'listing_category'}`. Every other fact needs an http(s) `source_url`. Only the listing facts are taken as one set.
  - `cal.block_text` always ends `If not, grab any time here: <link>`.
  - `python3 -m tools.planner.test_planner` already fails on origin/main (`1 FAILURE(S) … test_channels`). `test_copy_doc` has 4 failures there too.
  - `../gtm-hub-live` does not exist. Local main is 1 commit ahead of origin/main and 690 behind, with 56 dirty paths.
  - The WIP files (attio, schema, events, reply_agent, deploy/*) are identical on local main and origin/main.
  - origin/main ships 7 code files that prod has never run: `tools/ingest/{dispatch.py, icp.json, qualify.py, report.py, size_rule.py}`, `tools/observe.py`, `tools/finder/config.json`.
  - `reply_agent chase --as-of` is refused only together with `--apply`. A dry `--as-of` already runs against prod.
  - `send_refusal` has no placeholder rule. It refuses a draft whose status is `superseded`.
  - `deploy.sh` honours `REPLY_AUTOSEND=off` from the shell.
- **Also checked for revision 2 (read-only):**
  - dispatch.sh finds its report with `ls -t tools/ingest/runs/*"$b"-dispatch*.json | grep -v dry | head -1`. Its one-dry-run gate reuses any `$b-dispatch-dry-check*` report from the last 60 minutes.
  - `pick.py commit_pick` commits only when the branch is named `main` (line 146). It is the only branch-name check in the workflows, tools/ingest and tools/planner.
  - `round.py cmd_dispatch` does not `git_pull` before it loads round_dispatch. round_dispatch orders review reports by mtime.
  - The auto-send guard `_PLACEHOLDER` (reply_agent.py:648) allows no digits inside brackets. It catches `[MAGNET LINK]` but not `[asset 12]`.
  - `tools/research/listings.py` hard-codes `MIN_DAYS = 30` and `MAX_DAYS = 70`.
  - Attio `persona` options: `C-suite`, `Head of leasing`, `Head of operations`, `Leasing manager`, `Leasing agent`. The sendable `email_verification` values are `Verified` and `Catch-all`.
  - `write_report` adds `-2`, `-3` on a same-day label collision. It also writes dry runs, with `applied: false`.
  - deploy.sh takes its bucket from `INGEST_BUCKET` when that is set.
  - `review._norm`, `dispatch._names` and `reply_text.short_company_name` exist. `test_listings.py`, `test_batch_log.py` and `test_dispatch_sh.py` exist. `test_report.py` and `test_linkedin_queue.py` do not.
- **Also checked for revision 3 (read-only):**
  - The rulings file was last edited 2026-10-26 14:33, after revision 2. All its 10-26 entries are applied here.
  - The 4 old sales campaigns 4086413, 4091651, 4091654 and 4091659 went ACTIVE to PAUSED at 14:25 (`tools/ingest/runs/2026-10-26-pause-old-sales-campaigns.json`, uncommitted).
  - The 7 uncommitted LinkedIn engine paths (alerts.ts, alerts.test.ts, control.ts, errors.ts, livefix.test.ts, send.ts, docs/known-fixes.md) have identical bases on local main and origin/main (`git diff --stat main origin/main -- <paths>` is empty). They commit as-is without reverting anyone.
  - The banner files on origin/main: `AGENTS.md`, `context/history/status.md`, `context/process/batch-runbook.md`, and the batch-cursor `AGENT-round.md`, `AGENT.md` and `README.md`. `context/process/box-batch-prompt.md` and `context/process/workflows/batch-cursor/prompt-for-grok-round.md` have no banner.
  - `cal.pick_days` offers nothing before now + 20 h. `Cal.days(cal, now, …)` fetches from today for `DAYS_AHEAD` days and takes no not-before date. The offered times live in thread state `offered`; `cal.first_offered_start` reads them.
  - `review.render` puts every passing person (rendered, unchanged, approval_kept, reset_to_draft) in `renders`, with no outcome field. `REVIEW_FLAGS` holds unchanged, approval_kept, reset_to_draft and unfilled_variable.
  - `Dispatcher._history` (dispatch.py:1251-1276) adds campaign ids and use-case tokens from every enrollment row, whatever its outcome.
  - `round_dispatch.already_done` (:579) skips a batch whose dispatch status is `done` with an existing report.
  - `_pointer_ask` (reply_agent.py:5236) returns `level` for any L1/L2 replier.
  - The sheet today: H3 "Direct: this is a cold email" has signal "None, fits everyone" and levels L4, L3, L2, L1. H1 and H2 are L4, L3, L2. Magnet 11 "After-hours check" uses `{{company}}`. Magnet 24 has no Copy yet.
- **Also checked for revisions 4 and 5 (read-only, from the round-4 gap hunt):**
  - Luka's rows can't make a Live test set without edits to his cells. Magnet 11's Levels and Who it's for read `L4, L3`. Magnet 24's row is shifted: its copy sits in What they get, Levels holds a note, Criteria holds `Idea`, and Email 3 holds a note. So phase 1 uses its own TEST rows (F2).
  - Run reports keep each tool's data under a nested `report` key. Dispatch persists only a fixed whitelist there, with no per-lane counts (F23.10).
  - Every reply-agent store reads JSON only (`S3Store._read`, `AwsCliStore.get`), so a YAML body raises (F16.17).
  - Prod gtm-ingest logs nothing that names a non-Attio seed or a `dev-` campaign. A Smartlead reply webhook does leave an S3 dedupe marker under `webhook-seen/` (F14.8).
  - deploy.sh zips into the fixed path `/tmp/gtm-ingest.zip` with `zip -qr`, which adds to an existing archive. The prod-0 deploy scripts set no `GTM_COMMIT`, and its deploy-dev.sh hard-codes `REPLY_AUTOSEND=on` (F21.13).
  - P lives on the planner's month tab (`'Oct 2026'`, row 2, P and E per day). The `Daily` tab is batch_log's dashboard and has no P (F22.6).
  - origin/main holds 354 applied dispatch reports from October rounds. None has a `per_lead` section (F14.4).
  - `SmartleadProvider.pause_lead` exists and `resume_lead` does not. `GET /leads/?email=` returns the lead's custom_fields (F15.11).
  - pick.py always takes 25 accounts per batch (12 at 51-250, 13 at 11-50), with no flag to change it (F6.9).
  - Nothing tells `email1 prepare` the batch label, and `batch` already names the prompt-chunk integer in the writer and verifier schemas (F11.10).

## How to read the acceptance criteria

- Each criterion is numbered F#.n. Someone with zero context can run it.
- **Check** is the exact command or procedure. **Re-check** is the read-only version a verifier runs (see below).
- **Evidence** must appear in the conversation, in the same turn the box flips: the exact command and its trimmed output. A copy also goes to `loops/sales-hook-magnet/evidence/F#.n.txt` on main, but only for the record. The evaluator never reads files or follows links, so a file or a link alone never counts (F26). Missing evidence means not done.
- **When a box flips (2026-10-25, "Build-loop truth"):**
  - the test suites pass, with exit 0 shown, or with "0 new failures" against the BASE-0 pinned list (F21.5);
  - a fresh verifier agent re-runs the check, runs only its **Re-check** (below), and returns its result in the fixed VERIFY form (F26.5);
  - end-to-end evidence comes from real systems: Smartlead message history, the Attio record, the Slack thread (read back with SLACK below), the S3 object.
  - Copy quality is parked as "needs eyes". Luka judges it, and it is never auto-passed.
- **Re-checks are read-only.** The verifier never runs `--apply`, a deploy, a Send, or anything that opens a door (§6).
  - Two Lambda invoke kinds only read, and are allowed in a Re-check: `{"kind":"outreach_copy"}` and `{"kind":"health"}` (the one `reply_agent health` sends). No other invoke is.
  - Where no Re-check is listed, the Check is already read-only and serves as the Re-check.
  - One-time events (F2.4, F14.8, F15.6, F16.3) are re-checked by reading the recorded systems again, never by repeating them.
  - **Repeatable or recorded.** Each criterion is tagged in digest.sh (F26.1). A repeatable one re-runs its Re-check every time. A recorded one held at one moment and is undone later by design (for example F1.2b, F6.5, F17.3, F18.2, F18.9). It prints `RECORDED F#.n <VERIFY time>` from the VERIFY block pasted when its box flipped, and is never re-run.

  | Criterion | Re-check (read-only) |
  |---|---|
  | F1.5 | dry `reject_drafts.py 2026-10-06 cursor-oct23a-b1 … b4` → `cleared now 0 \| read-back {'none': N}`; the 4 DRY_ONLY refusals (a refusal reads nothing) |
  | F1.6 | dry `reject_drafts.py --unqueue 2026-10-06 cursor-oct23a-b1 … b4` → every batch `Email 0 of n · LinkedIn 0 of n` |
  | F2.4, F2.6, F2.7 | the Status and tick cells read now, the loop-folder sheet compare against the recorded before-read (F2.7), and `git log -1 --format='%h %s' origin/main -- context/strategy/outreach-copy.yaml` |
  | F3.3, F3.4 | `git log -1 --format='%h %s' origin/main -- context/strategy/outreach-copy.yaml`, the 3 hashes, and a dry `export` printing `unchanged` |
  | F3.6, F14.4 | the fake-client and fake-git test cases only |
  | F10.2, F10.3 | `git show origin/main:<the hiring run report>`, printing `cost` and the canary fields |
  | F14.6, F15.9 | the InboxKit thread read, and READBACK on the e2e address |
  | F13.12 | PERSON and ENROLL for the canary, READBACK `e2e-s2-canary`, and `reply_agent magnet-check --env prod --campaign <its id>` |
  | F14.8 | HISTORY for the 6 probe leads, the `webhook-seen/` marker listing read again, the InboxKit outbound threads, and `sales_campaigns inspect --env prod --legacy` |
  | F15.2, F15.10, F15.15 | READBACK |
  | F15.11 | the dispatch report's `per_lead.paused`, and `sales_campaigns inspect --env <env> --lead <E>` plus HISTORY for each paused lead |
  | F15.6 | the quoted lines, plus the reports' `started` and ENROLL `created_at`, read again |
  | F15.7, F22.4 | `batch_log.py verify --day <T>` and a dry `writeback.py <T>` |
  | F16.1, F16.9 | LAMBDA, plus the read-only invoke kinds named above |
  | F16.3, F16.4, F16.18 | HISTORY, THREAD and SLACK for that lead, plus the log receipt line |
  | F16.16 | the first line of SLACK for that lead (the parent card) |
  | F17.3 | recorded: SLACK for canary 2 (the draft card) and THREAD `drafted_at`, never today's list |
  | F17.4 | `magnet_list show` and SLACK |
  | F18.12 | a dry `reply_agent digest --env prod` |
  | F18.3, F18.4, F18.6 | THREAD, HISTORY (no new SENT after the refusal), SLACK |
  | F21.3 | LAMBDA gtm-ingest and LAMBDA gtm-reply-agent |
  | F21.8, F21.10 | LAMBDA gtm-ingest-dev and gtm-reply-agent-dev, plus the recorded log lines read again |
  | F21.9 | LAMBDA gtm-reply-agent-dev, and THREAD dev for that draft showing `superseded` |
  | F22.1 | the selftest refusal case and the Attio query of canary people |
  | F22.3 | dry `canary-clean` → `0 canary entries` |
  | F22.6 | P-CELLS for each test day, and `evidence/P-changes.md` |
  | F22.7 | ENROLL and READBACK `e2e-s2-canary` |
  | F22.10 | `email1_tables.py --batch e2e-s1-x` (and `e2e-s3-x`) and the InboxKit threads |
  | F22.13 | the two CloudWatch reads |

- **Loop-provable or Luka-gated.** The loop can prove every criterion not listed below on its own. The listed ones wait on a Luka door (§6):

  | Door | Criteria that wait on it |
  |---|---|
  | D8 · Luka OKs the planner rows going Live and the legacy rows archived | F14.7 |
  | D9 · Luka's launch line for each stage | F6.2 to F6.4, F6.8 (live line), F6.9 (live line), F8.3, F9.1 (real file), F9.2, F9.3, F10.1 to F10.3, F10.7, F11.2 to F11.5, F11.7, F11.10 (live), F12.3 to F12.5, F13.1 to F13.3, F13.12 (live part 1), F25.2 |
  | D10 · Luka approves a round's dispatch | F13.4, F13.12 (live part 2), F15.1 to F15.3, F15.6, F15.7, F15.10, F15.11 (live), F16.2, F20.4, F23.6, F23.9 (live, if a rerun happens), F23.10 (live). Also everything after activation, because the loop activates only after his first approved dispatch: F14.1 (ACTIVE part), F15.4, the prod canary parts of F16.3, F16.4, F16.16, F16.18 and F18.6, F17.2 to F17.4, F18.2, F18.12 (live), F19.2, F22.2 to F22.5, F22.11 (live part) |
  | Luka (through Grok) stops the cursor-oct23a Cursor agent | F1.8 (a) |
  | Luka adds TREG secrets in Cursor | F10.6 |
  | Luka's final approval in chat (go-live, §5) | done-statement 8, F25.3, F22.6 (restore) |

- **BLOCKED stop.** When the next step needs a Luka door, the loop stops and posts:
  - `## BLOCKED: waiting on Luka for D<n>`;
  - the exact line or action it needs from him;
  - what is done, and what runs next;
  - when the stop comes from a failure: what was tried and why each attempt failed, the best theory, and the one thing needed (2026-10-25, "Build-loop truth").
  - GOAL.txt treats this as a valid stop, not a failed turn. There is no Slack ping (2026-10-25).
- **WAITING stop** (F26.6). When the next step waits on a vendor clock, never on Luka, the loop stops and posts:
  - `## WAITING: <system> until <UTC time> (<criteria>)`;
  - how it computed the time (for step 1's first send, the campaign schedule printed by `sales_campaigns inspect`);
  - the resume it set (a CronCreate id or a Monitor), and what runs on resume.
  - GOAL.txt treats this as a valid stop. Examples: the wait for step 1 to go out after activation (F15.4), the PROBE-0 Microsoft leg of up to 75 minutes (F14.8), the day-3 chase run. Dispatch itself never waits for a send window (F15.11).
- **ENV**, the setup before every live command: `cd ../gtm-hub-live && git pull --ff-only -q && set -a && . ./.env && set +a`. Step 0 creates `../gtm-hub-live` (F3.8). Never print `.env` values, Lambda env values or Unipile links. From the live worktree, a manual push is always `git push origin HEAD:main`. A plain `git push` from branch `live` is refused, because `push.default` is unset.
- **Loop commit trailer.** Every loop commit after the base carries the trailer `Loop: sales-hook-magnet`: workers, the coordinator, fix-ups, and merge resolutions (made as separate commits). LOOPDIFF depends on it.
- **Placeholders:**
  - `<bucket>` = `gtm-hub-ingest-$(aws sts get-caller-identity --query Account --output text)`
  - `<B>` = batch label; `<L>` = round label; `<PD>` = the plan date in planner file names; `<T>` = today
  - `<RID>` = Attio person id; `<CID>` = Smartlead campaign id; `<E>` = lead email
  - `<RUN>` = the run id `email1 prepare` prints; `<v>` = config version `oc-…`
  - `<base sha>` = the F1.1 commit, read with `git show origin/main:loops/sales-hook-magnet/evidence/BASE-0/base-sha.txt`
  - `<prod-0 sha>` = the pre-loop prod tree (F1.10), read with `git show origin/main:loops/sales-hook-magnet/evidence/BASE-0/prod-0-sha.txt`

### Shared checks (named so the criteria stay short)

- **PERSON `<RID>`**: the Attio approval fields.
  ```
  python3 - <RID> <<'PY'
  import sys; from tools.ingest.attio import Attio as A; from tools.ingest import dispatch
  rid=sys.argv[1]; r=A(dry_run=True).by_ids('people',[rid])[rid]; sv=dispatch.read_send_vars(r)
  print('hook_status:',A.value(r,'hook_status')); print('send_vars keys:',sorted(sv))
  print('ids:',sv.get('_hook_id'),sv.get('_magnet_id'),sv.get('_config_version'),sv.get('_batch'))
  print('review_email:\n'+str(A.value(r,'review_email')))
  PY
  ```
- **ENROLL `<RID>`**: the person's enrollment rows.
  ```
  python3 - <RID> <<'PY'
  import sys; from tools.ingest.attio import Attio as A
  for e in A(dry_run=True).referencing('campaign_enrollments','person',[sys.argv[1]]):
      print(*(A.value(e,k) for k in ('smartlead_campaign_id','outcome','hook_id','magnet_id','config_version')),e.get('created_at'),sep=' | ')
  PY
  ```
- **HISTORY `<CID> <E>`**: Smartlead message history for one lead.
  ```
  python3 - <CID> <E> <<'PY'
  import sys; from tools.ingest.smartlead import SmartleadProvider
  s=SmartleadProvider(dry_run=True); cid,email=sys.argv[1:3]; lid=s._resolve_lead_id(email)
  h=s._request('GET',f'/campaigns/{cid}/leads/{lid}/message-history')
  for m in (h.get('history') if isinstance(h,dict) else h) or []:
      print(m.get('type'),m.get('time'),repr(m.get('subject')),(m.get('email_body') or '')[:200].replace('\n',' '))
  PY
  ```
- **THREAD `<env> <E>`** (env = dev or prod): the reply-thread state in S3. Run from the repo root.
  ```
  K=$(python3 -c 'import sys,urllib.parse;print(urllib.parse.quote(sys.argv[1].lower(),safe=""))' <E>)
  aws s3 cp "s3://<bucket>/<env>/reply-threads/$K.json" - | python3 -c "import json,sys;from tools.ingest import cal;s=json.load(sys.stdin);m=s.get('magnet') or {};print('magnet:',m.get('id'),m.get('status'),'yes',m.get('yes_at'),'due',m.get('draft_due'),'by',m.get('deliver_by'),'via',m.get('delivered_via'));print('times_from:',m.get('times_from'),'first offered:',cal.first_offered_start(s.get('offered')));print('ref source:',(s.get('magnet_ref') or {}).get('source'));print('auto_sends:',s.get('auto_sends'));print('answer==delivered:',s.get('chase_answer_at')==m.get('delivered_at'))"
  ```
- **SLACK `<env> <E>`**: the lead's Slack thread, read back (F19.4).
  `python3 -m tools.ingest.reply_agent thread --env <env> --lead <E>` prints one line per message: `ts · thread_ts · kind · first 120 chars · buttons`. The first line is the parent card.
- **READBACK `<B>`**: Smartlead against Attio for every sales lead of a batch (F15.2).
  - `python3 -m tools.ingest.sales_campaigns readback --batch <B> --env prod` lists the batch's leads from the systems, not from a report. It takes every person whose send_vars `_batch` is `<B>` and whose `_campaign` is a magnet campaign. It joins them with their enrollments in the 4 campaigns and with the leads Smartlead lists there, then cross-checks against every applied dispatch report of `<B>` (`report.all('dispatch', B)`, read under each file's `report` key, F23.7, F23.10).
  - Enrollments with outcome `Never sent` (an unpush, or a push dispatch rolled back) are skipped, the same rule as fill and `_history` (F15.15).
  - Per pushed lead it prints `<email> · <campaign> · keys 4 · subject equal · email_1 equal · email_2 equal · email_3 equal · _keys none · luka_edit: yes|no`. A lead the per-push read-back paused prints `paused · <field>` instead (F15.11).
  - Then it prints `not pushed (rejected or held): <n>`, `unpushed (Never sent): <n>`, `paused: <n>`, `enrolled, not in Smartlead: <n>` and `in Smartlead, not in any report: <n>`.
  - "All equal" means at least one lead line, every lead line equal, and `paused`, `enrolled, not in Smartlead` and `in Smartlead, not in any report` all 0. `not pushed` and `unpushed` are information only.
- **P-CELLS `<T>`**: the planner's day total for one day, read-only.
  `python3 -m tools.planner.sheet demand --day <T>` reads through `sheet.read_demand` and prints `<T> · tab '<Mon YYYY>' · P cell <A1> = <n> · E cell <A1> = <n>`. P lives on the month tab, never on `Daily` (F22.6).
- **LAMBDA `<fn>`**: the deployed Lambda's identity.
  ```
  aws lambda get-function-configuration --function-name <fn> --query '{mod:LastModified,sha:CodeSha256,magnet:Environment.Variables.MAGNET_REPLY,autosend:Environment.Variables.REPLY_AUTOSEND,commit:Environment.Variables.GTM_COMMIT,call_prep:Environment.Variables.CALL_PREP}'
  ```
- **LOOPDIFF `<paths>`**: the loop's own changes on some paths since base, without other sessions' commits.
  ```
  git fetch -q origin
  git log <base sha>..origin/main --no-merges --grep='^Loop: sales-hook-magnet' -p -- <paths>
  git log <base sha>..origin/main --no-merges --invert-grep --grep='^Loop: sales-hook-magnet' --format='%h %cI %an %s' -- <paths>
  ```
  - The first command is the loop's diff, and it is what the criterion judges.
  - The second lists other sessions' commits on those paths, labelled "other sessions, not ours". It is printed and never counted.
- **AMENDMENT (2026-10-29):** Luka's 2026-10-28/29 rulings on the test rounds (sales-only, lower account/draft caps, no L1/L2 canary, magnets M92/M93 in place of 90/91, the stage-3 hook swap replaced with H92+H90/H91 back to Idea/H93 Dropped, every magnet-thread reply as a Slack draft Luka sends, plus the canary-routing/dispatch-timeout and activate lead-count fixes) are recorded as dated amendment notes in `CONTEXT.md` §§2.4, 3.13, 3.14, 10, 11 and in `spec/done-statements.md` DS7-DS9. See `context/process/decisions.md` 2026-10-28 and 2026-10-29, and `LEDGER.md` W5o-W5t.

---

## 1. Problem and goal

**Problem**
- Since 2026-10-06, 2,509 sales emails to 1,184 people got 1 interested reply. Luka read 20 random email 1s: "this is absolutely garbage".
- The listing-fact opener ("Ashford Court Apartments in Houston is ask for price.") reads like a listing alert. The fixed body underneath has nothing to do with it.
- Luka stopped sales on 2026-10-25:
  - the 5 email sales rows went from Live to Planning;
  - all 721 old sales leads were paused (none left in sequence);
  - both batch systems carry a HOLD banner, because a batch run now would park sales picks and mark their firms used for good. The HOLD is a banner only, not code (2026-10-26).
- On 2026-10-26 the 4 old sales campaigns were paused as well.

**The new idea, from the prospect's view (2026-10-25)**
- **Hook** = "why are you writing this email to me?"
- **Lead magnet** = "why would I reply to this email?"
- Email 1 = one hook line, written per person by a subscription agent, plus one magnet line sent word for word from the sheet.
- The sheet decides:
  - which hooks and magnets are Live;
  - which pairs make sense (the matrix tab);
  - who each one suits (levels and criteria are sheet columns, never code).
- Emails 2-3 are pre-written per magnet in the sheet and filled in by code.

**Goal of phase 1**
- Build the plumbing end to end, prove it with test hooks and magnets, and ship it to production.
- The path: the sheet, then a validated YAML file (git and S3), then the batch agents (Claude Code and Grok), then Luka's approval in Attio, then one dispatch per batch into 4 new Smartlead campaigns, then replies, then magnet delivery.
- Phase 2 starts after Luka is happy in production. It fills the system with the final hooks, magnets and a matrix that covers every persona.

**Why plumbing first**
- The content will keep changing: Luka edits the sheet 2-3 times a month.
- The system has to let him swap hooks and magnets with no code change and no redeploy.

**What success means in phase 1**
- Every acceptance criterion below passes.
- The three test stages pass.
- Luka gives final approval.
- Reply rates are not a phase-1 measure. Phase 2 judges by engaged replies per person sent (yes, question, later, referral).

**Timeline:** built and tested end to end within 24 hours (2026-10-25).

---

## 2. Users and journeys

**Who is involved**
- **Luka.** Launches rounds, reviews and approves each round (every email 1 included), and delivers magnets. After phase 1 he edits the sheet and runs the export. During the phase-1 build the loop creates its own TEST rows and runs the export itself (2026-10-26). It never edits Luka's rows (F2.7).
- **Claude Code batch agent.** The main session, running `batch-to-review-v5.js` from `../gtm-hub-live`. The writer and verifier run as its subagents.
- **Grok Bot.** Luka's front door to Cursor. It launches one Cursor cloud agent per round (`round.py`), and that agent runs the writer and verifier as Cursor subagents. Grok runs most prod rounds (2026-10-25).
- **The reply agent.** The `gtm-reply-agent` Lambda. It is the one place allowed to call an API model (2026-10-25), with Jev as the classifier.
- **A prospect** (a property-management L1 to L4).

**J1 · The sheet is edited and exported**
1. Someone edits the "Outreach Copy" sheet (1wXhVf7y…) when no rounds are running: the loop during the phase-1 build (2026-10-26), only on its own `TEST ·` rows (H90+, magnets 90+, assets 90+), and Luka afterwards. The edits are:
   - Live flags and ticks in "Hook x magnet";
   - subjects, magnet lines and emails 2-3;
   - Reply context (naming assets as `[asset <id>]`, and saying when call times may start) and Reply notes.
   - Nobody deletes a hook, magnet or asset row. It is set to Dropped instead (F3.10).
2. The editor runs this one line, from any terminal:
   `cd ~/.superset/projects/gtm-hub-live && git pull --ff-only -q && set -a && . ./.env && set +a && python3 -m tools.ingest.outreach_copy export`
   - It prints one summary: counts, live pairs, coverage per level, warnings, and a diff against the committed file.
   - On any error it prints a table (tab, row, column, code, fix) and writes nothing.
3. The editor runs the same line with `export --apply`. The YAML is committed to main and uploaded to S3 dev/ and prod/.
4. From then on:
   - batches read the new file;
   - the reply agent picks it up within 5 minutes, with no redeploy.
5. If step 3 is forgotten, every batch refuses to start and prints the exact command to run. If a checkout is only behind origin/main, `check` says to `git pull` first, not "export again" (F5.6).

**J2 · Claude Code runs a round**
1. Luka writes the launch line `Luka launches round <label>`. While the HOLD banner is up, only a test round he launches himself runs. The coordinator quotes his message in the turn before the pick (F25.2). Nothing in code checks it (2026-10-26).
2. The agent runs these steps in order:
   1. `outreach_copy check` (must say FRESH);
   2. sweep;
   3. `pick.py --apply` (with `--accounts 10` for a phase-1 test round, F6.9), which runs the freshness gate, the coverage preflight, then the re-pick rules. The pick files are committed and pushed to main (F6.8);
   4. find and bank;
   5. the hiring check, only when a Live hook uses hiring;
   6. plan (with the hiring facts when the hiring check ran, F8.8), listings research, contact rounds, then the frozen final plan.
3. For each sales email pick, code picks one hook x magnet pair.
4. The writer subagent writes only the hook line. A separate verifier subagent reads the whole email as the recipient and passes it, fixes it or holds it.
5. Code re-checks every email, then renders it into Attio as a draft.
6. The batch report shows the hook x magnet table, the rule check and the usual two tables.
7. The agent stops and waits for Luka. On his "approved", each batch dispatches once, all lanes together, as today (F23):
   - if he said he changed a magnet line in a draft, the agent first runs `sales_campaigns set-magnet` for that person (F13.12);
   - `approve_drafts.py <PD> <B> --apply` flips every remaining fresh draft, sales email 1s included;
   - then the DRY_ONLY gate, then one `dispatch.sh <PD> <B>`;
   - each sales push is read back right after it lands. A mismatch pauses that one lead before it sends, and the rest of the batch goes on (F15.11, ruled 2026-10-26). Nothing waits for a send window.

**J3 · Grok runs a round**
1. Luka tells Grok Bot to launch round `<L>`. Grok starts one Cursor agent and puts Luka's exact line `Luka launches round <L>` at the top of its launch prompt. The agent's banner tells it to run only with that line (F25).
2. `round.py next` runs the same stages, with the subagents `batch-email1-writer` and `batch-email1-verifier`. A test round is set up with `round.py init --batches 1 --accounts 10` (F6.9).
3. It stops at WAITING FOR APPROVAL, with the same tables.
4. Luka's approval comes back through Grok as today's one strict line: `round.py dispatch --approval 'Luka approved round <L>, batches b1,b2: "<words>"' --apply`. It runs approve_drafts, the gate and the dispatch for every lane of each batch. `prompt-for-grok-round.md` keeps that single relay form.

**J4 · Luka approves**
1. In Attio's "To approve" view, each email 1 shows a header (Campaign, Pair, Verifier note), then `Subject:`, then the full body with the first name filled in.
2. Luka can edit any word. Code makes no checks on his edits.
3. He gives one verdict for the whole round, as today:
   - He edits or rejects what he wants in Attio: sales email 1s and the other lanes' drafts alike. A sales email he does not want sent gets `rejected`.
   - If he changed the magnet line of a draft to another magnet, he says so. Nothing detects it; the agent runs `set-magnet` for that person (F13.12).
   - Then he says "approved" (Claude Code) or tells Grok.
   - `approve_drafts` flips every remaining fresh draft to approved. Rejected stays rejected. Every lane of the batch then dispatches in one run.
4. Timing rules:
   - Approval can come days late. The round simply waits, and approved emails never expire.
   - Unapproved emails never change and never expire. A re-render keeps his edits (F13.8).
   - A sales email held at dispatch because his edit broke the Subject split (`push:per_lead_invalid`) is listed for him. Once he fixes it, an explicit rerun sends it on his word (F23.9).
   - He may scrap a round ("scrap round <L>"). Nothing from it sends (F24).
5. After the first round's dispatch, once READBACK shows every lead equal (F15.10), the loop activates the 4 new campaigns (2026-10-26). A campaign with no lead yet is skipped and started in a later round, after that round's READBACK (F14.4).
6. A lead the per-push read-back paused is listed for him. He decides: fix and resume it, or pull it (D18).

**J5 · A prospect replies**
1. They get email 1 on day 0, email 2 in the same thread on day 3, and email 3 on day 8.
2. If they say yes to the magnet:
   - about 3 minutes later an "on it" reply goes out, with a call offer. The offered times start on or after the date the magnet's Reply context allows (for the test magnets, the deliver-by date, F16.12);
   - Luka sees it scheduled in the lead's existing Slack thread. The thread's parent card has a Hook section and a Magnet section naming, with the sheet names, the hook and magnet the lead got (F16.16);
   - the person goes on the Attio list "Magnet needed".
   - A second yes on the same thread ("great, thanks!") becomes a draft for Luka, never a second "on it", and the promised dates stay as they were (F16.18).
3. If they ask a question or react to the hook ("not our listing", "who are you?"):
   - a draft lands in the thread for Luka to Edit and Send;
   - the reply agent uses the magnet's Reply context and the hook's Reply notes.
4. If they refer a colleague, the colleague's referral email keeps the magnet. Their yes takes the same magnet path (F16.10).

**J6 · Luka delivers a magnet**
1. Around day 3 (a workday), the chase drafts the delivery email in the lead's Slack thread, with the placeholder `[MAGNET LINK]`. If an older draft is still open in that thread, the delivery draft replaces it and also answers the older draft's open question (F18.10). The draft also shows in the 07:00 UTC morning digest, like any open draft (F18.12).
2. If he taps Send with the placeholder still there, the Send is refused and nothing goes out.
3. He taps Edit, pastes the link (a Google Doc, Drive or Loom link, never an attachment), then taps Send. The deadline is day 5.
4. Once it is delivered:
   - the person leaves "Magnet needed";
   - the normal 2/5/10/20-day nudges count from the delivery date.

---

## 3. Features

### F1 · Safe starting point: live prod code committed, rollback copies, cursor-oct23a retired

- **What:**
  - Commit the code that runs in prod but is in no commit, as-is, as its own commit, before the loop deploys anything.
  - Commit the 10-23 LinkedIn engine fixes as-is, in their own commit, with no Convex deploy (2026-10-26).
  - Save both prod Lambda zips as rollback copies, outside git.
  - Record the exact tree prod runs today as a commit (`pre-loop-prod`), so a hard rollback can restore it (F21.9).
  - Record which origin/main code prod has never run, because the first clean deploy ships it (F21.8).
  - Commit the loop folder to main, so every worktree, deploy and Cursor VM can read it.
  - Retire round cursor-oct23a whole:
    - nothing from it sends;
    - every one of its picks (Email and LinkedIn) leaves the Campaign queue;
    - its old Cursor agent is stopped;
    - its firms and people become re-pickable.
    - The tools are F24.
- **Rulings:**
  - 2026-10-26: "The prod code that runs but is in no commit (10-24 call-prep, phone-find and related edits) gets committed as-is, as its own commit, before the loop deploys anything".
  - 2026-10-26: "Round cursor-oct23a (123 drafts waiting since 10-24…) is retired whole. Nothing from it sends, and its firms become re-pickable."
  - 2026-10-26: "The uncommitted 10-23 LinkedIn engine fixes (Convex alerts/control/errors/send and tests, known-fixes.md) get committed as-is, in their own commit, with no Convex deploy."
  - 2026-10-26: the loop may deploy both Lambdas "with rollback zips saved first".

**Acceptance criteria**

- **F1.1** origin/main holds one commit, made before the loop's first deploy, that contains all of:
  - `tools/ingest/call_prep.py`, `phone_find.py`, `linkedin_find.py` and their tests;
  - the 10-24 hunks in attio.py, schema.py, events.py, reply_agent.py, deploy/deploy.sh, deploy/lambda_handler.py and deploy/reply_handler.py;
  - `tools/web-uploader/api/phone-find.ts` and `linkedin-find.ts`.
  - It is made in a temp worktree of origin/main with the files copied in as-is (their bases are identical, checked), and pushed with `git push origin HEAD:main`.
  - Its sha is written to `loops/sales-hook-magnet/evidence/BASE-0/base-sha.txt`, committed on main (F1.11).
  - Check: `git fetch -q origin && git log origin/main --format='%h %cI %s' -- tools/ingest/call_prep.py | tail -1`, then LAMBDA gtm-reply-agent after the loop's first deploy.
  - Evidence: the commit sha and time; `git show origin/main:loops/sales-hook-magnet/evidence/BASE-0/base-sha.txt` equal to that sha; and a Lambda LastModified that is later.
- **F1.2** The commit matches what prod runs. Prod was deployed on 10-24 from the shared checkout, not from origin/main, so this takes three checks.
  - **(a) The prod zip equals the shared working tree from before the commit.**
    - Check: `aws lambda get-function --function-name gtm-ingest --query Code.Location --output text | xargs curl -s -o /tmp/ingest.zip && rm -rf /tmp/z && unzip -q /tmp/ingest.zip -d /tmp/z && diff -rq /tmp/z/ingest tools/ingest -x '*.pyc' -x __pycache__ -x runs -x fixtures -x 'test_*'`, run in the shared checkout. Also diff the zip root:
      - `lambda_handler.py` and `reply_handler.py` against `tools/ingest/deploy/`;
      - `observe.py` against `tools/observe.py`;
      - `finder/` against the 6 shipped finder files;
      - `reply_context/` against `context/reply-agent/`.
    - Evidence: packaging-only lines and no other difference. Today the packaging-only lines are `bench_models.py`, `deploy`, `docs` and `fleet_credentials.csv`, which are not shipped.
  - **(b) The WIP files in the F1.1 commit are byte-equal to that working tree.**
    - Check: `git diff <base sha> -- <the F1.1 paths>`, run in the shared checkout.
    - Evidence: empty output.
  - **(c) The code that the first clean deploy ships for the first time is written down.**
    - Check: `git diff --name-only main origin/main -- tools/ingest tools/observe.py tools/finder context/reply-agent | grep -v -e /runs/ -e /fixtures/ > loops/sales-hook-magnet/evidence/BASE-0/first-deploy-delta.txt`, then print it.
    - Evidence: the list.
      - Today it is `tools/ingest/{dispatch.py, icp.json, qualify.py, report.py, size_rule.py}`, `tools/observe.py` and `tools/finder/config.json`, plus CLAUDE.md files and tests, which are not shipped.
      - These are the Better Stack silent-failure alarms and the 11-250 size rule.
      - They get their own dev smoke (F21.8) before the prod deploy.
- **F1.3** Both rollback zips are saved, outside git.
  - Check: `ls -l $HOME/gtm-hub-rollback/BASE-0/*.zip; aws s3 ls s3://<bucket>/rollback/BASE-0/`
  - Evidence: 2 files in each place, gtm-ingest and gtm-reply-agent, and `git ls-tree -r --name-only origin/main loops/sales-hook-magnet | grep -c '\.zip$'` = 0.
- **F1.4** cursor-oct23a is archived on origin/main, where Cursor VMs read it.
  - Check: `git fetch -q origin && git show origin/main:context/process/workflows/batch/archived-batches.json | python3 -c "import json,sys;d=json.load(sys.stdin);print(sorted(k for k in d if k.startswith('cursor-oct23a')))"`
  - Evidence: `['cursor-oct23a-b1', 'cursor-oct23a-b2', 'cursor-oct23a-b3', 'cursor-oct23a-b4']`.
- **F1.5** Nothing from cursor-oct23a can send by email, content picks included. This runs after the F24 tools merge (Step 1).
  - Check:
    - `DRY_ONLY=1 context/process/workflows/batch/dispatch.sh 2026-10-06 cursor-oct23a-b1`, repeated for b2 to b4;
    - `python3 context/process/workflows/batch/approve_drafts.py 2026-10-06 cursor-oct23a-b1`;
    - `python3 context/process/workflows/batch/reject_drafts.py 2026-10-06 cursor-oct23a-b1 cursor-oct23a-b2 cursor-oct23a-b3 cursor-oct23a-b4 --apply`.
  - Evidence:
    - each dispatch and approve call prints `REFUSED: cursor-oct23a-b<k> is archived (<reason>); nothing read or sent` and exits 2;
    - reject_drafts prints one line per batch, `<B> cleared now <n> (hook_status -> none) | read-back {'none': N}` (F24.2);
    - no `draft` or `approved` is left among that batch's picks. This includes the hook-only podcast and mentorship drafts, which have no send_vars (b1 has 6 of them in its 30 renders), and the LinkedIn picks with approved hooks.
- **F1.6** Every cursor-oct23a pick has left the Attio Campaign queue, Email and LinkedIn alike, so a whole-queue dispatch (`--scope queue`) cannot send any of them.
  - Today's read-only count: 164 of 167 Email picks are on the queue (35 of them content), plus 6 of b1's 8 LinkedIn picks.
  - Check: `python3 context/process/workflows/batch/reject_drafts.py --unqueue 2026-10-06 cursor-oct23a-b1 cursor-oct23a-b2 cursor-oct23a-b3 cursor-oct23a-b4` (dry), then the same with `--apply` (F24.3).
    - The candidate ids are every Email and LinkedIn pick in the 4 `2026-10-06-cursor-oct23a-b<k>-final-plan.json` files.
    - Each is checked with `Queue(Attio(dry_run=True))._already_queued()`.
  - Evidence:
    - before, per batch: `cursor-oct23a-b<k> picks on Campaign queue: Email k of n · LinkedIn k of n (would remove k)`;
    - after: `removed <k> · read-back on queue: Email 0 of n · LinkedIn 0 of n` for each batch.
    - The cover for this prod list delete is the 2026-10-26 retirement ruling, quoted in the same turn (D15).
- **F1.7** Its firms and people are re-pickable.
  - Check: see F6.1 and F6.5, and the F24.2 re-pick cases.
  - None of its cohort ids is "held back as in an unsent round", and none of its people stops at `research:hook_rejected` when re-picked (F24.2).
- **F1.8** The old cursor-oct23a Cursor agent can't act on a relayed approval.
  - Background: that agent has waited at WAITING FOR APPROVAL since 10-24 on a VM with the old code. Its round state shows `report.status 'written'`, `dispatch {}` and `approval None`. Its `round.py dispatch` would load round_dispatch without pulling, so the archive refusal would never run there.
  - Two fixes:
    - **(a)** Luka, or Grok on his word, stops that agent. The loop asks for this in the stage-1 entry BLOCKED stop, together with D8 and D9 (there is no earlier Luka stop now that the sheet work is the loop's).
    - **(b)** `round.py cmd_dispatch` runs `git_pull`, then re-execs itself before it loads round_dispatch. A stale VM then picks up the refusals.
  - Check: `python3 context/process/workflows/batch-cursor/test_round.py | tail -1` (a `dispatch pulls first` case: a fake git with a newer round_dispatch is pulled, then re-exec'd, before any dispatch). Then `git show origin/main:tools/planner/runs/2026-10-06-cursor-oct23a-round-state.json | python3 -c "import json,sys;s=json.load(sys.stdin);print(s.get('dispatch'),s.get('approval'))"`.
  - Evidence: the pass line (Step 1 exit); Luka's or Grok's quoted confirmation that the agent is stopped, with its time (stage-1 entry); and `{} None`.
- **F1.9** The 10-23 LinkedIn engine fixes are committed as-is, in their own commit, right before the F1.1 commit, so they sit below `<base sha>` and outside every LOOPDIFF.
  - Paths: `tools/linkedin/convex/{alerts.ts, alerts.test.ts, control.ts, errors.ts, livefix.test.ts, send.ts}` and `tools/linkedin/docs/known-fixes.md`.
  - Check: `git log origin/main -1 --format='%h %cI %s' -- tools/linkedin/convex/send.ts`, then `git diff <that sha> -- <the 7 paths>` in the shared checkout, then `git merge-base --is-ancestor <that sha> <base sha> && echo below-base`.
  - Evidence: the commit line, an empty diff, `below-base`, and no `convex deploy` anywhere in the loop's transcript.
- **F1.10** The tree prod runs today is a commit, for the hard rollback.
  - In a temp worktree of local `main` (the commit the shared checkout sits on), the shared checkout's shipped paths (`tools/ingest`, `tools/observe.py`, `tools/finder`, `context/reply-agent`) are copied in as-is, committed on branch `pre-loop-prod`, and pushed. Its sha goes to `evidence/BASE-0/prod-0-sha.txt` on main.
  - Check: `git fetch -q origin && git rev-parse origin/pre-loop-prod`, `git show origin/main:loops/sales-hook-magnet/evidence/BASE-0/prod-0-sha.txt`, then, in a temp worktree of that sha, the F1.2a diff against the unzipped prod zip (`/tmp/z`).
  - Evidence: the two equal shas, and packaging-only diff lines.
- **F1.11** The loop folder is on main.
  - `loops/sales-hook-magnet/` (spec, rulings, digest.sh, GOAL and text evidence, with a `.gitignore` for `*.zip`) is committed to main with the Loop trailer, together with the two uncommitted pause reports (`tools/ingest/runs/2026-10-25-pause-old-sales.json`, `2026-10-26-pause-old-sales-campaigns.json`).
  - From then on, workers return their evidence text to the coordinator, which writes and commits the evidence files from `../gtm-hub-live`. deploy-clean.sh reads `base-sha.txt` and `prod-0-sha.txt` with `git show origin/main:…`.
  - Check: `git show origin/main:loops/sales-hook-magnet/evidence/BASE-0/base-sha.txt; git ls-tree --name-only origin/main loops/sales-hook-magnet/ ; git log -1 --format=%h origin/main -- tools/ingest/runs/2026-10-26-pause-old-sales-campaigns.json`
  - Evidence: the base sha, the folder listing, and a commit for the pause report.

### F2 · Outreach Copy sheet: structure and phase-1 test content

- **What:**
  - The sheet is the only source for sales hooks, magnets, pairs and follow-up assets.
  - Phase 1 adds the columns the code needs. They are appended at the end; nothing is inserted between existing columns.
    - `Signal` on Hooks (none / listing / hiring);
    - `Link` on Follow-up assets;
    - five How-it-works rules: run the export after editing; what Signal means; the Criteria grammar (spec §2.2); how to name assets in a Reply context (`[asset <id>]`) and that the Reply context says when call times may start; and never delete a row (set it to Dropped instead).
  - **Test content lives in dedicated TEST rows** (coordinator decision 2026-10-26, inside the 10-26 rulings quoted below). The loop creates its own rows, drafts their copy, writes them as crm@, flips them Live and runs the export, all without stopping for Luka.
    - TEST hook ids start at H90, TEST magnet ids at 90, TEST asset ids at 90. Every TEST name starts `TEST · `.
    - Each tab gets its TEST rows below Luka's last row, under a new section row (column A blank, column B `SALES`), so no existing row moves. The Hook x magnet tab gets the TEST hook rows at the bottom and the TEST magnet columns at the right, with `SALES` in row 1 above them.
    - Code treats TEST rows like any other SALES row. The `TEST · ` prefix lives only in name cells, which prospects never see (the review header, the Slack card and the Magnet needed list are internal). No copy cell says "test".
  - **Luka's own rows are never edited by the loop:** hooks H1-H8, magnets 1-24 and his follow-up assets, every cell, the new Signal and Link cells on his rows included (F2.7). They stay Idea through phase 1. Revision 4's named overwrites of magnets 11 and 24 are withdrawn (A103).
- **Rulings:**
  - 2026-10-25 design: "The 'Lead magnets to test' sheet … drives it"; "A hook x magnet matrix tab that Luka fills"; "Levels and other criteria … live as sheet columns, not code".
  - 2026-10-25: "The subject line comes from the hook (a Subject column on the Hooks tab)"; "each lead magnet has ONE column holding all its reply context"; "Each hook has a 'Reply notes' column".
  - 2026-10-25: "Every persona must always have a fitting Live hook x magnet pair".
  - 2026-10-25: "Copy cells … Claude drafts them".
  - 2026-10-25: "Each magnet's Reply context names the asset ids to use."
  - 2026-10-25: "A magnet is delivered within 5 days at most."
  - 2026-10-26: "Claude creates the test rows in the sheet, flips them Live and runs the export during the build, without stopping for Luka." "Test content: 2 hooks and 2 magnets."
  - Coordinator decision (2026-10-26, applying those two rulings): the test rows are dedicated `TEST ·` rows the loop creates (hooks H90+, magnets 90+), never Luka's rows; one hook with a signal and one without; one magnet whose yes needs no work and one that promises work delivered as a link within 5 days; all 4 levels covered; the hiring signal exercised by swapping one TEST hook in a later stage.
  - 2026-10-26 (the newest entry): "test some other, more compatible combinations", read as: across the stages the loop rotates several TEST hook x magnet combinations, each chosen so the hook and magnet naturally fit, all 4 levels covered, together exercising the listing signal, the hiring signal, a no-signal direct hook and a who-I-am hook, plus a no-work magnet and a work-promising magnet; never more than 2 TEST hooks and 2 TEST magnets Live at once. Hence H93 below.
  - 2026-10-26: "Subject lines never use the listing name (rule 11)."
  - 2026-10-26: "The call offer after a magnet yes uses times on or after the magnet's delivery date. That timing rule … lives in the sheet (each magnet's Reply context)".

**The test set (coordinator decision 2026-10-26: dedicated TEST rows, 2 hooks x 2 magnets; the who-I-am hook H93 added by Luka's 10-26 rotation ruling)**
- Exactly 2 TEST hooks and 2 TEST magnets are Live at any time, and every level L4 to L1 has an always-fit pair.
- **Rows to create** (all at Step 1, all as Idea first): hooks H90, H91, H92 and H93; magnets 90 and 91; asset 90. Step 1 flips H90, H91, 90, 91 and asset 90 Live; H92 and H93 stay Idea until the swap before stage 3 (F2.4, F2.6).
- **Hooks:**
  - **H90 `TEST · Direct`**: the hook without a signal ("this is a cold email, I'll be direct"). Signal none, levels L4, L3, L2, L1, no criteria. It is the always-fit hook from Step 1 through stage 2, so it carries coverage for every level then. It goes to Idea in the swap before stage 3, when H93 takes over coverage (F2.6).
  - **H91 `TEST · Slow listing`**: the hook with a signal. Signal listing, `listing_days: 30-69`, levels L4, L3, L2. Live from Step 1 through stage 2.
  - **H92 `TEST · Hiring leasing agents`**: the hiring-signal hook for the later stage. Signal hiring, `posted_within_days: 30` and `title_has: leasing agent, leasing consultant`, levels L4, L3, L2. It is created with the others but stays Idea until the swap before stage 3, when it replaces H91 (F2.6), so the Grok round runs the treg check.
  - **H93 `TEST · Who I am`**: the who-I-am hook (who Luka is and why he writes), with no signal. Signal none, levels L4, L3, L2, L1, no criteria. Subject `leasing calls`. Example hook line, in Luka's voice and without the word "ai": "I run a small property management company for my family's units, and a company that answers leasing calls and books tours for other property managers." It is created with the others but stays Idea until the swap before stage 3, when it replaces H90 and becomes the always-fit hook that carries coverage for every level (Luka's 2026-10-26 rotation ruling).
- **Magnets** (both always-fit: levels L4 to L1, no criteria, placeholders only from {first_name, company}):
  - **90 `TEST · Walkthrough link`**: a yes that needs no work. What they get already exists: TEST asset 90's link. Delivery still runs through the normal delivery draft (F18), where the link pasted is asset 90's.
  - **91 `TEST · Custom after-hours check`**: a yes that promises work, delivered as a link within 5 days. Its copy and Reply context state the 5-day delivery.
  - A 7-day study can't meet `deliver_by` = yes + 5, so it would turn every yes into a draft (F16.4). Whether such magnets ever go Live is a phase-2 content call.
- **Asset 90 `TEST · Demo walkthrough`**: SALES, Live, Link `https://naironai.com/demo` (the link F18.6 pastes).
- **Ticks:** H90 x 90, H90 x 91, H91 x 90, H91 x 91, H92 x 90, H92 x 91, and H93 x 90, H93 x 91 (written at creation; while H92 and H93 are Idea their ticks make no Live pair). Each pair is chosen so the hook and the magnet read naturally as one email (the 10-26 "more compatible combinations" ruling); the verifier checks the join.
  - Stages 1-2 run 4 pairs: `H90x90` and `H90x91` (L4 to L1), `H91x90` and `H91x91` (L4 to L2).
  - Stage 3 runs 4 pairs: `H93x90` and `H93x91` (L4 to L1), `H92x90` and `H92x91` (L4 to L2).
  - Across the stages: the listing signal (H91), the hiring signal (H92), a no-signal direct hook (H90) and a who-I-am hook (H93), each with the no-work magnet 90 and the work magnet 91.
- Every TEST hook has a Subject and Reply notes. Subjects never name the listing (ruled 2026-10-26, rule 11; Q5 answered). H93's Subject is `leasing calls`.
- Every TEST magnet has Copy, Email 2, Email 3, and a Reply context that:
  - names `[asset 90]`;
  - says: offer call times from the deliver-by date on (the 10-26 ruling, held in the sheet, never in code; F16.12).
- The copy cells are Claude's drafts and are "needs eyes" for Luka; the plumbing never depends on their wording.

**Acceptance criteria**

- **F2.1** The Hooks header ends in `Signal` and the Follow-up assets header ends in `Link`. No existing column moved.
  - Check: `~/bin/gsheets get 1wXhVf7yY5whP6cWdYVqyMYGA09vVfwzip6xINK9RON8 "'Hooks'!A1:N1"` and `"'Follow-up assets'!A1:J1"`
  - Evidence: both header arrays, compared with the 2026-10-26 headers. Hooks had 13 columns ending `Luka call`. Follow-up assets had 9 columns ending `Luka call`.
- **F2.2** Signal is filled on the TEST hooks only: H90 none, H91 listing, H92 hiring, H93 none.
  - Luka's hooks keep a blank Signal. Signal is required only on Live rows, so his Idea rows export without an error, and he fills it in phase 2 when he makes a row Live.
  - Check: `~/bin/gsheets get 1wXhVf7yY5whP6cWdYVqyMYGA09vVfwzip6xINK9RON8 "'Hooks'!A1:N60"`, printing column A (id) and column N (Signal) per row.
  - Evidence: `H90 none`, `H91 listing`, `H92 hiring`, `H93 none`, and a blank Signal on every one of Luka's hook rows.
- **F2.3** The test set exports with 0 errors, and every level has an always-fit pair.
  - Check: ENV, then `python3 -m tools.ingest.outreach_copy export; echo exit=$?`
  - Evidence:
    - a line `live: 2 hooks · 2 magnets`, and every Live id a TEST id (H9x, 9x);
    - a line `coverage: L4 ok · L3 ok · L2 ok · L1 ok`;
    - pair lines `H90x90`, `H90x91`, `H91x90` and `H91x91` (stages 1-2), or `H93x90`, `H93x91`, `H92x90` and `H92x91` (stage 3);
    - each Live magnet's resolved asset list (`90 assets: 90`, `91 assets: 90`);
    - no `oc:promise_over_5_days` warning;
    - `exit=0`.
- **F2.4** The loop flipped its TEST rows Live itself, and the flip is visible in the sheet and in the export.
  - Check:
    1. The TEST rows are written first with Status Idea (their copy and ticks included), by the loop as crm@.
    2. Before the flip: read every Status cell and tick the test set uses: `~/bin/gsheets get 1wXhVf7y… "'Hooks'!<Status col>1:<Status col>60"`, the same for Lead magnets and Follow-up assets, and `"'Hook x magnet'!A1:<last col><last row>"`.
    3. The flip of H90, H91, magnets 90 and 91, and asset 90 to Live (the loop's sheet write as crm@), quoted in the turn.
    4. The same reads again, then the F2.7 compare, then the STALE check (F5.2), then `export --apply`.
  - Evidence: the first read (TEST rows Idea), the write, the second read (the 5 TEST rows Live, H92 and H93 still Idea), the compare line, STALE, and the export commit `outreach copy export oc-…`.
- **F2.5** Live copy obeys the hard rules:
  - no "ai" in subjects or magnet lines; (Luka 2026-10-28: the sheet's own copy may say AI — oc:says_ai is a warning, not an error; the writer never adds it.)
  - no em or en dashes in subjects, magnet lines or emails 2-3;
  - the magnet line is one line;
  - emails 2-3 are at least 40 characters and end in `.`, `?` or `!`;
  - Reply context is non-empty and names only valid assets (F3.9).
  - Check: covered by F2.3 (each rule is an export error on a Live row).
  - Evidence: the F2.3 output with 0 errors.
- **F2.6** The swap before stage 3 flips H90 to H93 and H91 to H92 (two hooks out, two in: the direct and listing TEST hooks out, the who-I-am and hiring TEST hooks in). It keeps 2 hooks and 2 magnets Live and keeps coverage on all 4 levels through H93.
  - The loop sets H90 and H91 to Idea and H92 and H93 to Live, four Status cells, in one write, so no export ever sees more than 2 hooks and 2 magnets Live. The H92 and H93 ticks are already in place. Then it runs the dry export, the F2.7 compare, the STALE check and `export --apply`.
  - Check: the F2.4 reads before and after, then the F2.3 command.
  - Evidence: `live: 2 hooks · 2 magnets`, `coverage: L4 ok · L3 ok · L2 ok · L1 ok` (H93 carries it), pair lines `H93x90`, `H93x91`, `H92x90` and `H92x91`, `exit=0`, and the new export commit. Then F5.1 FRESH.
  - H90 and H91 stay in the YAML as Idea, so stage-1 and stage-2 leads still resolve (`cfg.hook(id)` returns any status, F3).
- **F2.7** The loop never edited a cell of Luka's rows.
  - Before the loop's first sheet write, it saves raw reads of the 4 read tabs (the spec §2.4 RANGES) to `loops/sales-hook-magnet/evidence/sheet-before/`. After each sheet write (the structure edits, the TEST rows, the flip, the swap) it reads them again into `evidence/sheet-after/` and runs `python3 loops/sales-hook-magnet/sheet_compare.py evidence/sheet-before evidence/sheet-after`. This is a loop-folder script (W0), read-only.
  - The compare keys rows by column A (the id) and columns by header name, never by position. Every cell of a non-TEST row counts as Luka's, the new Signal and Link cells on his rows included.
  - Also a test_outreach_copy case: rows under a second `SALES` section row at the bottom of a tab export as sales rows.
  - Evidence: `Luka's cells changed: 0 · new TEST rows: <n> · new section rows: <k> · new header cells: 2 (Signal, Link) · new matrix cells: <m>`, the list of changed cells (each in a TEST row, a TEST matrix row or column, a new section row or a new header), and the pass line.

### F3 · Export: sheet to validated YAML in git and S3

- **What:**
  - `python3 -m tools.ingest.outreach_copy export [--apply]` reads the four SALES tabs: Hooks, Lead magnets, Hook x magnet and Follow-up assets.
  - It validates every Live row (spec §2.2 to §2.4, plus the clarifications below) and writes `context/strategy/outreach-copy.yaml`, with long copy as block text.
  - It prints `live: <h> hooks · <m> magnets` with the other counts.
  - With `--apply`, it uploads the same bytes to `s3://<bucket>/dev/outreach-copy/latest.yaml` and `…/prod/…`, then commits and pushes the file to main.
    - The bucket comes from `INGEST_BUCKET` when that is set, as in deploy.sh.
    - An upload failure stops the export before any commit.
  - It runs from `../gtm-hub-live` (F3.8).
    - The guard checks that HEAD equals origin/main after a fetch, and that the 2 target paths are clean.
    - It no longer checks the branch name: the live worktree is on branch `live`, which tracks origin/main.
    - `commit_and_push` pushes `HEAD:main`.
- **Contract clarifications (frozen; patch spec §2.2 to §2.4):**
  - **Asset references.**
    - A Reply context names an asset with the token `[asset <id>]`. The token is case-insensitive, matches the regex `\[asset\s+(\d+)\]`, can appear as many times as needed, and sits where the prose says when to use the asset.
    - Bare numbers ("5 days", "18 units") are never read as ids.
    - Each magnet in the YAML gains a derived `assets: ["12", …]`.
    - Errors on a Live magnet:
      - `oc:asset_unknown`: no such asset id;
      - `oc:asset_not_sales`: the asset is not in the SALES section;
      - `oc:asset_dropped`;
      - `oc:asset_no_link`.
    - A named asset may have any status except Dropped. A status outside idea/live/dropped (today, asset 5's `Only after a pilot`) gives the warning `oc:asset_status_unknown`, never an error, and that asset can still be named.
  - **Criteria value shape.** `parse_criteria` returns exactly `{'listing_days': [min, max] (ints), 'posted_within_days': int, 'title_has': [lowercased str], 'title_not': [lowercased str]}`.
    - A key that isn't set is absent.
    - The values are written into the YAML as JSON scalars and lists.
    - test_pairs and test_hiring use builder output, never hand-made dicts.
  - **Rows are never deleted.** The error `oc:row_removed` fires when a sales hook, magnet or follow-up asset id that is in the committed YAML is missing from the sheet.
    - Its fix text: `put the row back with Status Dropped (never delete a row: leads already sent it still need it)`.
    - Dropped and Idea rows stay in the YAML, so in-flight leads still resolve (`cfg.magnet(id)` returns a magnet of any status). This is what keeps H90 and H91 resolvable for stage-1 and stage-2 leads after the F2.6 swap.
  - **TEST rows are ordinary rows.** A section row may appear twice in a tab (Luka's SALES block, then the TEST block under a second `SALES` row at the bottom), and each row takes the section above it. Nothing in code looks at the `TEST · ` prefix or the 90+ ids.
  - **5-day promise.** The warning `oc:promise_over_5_days` fires when a Live magnet's copy or Reply context names a period over 5 days (`\b([6-9]|[1-9]\d)[- ]?days?\b`, `\bweeks?\b`).
  - **Listing window.** The warning `oc:listing_window_outside_default` fires when a Live listing hook's `listing_days` goes outside 30-69, the 10-06 default where older listings were "too old, never used". It is only a warning. The sheet's range wins, and the research follows it (F9).
- **Rulings:**
  - 2026-10-25 config format: "an export command converts the sheet into one committed YAML file (validated, with long copy as block text); agents read only that file plus a contract doc, never the sheet. Each email records hook_id, magnet_id and the config version."
  - 2026-10-25: "The sheet-to-YAML export is run by Luka after each edit"; 2026-10-26: during the build Claude "runs the export … without stopping for Luka".
  - 2026-10-25: "The sheet export also uploads the YAML to S3; the reply-agent Lambda reads the latest copy, with no redeploy after sheet edits."
  - 2026-10-25: "Each magnet's Reply context names the asset ids to use."

**Acceptance criteria**

- **F3.1** A dry run writes nothing.
  - Check: ENV, then `python3 -m tools.ingest.outreach_copy export; echo exit=$?; git status --porcelain context/strategy/outreach-copy.yaml; aws s3api head-object --bucket <bucket> --key prod/outreach-copy/latest.yaml --query LastModified`
  - Evidence:
    - the summary, ending `DRY RUN: would write context/strategy/outreach-copy.yaml (new|changed|unchanged) and upload …`;
    - `exit=0`;
    - an empty git status;
    - LastModified unchanged from before the run.
- **F3.2** A Live-row error blocks the export and writes nothing.
  - Check: `python3 -m tools.ingest.outreach_copy export --fixtures tools/ingest/fixtures/outreach_copy/<bad-ai-fixture> --out /tmp/oc-bad.yaml; echo exit=$?; ls /tmp/oc-bad.yaml`
  - Evidence: an error table naming `oc:em_dash` with tab, row, column and fix; `exit=1`; no file. (2026-10-28: oc:says_ai is a warning on Live rows now, never this blocker)
- **F3.3** After `--apply`, git and both S3 copies are byte-equal.
  - Check: `git log -1 --format=%s origin/main -- context/strategy/outreach-copy.yaml; git show origin/main:context/strategy/outreach-copy.yaml | shasum -a 256; for p in dev prod; do aws s3 cp s3://<bucket>/$p/outreach-copy/latest.yaml - | shasum -a 256; done`
  - Evidence: the subject `outreach copy export oc-…` and three equal hashes.
- **F3.4** A second `--apply` with no sheet change does nothing.
  - Check: run `export --apply` again.
  - Evidence: `up to date (<v>): nothing written`, and `git log -1` unchanged.
  - Re-check: a dry `export` printing `unchanged`, plus F3.3's hashes.
- **F3.5** A hand edit of the YAML is caught.
  - Check: `cp context/strategy/outreach-copy.yaml /tmp/x.yaml && sed -i '' 's/Best,/Best./' /tmp/x.yaml && python3 -m tools.ingest.outreach_copy check --path /tmp/x.yaml; echo exit=$?`
  - Evidence: `ERROR config:tampered …`, `exit=1`.
- **F3.6** `--apply` refuses when HEAD is not origin/main after a fetch, or when the target path is dirty. The live negative can never touch the real bucket.
  - Check:
    - the real proof: test_outreach_copy_cli's fake-git cases (behind, ahead, dirty);
    - live, in a scratch worktree one commit behind origin/main: `INGEST_BUCKET=gtm-hub-oc-guard-test-nonexistent python3 -m tools.ingest.outreach_copy export --apply; echo exit=$?`, then the real bucket's prod LastModified.
  - Evidence:
    - the pass line;
    - a refusal line naming the cause and the fix (`git pull --ff-only`), and a non-zero exit;
    - S3 LastModified unchanged.
    - If the guard were broken, the upload would fail on the missing bucket before any commit, so this check can't change the live config.
- **F3.7** The version and fingerprint rules hold:
  - the version ignores export time;
  - the version changes on a copy cell, a tick or the email frame;
  - the fingerprint ignores Evidence and Luka call;
  - the round trip is lossless on tricky text;
  - only the standard library is used;
  - `parse_criteria` returns the frozen value shape.
  - Check: `python3 -m tools.ingest.test_outreach_copy; python3 -m tools.ingest.test_outreach_copy_cli`
  - Evidence: `all outreach_copy tests passed` and `all outreach_copy_cli tests passed`.
- **F3.8** The export has a working home.
  - Check: `git -C ../gtm-hub-live rev-parse --abbrev-ref --symbolic-full-name @{u}; test -L ../gtm-hub-live/.env && echo env-linked`, then the J1 line (dry).
  - Evidence: `origin/main`, `env-linked`, and the dry export summary.
- **F3.9** Asset references are parsed and checked.
  - Check: test_outreach_copy cases:
    - `[asset 12]` resolves;
    - `5 days` and `18 units` are never read as ids;
    - each of `oc:asset_unknown`, `oc:asset_not_sales`, `oc:asset_dropped` and `oc:asset_no_link` fires once on a Live magnet;
    - `Only after a pilot` gives only the warning.
  - Evidence: the pass line.
- **F3.10** A deleted row is caught.
  - Check: test_outreach_copy_cli case. With a committed YAML holding magnet 24 and a sheet fixture without it, the export exits 1 with `oc:row_removed` and the fix text, and writes nothing.
  - Evidence: the pass line.
- **F3.11** The 5-day and listing-window warnings work.
  - Check: test_outreach_copy cases:
    - `7-day study` warns, while `custom demo within 5 days` does not;
    - `listing_days: 14-120` on a Live listing hook gives `oc:listing_window_outside_default`, while `30-69` does not.
  - Evidence: the pass line.

### F4 · Loader and agent contract

- **What:**
  - One reader, `tools.ingest.outreach_copy.load()`. It is standard library only and safe to run inside the Lambda.
  - A one-page contract doc for agents: `context/strategy/outreach-copy-contract.md`. It says:
    - never edit the YAML and never read the sheet;
    - use Live rows only;
    - code hands you hook_id and magnet_id;
    - the writer, verifier and reply-agent rules, including the `[asset <id>]` token and `times_from` (F16.12);
    - podcast, advice, content and LinkedIn are out of scope.
- **Rulings:** 2026-10-25 config format ("agents read only that file plus a contract doc, never the sheet").

**Acceptance criteria**

- **F4.1** The loader works offline, from the committed file only.
  - Check: `env -i PATH="$PATH" HOME="$HOME" python3 -m tools.ingest.outreach_copy show --level L4`
  - Evidence: the L4 live pairs, with no credential error.
- **F4.2** Importing the loader pulls in no planner or research code, so it stays Lambda-safe.
  - Check: `python3 -c "import sys, tools.ingest.outreach_copy; print(sorted(m for m in sys.modules if m.startswith(('tools.planner','tools.research'))))"`
  - Evidence: `[]`.
- **F4.3** The contract doc exists and states the rules.
  - Check: `test -s context/strategy/outreach-copy-contract.md && grep -c -i -E 'never (edit|read).*(yaml|sheet)' context/strategy/outreach-copy-contract.md`
  - Evidence: a count of at least 2.
- **F4.4** No agent prompt or agent file reads the sheet.
  - Check: `grep -rl 1wXhVf7y .cursor/agents context/process/workflows tools/research/runs/<RUN>/prompts`
  - Evidence: no output.

### F5 · Staleness gate, in both batch systems

- **What:**
  - Before any spend, a round compares the sheet's fingerprint with the committed export.
  - If the sheet changed since the last export, the round refuses and prints the export command.
  - In Claude Code, the gate runs at runbook step 0 and again inside `pick.py --apply`.
  - In Cursor, it runs inside `batch.py check` and again inside pick.py.
  - A dry pick only warns.
  - Before printing STALE, `check` asks whether origin/main holds a newer export than the local checkout. If it does, it prints `your checkout is behind origin/main: git pull --ff-only` and exits 2, so nobody re-exports by mistake.
- **Rulings:**
  - 2026-10-25: "each batch refuses to start if the sheet changed since the last export."
  - 2026-10-25: the sheet "is edited 2-3 times a month, when no prospecting agents are running".

**Acceptance criteria**

- **F5.1** A fresh export reads FRESH, and both S3 copies match.
  - Check: ENV, then `python3 -m tools.ingest.outreach_copy check --s3; echo exit=$?`
  - Evidence: `outreach copy: FRESH oc-… (exported …)`, `s3 dev: match`, `s3 prod: match`, `exit=0`.
- **F5.2** A sheet edit with no export reads STALE. This is proven live during the loop's own Live flip (F2.4), between the flip and its `export --apply`.
  - Check: `python3 -m tools.ingest.outreach_copy check; echo exit=$?`, then `python3 context/process/workflows/batch-cursor/batch.py check`
  - Evidence: `outreach copy: STALE …`, `exit=2`, and the Cursor check printing it as bad. After the export: FRESH.
- **F5.3** `pick.py --apply` refuses on a stale or broken config before Attio is touched or any money is spent. A dry pick prints `WARNING (dry run continues): …`.
  - Check: `PYTHONPATH=. python3 context/process/workflows/batch/test_pick.py`
  - Evidence: `all pick tests passed`, including `test_stale_config_refuses_apply` (exit 2, no candidates file, Attio never built).
- **F5.4** The Cursor round stops on STALE or ERROR, with a NEXT line telling the operator to run the export and then `round.py retry prepare`.
  - Check: `python3 context/process/workflows/batch-cursor/test_batch.py | tail -1; python3 context/process/workflows/batch-cursor/test_round.py | tail -1`
  - Evidence: both pass lines.
- **F5.5** Edits to Evidence or Luka call do not make the config stale. Covered by F3.7.
- **F5.6** A checkout that is only behind origin/main gets the pull hint, not STALE.
  - Check: test_outreach_copy_cli case, with a fake git where origin/main's YAML version is newer than the local one.
  - Evidence: the pass line, with the output `your checkout is behind origin/main: git pull --ff-only`, exit 2, and no STALE line.

### F6 · Picker: every past firm re-pickable, the 90-day rule protects each person

- **What:**
  - The "never re-pick" rule goes. Any In-ICP 11-250 firm can be picked again.
  - People are still screened by the 90-day re-contact rule and by "never two sequences at once".
  - Firms in a round that is waiting for approval are held until that round is dispatched (an applied dispatch report exists for the batch, `report.newest('dispatch', B)`) or archived. A waiting round holds its firms and therefore its people, so two rounds never work the same people.
  - Ranking uses the real day (`--today`), not the planner's plan date.
  - Re-picked firms reuse the people bank and are not searched again.
  - The canary company `Nairon E2E Canary` and every `is_e2e` email are never in the pick pool or in fill (F22.8).
  - Pick files are committed and pushed to main from the live worktree (F6.8). Without that, the Cursor side can't see the Claude Code round's firms.
  - **Test-round size (frozen).** `pick.py --apply --accounts N` takes N accounts in place of the usual 25, split evenly between 51-250 and 11-50 (the batch-size rule; an odd N gives the extra one to 11-50, as 12 + 13 does today). Without the flag nothing changes. `round.py init --accounts N` stores N in the round state and passes it to every pick. Each phase-1 test round is one batch of 10 (Q8). P stays the people total only (F22.6).
- **Rulings:**
  - 2026-10-26: "Test runs: dev with 1 batch (nothing sent), then prod on Claude Code with about 10 accounts, then prod on Grok with about 10 accounts."
  - 2026-10-25: "Every past firm becomes re-pickable (the picker's never-re-pick rule goes); the existing 90-day rule still protects each person."
  - 2026-10-25: old recipients' "firms count as fresh automatically (needs a pick.py change, since today it never re-picks a used account)".
  - 2026-10-25: "A scrapped round needs no cleanup: people who were never sent stay pickable."
  - 2026-10-25: "Unapproved emails: nothing changes and nothing expires."
  - 2026-10-26: cursor-oct23a's "firms become re-pickable".
  - 2026-10-26: "A round dispatches all its lanes together after Luka approves."
  - two-batch-systems (2026-10-13): account lists are pushed the moment they're picked.

**Acceptance criteria**

- **F6.1** Used firms are candidates again; an undispatched round's firms are held until it is dispatched or archived; the ranking uses today; searched firms are not searched again.
  - Check: `PYTHONPATH=. python3 context/process/workflows/batch/test_pick.py`
  - Evidence: `all pick tests passed`, covering `test_used_accounts_are_candidates_again`, `test_open_ids_window_archive_dispatch`, `test_rank_uses_today` and `test_find_list_skips_searched`.
- **F6.2** A real pick (stage 2) says what it re-used.
  - Check: the pick output.
  - Evidence: the lines `re-pick: any past firm (Luka 2026-10-25); held back as in an unsent round: <n>` and `b1: <N> accounts (…; <k> re-picked: bank reused, not searched again)`.
- **F6.3** Re-picked firms are not searched again.
  - Check: `wc -l < tools/planner/runs/<PD>-<B>-find.txt`, then compare with N − k from F6.2.
  - Evidence: the find list has exactly N − k lines.
- **F6.4** No picked person was contacted in the last 90 days, and nobody is in a live sequence.
  - Check: for every `record_id` in the `picks` of `tools/planner/runs/<PD>-<B>-final-plan.json`, run ENROLL and confirm no row other than `Never sent` has a `created_at` within 90 days of `<T>`.
  - Evidence: the script prints `0 picks contacted inside 90 days`, and the plan's ledger shows its `fill:contacted_recently`, `fill:in_sequence` and `fill:replied` counts.
- **F6.5** cursor-oct23a firms are not held. Before the first new round, `pick.py --pool-only --today <T>` prints `held back as in an unsent round: 0`.
  - Evidence: that line.
- **F6.6** Withdrawn in revision 3 (a person screen for a dispatch design that no longer exists). A waiting round's people are held through its firms (F6.1).
- **F6.7** The canary company is never picked. Covered by F22.8.
- **F6.8** A Claude Code pick from `../gtm-hub-live` reaches GitHub.
  - `commit_pick` commits when HEAD's upstream is origin/main (`git rev-parse --abbrev-ref @{u}` = `origin/main`). It pushes `HEAD:main` through `commit_and_push(target='main')`.
  - Cursor `cursor/…` branches stay excluded. round.py commits a Cursor pick itself.
  - Check: `PYTHONPATH=. python3 context/process/workflows/batch/test_pick.py`, with `test_commit_pick_live_branch`:
    - a branch `live` tracking origin/main gives `committed and pushed to main`;
    - a `cursor/x` branch commits nothing.
    - Then the stage-2 pick output and `git log -1 --format='%h %s' origin/main -- tools/planner/runs/<PD>-<B>-*`.
  - Evidence: the pass line; the stage-2 line `git: pick files committed and pushed to main`; and a commit `<B>: accounts picked` on origin/main.
- **F6.9** A test round picks the number of accounts it was given.
  - Check:
    - `PYTHONPATH=. python3 context/process/workflows/batch/test_pick.py`, with `test_accounts_flag_splits_evenly`: `--accounts 10` gives 5 at 51-250 and 5 at 11-50; `--accounts 11` gives 5 and 6; no flag gives 12 and 13;
    - `python3 context/process/workflows/batch-cursor/test_round.py`: `init --batches 1 --accounts 10` stores 10 in the round state and passes `--accounts 10` to pick;
    - live: each stage's pick output (`pick.py --apply --accounts 10`, or the Cursor round's pick).
  - Evidence: the pass lines, and the live line `b1: 10 accounts (51-250: 5 · 11-50: 5 …)`.

### F7 · Coverage preflight

- **What:**
  - Before any spend, `pick.py --apply` checks every Live sales magnet row (Email, `use_case` magnet, Share % above 0).
  - Each of the row's levels must have at least one always-fit Live pair.
  - If a level has none, the round refuses and prints the gap and the fix.
- **Rulings:** 2026-10-25: "Every persona must always have a fitting Live hook x magnet pair (a preflight check)."

**Acceptance criteria**

- **F7.1** A config with a gap is refused before any paid call, and the identity pre-check subprocess is never called.
  - Check: `PYTHONPATH=. python3 context/process/workflows/batch/test_pick.py` (`test_preflight_gap_refuses_before_precheck`) and `python3 -m tools.planner.test_pairs; echo exit=$?`
  - Evidence: the pass lines and `exit=0`.
- **F7.2** The live config has no gaps.
  - Check: `python3 -m tools.ingest.outreach_copy check`
  - Evidence: `coverage: L4 ok · L3 ok · L2 ok · L1 ok`, and the real picks of stages 2 and 3 print `outreach copy: FRESH <v>` with no `pairs preflight` line.
- **F7.3** The refusal text is exact:
  - `pairs preflight: REFUSED`;
  - one line per gap (persona, level, row, name);
  - then `Fix: tick a Live pair that needs no signal for that level, or set that magnet row to Planning`.
  - Exit 2.
  - Evidence: the unit test output.

### F8 · Pair selection: fit, even split, colleague variety, re-touch by magnet id, Fallback

- **What:**
  - For each sales email pick, code (not a model) picks one (hook, magnet):
    1. take the Live pairs for the person's level;
    2. keep the pairs whose hook signal is met for the person's firm, whose magnet placeholders can be filled, and whose magnet the person has never been sent;
    3. split evenly across the fitting hooks, then evenly across that hook's fitting magnets;
    4. give colleagues at one firm different hooks when their options allow;
    5. make the result deterministic.
  - A person with no fitting pair takes the head row's existing Fallback chain, inside the planner walk (interface below).
  - How many people go to sales at all is still set by the planner's Share %.
- **Fallback interface (frozen; patch spec §3 allocate row and §2.7):**
  - `run.plan` builds `magnet_fit(cand) -> bool` = `bool(pairs.fit(cfg, cand.level, facts_for(cand.account_id), cand.tried_magnets, today).options)`, using the facts files the plan was given.
  - When the hiring step ran, the round's `<T>-<L>-hiring-facts.json` is one of those files in every `tools.planner plan --facts` call (f1, final, final2), in both systems (F8.8).
  - It passes `magnet_fit` to `allocate`. The default is None, which never skips.
  - In the walk: when the row is Live, Email and use_case `magnet`, and `magnet_fit(cand)` is False, the row counts as exhausted for that person. The walk takes the row's Fallback (the existing `fill:fell_back`).
  - Before listing research (the p2 plan), an unknown fact family is not offered, so only always-fit pairs and hiring pairs (whose facts are already in) count. At the frozen final plan the facts are in, and the check is exact.
  - A missing or invalid config passes None, so the walk never skips because of the config.
  - `email1 prepare` takes its facts only from the final plan's `facts_paths`, so prepare and the final plan can't read different facts. `email1:no_pair_fits` stays in prepare as a safety net. It is reported in the batch report and should never fire.
- **Rulings:**
  - 2026-10-25 design: "Per person: split evenly across the Live hooks that fit (the signal exists), then evenly across that hook's ticked Live magnets"; "Different hook/magnet per colleague only when easy."
  - 2026-10-25: "A firm with no listing can stay in the sales lane on hooks that need no listing… How many go to each lane is still set by the planner's daily allocation (Share %)".
  - 2026-10-25: "Never send the same magnet to a person twice: re-touch memory keys on magnet id, not the campaign name's last token."
  - 2026-10-25: "Only if there is truly none does the person take the existing Fallback chain."

**Acceptance criteria**

- **F8.1** The fit rules from spec §2.6 hold:
  - listing days inside the hook's range fit (45 fits 30-69; 29 and 70 do not);
  - a missing fact family means "unknown", and its pairs are not offered;
  - a hiring post older than the window does not fit;
  - a tried magnet is excluded;
  - the level filter applies.
  - Check: `python3 -m tools.planner.test_pairs; echo exit=$?`
  - Evidence: the printed checks and `exit=0`.
- **F8.2** The split is even and deterministic:
  - 12 people over two pairs gives 6/6;
  - for 7 people, the counts differ by at most 1;
  - shuffled input gives identical output;
  - colleagues differ when they can.
  - Check: the F8.1 suite.
  - Evidence: the same.
- **F8.3** Real batches split evenly. In each batch, for each (level, set of fitting hooks), the hook counts differ by at most 1.
  - Check: `PYTHONPATH=. python3 context/process/workflows/batch/email1_tables.py --batch <B>`
  - Evidence: the pair table (Hook | Magnet | L4 | L3 | L2 | L1 | Total) and the person table.
- **F8.4** The same magnet never goes to the same person twice.
  - Selection skips any magnet_id on that person's enrollments (except outcome `Never sent`).
  - Dispatch holds any repeat as `push:magnet_already_sent`.
  - Re-touch for magnet campaigns never uses the name's last token: `use_case_token('…/magnet')` returns None.
  - Check: `python3 -m tools.planner.test_pairs; python3 -m tools.ingest.test_sales_dispatch; python3 -m tools.ingest.test_sales_chain`
  - Evidence: the pass lines. Chain check 2 shows that the person with a tried magnet in the fixture never got that magnet again.
- **F8.5** No fitting pair means the Fallback chain, chosen in the planner walk.
  - Check: a planner fixture test in `test_pairs` or `test_planner`, with two cases:
    - an L4 person whose tried magnets cover every always-fit magnet and who has no listing facts lands on the head row's Fallback (`content/Leasing/L4/C-suite/11-250/advice`), flagged `fill:fell_back`;
    - the same person, with listing facts that fit the fixture's listing hook and an untried magnet ticked with it, stays on the magnet row.
  - Evidence: the pass line and the landed row name for each case. In the first case the person never gets a sales email 1, and is never dropped without a reason.
- **F8.6** Selection leaves lane volumes unchanged: the existing planner fixtures give byte-identical lane counts and picks.
  - Check: `python3 -m tools.planner.test_planner 2>&1 | tail -4; python3 -m tools.planner.test_channels 2>&1 | grep FAIL`
  - Evidence:
    - the only FAIL label printed is the BASE-0 pinned one (F21.5): 'the row names are the approved copy sections, one to one';
    - test_planner prints every other sibling OK and every PLN-2 case OK.
- **F8.7** A firm with no listing still gets sales on a signal-none pair.
  - Check: the F8.1 suite (a `listing_category none` case gets a signal-none pair).
  - Evidence: the pass line.
- **F8.8** The final plan sees the hiring facts, and prepare reads the same facts.
  - Check:
    - a planner test: a person whose only fitting pair is a hiring-hook pair (every always-fit pair's magnet tried) stays on the magnet row when the plan is given the hiring facts file, and falls back without it;
    - `python3 -m tools.research.test_email1`: prepare reads its facts from the final plan's `facts_paths` only (a facts file passed on the command line but absent from `facts_paths` is refused with `email1:bad_input`);
    - `PYTHONPATH=. python3 context/process/workflows/batch/test_batch_hooks.py` and `python3 context/process/workflows/batch-cursor/test_batch.py`: with the hiring step on, every `tools.planner plan` call carries the hiring facts file;
    - live (stage 3): `python3 -c "import json;print(json.load(open('tools/planner/runs/<PD>-<B>-final-plan.json'))['facts_paths'])"`.
  - Evidence: the pass lines, and a `facts_paths` list that includes `<T>-<L>-hiring-facts.json`.

### F9 · Listing signal (the TEST listing hook H91 in phase 1)

- **What:**
  - Magnet rows ask for the existing listings research (listing_category, listing_name, listing_days) whenever a Live hook has signal listing, or a Live pair's magnet uses `{{listing_name}}`. The TEST listing hook H91 is Live from Step 1 through stage 2 (F2).
  - A listing hook line names the listing and how long it has been up. The writer never puts the rent or a price cut in it.
  - L1 and L2 lines carry no day or week counts.
  - **The listing window follows the sheet, everywhere it is written.**
    - `listings prepare` reads the union of the Live listing hooks' `listing_days` from `outreach_copy.load()`, the same way hiring reads its window.
    - It uses that union as its MIN and MAX days. This covers the keep or refuse rule for `with_days`, the "too old means none" rule, and the prompt text ("of <min> to <max> days"), including the method steps of `listings._METHOD`.
    - The agent rules carry no window of their own: v5's `LISTING_RULES` and `.cursor/agents/batch-listings.md` say "the window in your prompt" instead of "UNDER 70 days" or "30-69". The window text reaches the researcher only through the prompt that `listings prepare` writes.
    - With no Live listing hook, it keeps today's 30/70.
    - The export warns when the window leaves the 10-06 default (F3, `oc:listing_window_outside_default`).
  - **The pre-approval auto-reject follows the email 1 pair.** Cursor's `round_report.rule_checks` (and the runbook's hand rule "reject hard rule-breakers: … listing over 70 days") checks the listing age and listing_gone on listing-hook email 1 drafts too: a person whose pair's hook has signal listing and whose verified row has `listing_name`. The age limit is that hook's `listing_days` max from the YAML, never `LISTING_MAX_DAYS = 70`. Opener checks stay as they are.
  - File owners: `tools/research/listings.py` is W3's; v5 is W2's; `batch-listings.md`, `round_report.py` and its test are W1's; the runbook line is W5's.
- **Rulings:**
  - 2026-10-25: Magnet 24 "to test with the slow-listing hook H1. Example: 'Your listing on 234 Happy Day Rd has been on the market for 36 days. Would you be interested in getting your listings leased quicker?'" (Luka's own rows; phase 1 proves the same listing plumbing on the TEST rows, F2.)
  - 2026-10-25: "Emails are written and dispatched the same day, so the 48h listing-fact expiry never bites", later refined by F13.6.
  - 2026-10-25 design: "Levels and other criteria … live as sheet columns, not code".

**Acceptance criteria**

- **F9.1** The planner requests listing facts for every account with a sales magnet pick.
  - Check: `python3 -m tools.planner.test_planner` (PLN-2 cases) and the real file `tools/planner/runs/<PD>-<B>-p2-facts-needed.json`
  - Evidence: the PLN-2 case lines OK, and an excerpt naming `listing_category`, `listing_name` and `listing_days` for those accounts.
- **F9.2** Every listing-hook email (H91) names a listing from the facts file, and its days sit inside that hook's range.
  - Check: `email1_tables.py --batch <B>` (rule hits). For each H91 person, compare `listing_days` in the facts file with the YAML criteria.
  - Evidence: `Email 1 rules: 0 hits`, plus a 3-row excerpt (person, listing_name, listing_days).
- **F9.3** L1 and L2 listing-hook lines carry no day, week or "since <month>". (H91 is L4 to L2, so this bites on L2.)
  - Check: `email1_tables.py` rule hits (`level_detail`) = 0.
- **F9.4** Research uses the sheet's window.
  - Check: `python3 -m tools.research.test_listings`, with these cases:
    - a YAML whose one Live listing hook is `listing_days: 14-120` gives a prompt saying `14 to 120 days`, keeps a 20-day listing as with_days, and keeps a 100-day listing;
    - two Live listing hooks, 30-69 and 60-90, give the window 30-90;
    - no Live listing hook gives 30/70 and today's prompt text, byte for byte.
  - Evidence: the pass line.
- **F9.5** No agent rule hard-codes the window.
  - Check:
    - test_listings case: with `listing_days: 14-120`, no written prompt file contains `UNDER 70`, `70+`, `30-69` or `30 to 69`;
    - `PYTHONPATH=. python3 context/process/workflows/batch/test_batch_hooks.py` case: v5's rendered listing-agent text holds no window numbers;
    - `grep -n -E 'UNDER 70|70\+|30-69|30 to 69' .cursor/agents/batch-listings.md context/process/workflows/batch/batch-to-review-v5.js tools/research/listings.py`.
  - Evidence: the pass lines, and no grep output.
- **F9.6** The auto-reject rule follows the pair.
  - Check: `python3 context/process/workflows/batch-cursor/test_round_report.py | tail -1`, with these cases:
    - a listing-hook email 1 draft at 75 days under a 30-90 window is not a hit, and one at 95 days is;
    - a listing-hook draft whose listing is gone is a hit;
    - opener checks are unchanged (an opener at 75 days with no Live listing hook is still a hit at 70).
    - Then `grep -n 'listing over' context/process/batch-runbook.md`.
  - Evidence: the pass line, and a runbook line that names the hook's `listing_days` max instead of 70.

### F10 · Hiring signal (the TEST hiring hook H92 in stage 3): Indeed and LinkedIn via treg

- **What:**
  - `python3 -m tools.research hiring --cohort F… --label <L>-hiring --cap-usd X [--apply]` runs once per round, after bank, and only when a Live sales hook has signal hiring. The TEST hiring hook H92 is Live in stage 3, after the swap (F2.6), so the live hiring criteria are proven on the Grok round.
  - **Sources. Both run on every firm:**
    - LinkedIn jobs, matched by company page, never by name;
    - Indeed, matched only on an exact employer name.
  - It is pay as you go on treg. It is dry by default, prints the price first, and stops at the cap.
  - **Guards:**
    - an empty result never means "not hiring";
    - one firm we know is hiring runs as a canary in every run;
    - commercial and generic titles are dropped.
  - The facts are hiring_category, hiring_title, hiring_board, hiring_city and hiring_posted. The posted date never appears in copy.
  - The hiring facts file goes into every planner `plan --facts` call of the round (F8.8).
  - **Facts contract (frozen; `tools/research/facts.py` moves to W3's files):**
    - `hiring_category` joins `DERIVED_NAMES`, so it needs no source_url. This matters most for `none`, which has no page.
    - The other hiring facts carry the job post's URL.
    - `facts_for` takes the hiring facts as ONE set, the same way it takes the listing facts. The winning `hiring_category` (latest found_at) decides, and title, board, city and posted are taken only with that same found_at.
- **Rulings:**
  - 2026-10-25: "Hiring data: PAYG only, price shown before any spend."
  - 2026-10-25: "H2 source: Indeed + LinkedIn via treg, pay-as-you-go, under $0.05 per batch"; the research is in `context/research/pm-job-sources-2026-10-25/`.
  - 2026-10-26: "Luka adds TREG_TOKEN and TREG_ORG to the Cursor agent's Secrets for the H2 check in Grok rounds."

**Acceptance criteria**

- **F10.1** The dry run shows the price and spends nothing.
  - Check: ENV (after a pull that brings in the stage-3 cohort), then `python3 -m tools.research hiring --cohort tools/planner/runs/<PD>-<B>-cohort.txt --label <L>-hiring --cap-usd 0.05`
  - Evidence: the first line `hiring: N accounts, estimate $x, cap $0.05 (treg PAYG)`, and the treg balance (`mcp__treg__balance`) unchanged.
- **F10.2** The real run stays at or under the cap, and at or under $0.05 per batch.
  - Check: the round's `--apply` run, then `python3 -c "import json,glob;d=json.load(open(sorted(glob.glob('tools/research/runs/*-<L>-hiring*.json'))[-1]));print(d.get('cost'))"`
  - Evidence: spend ≤ 0.05 × batches, and a treg balance delta that matches.
- **F10.3** Both sources and the canary ran.
  - Check: the run output.
  - Evidence: `hiring: N checked -> hiring H, none M …; canary indeed ok, linkedin ok`.
  - If the canary fails, the first line starts with `!!!`, no hiring-hook pair is offered in that run, and the round goes on. It is a red flag, not a crash.
- **F10.4** The wrong-firm and empty-result rules hold:
  - 'Atrium Health' never matches Atrium Management;
  - an empty Indeed result gives 2 calls and then `indeed_unknown`;
  - a 35-day-old post gives `stale_only`;
  - a 402 gives `treg_refused` plus the alarm.
  - Check: `python3 -m tools.research.test_hiring`
  - Evidence: `all N hiring tests passed`.
- **F10.5** With no Live hiring hook, the step is skipped at $0.
  - Check: with no hiring hook Live (the stage 1-2 config, or a fixture), the step prints `hiring: off` and exits 0.
  - Evidence: that line.
- **F10.6** Grok rounds have the treg secrets.
  - Check: the stage-3 `batch.py check` output.
  - Evidence: no `treg: TREG_TOKEN MISSING (a hiring hook is Live)` line, and the H92 pair rows in the round report.
- **F10.7** No hiring email mentions the posting date or "still open".
  - Check: for every H92 person in `<RUN>-email1-verified.json`, grep `email_1` for their `hiring_posted` date and for `still open`.
  - Evidence: 0 matches.
- **F10.8** Hiring facts load and stay consistent.
  - Check: `python3 -m tools.research.test_hiring` cases:
    - a `hiring_category: none` fact with no source_url passes `write_facts` and `load_facts`;
    - two passes with different found_at never mix title, board or posted;
    - the facts file written by a fixture run loads through `facts.facts_for_files`.
  - Evidence: the pass line.

### F11 · Writer and verifier as subscription agents

- **What:**
  - **Writer.** For each sales pick, it writes **only the hook line**. It sees the whole email exactly as it will arrive: the subject from the hook (with the short firm name filled in), then `Hi {{first_name}},`, then the `{{hook}}` slot followed by the fixed magnet line, then the sign-off.
  - **Verifier.** A separate, fresh agent. It reads each finished email 1 as the recipient. It passes the email, fixes the hook line itself, or holds the person.
  - **Code re-check.** Code checks the final line and stops any email that still breaks a rule.
  - **Verifier note.** verify-ingest builds `verifier_note` as one line: the verdict, then the reasons joined with `; `, with newlines collapsed to spaces, capped at 200 characters. The note sits inside the review_email header, so it must never break the parse (F13.9).
  - **Emails 2-3** come from the sheet and are filled in by code. No model and no verifier touches them.
  - **No API models** anywhere in prospecting, and no new API usage anywhere without Luka's approval (2026-10-26). The finder's existing OpenRouter calls (persona, ICP, rank) stay as they are.
  - **Prepare inputs (frozen; patch spec §2.8):**
    - **The batch label comes in as a flag.** `email1 prepare --batch B` is required, and v5, batch.py, exercise-plan and the canary always pass it. Prepare writes B as the top-level `batch` (a string) of its state and of the verified file. It never derives B from `--label`, the plan file name or a prompt chunk. A missing `--batch` stops prepare with `email1:bad_input`.
    - The prompt chunk number is renamed `prompt_n` everywhere: state, prompt headers, and the writer and verifier schemas (`{"prompt_n": 1, "people": […]}`, `{"stage": "verify1", "prompt_n": 1, "people": […]}`). The word `batch` then means only the batch label.
    - `email1 prepare` reads company names once, with `Attio(dry_run=True).by_ids('companies', account_ids)`, as hiring.py does. `company_full` is the Attio name. `company_short` is `reply_text.short_company_name(company_full)`.
    - Its facts come only from the final plan's `facts_paths` (F8.8).
    - `campaign_id` = `pick.campaign_ids[0]`. An empty list stops the person with `email1:bad_input` (a new code in `tools/research/reasons.py`).
    - `campaign_name` comes from the final plan's `allocation.groups[].rows[]`, matched on `pick.campaign_row`.
    - The placeholder split is frozen in F13.11: prepare fills `{{company}}` and `{{listing_name}}` in the subject and the magnet line and keeps every `{{first_name}}`.
    - The verified file carries `batch` at the top level only (from `--batch`). Its person rows carry none.
    - The review render (RV-1) checks that `campaign_name` equals the provider's `campaign.name`. If not, it stops the person with `review:campaign_mismatch` (a new code in `tools/ingest/reasons.py`).
- **Rulings:**
  - 2026-10-25 design: "The agent writes email 1 whole (hook + magnet line)… Emails 2-3 are pre-written per magnet in the sheet, informational nudges, filled by code (no model, no verifier)"; "A verifier agent reads every finished email 1 as the recipient".
  - 2026-10-25: "The magnet line is sent word for word from the sheet; the model writes only the hook so it joins it."
  - 2026-10-25: "When the verifier fails an email 1, the verifier fixes it itself… and code re-checks it; Luka still approves every email."
  - 2026-10-25: "the hook must join the magnet grammatically and in voice: the hook writer sees the whole email around a {{hook}} slot, and the verifier checks the join."
  - 2026-10-25: "Email 1 never says 'ai'." (Luka 2026-10-28: the sheet's own copy may say AI — oc:says_ai is a warning; the writer never adds it.)
  - 2026-10-25: "Researched hooks… are not used for sales." "Luka prefers the provenance style ('I was googling...', 'chatgpt...')": where a hook line says how we found them, it names the plain, real source, per the human-copy provenance rule the writer reads; the banned discovery verbs (saw, noticed, came across) stay banned.
  - 2026-10-25: "the writer and the verifier run only as subscription agents… never as API model calls."
  - 2026-10-26: Email 1 frame: "Hi {{first_name}}," / hook line + magnet line in one paragraph / "Best," / "Luka", with no opt-out line.
  - 2026-10-26: "The finder's existing OpenRouter calls (persona, ICP, rank) stay as they are. No new API usage anywhere without Luka's approval."
  - Short company names in copy (2026-10-12).

**Acceptance criteria**

- **F11.1** No model API call in prospecting code, and no new API usage anywhere.
  - Check:
    - `git grep -n -i -E 'anthropic|openrouter|api\.openai|complete_json|messages\.create' origin/main -- tools/research/email1*.py tools/research/hiring.py tools/planner/pairs.py tools/ingest/outreach_copy*.py tools/ingest/sales_send.py`;
    - LOOPDIFF `tools context/process/workflows`, piped through `grep -n -i -E '^\+.*(anthropic|openrouter|api\.openai|complete_json|messages\.create|OPENROUTER_|ANTHROPIC_)'`.
  - Evidence: no output from either. The finder's existing calls are not in the loop's diff, so they never show.
- **F11.2** The writer prompt shows the email exactly as it will arrive.
  - Check: `sed -n '1,80p' tools/research/runs/<RUN>/prompts/email1-01.md`
  - Evidence:
    - the first line points to the repo's `.claude/skills/human-copy/SKILL.md` and the contract doc, never to `~/.claude`;
    - per person, a `Subject: …` line with the short firm name filled in and no `{{company}}` left, and `Hi {{first_name}},` with the `{{hook}}` slot right before the magnet line;
    - the short firm name, plus "never write the full name …".
- **F11.3** The magnet line is word for word, and the subject comes from the hook.
  - Check:
    ```
    python3 - <RUN> <<'PY'
    import json,sys
    run=sys.argv[1]
    st=json.load(open(f'tools/research/runs/{run}/state.json'))['people']
    d=json.load(open(f'tools/research/runs/{run}-email1-verified.json'))['people']
    bad=0
    for rid,p in d.items():
        s=st[rid]
        ok_m = p['email_1'].count(s['magnet_line'])==1
        ok_s = p['subject_1']==s['subject_1'] and '{{' not in p['subject_1'].replace('{{first_name}}','')
        bad += not (ok_m and ok_s)
    print('people',len(d),'bad',bad)
    PY
    ```
    `magnet_line` and `subject_1` in state.json are prepare's filled text (F13.11), with `{{first_name}}` kept. The canonical check is the `email1_tables.py` `rule_hits` ("magnet line not verbatim", "subject ≠ hook subject").
  - Evidence: `bad 0` and `Email 1 rules: 0 hits`.
- **F11.4** The hard rules hold on every verified email:
  - no "ai" (as a word or as a.i., in the subject or the email);
  - no em or en dash;
  - a hook line of at most 25 words and 2 sentences;
  - no `?` and no ask in the hook line;
  - the short firm name only;
  - no invented number;
  - the signal is named;
  - no greeting or sign-off inside the hook.
  - Check: `PYTHONPATH=. python3 context/process/workflows/batch/email1_tables.py --batch <B>`, plus the report's check 7.
  - Evidence: `Email 1 rules: 0 hits` and check 7 = 0.
- **F11.5** The writer and the verifier are different agents, and every email that reaches Attio was verified.
  - **Claude Code:** the v5 workflow labels `email1-write` and `email1-verify` in the run log, with two distinct agent ids.
  - **Cursor:** round.py records only subagent names, so the proof is in what it writes:
    - `git show origin/main:tools/planner/runs/<D>-<L>-round-state.json` shows `email1` and `verify1` jobs in different waves (the verify1 wave number is higher), issued to `batch-email1-writer` and `batch-email1-verifier`;
    - `git log -1 --format=%cI origin/main -- tools/research/runs/<RUN>/prompts/verify1-01.md` is later than the same for `tools/research/runs/<RUN>/responses/email1-01.json`.
  - Both systems: `python3 -c "import json,collections;s=json.load(open('tools/research/runs/<RUN>/state.json'));print(collections.Counter(p['status'] for p in s['people'].values()))"`.
  - Evidence: the two distinct agent ids (Claude Code) or the wave lines and the two commit times (Cursor); every rendered person has status `verified`; every other person is `stopped`, each with a reason.
- **F11.6** A verifier fix that still breaks a rule stops the person (`verify1:fix_failed`). A pass with an open required fix is also `fix_failed`.
  - Check: `python3 -m tools.research.test_email1; python3 -m tools.research.test_email1_verify`
  - Evidence: `all email1 tests passed` and `all email1 verify tests passed`.
- **F11.7** The run balances: arrived = verified + stopped, and every stop has a code from `tools/research/reasons.py`.
  - Check: the email1 run report shows `balanced: true`.
  - Evidence: that field and the stop counts.
- **F11.8** The verifier note is one line.
  - Check: test_email1_verify case. A verify response with 3 reasons, one of them holding a newline, gives a `verifier_note` with no newline, joined with `; `, at most 200 characters.
  - Evidence: the pass line.
- **F11.9** Prepare has every input it needs.
  - Check: `python3 -m tools.research.test_email1`, with these cases:
    - the company names are read once (one `by_ids` call for the whole cohort), and the state holds `company_full` and `company_short`;
    - `campaign_id` is `campaign_ids[0]`;
    - an empty `campaign_ids` stops `email1:bad_input`;
    - `campaign_name` comes from the allocation row matched on `campaign_row`.
    - Also `python3 -m tools.ingest.test_review`, with a case where `campaign_name` differs from the provider's name, which gives `review:campaign_mismatch`.
  - Evidence: both pass lines.
- **F11.10** Prepare is told the batch, and the batch label reaches send_vars unchanged.
  - Check:
    - `python3 -m tools.research.test_email1` cases: a missing `--batch` stops prepare with `email1:bad_input`; the state's and the verified file's top-level `batch` equal the flag, as a string; the writer and verifier schemas carry `prompt_n` and no `batch` key;
    - `PYTHONPATH=. python3 context/process/workflows/batch/test_batch_hooks.py` and `python3 context/process/workflows/batch-cursor/test_batch.py`: every `email1 prepare` call carries `--batch <B>`;
    - live: `python3 -c "import json;print(json.load(open('tools/research/runs/<RUN>-email1-verified.json'))['batch'])"`, then PERSON for one rendered person.
  - Evidence: the pass lines, and the verified `batch` equal to `<B>` and to PERSON's `_batch`.

### F12 · Both batch systems run the same chain

- **What:**
  - **Claude Code v5:** an `email1-write` agent, then a fresh `email1-verify` agent. They run in parallel with the hooks pipeline for podcast, advice and LinkedIn. `openers` is removed.
  - **Cursor `round.py`:** job kinds `email1` and `verify1`, on subagents `batch-email1-writer` and `batch-email1-verifier`, pinned to `model: grok-4.7[fast=false]`. `batch-openers` is retired.
  - Both write the same `<RUN>-email1-verified.json`, render with `--vars`, and report the hook x magnet table, the Config line and check 7. The two required tables stay at the end.
  - Both dispatch once per batch after Luka's approval, all lanes together (F23). `round_dispatch.py` and its test join the ORC-CUR file list.
- **Rulings:**
  - two-batch-systems (2026-10-13): "I want to have both systems. Not one or the other."
  - 2026-10-25: the writer and verifier run "inside the two batch systems (Claude Code subagents, Cursor/Grok agents)".
  - 2026-10-25: "Grok runs most prod rounds."
  - 2026-10-26: "all dispatch is done by approving. same as it is now".
  - batch-report-tables (2026-10-06).

**Acceptance criteria**

- **F12.1** The Claude Code path passes its tests and has no openers.
  - Check: `PYTHONPATH=. python3 context/process/workflows/batch/test_batch_hooks.py && PYTHONPATH=. python3 context/process/workflows/batch/test_email1_tables.py && PYTHONPATH=. python3 context/process/workflows/batch/test_batch_log.py && grep -c 'openers prepare' context/process/workflows/batch/batch-to-review-v5.js`
  - Evidence: three pass lines, then `0`.
- **F12.2** The Cursor path passes its tests and has no openers.
  - Check: `for t in test_batch test_round test_round_dispatch test_round_report test_cursor_cost test_agents_docs; do python3 context/process/workflows/batch-cursor/$t.py | tail -1; done; grep -c "'openers', 'prepare'" context/process/workflows/batch-cursor/batch.py; grep -h '^model:' .cursor/agents/batch-email1-*.md`
  - Evidence: six pass lines, `0`, and two `model: grok-4.7[fast=false]` lines.
- **F12.3** Both systems produce the same artifact shape.
  - Check: `python3 -c "import json,sys;a,b=(json.load(open(p)) for p in sys.argv[1:3]);ka=set(next(iter(a['people'].values())));kb=set(next(iter(b['people'].values())));print(ka==kb, sorted(ka^kb), a.get('batch') is not None, b.get('batch') is not None)" <stage-2 verified> <stage-3 verified>`
  - Evidence: `True [] True True`.
- **F12.4** The reports are complete.
  - Check: grep the stage-2 batch report and the stage-3 round report for `Config: outreach copy oc-`, the hook x magnet table header, and `Email 1 rules`. Confirm the last two tables are the listing groups and the plan by campaign.
  - Evidence: the grep lines and the report tails.
- **F12.5** Rounds don't overlap: the stage-3 round starts only after stage 2 is dispatched or archived.
  - Check: `PYTHONPATH=. python3 context/process/workflows/batch/batch_log.py verify --day <T>`, the Batches tab, and `pick.py --pool-only --today <T>` before stage 3.
  - Evidence: `0 mismatch(es)`, no two open rounds, and `held back as in an unsent round: 0`.

### F13 · Attio approval of the whole email 1

- **What:**
  - `review render ROUTING --vars <verified> --apply` writes three fields per person:
    - `review_email`: `Campaign: <name>` / `Pair: <label>` / `Verifier: <note>`, a blank line, `Subject: <subject>`, a blank line, then the body with the first name filled in. `format_review_email` flattens any newline in campaign, pair and note to a space;
    - `send_vars`: hidden ids plus the 4 per-lead texts (first name filled), with no `_expires_at`;
    - `hook_status = draft`.
  - Luka reads and edits in the "To approve" view, and gives his one verdict for the round as today (F23).
  - His approved text goes out exactly as written. Code does nothing to it beyond splitting the Subject line from the body.
  - Approved emails never expire. Unapproved emails never change and never expire.
  - **A re-render never overwrites his edit (frozen; patch spec RV-1 step 8).**
    - Luka edited a draft when `parse_review_email(stored review_email)` differs from (send_vars `subject_1`, send_vars `email_1`), after `review._norm` on both sides. This is the same rule readback uses (F15).
    - The header lines (Campaign, Pair, Verifier) are never compared, because send_vars does not hold them.
    - If the stored `_batch` is this batch and the person is edited, render keeps the stored review_email and send_vars and writes nothing. It records `outcome: luka_edit_kept` on the render row and the flag `review:luka_edit_kept`, and lists the person in the batch report.
    - `review:luka_edit_kept` is registered in `REVIEW_FLAGS` (a pass with a flag), never in `REVIEW_REASONS`. The person passes on, so they are in `renders` and in `rendered_ids` (F15).
    - Otherwise it re-drafts, header lines included. A changed verifier note alone is never taken for an edit.
  - **Every render row carries `outcome`** (`rendered`, `unchanged`, `approval_kept`, `reset_to_draft` or `luka_edit_kept`). The batch report's `luka_edit_kept` list reads it.
  - **Fill values (frozen; patch spec DS-1 `build_send_vars`, RV-1 step 4 and §2.8).**
    - RV-1 computes `first = dispatch._names(person)[0]` and `company = reply_text.short_company_name(Attio.value(company_record, 'name'))`.
    - It builds one dict, `values = {**row.values, 'first_name': first, 'company': company}`, and uses it for all four texts.
    - In `subject_1` and `email_1` it fills only `{{first_name}}` (prepare already filled `{{company}}` and `{{listing_name}}`, F13.11).
    - `build_send_vars` fills `{{first_name}}`, `{{company}}` and `{{listing_name}}` in email_2 and email_3 from `values` only.
    - For a magnet campaign RV-1 never calls `dispatch.lead_payload` to fill these texts. `company_name` (the full Attio name, from `segment.flatten`) is never a fill source.
    - Any `{{` left in any of the four texts stops the person with `review:missing_variable`.
  - **Batch identity.** RV-1 reads the batch from the verified file's top-level `batch` (set by `email1 prepare --batch`, F11.10) and writes it as send_vars `_batch`. The render report's label is `<B>-review`.
  - **The review report is always written (frozen).** RV-1 writes its report in a `finally` block. A render that crashes after some Attio writes still leaves an applied report, marked `partial: true`, holding the renders written so far. Dispatch, the Cursor gate and approve_drafts refuse a batch whose newest review report is partial or missing (F23.11).
  - **Changing a lead's magnet (frozen; ruled 2026-10-26).** If Luka changes the magnet line in an Attio draft to another magnet's offer, he tells Claude. Nothing detects it. The agent then runs one command for that person:
    `python3 -m tools.ingest.sales_campaigns set-magnet --person <RID> --magnet <id> [--hook <id>] [--apply]`
    - It is dry by default and prints every field before and after.
    - It refuses a magnet id unknown to the config, and a magnet already sent to that person (the `push:magnet_already_sent` rule).
    - **Before dispatch** (run before approve_drafts): it rewrites send_vars `_magnet_id` (and `_hook_id` with `--hook`) and `_config_version`, refills `email_2` and `email_3` from the new magnet through `build_send_vars`, and rewrites the review_email `Pair:` header line. It never touches the Subject or the body Luka wrote, never changes `hook_status` (an approval stays an approval), and keeps `_batch` and the person's `rendered_ids` entry. So it never trips `luka_edit` or `push:per_lead_stale`.
    - **After dispatch:** it also updates the enrollment's `magnet_id` and `hook_id` (they outrank send_vars when the reply agent resolves the pair), clears the S3 thread `magnet_ref` cache, updates any thread `magnet` record and Magnet needed entry, and prints that Smartlead's `email_2` and `email_3` still hold the old text. Those are fixed with `sales_campaigns unpush --fix` (Luka's word for a real prospect in an ACTIVE campaign, D18).
    - It reads every field back. The runbook and AGENT-round.md each carry one line: run it when Luka names a change, before approve_drafts.
- **Rulings:**
  - 2026-10-25 design: "Luka approves every email in an Attio view."
  - 2026-10-25: "No code checks on Luka's own Attio edits; his approved text goes out as written."
  - 2026-10-26: "If Luka changes a magnet line in an Attio draft, he tells Claude, and the agent updates that lead's stored snapshot (magnet_id and related send_vars) so the reply agent uses the right Reply context. No automatic detection. A simple command must exist for this update."
  - 2026-10-25: "Unapproved emails: nothing changes and nothing expires. Approved emails dispatch as they are even if a week late… the 48h listing-fact expiry must not hold an email Luka has approved".
  - 2026-10-25: Luka "may scrap the round."
  - Short company names in copy (2026-10-12).

**Acceptance criteria**

- **F13.1** The rendered fields have the right shape.
  - Check: PERSON `<RID>` for one person per Live pair.
  - Evidence:
    - `hook_status: draft`;
    - send_vars keys exactly `['_batch', '_campaign', '_config_version', '_hook_id', '_magnet_id', 'email_1', 'email_2', 'email_3', 'subject_1']`;
    - a review_email that starts with the 3 header lines, then `Subject:`, then `Hi <First>,`.
- **F13.2** Every verified person was rendered.
  - Check: `python3 -m tools.ingest.report newest --kind review --batch <B> --print review.renders` (F23.7) and `python3 -c "import json;print(len(json.load(open('tools/research/runs/<RUN>-email1-verified.json'))['people']))"`
  - Evidence: the report path, `review.renders: <n>` and `partial: false`, with n equal to the verified count.
- **F13.3** Luka sees them all.
  - Procedure: Attio, People, the "To approve" view, filtered to the batch.
  - Evidence: a count equal to F13.2, read back with the PERSON check for that batch (the `hook_status: draft` count), plus Luka's own confirmation quoted from chat.
- **F13.4** Luka's edit goes out as written.
  - Luka edits at least one email 1 and approves the round. Any words count, including ones the writer rules forbid, for example a `?` or a 40-word line.
  - When it is dispatched, Smartlead holds his text unchanged.
  - Check: READBACK `<B>`.
  - Evidence: at least one line with `luka_edit: yes` that also reads `subject equal · email_1 equal · email_2 equal · email_3 equal · _keys none`, plus PERSON showing his edit.
- **F13.5** The only refusal on approved text is structural. A missing `Subject:` line, an empty subject or an empty body gives `push:per_lead_invalid`, reported in the DRY_ONLY output. There are no content checks on his body.
  - Check: `python3 -m tools.ingest.test_sales_send; python3 -m tools.ingest.test_sales_dispatch`
  - Evidence: pass lines, including a case where a rule-breaking edit pushes.
- **F13.6** Late approval works on both paths. An approved email whose facts are past 48h pushes. A not-yet-approved one waits as pending (per-lead path) and is never changed.
  - Check: `python3 -m tools.ingest.test_person_vars && python3 -m tools.ingest.test_review && python3 -m tools.ingest.test_sales_send`
  - Evidence: three pass lines. They include "approved + past → pushed" and "a draft Luka edited, same row → unchanged".
- **F13.7** A re-render never overwrites an approved email from the same batch (`review:approval_kept`), and `rejected` never sends.
  - Check: the F13.6 suites.
  - Evidence: the same.
- **F13.8** A re-render never overwrites a draft Luka edited, never takes a header change for an edit, and never drops the edited person.
  - Check: test_review cases:
    - (a) a Luka-edited, unapproved draft, re-run under the same batch with a new hook line from the writer, stays byte-identical, carries `outcome: luka_edit_kept`, and is in `renders`;
    - (b) a draft whose body Luka never touched, re-run with only a new verifier note, is re-drafted with the new note and is not flagged;
    - (c) an edit to the Subject line alone counts as an edit;
    - (d) a test_sales_dispatch case: that luka_edit_kept person, once approved, pushes and is not held `push:per_lead_stale`.
    - Live: on any stage re-run, the review report's `luka_edit_kept` list.
  - Evidence: the pass lines, and the list (or `luka_edit_kept: 0`).
- **F13.9** The header never breaks the parse.
  - Check: test_sales_send case. `format_review_email` with a 3-reason note holding a newline, then `parse_review_email`, returns the subject and body, and the approved email pushes.
  - Evidence: the pass line.
- **F13.10** Emails 2-3 use the short firm name.
  - Check: test_review case. An `email_2` template with `{{company}}` and `{{first_name}}`, for a person at "Atrium Management Company", renders `Atrium` and the first name. It never renders the full name. A template naming `{{company_name}}` stops with `review:missing_variable`.
  - Evidence: the pass line.
- **F13.11** The subject and email 1 placeholders are filled once each, in the right place (frozen).
  - **prepare** fills `{{company}}` (company_short) and `{{listing_name}}` (from `values`) in `subject_1` and the magnet line, and keeps every `{{first_name}}`. The writer and verifier prompts show `{{first_name}}` kept.
  - **RV-1** fills only `{{first_name}}` in `subject_1` and `email_1`, with `dispatch._names(person)[0]`, from the same `values` dict build_send_vars uses (F13 fill values).
  - Check: `python3 -m tools.research.test_email1` and `python3 -m tools.ingest.test_review`, with these cases:
    - a hook Subject `{{company}} leasing` for "Atrium Management Company" gives `Atrium leasing` in prepare's `subject_1`;
    - a Subject `{{first_name}}, quick one` and a magnet line holding `{{first_name}}` for an Attio person named "C David Barton" give `David` in the subject, the greeting and the magnet line alike;
    - a magnet campaign render never calls `lead_payload` (a fake that raises if it is called);
    - an unknown placeholder left after RV-1 stops `review:missing_variable`.
  - Evidence: both pass lines.
- **F13.12** `set-magnet` moves a lead to the named magnet everywhere dispatch and the reply agent look.
  - Check:
    - `python3 -m tools.ingest.sales_campaigns --selftest`, with these cases:
      - before dispatch: send_vars `_magnet_id`, emails 2-3 and the `Pair:` line change; the Subject, the body and `hook_status` don't; an approved person stays approved and later pushes, never held `push:per_lead_stale` and never read as `luka_edit`;
      - after dispatch: the enrollment ids, the thread `magnet_ref` cache, the thread `magnet` record and the Magnet needed entry change, and the Smartlead line is printed;
      - an unknown magnet id and a magnet already sent to that person are refused;
      - a dry run writes nothing.
    - Live part 1 (stage 1, before dispatch): on one exerciser canary, the dry run, then `--apply`, then PERSON.
    - Live part 2 (stage 2a, after dispatch): on the swap canary, `set-magnet --apply`, then `sales_campaigns unpush --batch e2e-s2-canary --lead <E> --fix --apply`, then ENROLL, READBACK `e2e-s2-canary` and `python3 -m tools.ingest.reply_agent magnet-check --env prod --campaign <its campaign id>`.
  - Evidence: the pass line; PERSON with the new `_magnet_id`, the new emails 2-3 and Pair line, and `hook_status` unchanged; ENROLL with the new ids; READBACK all equal; magnet-check resolving the canary to the new magnet.

### F14 · Four per-level Smartlead campaigns, and their planner rows

- **What:**
  - **The 4 new campaigns:**
    - `sales/Leasing/L4/C-suite/11-250/magnet`
    - `sales/Leasing/L3/Head/11-250/magnet`
    - `sales/Leasing/L2/Manager/11-250/magnet`
    - `sales/Leasing/L1/Agent/11-250/magnet`
  - **Steps:** `{{subject_1}}`/`{{email_1}}` on day 0, then `{{email_2}}` on day 3 (empty subject, so it threads as a reply), then `{{email_3}}` on day 8. The delays are written [3, 5, 0] in our after-semantics.
  - **Settings:** plain text, tracking off, bcc crm@, the shared sender pool, and the other settings per spec §2.11. The opt-out and footer stay as they are today.
  - They are created DRAFTED. They are never edited when copy changes, because the copy lives in lead variables.
  - **Activation is the loop's, through one narrow command (2026-10-26).**
    - `sales_campaigns activate --env prod --batch <B> [--batch <B2>] [--apply]` resolves campaigns by exact name. It refuses any name other than the 4 magnet names, and any unknown id, before it builds any status call. No other campaign (the legacy ones included) can ever be started by it.
    - It runs READBACK for every named batch first and refuses unless each is all equal.
    - **It proves a real approved magnet dispatch first (frozen).** It refuses unless an applied dispatch report of a non-`e2e-` batch exists that started after the 4 campaigns' `created_at` and whose `report.per_lead.sends` holds at least one send into one of the 4 magnet campaign ids. October's 354 older reports have no `per_lead` section, so they can never satisfy it. The campaigns therefore stay empty until Luka approves a round's dispatch.
    - Every named non-`e2e-` batch's READBACK must have at least one lead line ("all equal" needs one, F15.15), so an old batch with no magnet leads can't pass as "all equal".
    - It is dry by default and prints each campaign it would start, with its lead count.
    - In dev, it starts only `dev-e2e/` names.
    - **Empty campaigns and re-runs.** Smartlead refuses to start a campaign with no leads. So `activate` skips a 0-lead campaign with `skipped <name>: 0 leads (Smartlead refuses an empty start)`, prints `already active` for a started one, and starts the rest. It can be re-run at any time.
      - Stage 2a pushes one canary into each level whose campaign got no real lead, so all 4 start then (F22).
      - In any later round where a magnet campaign is still DRAFTED, the runbook and AGENT-round.md say: run `activate --batch <B> --apply` after that batch's READBACK all equal.
    - Smartlead can't put an ACTIVE campaign back to DRAFTED.
  - **The legacy campaigns.** The 4 old sales campaigns 4086413, 4091651, 4091654 and 4091659 were paused on 2026-10-26, with their leads paused too. The loop tests by hand in Step 0, on dev campaigns, whether replies still fire the reply webhook in that exact state (campaign paused and lead paused), and whether our outbound replies still reach a paused lead (F14.8). If only the campaign pause loses replies, the loop resumes those 4 campaigns with their leads still paused, and the code fence `push:campaign_retired` (F15.12) stops any push into them. If the lead pause or the outbound leg fails, it is Luka's call (BLOCKED), because resuming leads would restart follow-ups he stopped.
  - **Planner Campaigns tab:**
    - 4 new rows (Email, sales, magnet), with Fallbacks per spec DS-8.
    - `rows` sets `target_level` from the name's level token (L4/L3/L2/L1). It copies `niche` from the same-level legacy row (today `Property Management`). A blank target_level matches no level, so without it the rows would take nobody.
    - Each row copies Share % from the same-level legacy row:
      - L4 from `sales/Leasing/L4/C-suite/11-250/slow-listing` (not the listing-named row);
      - L3 from `…/L3/Head/11-250/slow-listing`;
      - L2 from `…/L2/Manager/11-250/slow-listing`;
      - L1 from `…/L1/Agent/11-250/intro`.
      - In the 10-24 plans these were 50, 90, 70 and 70.
    - In one D8 step on Luka's go, the 4 rows flip Live and the 5 legacy email sales rows go to Archived (`status --to Live --archive-legacy --apply`).
    - A Planning row keeps its Share % and holds that share in the bank (`fill:held_planning`). Leaving the legacy rows on Planning would therefore bank about half of the sales allotment.
- **Rulings:**
  - 2026-10-25: "New sales Smartlead campaigns: one per level, with all 3 emails as per-lead variables ({{subject_1}}, {{email_1}}, {{email_2}}, {{email_3}}), never edited when copy changes."
  - 2026-10-25 leash: "The loop may on its own… create Smartlead DRAFT campaigns".
  - 2026-10-26: "The loop may activate the 4 new prod sales campaigns itself; they stay empty until Luka approves a round's dispatch." (This replaces the 10-25 leash line that activation waits for Luka.)
  - 2026-10-26: "The 4 old sales campaigns … are PAUSED, verified … The loop must test this in dev early; if replies are lost, resume those campaigns (their leads stay paused) and fence pushes in code instead."
  - 2026-10-26: "Dev testing of sales uses NEW dev campaigns. The new prod campaigns are activated for real users."
  - 2026-10-25: "Opt-out line and postal address: leave as is (Luka)."
  - Instantly step-delay memory: seed-test every new sequence.

**Acceptance criteria**

- **F14.1** The 4 campaigns exist with the right steps and settings.
  - Check: ENV, then `python3 -m tools.ingest.sales_campaigns inspect --env prod`
  - Evidence: 4 lines `… · status DRAFTED · delays [3, 5, 0] · subjects [{{subject_1}}, '', ''] · bodies [{{email_1}}, {{email_2}}, {{email_3}}] · senders 138 (diff vs 4086413: 0) · bcc crm@naironai.com · plain_text True · tracking off · window <days> <hours> <tz> …`. After the stage-2a activation the same 4 lines read `status ACTIVE`.
- **F14.2** Footer and opt-out are as today. The new campaigns' signature, unsubscribe and footer settings equal those of the legacy sales campaign 4086413 (paused 2026-10-26). Only the name, steps and status differ.
  - Check: `sales_campaigns inspect --env prod --legacy`, then compare the setting fields.
  - Evidence: the side-by-side lines.
- **F14.3** The legacy 5 are untouched by the loop, apart from the F14.8 resume if that probe failed.
  - Check: `python3 -m tools.ingest.sales_campaigns inspect --env prod --legacy > /tmp/after.txt; diff loops/sales-hook-magnet/evidence/INT-1/inspect-before.txt /tmp/after.txt`
  - Evidence: an empty diff (or only the 4 status lines PAUSED → ACTIVE from F14.8), and the 721 old leads still paused (0 in sequence, as in `tools/ingest/runs/2026-10-25-pause-old-sales.json`).
- **F14.4** Code can activate only the 4 magnet campaigns, only after READBACK all equal, and proving that never risks a campaign.
  - Check:
    - `python3 -m tools.ingest.campaign_reconcile --selftest; python3 -m tools.ingest.sales_campaigns --selftest`. The selftest, on a fake client, covers:
      - a legacy name and id (4086413) are refused before any status call is built;
      - any other non-magnet name is refused before any status call;
      - a magnet name with a READBACK mismatch, or a paused lead, is refused;
      - with no applied non-`e2e-` dispatch report, it is refused;
      - an old-format applied report with no `per_lead` sends (the October reports), and a report started before the campaigns' `created_at`, are both refused;
      - a named batch whose READBACK has 0 lead lines is refused;
      - a magnet name with READBACK all equal reaches `START`;
      - a 0-lead campaign prints `skipped … 0 leads` while the others reach `START`, and a re-run prints `already active` for those;
      - a `dev-e2e/` name reaches `START` in dev.
    - Live, only against a campaign id that does not exist: `sales_campaigns activate --env prod --campaign-id 999999999 --apply; echo exit=$?`.
    - Never run a live negative against a real id.
  - Evidence: `SELFTEST PASSED`, `sales_campaigns selftest: all checks passed`, and the live line `REFUSED: campaign 999999999 not found` with a non-zero exit.
- **F14.5** A sheet edit never edits a campaign. After an export that changes a test magnet's Email 2 (or the F2.6 swap), the F14.1 output is unchanged.
  - Evidence: inspect before and after, with an empty diff.
- **F14.6** The sequence threads and sends one step at a time (a seed check on our own inboxes).
  - On the dev twin `dev-e2e/sales/magnet`, one lead at a `+e2e-d1-` address gets 3 messages.
  - Steps 2 and 3 land in step 1's thread, with no visible `<p>`, `{{` or em dash, and the step spacing matches the dev delays.
  - Check: `python3 -m tools.ingest.sales_campaigns render-test --fixture tools/ingest/fixtures/sales_render.json --to lukaeric+e2e-d1-smoke@naironapp.com --campaign magnet --apply`, then read the inbox with InboxKit `list_email_threads` / `get_email_thread`.
  - Evidence: the thread, with 3 message timestamps and bodies.
- **F14.7** The planner rows are set. This is checked after `sales_campaigns rows --apply` and after the single D8 step `sales_campaigns status --to Live --archive-legacy --apply` on Luka's go.
  - The Campaigns tab has the 4 rows Live, with:
    - target_level L4/L3/L2/L1 and niche `Property Management`;
    - required vars `subject_1, email_1, email_2, email_3`;
    - Share % copied from the rows named above;
    - Fallbacks: L4 to content L4 advice, L3 to podcast L3 guest-invite, L2 to content L2 advice, L1 to content L1 advice.
  - The 5 legacy rows are Archived.
  - Check: `python3 -m tools.ingest.sales_campaigns rows` (dry read-back), the selftest (which asserts target_level and niche per row), then a dry planner plan.
  - Evidence: the 9 row lines with status, target_level, niche and Share %, and the dry plan's ledger showing 0 `fill:held_planning` on sales rows and a non-zero sales pick count on each magnet row the day allows.
- **F14.8** Replies from the paused old-sales leads still reach us, and our replies still reach them; or the legacy campaigns are resumed with their leads paused (2026-10-26). PROBE-0 line 4, hand-run in Step 0 before any deploy, so it needs no code change.
  - **Why this shape.** The 721 old leads are paused twice: at lead level (10-25) and at campaign level (10-26). The legacy campaigns send from 58 Google and 80 Microsoft mailboxes, and Smartlead reads Outlook replies only every 30-60 minutes. Prod gtm-ingest logs nothing that names a non-Attio seed or a `dev-` campaign, but every reply webhook leaves an S3 dedupe marker.
  - **Setup** (a hand script; every name starts `dev-e2e/` so prod events stays quiet; 24/7 schedule, 1 step):
    - 4 dev campaigns, one sender each: `dev-e2e/sales/probe-paused-g` and `…-m` (one Google and one Microsoft sender), and `dev-e2e/sales/probe-active-g` and `…-m`.
    - Leg A, today's legacy state: in each `probe-paused` campaign one seed (`lukaeric+e2e-d0-pp-g@naironapp.com`, `…-pp-m@…`) gets step 1, then its lead is paused (`pause_lead`), then the campaign is paused.
    - Leg B, the state after the FAIL remedy: in each `probe-active` campaign one seed (`…+e2e-d0-lp-g@…`, `…-lp-m@…`) gets step 1, then its lead is paused; the campaign stays ACTIVE.
    - Control: in each `probe-active` campaign one more seed (`…+e2e-d0-ctl-g@…`, `…-ctl-m@…`) gets step 1 and stays active.
    - Each of the 6 seeds then replies in thread through InboxKit. The Google replies and the Microsoft replies are sent at least 15 minutes apart, in a quiet window.
    - Outbound leg: one `reply-email-thread` message from the dev Smartlead client (the path Slack Send, the 3-minute auto-send and chase Sends all use) to the Leg A Google seed and to the Leg B Google seed.
  - **Check:**
    - HISTORY for each of the 6 leads (a REPLY row each);
    - per lead: `aws s3api list-objects-v2 --bucket <bucket> --prefix 'webhook-seen/reply-t%3Awebhook%3A<urlquoted seed>%3A<cid>' --query 'Contents[].[Key,LastModified]'`. A `reply-t:webhook` marker proves Smartlead's webhook fired. A `reply-t:inbox` marker is the inbox check and does not count;
    - InboxKit `get_email_thread` for the two outbound sends.
  - **Rules:**
    - The window is 15 minutes after the REPLY row for a Google sender and 75 minutes for a Microsoft one (a WAITING stop, F26.6).
    - A control with no marker in its window makes the probe inconclusive; it runs again and is never a PASS.
    - PASS: both Leg A leads show a marker, and both outbound messages arrive in their threads. Nothing changes on the legacy campaigns.
    - FAIL, campaign pause: a Leg A lead shows no marker while both Leg B leads do. The loop resumes 4086413, 4091651, 4091654 and 4091659 with their leads still paused (the ruling covers it):
      - before and after, it reads each campaign's lead status counts (a hand script at Step 0, `sales_campaigns inspect --env prod --legacy` once it exists), and they must show 0 leads in sequence;
      - if any lead leaves paused, it pauses that campaign again at once and makes a BLOCKED stop;
      - nothing dispatches until the `push:campaign_retired` fence (F15.12) has merged.
    - BLOCKED for Luka: a Leg B lead shows no marker (the lead pause itself loses replies), or an outbound message never arrives. Resuming the leads would restart the follow-ups he stopped, so the loop changes nothing and asks.
  - Evidence: `evidence/PROBE-0.md` line 4 with the senders used (address and type per campaign), the 6 marker listings with their LastModified against each REPLY time, the 2 outbound threads, and the verdict. On FAIL also the before and after counts, the 4 status lines, and the fence's pass line.

### F15 · Dispatch: the per-lead path

- **What:**
  - Dispatch is triggered as today: Luka approves and tells the round's agent. It runs one batch at a time, from the main session or from `round.py dispatch`, and each batch's dispatch carries every lane at once (F23).
  - For a magnet campaign, it sends:
    - the approved `review_email`, split into subject and body;
    - `email_2` and `email_3` from send_vars.
    - That makes exactly 4 lead variables. HTML is added only at the Smartlead boundary.
  - It writes `hook_id`, `magnet_id` and `config_version` on the Attio enrollment row. Each `per_lead.sends` row in the report also carries the lead's `email`.
  - It never sends the same magnet twice.
  - It never sends a stale draft (`push:per_lead_stale`, F23.5).
  - Approved emails go out even if late.
  - A held colleague never blocks an approved one.
  - **Batch identity (frozen; patch spec DS-1):**
    - `dispatch execute` takes `--batch B`. dispatch.sh, round_dispatch and the canary command always pass it.
    - It is required when the routing holds per-lead picks: `REFUSED: routing has per-lead picks: pass --batch`, before Attio is built.
    - The archive refusal and `push:per_lead_stale` both use it.
    - The signature is `per_lead_hold(person, send_vars, campaign_name, *, sent_magnets, batch, rendered_ids)`.
    - `rendered_ids = {r['record_id'] for r in d['report']['review']['renders']}`, where `d` is the loaded file `report.newest('review', batch)` returns (F23.7, F23.10). It is loaded once per dispatch. Every person who passed review is in `renders`, whatever their outcome (rendered, unchanged, approval_kept, reset_to_draft, luka_edit_kept); a stopped person never is.
  - **Re-touch history skips `Never sent` (frozen).** `Dispatcher._history` skips enrollment rows whose outcome is `Never sent` (`account_state.NEVER_SENT_OUTCOME`) for both `campaign_ids` and use-case tokens, the rule fill and account_state already apply. So an unpushed lead can be pushed again into the same campaign. Smartlead's own duplicate refusal stays as the safety net for an ambiguous failed push.
  - **Retired campaigns are fenced.**
    - `sales_send.RETIRED_SALES_CAMPAIGNS` pins the 5 legacy email sales campaigns: 4086413, 4091651, 4091654, 4091659 and 4086417.
    - Any Email push into one of them is held `push:campaign_retired`, approved or not.
    - The 4 were paused on 2026-10-26. They may be resumed (with their leads paused) if replies to a paused campaign are lost (F14.8), so the fence must hold either way.
    - A sample of 2,000 of the 3,538 queue entries shows 1 approved and 59 draft old-format sales people still queued.
    - The fence is read-only and edits no campaign (D14).
  - **Readback (frozen).**
    - It enumerates from the systems, as described under READBACK.
    - `email_k equal` means `custom_fields[email_k] == smartlead.html_field(plain_k)`, byte for byte. plain_1 is the body of `parse_review_email(review_email)`; plain_2 and plain_3 are send_vars `email_2` and `email_3`.
    - `subject equal` is raw equality with the parsed subject.
    - `luka_edit: yes` means the parsed (subject, body) differs from send_vars (`subject_1`, `email_1`) after `review._norm`.
    - A crashed apply that pushed leads and wrote no report shows up as `in Smartlead, not in any report`. A crash between creating the enrollment and `add_lead` shows up as `enrolled, not in Smartlead`. Both block "all equal".
    - Enrollments with outcome `Never sent` are skipped and printed as `unpushed (Never sent): <n>` (F15.15). A lead the per-push read-back paused counts in `paused: <n>` and blocks "all equal" until it is fixed or pulled. "All equal" needs at least one lead line.
    - READBACK stays the batch-level post-check and the activation gate (F15.10). The per-push read-back below is the first line of defence.
  - **Per-push read-back and pause (frozen; ruled 2026-10-26, Q11 answered).** "Read-back runs right after each push, comparing Smartlead to the approved Attio text. A mismatch pauses that lead before its send; the small send window is accepted."
    - Inside the per-lead push (`_enroll_and_push`), right after each `add_lead`, `sales_send.readback_lead` re-reads the lead (`GET /leads/?email=`) and compares its 4 custom fields with the approved text by the READBACK rule above (`html_field` equality for email_1 to email_3, raw equality for subject_1).
    - A lead not yet visible, or a failed read, gets one retry after 5 seconds. If it still can't be read, it counts as a mismatch (fail closed).
    - On a mismatch, dispatch pauses that one lead with `pause_lead`. The pause is fenced: it refuses any campaign other than the 4 magnet names and `dev-e2e/` names. The enrollment outcome becomes `Paused`, the person is held `push:readback_paused`, the report records `per_lead.paused: [{email, field}]`, and the summary prints `PER-LEAD paused <n>`. The rest of the batch, every other lane included, goes on.
    - If the pause call itself fails, dispatch prints a line starting `!!!` that names the lead, pushes no further per-lead lead, and exits non-zero.
    - Dispatch never waits for a send window. It has no window rule and no window flag, and neither has round.py. The canary push is read back the same way (F22.7).
    - A paused lead is listed for Luka. For a real prospect he decides per lead (D18): `unpush --fix --resume`, or `unpush`.
  - **Repair.** `sales_campaigns unpush --batch <B> [--lead E] [--fix [--resume]] [--active-ok] [--apply]`:
    - Without `--fix`, it deletes the lead from the campaign. It sets the enrollment's outcome to `Never sent` with an ended_date, which releases the 90-day rule, `already_enrolled` (through the history rule above) and tried_magnets.
    - With `--fix`, it rewrites the lead's 4 custom fields from Attio, through `html_field`, and reads them back.
    - With `--fix --resume`, after a read-back that matches, it resumes a lead the per-push read-back paused (`SmartleadProvider.resume_lead`, new) and sets the outcome back from `Paused`. A read-back that still differs leaves the lead paused.
    - On an ACTIVE campaign it refuses unless `--active-ok` (or `--resume` on a lead the read-back paused). It only touches leads whose message history has no SENT row, and for a real prospect only on Luka's quoted word (D18).
    - `sales_campaigns inspect --env <env> --lead <E>` prints the lead's campaign, its status (ACTIVE or PAUSED), and the 4 field-equal lines.
    - `render-test --force-mismatch` (dev only) pushes through the same per-lead push and read-back code, and alters email_2 in Smartlead between the push and the read-back, so the pause path is proven live (F15.11).
- **Rulings:**
  - 2026-10-25: "Dispatch trigger stays as today: Luka tells the round's agent to dispatch."
  - 2026-10-26: "all dispatch is done by approving. same as it is now". A round dispatches all its lanes together after Luka approves.
  - 2026-10-26: "Read-back runs right after each push, comparing Smartlead to the approved Attio text. A mismatch pauses that lead before its send; the small send window is accepted."
  - 2026-10-25: "Approved emails dispatch as they are even if a week late"; "Never send the same magnet to a person twice".
  - 2026-10-25: "Each email records hook_id, magnet_id and the config version."
  - 2026-10-25 leash: "any dispatch to real prospects, anything that unsubscribes or edits a live campaign" waits for Luka.
  - Rules for every agent (CLAUDE.md): "Dispatch runs one batch at a time, from the main session."

**Acceptance criteria**

- **F15.1** The gate sends every sales pick to the new campaigns, in the same run as the other lanes.
  - Check:
    - `DRY_ONLY=1 context/process/workflows/batch/dispatch.sh <PD> <B>` (after `approve_drafts.py <PD> <B> --apply`);
    - `python3 -c "import json,sys,collections;d=json.load(open(sys.argv[1]));print(collections.Counter((p['lane'],p['channel'],p.get('use_case')) for p in d['picks']))" tools/planner/runs/<PD>-<B>-final-plan.json`.
  - Evidence:
    - one dry summary holding the usual lane lines and `PER-LEAD n would push · rejected r · invalid 0 · magnet repeat 0 · stale 0 · campaign_retired 0`, where n + r equals the batch's rendered sales Email picks;
    - every `('sales','Email',…)` key has use_case `magnet`;
    - the 5 legacy campaigns get 0.
- **F15.2** Smartlead holds exactly the approved text.
  - Check: READBACK `<B>`.
  - Evidence: at least one lead line, every lead reads `keys 4 · subject equal · email_1 equal · email_2 equal · email_3 equal · _keys none`, plus `paused: 0`, `enrolled, not in Smartlead: 0` and `in Smartlead, not in any report: 0`.
- **F15.3** The enrollment carries the ids.
  - Check: ENROLL `<RID>` for each sent sales lead.
  - Evidence: a row with the magnet campaign's id, and `hook_id`, `magnet_id` and `config_version` equal to the send_vars ids in PERSON.
- **F15.4** Step 1 goes out in the next send window after the loop activates.
  - Check: HISTORY `<CID> <E>` for one lead per campaign used, after the WAITING stop ends (F26.6).
  - Evidence: a `SENT` row with `subject_1` and the start of `email_1`.
  - Post-launch watch, not a phase-1 gate: on day 3 and day 8, `SENT` rows for steps 2 and 3, in the same thread (`Re:` subject).
- **F15.5** Magnet repeat, late approval and colleague isolation work:
  - a repeat is held `push:magnet_already_sent` (`Never sent` excepted);
  - an approved email with past facts pushes;
  - a held colleague (rejected, invalid or stale) never blocks the approved one;
  - `already_enrolled` holds.
  - Check: `python3 -m tools.ingest.test_sales_dispatch`
  - Evidence: `all sales dispatch tests passed`.
- **F15.6** Each dispatch happened only after Luka said so.
  - Check: his approval against the `started` of every `report.all('dispatch', <B>)`, plus ENROLL `created_at` for every sales enrollment.
  - Evidence:
    - Claude Code: his own message, quoted from this conversation with its time, before each `started`;
    - Cursor: `git show origin/main:tools/planner/runs/<D>-<L>-round-state.json`, showing `approval {text, at}` and every `dispatch[b].runs[i].at` (the first run is `runs[0]`, a rerun appends, F23.9), with the approval earlier than each dispatch;
    - every sales enrollment's `created_at` later than the approval.
- **F15.7** The books match after the dispatch.
  - Check: `python3 context/process/workflows/batch/writeback.py <T> --apply && PYTHONPATH=. python3 context/process/workflows/batch/batch_log.py verify --day <T>`, after each batch's dispatch (and after a rerun, F23.9).
  - Evidence: `0 mismatch(es)` each time.
- **F15.8** All existing send-path suites stay green.
  - Check: `for m in test_person_vars test_dispatch_cap test_dispatch_scope test_enroll_unconfirmed test_preflight test_review test_ingest test_smartlead test_report; do echo "$m: $(python3 -m tools.ingest.$m 2>&1 | tail -1)"; done; PYTHONPATH=. python3 context/process/workflows/batch/test_dispatch_sh.py | tail -1`
  - Evidence: every line is a pass line.
- **F15.9** A pushed lead can be fixed or pulled before activation, and only narrowly after it.
  - Check:
    - `python3 -m tools.ingest.sales_campaigns --selftest`, with these cases:
      - an ACTIVE campaign without `--active-ok` is refused;
      - with `--active-ok`, a lead with a SENT row is refused and a lead with none is removed;
      - unpush deletes and sets `Never sent`;
      - `--fix` rewrites 4 fields;
      - a dry run writes nothing.
    - A dev run on a never-activated `dev-e2e/sales/unpush-check` campaign: `render-test … --campaign unpush-check --no-activate --apply`, then `unpush --email <e2e> --env dev --apply`, then a re-push, then `unpush --fix`, then READBACK on that address.
  - Evidence: the selftest pass line, and the dev lines `removed`, `re-pushed`, `fixed`, then `keys 4 · … all equal` with `unpushed (Never sent): 1` (the first push's row, F15.15).
- **F15.10** Readback gates activation.
  - The loop runs `sales_campaigns activate` (F14.4) only in a turn that pastes READBACK `<B>` (and READBACK `e2e-s2-canary`) all equal: at least one lead line, `paused: 0`, and both "not in" counts 0. The command re-runs READBACK itself and refuses on any mismatch.
  - It also needs proof of Luka's first approved magnet dispatch: an applied non-`e2e-` dispatch report, started after the campaigns' `created_at`, with at least one `per_lead` send into a magnet campaign (F14.4).
  - A mismatch or a paused lead makes the BLOCKED stop with the lead list. For real prospects, `unpush --fix` (with `--resume` for a paused lead) runs on Luka's word (D18).
  - If Luka scraps after the dispatch, `unpush` runs on his word (D18), before any activation.
  - Evidence: that READBACK output, and the activate output, in the same turn.
- **F15.11** Each sales push is read back at once, and a mismatch pauses only that lead before it sends (ruled 2026-10-26).
  - Check:
    - `python3 -m tools.ingest.test_sales_dispatch`, on a fake Smartlead client, with these cases:
      - a read-back that matches pushes, with no pause call;
      - one altered field pauses that lead only: outcome `Paused`, hold `push:readback_paused`, `per_lead.paused` names the field, `PER-LEAD paused 1`; the podcast, content and LinkedIn picks and the other sales leads of the same routing still push;
      - a lead not visible on the first read passes on the 5-second retry;
      - a read that fails twice pauses the lead (fail closed);
      - a failed pause prints `!!!`, pushes no further per-lead lead, and exits non-zero;
      - the pause fence refuses a campaign outside the 4 magnet names and `dev-e2e/`.
    - `PYTHONPATH=. python3 context/process/workflows/batch/test_dispatch_sh.py` and `python3 context/process/workflows/batch-cursor/test_round_dispatch.py`: no window refusal exists, and the gate lists `push:readback_paused` as a Luka hold and passes.
    - Dev leg (Step 1), on the ACTIVE 24/7 `dev-e2e/sales/readback-check`: `sales_campaigns render-test --fixture tools/ingest/fixtures/sales_render.json --to lukaeric+e2e-d1-rb@naironapp.com --campaign readback-check --force-mismatch --apply`; then `sales_campaigns inspect --env dev --lead <that address>` and HISTORY; then `sales_campaigns unpush --env dev --lead <that address> --fix --resume --apply` and `inspect --lead` again.
    - Live line (stages 2a and 3): the dispatch summary.
  - Evidence: the pass lines; in dev `PER-LEAD paused 1`, the lead `status PAUSED`, HISTORY with no SENT row, then `fixed · resumed` and all four fields equal; live `PER-LEAD paused 0`, or the paused leads listed in a BLOCKED stop (D18).
- **F15.12** Retired campaigns can't receive a push.
  - Check: `python3 -m tools.ingest.test_sales_dispatch`, with a case where an approved legacy-sales person with a past `_expires_at` is held `push:campaign_retired`. Live: the F15.1 dry line.
  - Evidence: the pass line, and `campaign_retired 0` (the stage batches route no one there).
- **F15.13** The batch is always named.
  - Check: `python3 -m tools.ingest.test_dispatch_scope`, with these cases:
    - a routing with per-lead picks and no `--batch` is refused before Attio is built;
    - `--batch` naming an archived batch is refused;
    - `per_lead_hold` with `batch` ≠ send_vars `_batch` gives `push:per_lead_stale`.
  - Evidence: the pass line.
- **F15.14** A `Never sent` enrollment never blocks a re-push.
  - Check: `python3 -m tools.ingest.test_sales_dispatch; python3 -m tools.ingest.test_dispatch_scope`, with these cases:
    - a person whose only enrollment in campaign C has outcome `Never sent` is pushed into C again, and the queue entry is not removed;
    - the same person with a `Sent` enrollment in C is held `push:already_enrolled`, as today;
    - a `Never sent` row adds no use-case token.
    - Live: the F15.9 dev line `re-pushed`.
  - Evidence: the pass lines, and the dev line.
- **F15.15** READBACK counts only what can send, and never reads an empty batch as equal.
  - Check: `python3 -m tools.ingest.sales_campaigns --selftest`, with these cases:
    - after `unpush`, the lead's `Never sent` enrollment prints as `unpushed (Never sent): 1` and does not block "all equal";
    - a push that dispatch rolled back (outcome `Never sent`) is skipped the same way;
    - a lead the per-push read-back paused prints `paused · <field>`, counts in `paused: 1`, and blocks "all equal";
    - a batch with 0 lead lines is never "all equal".
    - Live: the F15.9 dev READBACK line.
  - Evidence: the pass line, and the dev line `unpushed (Never sent): 1 · paused: 0 · all equal`.

### F16 · Reply agent: magnet-aware replies

- **What:**
  - **Finding the pair.** For a sales lead in a magnet campaign, the reply agent finds the lead's hook and magnet. It looks at the enrollment ids first, then at send_vars.
    - `_magnet_ref` resolves enrollment ids for any sales-lane campaign (referral campaigns included), not only names ending `/magnet`.
  - **Loading the copy.**
    - It loads the latest YAML from S3, with a 5-minute cache and no redeploy.
    - **The stores read text (frozen).** Every existing reply-agent store reads JSON only, so a YAML body would raise and every magnet reply would fall to `magnet_config_failed`. S3Store (reply_handler.py), AwsCliStore (chase.py) and the in-memory test store gain `get_text(key) -> str | None`: the raw UTF-8 body, None for a missing key, any other error raised. `magnet_context.load` calls it with `config.prefix + 'outreach-copy/latest.yaml'`, adding the env prefix the way `thread_key` does (F16.17).
    - It adds a block to the prompt with: the magnet's Reply context, the hook's Reply notes, the follow-up assets the Reply context names with `[asset <id>]` (with their sheet Links), the level, today's date and the deliver-by date.
  - **Asset tokens never reach the model raw.**
    - `magnet_context.block` replaces each `[asset N]` with `<asset name> (<Link>)` before building the prompt.
    - `text_guards` also flags `(?i)\[asset\s*\d+\]`, so any reply that still holds a token becomes a draft. Today's `_PLACEHOLDER` allows no digits inside brackets, so without this a token could auto-send.
  - **A clean magnet yes** gets an "on it" reply 3 minutes later, offering a short call with times.
    - The model's own lines carry no link and never say "attached".
    - The only link is the sales calendar inside the code-built times block (`If not, grab any time here: <sales calendar>`).
    - **No part of the reply invites a time before times_from (frozen).** In a magnet thread with a times_from, that link carries Cal.com's date query (`?month=<YYYY-MM>&date=<times_from>`), so the page opens on that day, and the block leaves out `HOSPITABLE_LINE` (the "whenever works best" line). PROBE-0 line 5 checks by hand that Cal.com honours the query. A Cal.com booking that still starts before times_from is noted inside the existing booking card, never in a new message. Outside magnet threads the block is unchanged.
    - This holds for every magnet, the no-work one and the one that promises work, and for every level (F16.14).
  - **Call times follow the magnet's Reply context (frozen; 2026-10-26).** The magnet-lane OUTPUT_SCHEMA and MAGNET_EXTRA gain `times_from: "YYYY-MM-DD" | null`, the earliest call day the Reply context allows. Code holds no timing rule.
    - Code calls `Cal.days(..., not_before=times_from)`: the fetch starts at the later of today and times_from and runs `DAYS_AHEAD` days, and `pick_days` drops any range before the later of now + 20 h and the start of times_from.
    - On a magnet yes with offer_times true, a missing, unparseable or past times_from, or an empty window, makes a draft. A Reply context with no timing rule yields today's date and today's window.
    - It is stored as thread `magnet.times_from`; THREAD prints it with the first offered start.
  - **A yes plus a question,** a hook reaction, or any doubt becomes a draft for Luka.
  - **Magnet-branch rules** (a sales thread with a resolved magnet_ref):
    - auto-send needs `magnet_yes == true` and a successful registration (thread `magnet`, Magnet needed, `draft_due`). Intent yes without magnet_yes gives a draft noting `yes without magnet_yes: check what they said yes to`; a failed registration gives a draft and logs `magnet_register_failed` (F16.15);
    - the L1/L2 `level` pointer ask is skipped, so every level gets "on it", with no pointer research and no INTRO_ASK_NOTE. `wrong_person` stays; any L1/L2 hand-off comes only from the Reply context (F16.14);
    - a named or picked time before times_from is never auto-booked (a draft); a later one may auto-book as today; the next-step asset is always the sales calendar, never `lane_asset`'s tour-video swap; the magnet is registered on every yes path, autobook and Book it included (F16.13);
    - **a repeat yes never gets a second "on it" (frozen).** "A successful registration" means this turn created the thread `magnet` record. When a record already exists (needed, drafted or delivered), any yes becomes a draft with the note `magnet already <status> (deliver by <date>)`. said_yes_at, draft_due and deliver_by stay unchanged, and the block shows the registered deliver_by (or delivered_at), never a fresh date (F16.18).
  - **A yes the reply agent missed is registered on replay (frozen).** When gtm-ingest can't hand a reply to the reply agent (invoke failure or timeout), Luka gets today's fallback alert, unchanged. `python3 -m tools.ingest.reply_agent replay --lead <E> --apply` on a magnet-campaign yes then registers the magnet like a normal yes, dated from the original reply time (said_yes_at, so draft_due and deliver_by keep the 5-day clock), and adds the Magnet needed entry. The replay reply itself stays a draft (force_draft). fast-reply.md names the command (F16.19).
  - **Links and the tour video.** `links(m, h, assets)` returns exactly the sales calendar (`calendars.sales` from `assets.json`) plus the Links of the assets the Reply context names. The tour video appears only where a Reply context says so. `assets.json` stays as it is for the other lanes (2026-10-26).
  - **The reply alert names the pair (ruled 2026-10-26).** The reply alert is the lead thread's parent card (`tools/ingest/reply_agent.py` `parent_blocks`, which the ruling cites at :963 in the working tree and which sits at :936 on origin/main 4c51b412, via `events.slack_alert_blocks`). It gains two sections:
    - `Hook: <id> · <name>` and `Magnet: <id> · <name>`, using the sheet names (the ruling's example: `Hook: H1 · Slow listing`, `Magnet: 24 · Get your listings leased quicker`; in phase 1, for example `Hook: H90 · TEST · Direct`);
    - resolved from the lead's stored hook_id and magnet_id (the thread `magnet_ref`: enrollment ids first, then send_vars) and the exported config, so it is visible at a glance what is working.
    - A lead with no hook_id or magnet_id (old sales, podcast, advice, content) gets the card exactly as today. An unreadable config gives the ids alone, never a failure.
    - It is a change to an existing message, never a new one. The section code stays inside `parent_blocks` (W6); `events.py` is not edited (F16.16).
  - **Referrals keep the magnet.**
    - When a referral card comes from a thread with a `magnet_ref`, `referrals.bank_referral` copies X's `hook_id`, `magnet_id` and `config_version` onto Y's referral enrollment.
    - Y's yes then takes the magnet path ("on it", Magnet needed, the delivery draft), and Y's tried_magnets includes that magnet.
    - The referral email already "keeps the original email's offer" (referrals.py).
  - **Kill switch:** `MAGNET_REPLY=off` turns off the new reply content, the auto "on it" and the card sections. Two rules stay on whatever the switch says: the `[MAGNET LINK]` Send refusal, and "magnet campaign: draft only when no ref". The switch survives later deploys (F21.10).
  - It keeps API model access (the one exception).
- **Rulings:**
  - 2026-10-25: "After a magnet yes… an 'on it' reply auto-sends and offers a call to review. Each magnet carries its own reply context, and that context dictates how the reply agent answers… The old tour video in replies gets handled inside this reply redesign".
  - 2026-10-25: "Every magnet yes gets the 3-minute auto reply ('on it' or similar), including magnets that promise work".
  - 2026-10-25: "Next steps per magnet per persona (L1/L2 included) are set per magnet later."
  - 2026-10-25: "The reply agent reads both" (Reply context, Reply notes).
  - 2026-10-25: "the reply-agent Lambda reads the latest copy, with no redeploy after sheet edits."
  - 2026-10-25: "Each magnet's Reply context names the asset ids to use."; 2026-10-26: "assets.json stays as is for the other lanes; magnet-lane replies take links from the sheet's Follow-up assets".
  - 2026-10-26: "The call offer after a magnet yes uses times on or after the magnet's delivery date. That timing rule, like all magnet reply behaviour, lives in the sheet (each magnet's Reply context) and is never hard-coded."
  - 2026-10-26: the reply alert "gets a 'Hook' section and a 'Magnet' section naming the hook and magnet the lead got, using the sheet names … resolved from the lead's stored hook_id/magnet_id and the exported config, so it is visible at a glance what is working. This is a change to an existing message, not a new one. Leads without a hook_id/magnet_id (old sales, podcast, advice, content) show the card as today."
  - 2026-10-26: "No extra Slack lines, not even in-thread: magnet dates ride inside existing messages (the scheduled-send notice and the day-3 draft card)."
  - 2026-10-25: "The reply agent keeps API model access (the exception)."
  - 2026-10-25: "The Carroll line in the reply agent's facts stays as is."
  - 2026-10-25: judge by engaged replies (yes, question, later, referral).

**Acceptance criteria**

- **F16.1** The reply agent picks up a new export without a redeploy. This is checked within 5 minutes of an export that changes a test magnet's Reply context (or of the F2.6 swap).
  - Check: `aws lambda invoke --function-name gtm-reply-agent --cli-binary-format raw-in-base64-out --payload '{"kind":"outreach_copy"}' /dev/stdout`, `python3 -m tools.ingest.outreach_copy show --version-only`, and LAMBDA gtm-reply-agent.
  - Evidence: `"ok": true` with the new version equal to `show`, and LastModified unchanged.
- **F16.2** Every dispatched lead resolves.
  - Check: `python3 -m tools.ingest.reply_agent magnet-check --env prod --campaign <L4 id> <L3 id> <L2 id> <L1 id>`
  - Evidence: `N leads · N resolved (enrollment N / send_vars 0) · 0 missing · 0 unknown magnet`.
- **F16.3** A clean magnet yes auto-sends "on it" plus a call offer, on time, with times that follow the Reply context. This is checked on the no-work TEST magnet 90, in dev stage 1 and on the prod canary (stage 2b).
  - Check: HISTORY `<CID> <E>`, THREAD `<env> <E>`, SLACK `<env> <E>`, and the receipt time: `aws logs filter-log-events --log-group-name /aws/lambda/gtm-reply-agent[-dev] --filter-pattern '"<E>"' --start-time <ms>` (the Lambda's own log time for that reply).
  - Evidence:
    - a `REPLY` row, then a `SENT` row at `max(REPLY + 180 s, receipt + 30 s)` ± 60 s. The agent schedules at `max(reply_moment + 180 s, now + 30 s)`, so any relay or Smartlead detection lag moves SENT later;
    - SENT text that thanks them, says it's on and when, and offers a call with times;
    - THREAD `times_from` equal to `deliver_by` (the test Reply contexts say "from the deliver-by date on"), and `first offered` on or after `times_from`;
    - no link except the sales calendar link inside the times block, carrying `month=` and `date=` for times_from; no "whenever works best" line; and no "attached";
    - THREAD `auto_sends: 1`;
    - the SLACK line for the existing `Scheduled · goes out ~<t> (3 min after their reply)` message, with a `thread_ts`.
    - In prod, the REPLY-to-SENT gap inside 180-330 s is also reported. It is a watch: Smartlead's detection lag can push it out, and that is not a failure.
- **F16.4** A yes to the work-promising TEST magnet 91 (delivered as a link within 5 days) gets the same auto "on it". Same check as F16.3, on that magnet's seed (stage 1) and canary (stage 2b), plus the Magnet needed entry with `deliver_by` = yes + 5.
- **F16.5** Questions and hook reactions become drafts:
  - `How much does this cost?` gives a draft;
  - `That's not our listing.` (H91, the listing hook) and `Who are you?` (H90, signal none) give drafts that use the hook's Reply notes, with no magnet registered;
  - a yes plus a question gives a draft, with the magnet registered.
  - Check: THREAD and SLACK for each dev reply.
  - Evidence: a draft-card line per reply (kind draft, Send and Edit buttons), and the THREAD magnet status (`needed` or none).
- **F16.6** Links and the tour video follow the rules:
  - a magnet-lane reply may link only the sales calendar and the follow-up asset links its Reply context names;
  - the tour video appears only where the Reply context says so.
  - Check: `python3 -m tools.ingest.test_magnet_reply`
  - Evidence: `all N magnet reply tests passed` (cases 1 and 9), plus the canary reply texts showing no other link.
- **F16.7** Failures fail safe:
  - an unreadable config gives a draft only and logs `magnet_config_failed`;
  - a magnet campaign with no ref gives a draft only and logs `magnet_ref_failed`;
  - with `MAGNET_REPLY=off`, old-sales replies (no ref) are byte-identical to origin/main;
  - with `MAGNET_REPLY=off`, a magnet campaign with no ref is still draft only, and Send on a delivery draft holding `[MAGNET LINK]` is still refused.
  - Check: the F16.6 suite (cases 4, 5, 6, plus the two `off` cases), then LAMBDA gtm-reply-agent.
  - Evidence: the pass lines, and `magnet: on`.
- **F16.8** The shared reply facts and playbooks are unchanged, the Carroll line included.
  - Check: LOOPDIFF `context/reply-agent/`.
  - Evidence: no loop diff. Other sessions' commits, if any, are listed separately.
- **F16.9** The prod reply agent stays healthy.
  - Check: `python3 -m tools.ingest.reply_agent health --env prod`, right after the deploy and again after the canary leg.
  - Evidence: no new `*_failed` kinds compared with the pre-deploy run.
- **F16.10** A referral from a magnet lead keeps the magnet.
  - Check: test_magnet_reply case. X is in a magnet thread (magnet 91 in the fixture) and refers Y. Y's referral enrollment carries X's hook_id, magnet_id and config_version. Y says yes, gets the auto "on it", lands on Magnet needed, and Y's tried_magnets includes 91.
  - Evidence: the pass line.
- **F16.11** An asset token can't auto-send.
  - Check: test_magnet_reply cases:
    - `magnet_context.block` output holds no `[asset` text and holds `<name> (<Link>)`;
    - a model reply containing `[asset 12]` becomes a draft, not an auto-send.
  - Evidence: the pass line.
- **F16.12** Call times follow the Reply context, with no rule in code.
  - Check: `python3 -m tools.ingest.test_magnet_reply` and `python3 -m tools.ingest.cal --selftest` (or the suite that covers cal), with these cases:
    - a Reply context saying "offer call times from the deliver-by date on" gives `times_from` = deliver_by and a first offered start on or after it;
    - a Reply context that names no rule gives today's window;
    - outside a magnet thread, the times block is byte-identical to origin/main for the same calendar fixture;
    - in a magnet thread with times_from, the block's link carries `month=<YYYY-MM>&date=<times_from>` and the block holds no `HOSPITABLE_LINE`;
    - a Cal.com booking that starts before times_from is noted inside the existing booking card, and no new Slack post is made;
    - a missing times_from on a magnet yes gives a draft;
    - a times_from before today gives a draft;
    - `Cal.days(..., not_before=D)` offers nothing before D, and still nothing before now + 20 h;
    - `grep -n -E 'deliver_by.*(days|timedelta)|times_from *= ' tools/ingest/reply_agent.py tools/ingest/cal.py` finds no code that computes times_from.
  - Evidence: the pass lines, an empty grep, PROBE-0 line 5 (the dated link opens on that date), and the live F16.3 and F16.4 lines.
- **F16.13** A magnet yes with a time never books before times_from, and always registers the magnet.
  - Check: test_magnet_reply cases:
    - "Yes please, Thursday at 2 works", with Thursday before times_from: a draft, the magnet registered, no Cal.com booking call;
    - the same with a time after times_from: booked, the magnet registered, a Magnet needed entry;
    - with offer_times false, a magnet-lane reply never carries the tour video.
  - Evidence: the pass line.
- **F16.14** L1 and L2 magnet yeses get "on it".
  - Check: test_magnet_reply cases:
    - an L1 and an L2 magnet yes auto-send "on it", with 0 pointer research calls (fake Exa and Apify) and no INTRO_ASK_NOTE;
    - an old-sales L1 reply (no ref) is unchanged from origin/main.
    - Live: at least one stage-1 seed thread and one stage-2 canary is L1 or L2 (F22).
  - Evidence: the pass line, and that live thread's SENT row.
- **F16.15** A yes the model did not flag as a magnet yes never auto-sends.
  - Check: test_magnet_reply cases:
    - intent yes, auto_send_ok true, magnet_yes false: a draft with the note `yes without magnet_yes: check what they said yes to`;
    - magnet_yes missing: the same;
    - magnet_yes true and a failing registration (fake Attio error): a draft, and `magnet_register_failed` logged.
  - Evidence: the pass line.
- **F16.16** The Slack reply alert has a Hook section and a Magnet section naming, with the sheet names, the hook and magnet the lead got (ruled 2026-10-26).
  - Check:
    - `python3 -m tools.ingest.test_magnet_reply`, with these cases:
      - a lead with hook_id H1 and magnet_id 24 under a config fixture gives a parent card with a `Hook: H1 · Slow listing` section and a `Magnet: 24 · Get your listings leased quicker` section (the ruling's example);
      - the ids come from the lead's stored ids: an enrollment with H90 x 91 and send_vars with H91 x 90 shows H90 and 91 (enrollment first);
      - an old-sales, a podcast, an advice and a content lead (no hook_id or magnet_id) each give blocks byte-identical to origin/main;
      - an unreadable config gives `Hook: H1` and `Magnet: 24` and no failure;
      - `MAGNET_REPLY=off` gives the card as today;
      - the fake Slack counts one parent post per reply thread, as today (F19.5).
    - Live: the first line of SLACK `dev <seed>` for one stage-1 seed per Live magnet, and of SLACK `prod <canary>` for each stage-2b canary.
  - Evidence: the pass line, and per live card the parent line holding both sections with the TEST names the lead got, for example `Hook: H90 · TEST · Direct` and `Magnet: 91 · TEST · Custom after-hours check`, matching ENROLL (prod) or the dev overlay (dev).
- **F16.17** The reply stores read the YAML as text.
  - Check: `python3 -m tools.ingest.test_magnet_reply` and `python3 -m tools.ingest.chase --selftest`, with these cases:
    - `outreach_copy.dumps()` output stored through S3Store (fake S3 client), AwsCliStore (fake `aws`) and the in-memory test store reads back byte-equal through `get_text`;
    - a missing key gives None, and any other error raises;
    - `magnet_context.load` asks for `<prefix>outreach-copy/latest.yaml`.
    - Live: the F16.1 invoke, and `reply_agent health --env prod` with 0 `magnet_config_failed` after the stage-2b canary yeses.
  - Evidence: the pass lines and the live lines.
- **F16.18** A repeat yes never gets a second "on it".
  - Check: test_magnet_reply cases:
    - after a registered yes, `yes thanks!` gives a draft with the note `magnet already needed (deliver by <date>)`; `auto_sends` stays 1; said_yes_at, draft_due and deliver_by are unchanged;
    - a yes after delivery gives a draft that never says "on it" and shows `delivered_at`;
    - a first yes still auto-sends.
    - Live: a second `yes thanks!` on one stage-1 seed thread (dev) and on one stage-2b canary (prod), then THREAD and SLACK.
  - Evidence: the pass line; THREAD with `auto_sends: 1` and the same `yes`, `due` and `by` values as before the second yes; a draft-card line.
- **F16.19** A yes the reply agent missed is registered on replay.
  - Check: test_magnet_reply case: a magnet-campaign yes whose hand-off to the reply agent failed, then `reply_agent replay --lead <E> --apply`, gives a registered magnet with `yes_at` = the original reply time, draft_due and deliver_by counted from that time, a Magnet needed entry, and a draft (never an auto-send). Then `grep -n 'replay' tools/ingest/docs/fast-reply.md`.
  - Evidence: the pass line and the fast-reply.md line.

### F17 · "Magnet needed" list in Attio

- **What:**
  - Every magnet yes adds the person to the Attio people list `Magnet needed` (slug `magnet_needed`).
  - The entry holds: magnet, hook, said_yes_at, draft_due, deliver_by, stage (Needed / Draft in Slack), campaign and slack_thread.
  - The entry comes off when the magnet is delivered, or when the thread is cancelled (opt-out or stop).
  - Code deletes Magnet needed entries only through `magnet_list.remove`.
  - This phase adds only two other delete sites, both fenced:
    - `sales_campaigns canary-clean` (canaries only, F22.9);
    - `reject_drafts.py --unqueue` (archived batches only, F24.3).
  - The three delete sites that already exist are unchanged: dispatch queue removal, the qualify sweep, and the reply-agent unsubscribe path.
- **Rulings:** 2026-10-25: "Every magnet yes goes on a 'Magnet needed' status list in Attio and comes off when the magnet is delivered."

**Acceptance criteria**

- **F17.1** The list exists, with 8 attributes and 2 stage options.
  - Check: ENV, then `python3 -m tools.ingest.magnet_list schema`
  - Evidence: `{'list': 'present', 'created': [] …}`.
- **F17.2** A canary yes adds an entry within a minute.
  - Check: `python3 -m tools.ingest.magnet_list show`
  - Evidence: the canary's row with all 8 values, and `deliver_by` = the yes date + 5 days.
- **F17.3** The stage moves to `Draft in Slack` when the delivery draft lands. This is proven in stage 2b on a second canary, without waiting for its date.
  - Check: `python3 -m tools.ingest.reply_agent magnet-draft --env prod --lead <canary 2> --apply`, then `magnet_list show`.
  - Evidence: that canary's row with stage `Draft in Slack`. The canary kept for its real draft date is a non-blocking watch.
- **F17.4** Delivery or cancel removes the entry.
  - After canary 2's delivery is sent (F18.6, prod part), `magnet_list show` no longer lists the person.
  - An opt-out after a yes does the same (F18.8 suite).
  - Evidence: the show output before and after.
- **F17.5** Deletes are fenced: `remove` with any other slug raises, and `remove` never targets the Booked conversations list.
  - Check: `python3 -m tools.ingest.magnet_list --selftest | tail -1; python3 -m tools.ingest.bookings --selftest | tail -1`, then LOOPDIFF `tools/ingest context/process/workflows`, piped through `grep -n -E '^\+.*(DELETE|delete_entry|_remove_entry\()'`.
  - Evidence: two pass lines, and added delete call sites only in `magnet_list.remove`, `sales_campaigns canary-clean` and `reject_drafts --unqueue`.

### F18 · Chase magnet track

- **What:**
  - **Pausing nudges.** While a magnet is owed, the chase sends no nudges. The Attio chase status reads "Waiting on Luka".
  - **The draft.** On `draft_due`, the weekday chase drafts the delivery email in the lead's existing Slack thread, with the placeholder `[MAGNET LINK]`. `draft_due` is the last workday on or before yes + 3 days, and never earlier than the next workday after the yes. The magnet dates ride inside the draft card's text, never as a separate line (2026-10-26).
  - **An older open draft never blocks it.** Another draft may still be open in the thread on `draft_due`, for example a yes-plus-question draft Luka never sent. The delivery draft supersedes it under the existing one-open-draft rule. Its prompt carries the unanswered question, so the delivery email answers it.
  - **Send is refused** while the placeholder is left. This check applies to this draft type only, and stays on with `MAGNET_REPLY=off`.
    - **It is its own check, `delivery_refusal` (frozen).** It is called in `_handle_action` and in every other send path, and sits outside `send_refusal`. The 07:00 UTC morning digest leaves out every draft `send_refusal` refuses, and Luka finds old-thread drafts mainly through that digest. Kept separate, the delivery draft stays listed there while it still holds the placeholder (F18.12).
    - Hard rollback note: the old code's `send_refusal` already refuses a `superseded` draft, which is what F21.9 step 1 relies on.
  - **Delivery.** Luka taps Edit, pastes the link, then taps Send. That counts as delivered and re-anchors the chase. The 2/5/10/20-day nudges count from the delivery.
  - **Deadline:** `deliver_by` = yes + 5 calendar days.
  - **Reconcile before re-open (frozen).** `_magnet_step` first squares the magnet with what actually went out:
    - delivery draft `sent` while the magnet is `drafted` → delivered (`delivered_at` = the draft's `sent_at`, via `send`), and the list entry is removed. This catches a Send that succeeded but whose thread re-read failed;
    - delivery draft superseded `ANSWERED_IN_SMARTLEAD` (an uncertain Send that landed, then a second click) → delivered via `manual`, and the entry is removed;
    - only `REPLACED_BY_REPLY` re-opens the magnet to `needed`.
  - **Edge cases:**
    - their reply supersedes the draft (`REPLACED_BY_REPLY`); the magnet goes back to needed, and the next run redrafts it;
    - an opt-out cancels;
    - a booking keeps the magnet step.
  - **Dry runs on any date.** A dry `reply_agent chase --env <env> --as-of D` runs locally in both envs, as it does on origin/main today. `--as-of` together with `--apply` is refused in prod.
- **Rulings:**
  - 2026-10-25: "A magnet is delivered within 5 days at most. The chase gets a magnet track: on day 3 it drafts the delivery email in the lead's Slack thread… normal nudges then follow from the delivery."
  - 2026-10-25 (later, so it wins over "link or attachment"): "A delivered magnet is a link (Google Doc, Drive, Loom), not a file attachment. The day-3 delivery draft carries a placeholder (e.g. [ADD LINK]); the Slack Send button refuses while a placeholder is left (a check on this draft type only)."
  - 2026-10-26: "No extra Slack lines, not even in-thread: magnet dates ride inside existing messages (the scheduled-send notice and the day-3 draft card)."
  - Chase system (2026-10-09): 4 touches at 2/5/10/20 days, drafts only.

**Acceptance criteria**

- **F18.1** The date table is right: Mon to Fri, plus Thanksgiving.
  - Check: `python3 -m tools.ingest.chase --selftest | tail -1; python3 -m tools.ingest.lead_lists --selftest | tail -1`
  - Evidence: pass lines. The selftest prints the date table.
- **F18.2** No nudges while the magnet is open.
  - Check: right after a canary yes, `python3 -m tools.ingest.reply_agent chase --env prod --as-of <yes + 1 workday>` (dry, local).
  - Evidence: the canary's line shows `Waiting on the magnet` and no touch due.
- **F18.3** The draft lands in the thread on the due date.
  - Check:
    - dev: `python3 -m tools.ingest.reply_agent chase --env dev --apply --as-of <draft_due>`;
    - prod: canary 2, via `reply_agent magnet-draft --env prod --lead <canary 2> --apply` in stage 2b. The kept canary on its real `draft_due` (after the 13:00 UTC weekday run) is a non-blocking watch.
  - Evidence: `magnet: drafted <draft_id>`; the SLACK line of the draft card, containing `[MAGNET LINK]`, with Send and Edit buttons; and THREAD `status drafted`.
- **F18.4** Send is refused while the placeholder is left.
  - Check: `aws lambda invoke --function-name gtm-reply-agent-dev --cli-binary-format raw-in-base64-out --payload '{"kind":"slack_action","payload":{"action":"send","draft_id":"<id>","user_name":"dev-e2e"}}' /dev/stdout`, and the same on `gtm-reply-agent` for canary 2.
  - Evidence: `"status": "magnet_link_missing"`; HISTORY with no new SENT row; and the SLACK line of the in-thread warning telling Luka to add the link, with no attachment wording.
- **F18.5** The placeholder check applies to delivery drafts only: a normal draft containing `[` sends normally.
  - Check: `python3 -m tools.ingest.test_magnet_reply`
  - Evidence: the pass line.
- **F18.6** Edit plus Send delivers and re-anchors the chase.
  - Replace the slot with `https://naironai.com/demo`, then Send. In dev this is a view_submission invoke; in prod it is the same for canary 2.
  - Evidence:
    - `sent`;
    - the test inbox gets it in the same thread;
    - THREAD prints `via send` and `answer==delivered: True`;
    - the Magnet needed entry is gone (prod canary 2, F17.4).
- **F18.7** Nudges count from delivery.
  - Check: `python3 -m tools.ingest.reply_agent chase --env dev --as-of <delivery + 2 workdays>`
  - Evidence: `touch 1 due …`, dated delivery + 2 workdays.
- **F18.8** The edge cases hold:
  - a draft superseded by their reply goes back to needed and is redrafted;
  - an opt-out cancels and removes the entry;
  - a booking keeps the step;
  - a dry run writes nothing;
  - `--as-of` with `--apply` is refused in prod (exit 2), while a dry `--as-of` runs in prod.
  - Check: `python3 -m tools.ingest.test_magnet_reply | tail -1`
  - Evidence: the pass line.
- **F18.9** The code changes leave existing threads' chase plans unchanged.
  - Check: back to back, in a temp worktree of `<base sha>` and in `../gtm-hub-live`, run `python3 -m tools.ingest.reply_agent chase --env prod --as-of <T>` (dry), then diff the two outputs. The BASE-0 baseline file stays as a record.
  - Evidence: an empty diff, or only the canary lines.
- **F18.10** An open draft never blocks the delivery draft.
  - Check: test_magnet_reply case. A thread with an open yes-plus-question draft reaches `draft_due`. The delivery draft lands, the old draft is superseded, and the delivery prompt holds their question.
  - Evidence: the pass line.
- **F18.11** The magnet state follows what actually went out.
  - Check: test_magnet_reply cases:
    - a delivery draft with status `sent` while the magnet reads `drafted` (thread re-read failed after Send) is marked delivered on the next run, with `delivered_at` = `sent_at`, via `send`, and the list entry removed;
    - a delivery draft superseded `ANSWERED_IN_SMARTLEAD` is marked delivered via `manual`, never re-drafted, and nudges resume from it;
    - a draft superseded `REPLACED_BY_REPLY` re-opens to needed.
  - Evidence: the pass line.
- **F18.12** The delivery draft stays in the morning digest.
  - Check: test_magnet_reply cases: `digest_items` lists an open delivery draft that still holds `[MAGNET LINK]`, while its Send is refused by `delivery_refusal`; `send_refusal` alone never refuses it. Then, in stage 2b after canary 2's `magnet-draft`, a dry `python3 -m tools.ingest.reply_agent digest --env prod`.
  - Evidence: the pass line, and the dry digest listing canary 2's delivery draft.

### F19 · No new Slack messages

- **What:**
  - No new channels, DMs, digests, alerts, overdue pings, top-level posts, or extra in-thread lines (2026-10-26).
  - Everything magnet-related happens inside the lead's existing reply thread, using the message kinds that thread already gets:
    - the draft card with Send and Edit;
    - the scheduled auto-send notice;
    - the in-thread warning when Send is refused.
  - The magnet dates ride inside the scheduled-send notice and the day-3 draft card.
  - The one change to an existing message is the parent card's Hook and Magnet sections (F16.16, ruled 2026-10-26).
  - A round's approval package goes back where Luka launched the round (the Claude Code chat or Grok), as today.
  - A read-only reader proves this from real Slack: `python3 -m tools.ingest.reply_agent thread --env dev|prod --lead E [--top-level-since <ms>]`.
    - It reads the card ts from the S3 thread state and calls `conversations.replies` with the bot token.
    - `--top-level-since` lists the bot's top-level posts in the alerts channel (`conversations.history`), each as `ts · kind · lead`. The kind and lead come from the `kind=slack_post` log line, or from matching the card ts to the S3 thread state.
    - If the bot lacks the history scopes, every `slack.post` logs `kind=slack_post` with its kind, channel and thread_ts instead, and the reader filters CloudWatch.
- **Rulings:** 2026-10-25: "No new Slack messages; the existing lead reply threads with Send/Edit are enough." 2026-10-26: "No extra Slack lines, not even in-thread". 2026-10-26: the parent card's Hook and Magnet sections.

**Acceptance criteria**

- **F19.1** No new top-level Slack post call sites, and no new channel or DM ids.
  - Check: LOOPDIFF `tools/ingest context/process/workflows`, piped through `grep -n -E '^\+.*(chat\.postMessage|conversations\.open|SLACK_[A-Z_]*CHANNEL|self\.slack\.post\(|_post_in_thread\()'`.
  - Evidence: no output, or only lines that pass an existing lead thread's `thread_ts`. Each such line is quoted and read.
- **F19.2** Every Slack message the canaries produced sits inside their lead threads, and the magnet flows made no top-level post.
  - Prod keeps posting top-level for other reasons during the test window: the 07:00 UTC digest, chase check alerts, and parent cards for real podcast, advice and content leads (stage 2a dispatches more of them). Those are listed and never counted.
  - Check: SLACK `prod <E>` for each stage-2 canary, then `python3 -m tools.ingest.reply_agent thread --env prod --top-level-since <test start ms>`.
  - Evidence: every canary message line apart from its parent card has a `thread_ts`; among the top-level lines there is no post of a magnet kind and none for a canary other than its one parent card. The other lines are printed with their kind and lead, labelled "not ours, not counted".
- **F19.3** No extra in-thread lines (answered 2026-10-26). There is no "Magnet needed: … deliver by …" line, no "Magnet delivered by …" line, and no 🧲 parent line. Covered by F19.5.
- **F19.4** The reader works.
  - Check: `python3 -m tools.ingest.reply_agent thread --env dev --lead <a stage-1 e2e email>`
  - Evidence: one line per message, with ts, thread_ts, kind and buttons.
- **F19.5** The magnet flows post nothing new.
  - Check: test_magnet_reply case, with a fake Slack that counts posts across yes, repeat yes, yes-plus-question, a replayed missed yes, delivery draft, refused Send and delivered.
  - Evidence: 0 top-level posts beyond today's parent card; in-thread posts only of the 3 existing kinds; no `🧲` text.

### F20 · Other lanes unchanged

- **What:**
  - Podcast, advice (mentorship), content and LinkedIn (including the LinkedIn sales rows) keep today's copy, code paths, payloads and prompts.
  - They also keep today's dispatch: one approval, one dispatch per batch (2026-10-26), with no new wait. A sales read-back mismatch pauses only that one sales lead; the other lanes never wait on it (F15.11).
  - The content lane stays a template with no approval.
  - The 721 paused old-sales leads stay paused.
  - The 11 people mid-sequence at firms where a colleague replied keep running.
- **Rulings:**
  - 2026-10-25: "Sales only for now: podcast, advice and content keep today's live copy"; "Content lane… stays a template with no per-person approval".
  - 2026-10-25: "LinkedIn sales rows are unchanged."
  - 2026-10-25: "Today's 11 people mid-sequence at firms where a colleague replied are left running".
  - 2026-10-26: "all dispatch is done by approving. same as it is now".
  - 2026-10-25 phases: "podcast/advice/content/LinkedIn unchanged" (the scope).

**Acceptance criteria**

- **F20.1** Payloads and renders for non-sales picks are byte-identical.
  - Check: `python3 -m tools.ingest.test_review; python3 -m tools.ingest.test_sales_chain; python3 -m tools.ingest.test_sales_dispatch`
  - Evidence: pass lines. The suites include "a podcast pick in the same routing is byte-identical to today" (chain check 9).
- **F20.2** The hooks pipeline is unchanged by the loop, apart from the listing window lines.
  - Check: LOOPDIFF `.cursor/agents/batch-hook-writer.md .cursor/agents/batch-hook-judge.md .cursor/agents/batch-identify.md`, then LOOPDIFF `.cursor/agents/batch-listings.md`.
  - Evidence: no loop diff on the first three. On batch-listings.md, only the window lines changed (F9.5), quoted. The second lists may show other sessions' commits (for example the 10-24 token-trim commits 91dcb820 and 2d451479), labelled "other sessions, not ours".
- **F20.3** The LinkedIn engine is green and untouched by the loop.
  - Check: `cd tools/linkedin && npx vitest run`, and LOOPDIFF `tools/linkedin/convex`.
  - Evidence: 0 failed, and no loop diff. The 10-23 fixes commit (F1.9) sits below `<base sha>`, so it never shows.
- **F20.4** In stages 2 and 3, non-sales picks dispatch normally, in the same dispatch as the sales emails, after Luka's approval.
  - Check: the dispatch report per lane, and HISTORY for one podcast lead.
  - Evidence: non-sales pushes equal their allocated counts, and a SENT row with today's podcast copy.
- **F20.5** The old sales leads stay paused: the in-sequence lead count for the 5 legacy campaigns is 0, as in `2026-10-25-pause-old-sales.json`.
  - Check: `sales_campaigns inspect --env prod --legacy` (lead status counts).
  - Evidence: the counts.

### F21 · Deploy and kill switches

- **What:**
  - The loop may deploy both Lambdas (gtm-ingest and gtm-reply-agent ship from one zip) from a clean main commit after dev passes, with rollback zips saved first (2026-10-26).
  - Prod deploys only through `tools/ingest/deploy/deploy-clean.sh <pushed sha> prod|dev`. It works from a fresh worktree of the commit, never the shared checkout.
  - **Guards:**
    - For prod, it runs `git fetch` and requires `git merge-base --is-ancestor <sha> origin/main`. A sha that sits only on a worker or `sales-magnet` branch is refused. Dev accepts any sha on a remote branch.
    - For prod, it reads `GTM_COMMIT` of BOTH `gtm-ingest-dev` and `gtm-reply-agent-dev`. It refuses unless each equals `<sha>`, or `git diff --quiet <dev sha> <sha> -- tools/ingest tools/observe.py tools/finder context/reply-agent` holds for each (only non-shipped paths differ). The refusal reads `REFUSED: <sha> has not run in dev (<fn> runs <dev sha>; shipped paths differ)`. This enforces "after dev passes".
    - The one exception is `--rollback`. It accepts only `<prod-0 sha>` (F1.10), read with `git show origin/main:loops/sales-hook-magnet/evidence/BASE-0/prod-0-sha.txt`: the exact tree prod ran before the loop.
    - It refuses a tree without `call_prep.py` or without the `CALL_PREP` env, except for `--rollback`.
  - It prints what it is NOT shipping and the dev-sha lines, runs an import smoke from the zip, saves both current prod zips first (to `$HOME/gtm-hub-rollback/<UTC stamp>/` and `s3://<bucket>/rollback/<UTC stamp>/`), and stamps `GTM_COMMIT`.
  - **Both functions are checked after every deploy.** deploy.sh updates gtm-reply-agent, then gtm-ingest, in separate calls, so a failure in between splits them. After deploying, deploy-clean.sh asserts that both functions report `GTM_COMMIT=<sha>` and a `CodeSha256` equal to the built zip's (`openssl dgst -sha256 -binary <zip> | base64`). Otherwise it exits non-zero and prints the re-run command and the rollback command.
  - **Each deploy builds its own private zip (frozen).** Today deploy.sh zips into the fixed `/tmp/gtm-ingest.zip` with `zip -qr`, which adds to an existing archive, and deletes it only on success. So a failed deploy leaves a stale archive the next deploy builds on, and another session's deploy can write the same path between the loop's build and upload.
    - deploy.sh builds into `$(mktemp -d)/gtm-ingest.zip`, removes that path first, adds it to the EXIT trap, and exports it as `GTM_ZIP`. deploy-clean.sh hashes that file for the CodeSha256 check.
    - Under `--rollback`, prod-0's own deploy.sh still uses `/tmp/gtm-ingest.zip`, so deploy-clean.sh removes that path before it runs the old script (F21.13).
  - **A rollback is stamped and keeps the magnet path off (frozen).** prod-0's deploy scripts know nothing of `GTM_COMMIT` or `MAGNET_REPLY`, replace the whole environment, and its deploy-dev.sh hard-codes `REPLY_AUTOSEND=on`. So under `--rollback`, after the old script returns, deploy-clean.sh merges `GTM_COMMIT=<prod-0 sha>`, `MAGNET_REPLY=off` and the caller's `REPLY_AUTOSEND` into each function's live environment (get-function-configuration, a merge, one update-function-configuration; values never printed). Then it runs its post-check. The next forward deploy reads `MAGNET_REPLY=off` as the live value and keeps it off until `--switch-on` (F21.10). The digest's drift line accepts `<prod-0 sha>` after a rollback (F26.1).
  - **deploy.sh runs only under deploy-clean.sh.** It refuses unless `GTM_COMMIT` is set, equals `git -C $ROOT rev-parse HEAD`, and `git status --porcelain` is empty on the shipped paths (`tools/ingest`, `tools/observe.py`, `tools/finder`, `context/reply-agent`). `--unsafe-tree` is the one loud escape, and it prints a banner. `tools/ingest/CLAUDE.md` (its Deploy and Rollback lines) points at deploy-clean.sh.
  - **The switches survive deploys.** deploy.sh replaces the whole Lambda environment on every deploy, and each switch defaults to on.
    - Before deploying, deploy-clean.sh reads the live function's `MAGNET_REPLY` and `REPLY_AUTOSEND`. It keeps them unless the caller sets them explicitly, and prints `MAGNET_REPLY kept off (live value)` or the equivalent.
    - Turning a switch from off to on needs `--switch-on`.
  - The reply role gets read access to `<prefix>outreach-copy/*`.
  - **The first clean deploy also ships the origin/main code prod has never run** (F1.2c). Before the prod deploy, that code gets its own dev smoke (F21.8).
  - **Rollback.**
    - `MAGNET_REPLY=off` is the soft rollback. It keeps the placeholder refusal and the magnet-campaign draft-only rule (F16.7).
    - A hard rollback first makes open magnet threads safe, then deploys `<prod-0 sha>` (F21.9).
- **Rulings:**
  - 2026-10-25 leash: "deploy to dev; … deploy the prod reply Lambda from a clean worktree after dev e2e passes; merge to main and push after each verified item."
  - 2026-10-26: "The loop may deploy both Lambdas (gtm-ingest and gtm-reply-agent ship from one zip) from a clean main commit after dev passes, with rollback zips saved first."
  - deploy-from-clean-worktree (2026-10-19).
  - 2026-10-26: the live code is committed first.

**Acceptance criteria**

- **F21.1** The deploy scripts are valid and the S3 grant is in place.
  - Check: `bash -n tools/ingest/deploy/deploy.sh && bash -n tools/ingest/deploy/deploy-dev.sh && bash -n tools/ingest/deploy/deploy-clean.sh && echo syntax-ok && grep -c 'outreach-copy' tools/ingest/deploy/deploy.sh`
  - Evidence: `syntax-ok` and a count of at least 2.
- **F21.2** A dry deploy makes no AWS write: `./tools/ingest/deploy/deploy-clean.sh <sha> dev --dry` prints the NOT SHIPPING list, the switch values it would keep, and the planned steps.
  - Evidence: that output.
- **F21.3** The prod deploy is the pushed commit on both functions, with call-prep kept.
  - Check: LAMBDA gtm-reply-agent and LAMBDA gtm-ingest after the deploy.
  - Evidence:
    - today's LastModified on both;
    - `commit` equal on both, equal to a sha on origin/main, and equal to both dev functions' commit (or a sha with the same shipped tree);
    - `sha` equal on both, and equal to the built zip's hash;
    - `magnet: on`;
    - `call_prep: on`;
    - `unzip -l <saved new zip> | grep -c call_prep.py` of at least 1.
- **F21.4** The rollback copies exist: `ls $HOME/gtm-hub-rollback/*/` and `aws s3 ls s3://<bucket>/rollback/ --recursive`.
  - Evidence: two zips per deploy, with time stamps before that deploy. None is in git.
- **F21.5** Everything is green, with no new failures since BASE-0.
  - **Pin.**
    - At BASE-0, every suite that already fails on `<base sha>` is pinned in `tools/test_known_failures.json`.
    - Each entry is (suite module, exact FAIL label as printed). Today that is `tools.planner.test_channels` with 'the row names are the approved copy sections, one to one', plus the 4 LinkedIn-count FAIL labels in `tools.ingest.test_copy_doc`, each by name.
    - The pin is made in full mode (vitest and finder included), the same mode F21.5 gates on.
    - It is a test-only commit and changes no LinkedIn engine code or planner row.
  - **test_all:**
    - parses every FAIL line each suite prints, and runs test_channels directly;
    - prints each pinned label as KNOWN;
    - fails on any label outside the pin (a new failure inside a pinned module counts as new);
    - fails on any pinned label that no longer prints while the pin is not updated (`pin stale`).
  - Check: `python3 -m tools.test_all && python3 -m tools.ingest.test_sales_chain`
  - Evidence: `ALL GREEN: <N> passed, 0 new failed, <k> known (BASE-0 pin) across <S> suites (report …)` and `sales chain: 9 checks passed`.
- **F21.6** The kill switches are written down. `tools/ingest/docs/fast-reply.md` has a `## Lead magnets (2026-10-26)` section that names `MAGNET_REPLY=off`, what it keeps on, that later deploys keep a switch's live value, and the hard-rollback order (F21.9).
  - Check: `grep -c '^## Lead magnets' tools/ingest/docs/fast-reply.md`
  - Evidence: `1`.
- **F21.7** A prod deploy refuses unmerged code and code that has not run in dev on both functions.
  - Check:
    - `./tools/ingest/deploy/deploy-clean.sh <a sm/W* sha not on origin/main> prod --dry; echo exit=$?`;
    - `./tools/ingest/deploy/deploy-clean.sh <an origin/main sha whose shipped tree differs from dev's GTM_COMMIT> prod --dry; echo exit=$?`;
    - `./tools/ingest/deploy/deploy-clean.sh <dev's GTM_COMMIT> prod --dry`.
  - Evidence: the first gives a refusal naming `not on origin/main`; the second gives `has not run in dev`; both exit non-zero with no AWS write; the third prints `gtm-ingest-dev runs <sha>: ok` and `gtm-reply-agent-dev runs <sha>: ok`.
- **F21.8** The code prod has never run is smoke-tested in dev first, on both dev functions.
  - Check: after `deploy-clean.sh <C> dev`:
    - LAMBDA gtm-ingest-dev and LAMBDA gtm-reply-agent-dev both show `commit` = C;
    - replay one recorded Smartlead webhook fixture to gtm-ingest-dev, expecting HTTP 200 and the event in the dev log;
    - from the built zip root, import `ingest.qualify`, `ingest.size_rule` and `observe`, call the size-band function on 5, 40 and 300 staff, and call `observe.report` in no-op mode.
  - Evidence: the two commit lines, the 200 line, the 3 bands (5 out, 40 and 300 in), the no-op line, and the F1.2c list next to it.
- **F21.9** A hard rollback restores the pre-loop tree, and can't send a placeholder or the old sales playbook.
  - **The order** (written in fast-reply.md):
    1. `python3 -m tools.ingest.reply_agent magnet-check --env prod --supersede-delivery-drafts --apply`. It marks every open delivery draft `superseded`, which the old code's `send_refusal` already refuses.
    2. `REPLY_AUTOSEND=off ./tools/ingest/deploy/deploy-clean.sh <prod-0 sha> prod --rollback`: the exact pre-loop code (F1.10), with every reply as a draft. deploy-clean merges `GTM_COMMIT`, `MAGNET_REPLY=off` and `REPLY_AUTOSEND=off` into the env (F21.13). Later deploys keep both switches off (F21.10).
    3. Only if the deploy path itself is broken: pause the 4 magnet campaigns, then run `aws lambda update-function-code --zip-file fileb://<saved zip>` per Lambda, and confirm each `CodeSha256` equals its saved zip.
  - Check: in dev, register a delivery draft, run step 1 against dev, run step 2 against dev (`REPLY_AUTOSEND=off … <prod-0 sha> dev --rollback`), then a send invoke; then diff the rolled-back zip's shipped paths against the F1.2a tree; then restore dev with `deploy-clean.sh <C> dev --switch-on`.
  - Evidence: the supersede line `superseded <n> delivery drafts`; LAMBDA gtm-reply-agent-dev with `autosend: off`, `magnet: off` and `commit` = `<prod-0 sha>`; deploy-clean's post-check passing; `"status"` showing the existing `superseded` refusal; packaging-only diff lines; and LAMBDA dev back on C with `magnet: on`.
- **F21.10** A switch that is off stays off through later deploys.
  - Check:
    - in dev, `MAGNET_REPLY=off ./tools/ingest/deploy/deploy-clean.sh <sha> dev`, then `./tools/ingest/deploy/deploy-clean.sh <sha> dev --dry` with no switch set;
    - then the same without `--switch-on`, but with `MAGNET_REPLY=on`.
  - Evidence: `MAGNET_REPLY off (kept: live value)`; then a refusal `MAGNET_REPLY is off live: pass --switch-on to turn it on`; then LAMBDA gtm-reply-agent-dev showing `magnet: off`. Restore it with `--switch-on`.
- **F21.11** deploy.sh can't ship a shared checkout by accident.
  - Check: `bash tools/ingest/deploy/test_deploy_guard.sh`, run with a fake `aws` first on PATH that records every call, with these cases:
    - `GTM_COMMIT` unset: `REFUSED: deploy.sh runs only from deploy-clean.sh …`, non-zero, 0 aws calls;
    - `GTM_COMMIT` ≠ HEAD: refused, 0 aws calls;
    - a dirty shipped path: refused, 0 aws calls;
    - `--unsafe-tree`: runs, with the banner.
    - Then `grep -n 'deploy' tools/ingest/CLAUDE.md`.
  - Evidence: `deploy guard: all checks passed`, and the CLAUDE.md Deploy and Rollback lines naming deploy-clean.sh.
- **F21.12** A half-done deploy is caught.
  - Check: `bash tools/ingest/deploy/test_deploy_clean.sh`, with a fake `aws`, with these cases:
    - the gtm-ingest update fails after gtm-reply-agent's succeeded: non-zero, printing the re-run and rollback commands;
    - a CodeSha256 that differs from the built zip: non-zero;
    - the prod gate with gtm-ingest-dev on another shipped tree than gtm-reply-agent-dev: refused;
    - `--rollback` with any sha other than `<prod-0 sha>`: refused;
    - the switch keep (F21.10) on a fake live env.
  - Evidence: `deploy-clean: all checks passed`.
- **F21.13** Each deploy ships only its own tree, and a rollback is stamped and keeps the magnet path off.
  - Check: `bash tools/ingest/deploy/test_deploy_clean.sh`, with a fake `aws`, with these cases:
    - a stale `/tmp/gtm-ingest.zip` holding an extra file never reaches the uploaded zip, and the hashed zip is the private `GTM_ZIP`;
    - a failed deploy leaves no zip behind (the EXIT trap);
    - `--rollback` on a fake old tree whose scripts set no `GTM_COMMIT` and hard-code `REPLY_AUTOSEND=on`: afterwards each function's env holds `GTM_COMMIT=<prod-0 sha>`, `MAGNET_REPLY=off` and the caller's `REPLY_AUTOSEND`; no env value is printed; the post-check passes;
    - the next forward deploy keeps `MAGNET_REPLY` off unless `--switch-on` is given;
    - the drift check accepts `<prod-0 sha>` after a rollback.
    - Live: the F21.9 dev rehearsal lines.
  - Evidence: `deploy-clean: all checks passed`, and the F21.9 dev lines.

### F22 · Test aids: canaries, the free seed check, test-day P, the pair exerciser

- **What:**
  - **Canaries.** Permanent test people in prod Attio under the company `Nairon E2E Canary`, at our own inboxes (`E2E_ADDRESS_RE`). They prove the prod send and reply legs, and are removed from lists after each test.
  - **One canary helper.** `tools/ingest/canary.py` `is_canary(email, company_name)` is True only when `is_e2e(email)` holds AND the company is `Nairon E2E Canary`. preflight, the pick pool and fill, canary-clean, `daily_review` and `batch_log` all call it.
  - **Canary record contract (frozen; every value is a legal Attio option that passes qualify and the sendable check):**
    - The company:
      - domain `e2e-canary.naironai.com`;
      - niche `Property Management`;
      - employee_range `11-50`. This is a vendor range that `size_band` accepts; `11-250` is a planner band, not an Attio option;
      - icp_status `In ICP`.
    - Each person:
      - a single-word first name and a last name;
      - a job title that fits the level (L4 CEO, L3 Head of Leasing, L2 Leasing Manager, L1 Leasing Agent);
      - persona from Attio's options (L4 `C-suite`, L3 `Head of leasing`, L2 `Leasing manager`, L1 `Leasing agent`);
      - target_level L4/L3/L2/L1;
      - a distinct slice;
      - email_verification `Verified`;
      - an email matching `E2E_ADDRESS_RE`.
    - A new person per stage (`+e2e-s1-…`, `+e2e-s2-…`, `+e2e-s3-…`). Smartlead refuses a lead it already holds (`ignore_duplicate_leads_in_other_campaign: False`), and the 90-day rule blocks re-use, so canaries are never reused across stages.
    - At least one stage-2 canary is L1 or L2 (F16.14).
  - **Canary labels.** Batch `e2e-s<k>-canary`; review report label `e2e-s<k>-canary-review`; dispatch label `e2e-s<k>-canary-dispatch`. READBACK `e2e-s<k>-canary` and `report.newest` find them (F23.7). Labels starting `e2e-` have no candidates file, so they never count as open rounds.
  - **Canary dispatch command.** `python3 -m tools.ingest.sales_campaigns canary --stage s2 --magnet <id> --level <L> [--apply]`. It never uses a hand-written routing.
    - **After-approval guard (frozen).** It runs only when an applied dispatch report of a non-`e2e-` batch exists that started after the 4 campaigns' `created_at` and holds at least one `per_lead` send into a magnet campaign, the same proof activate needs (F14.4). So the campaigns stay empty until Luka approves a round's dispatch (2026-10-26), and October's old reports can't satisfy it.
    - **Donors (frozen).** The canary's email 1 is a donor's verified row: from the stage batch's own verified file first, then the newest exerciser verified file (`e2e-s1-x`). It takes the same pair, and the same level where one exists. With no donor for that pair, the command refuses.
    - In order, it:
    1. creates the canary person (create-only);
    2. renders the donor row for the canary through the review render path, with `_batch` set to the canary label `e2e-s2-canary`;
    3. writes the review report under the label `e2e-s2-canary-review`, listing the canary as rendered, then sets hook_status approved;
    4. enqueues the canary on the Campaign queue and writes a routing with `people=[<rid>]`;
    5. runs the dry dispatch with `--batch e2e-s2-canary`, and refuses unless it shows exactly `PER-LEAD 1 would push`, 0 other pushes, and an address that matches `E2E_ADDRESS_RE`;
    6. then runs `dispatch execute --batch e2e-s2-canary --label e2e-s2-canary-dispatch --apply`. Its push is read back at once like every per-lead push (F15.11).
    - Stage 2a pushes one canary into each level whose campaign got no real lead, so all 4 campaigns can start (F14.4), plus one per Live magnet not yet covered, with at least one at L1 or L2.
  - **Preflight exemption, narrow.** A canary (`canary.is_canary`) skips only the account-level rules: slice_active, slice_collision, batch_account_cap, account_cap (Email 4) and account_state (reply window, Cooling). Every person-level rule stays: already_enrolled, in_campaign and the 90-day rule.
  - **Never picked.** pick.py's pool and fill drop the canary company and every `is_e2e` email.
  - **Never counted.** `daily_review.attio_conversations` and `attio_enrolled`, and batch_log's Daily "New conversations" and people-contacted counts, skip canaries. A canary yes is never a north-star conversation.
  - **Canary cleanup.** `python3 -m tools.ingest.sales_campaigns canary-clean [--apply]` is dry by default and prints each entry before it deletes.
    - It deletes list entries only when `canary.is_canary` holds.
    - The lists covered: Magnet needed, replied_leads, interested_leads, Booked conversations and the Campaign queue.
  - **Canary guards.** Their reply-sheet rows go to the `Dev tests` tab, and call-prep skips them.
  - **Dev seeds are never Attio people (stage-1 isolation).** The Smartlead webhook is account-wide, so prod gtm-ingest also sees dev campaign events. A dev send to a canary's own address would reach the prod reply agent (old code in stage 1) and be handled twice.
    - `render-test` refuses any `--to` that belongs to an Attio person (one Attio lookup by email, canaries included): `REFUSED: <address> is an Attio person (<rid>): use a +e2e-d1-… seed`.
    - Stage-1 seeds are always `+e2e-d1-…` (and `+e2e-d3-…` for the stage-3 exerciser), never a canary's `+e2e-s<k>-…` email.
    - The dev reply overlay (`fixtures/dev_reply_leads.json`, `dev_fixtures`) maps each seed to the canary's send_vars, so the dev reply agent resolves the pair.
  - **Free seed check only.** Inbox placement is checked by sending to our own seed inboxes and reading them through InboxKit, never with a paid placement test.
  - **Test-day P.** The loop may set a small day total (P) on the planner sheet, for test days only. P lives on the month tab (`'Oct 2026'`, row 2, P and E per day), which `sheet.read_demand` reads; the `Daily` tab is batch_log's dashboard, has no P and is rebuilt on every sync. The loop reads P with P-CELLS, writes the cell P-CELLS names as crm@, and restores every changed cell after the last test round. Luka sets the real totals in phase 2 (D17). The account count of a test round is `pick.py --accounts`, never P (F6.9).
  - **Pair exerciser.** About 10 real accounts can't promise a firm that fits the hiring hook (a fresh leasing post) or the listing hook (a listing up 30-69 days). `python3 -m tools.ingest.sales_campaigns exercise-plan --stage s1|s3 [--apply]` closes that gap for the Live pairs of that stage (stage 1: H90x90, H90x91, H91x90, H91x91; before stage 3, under the swapped config: H93x90, H93x91, H92x90 and H92x91):
    - it creates one canary person per Live pair;
    - it writes a synthetic final plan, a routing and a facts fixture under the label `e2e-s1-x` (or `e2e-s3-x`). The facts use listing days in the middle of H91's range, and a 3-day-old hiring post whose title comes from H92's `title_has`;
    - it passes `--batch e2e-s1-x` (or `e2e-s3-x`) to `email1 prepare` (F11.10);
    - each synthetic pick carries `pin_pair: '<hook>x<magnet>'`. `email1 prepare` honours it only when the label starts `e2e-` AND `canary.is_canary` holds, and only after checking that the pin is among the person's `pairs.fit` options (otherwise `email1:no_pair_fits`). Without the pin, the even split at one company can leave a pair with no row;
    - that plan then runs through the real `email1 prepare`, the writer and verifier agents, `review render --apply` (canary people only), a render-test to a `+e2e-d…` seed, and a reply from that seed.
- **Rulings:**
  - 2026-10-26: "The e2e tests may create permanent test people in prod Attio under the company 'Nairon E2E Canary', using our own inboxes, and remove them from lists after each test."
  - 2026-10-26: "The loop may set a small day total (P) on the planner sheet just for the test days, and Luka sets the real totals for go-live. Inbox placement uses the free seed check only."
  - 2026-10-26: "The loop may activate the 4 new prod sales campaigns itself; they stay empty until Luka approves a round's dispatch."
  - 2026-10-25 go-live gate: "every Live pair run through successfully".
  - ICP size 11-250 only (2026-10-23).

**Acceptance criteria**

- **F22.1** Canaries are fenced and complete, and they pass the real gates.
  - Check:
    - an Attio query of people under the canary company;
    - `python3 -m tools.ingest.sales_campaigns render-test --fixture tools/ingest/fixtures/sales_render.json --to someone@example.com --campaign render-check --apply`;
    - `python3 -m tools.ingest.test_preflight`, with two cases: a 6-canary set at one company through preflight gives 0 holds; and the real `qualify_coded` on the frozen canary company and person records gives 0 fails and `sendable`.
  - Evidence: the list of canary emails, each matching `E2E_ADDRESS_RE` with a per-stage tag and every contract attribute set at its frozen value; the refusal line; the pass line.
- **F22.2** Canary replies go to `Dev tests` and skip call-prep.
  - Check: the reply sheet's Dev tests tab, and `aws logs filter-log-events --log-group-name /aws/lambda/gtm-reply-agent --filter-pattern '"call_prep skipped:e2e"' --start-time <ms>`
  - Evidence: the rows, and one log line per canary reply.
- **F22.3** Canaries are cleaned off lists after each test.
  - Check: `python3 -m tools.ingest.sales_campaigns canary-clean` (dry), then `--apply`, then `python3 -m tools.ingest.magnet_list show`, then the dry canary-clean again.
  - Evidence: the entries listed, then `0 canary entries`. The one canary kept on purpose for its real day-3 draft is excepted until that watch is done.
- **F22.4** Sent numbers stay honest. Canary sends are taken out of the planner's sent count with `python3 context/process/workflows/batch/writeback.py <T> --adjust Email:sales=-<N> --note 'e2e canaries' --apply`.
  - Evidence: the writeback output, and `batch_log.py verify --day <T>` printing `0 mismatch(es)`.
- **F22.5** Seed placement is checked for free.
  - For each of the 4 prod campaigns, the canary's step 1 is read in a Google seed (lukaeric@naironteam.com or lukaeric@naironapp.com) and a Microsoft seed (luka@naironworks.com), with InboxKit `list_email_threads` / `get_email_thread`.
  - The placement (Inbox / Promotions / Spam) is recorded. It is reported, never a fail. getnairon.com landing in spam is expected.
  - Evidence: a table of campaign × seed × folder, and `grep -c run_inbox_placement_test loops/sales-hook-magnet/evidence -r` = 0.
- **F22.6** Test-day P is set on the month tab, recorded, and restored.
  - P lives on the planner's month tab (`'Oct 2026'`, row 2, P and E per day), the cells `sheet.read_demand` reads. A write to `Daily` would change nothing.
  - Check: P-CELLS `<T>` before and after each test-day change. The write is the loop's crm@ gsheets write to the cell P-CELLS names, for example `~/bin/gsheets get <planner sheet id> "'Oct 2026'!<day column>1:<day column>12"` before and after. After the last test round (go-live), P-CELLS again for every changed day.
  - Evidence: the before and after lines pasted in the turn, plus `evidence/P-changes.md` with date, cell address, old value and new value. At go-live every changed cell reads its old value again. Luka sets the real totals in phase 2 (D17).
- **F22.7** The canary command can only push one canary, and only after Luka's approved magnet dispatch.
  - Check: `python3 -m tools.ingest.sales_campaigns --selftest` cases:
    - a routing that would push 2 is refused;
    - a non-e2e address is refused;
    - with no applied non-`e2e-` dispatch report, it is refused;
    - an old-format report with no `per_lead` sends, or one started before the campaigns' `created_at`, is refused;
    - the donor comes from the stage batch's verified file first, then the newest exerciser file, with the same pair (and level where possible), and no donor refuses;
    - the routing always carries `people`;
    - the dispatch call carries `--batch e2e-s<k>-canary` and the label `e2e-s<k>-canary-dispatch`.
    - Live: the stage-2a output per canary.
  - Evidence: the pass line, and per canary `dry: PER-LEAD 1 would push · 0 other`, then `canary <email> → <campaign> enrolled <enrollment id>`.
- **F22.8** The exemption is narrow, and canaries are never picked.
  - Check:
    - test_preflight cases: canaries pass the account rules; the same 6 people at a real company are still held; a canary already in a campaign is still held; an e2e address under another company is not a canary.
    - Then `test_pick` and the planner case: the canary company is absent from the pool and from fill.
  - Evidence: the pass lines.
- **F22.9** canary-clean deletes canaries only.
  - Check: sales_campaigns selftest cases: a real person on interested_leads is never deleted; an e2e address under another company is never deleted.
  - Evidence: the pass line.
- **F22.10** Every Live pair is exercised.
  - Check: `exercise-plan --stage s1 --apply` (and, before stage 3, `--stage s3`), the writer and verifier run, `email1_tables.py --batch e2e-s1-x` (and `e2e-s3-x`), then one render-test thread and one reply per pair.
  - Evidence:
    - a pair table with exactly 1 verified row per Live pair of that config (s1: `H90x90`, `H90x91`, `H91x90`, `H91x91`; s3: `H93x90`, `H93x91`, `H92x90`, `H92x91`, and no H90 or H91 row), each row's pair equal to its `pin_pair`;
    - `Email 1 rules: 0 hits`;
    - per pair, a 3-message thread plus a yes reply line, at least one of them on an L1 or L2 seed.
    - A pair the exerciser can't run is listed as "not exercised", which blocks go-live unless Luka accepts it.
- **F22.11** Canaries never inflate the north star.
  - Check: test cases in `python3 -m tools.planner.test_daily_review` (or the suite that covers `attio_conversations`) and `test_batch_log.py`: an Interested canary enrollment is not counted in conversations or people contacted. Live: the digest line `north-star conversations <T>: <n>`, before and after the stage-2b canary leg.
  - Evidence: the pass lines, and the same `<n>` before and after, with only canary replies in between.
- **F22.12** A pinned pair is honoured only for canaries in e2e labels.
  - Check: `python3 -m tools.research.test_email1` cases:
    - 3 pairs at one level across 2 hooks, all at one canary company: all 3 rows are produced;
    - a pin outside the person's fit options stops `email1:no_pair_fits`;
    - a pin on a real person, or under a non-`e2e-` label, is ignored.
  - Evidence: the pass line.
- **F22.13** Dev sends never reach the prod reply agent.
  - Check:
    - `python3 -m tools.ingest.sales_campaigns --selftest` case: `render-test --to <an Attio person's email>` is refused before any Smartlead call;
    - at stage-1 exit: `aws logs filter-log-events --log-group-name /aws/lambda/gtm-reply-agent --filter-pattern '"+e2e-"' --start-time <stage-1 start ms>`, and the gtm-ingest log for the dev-e2e campaign ids since the same time.
  - Evidence: the pass line; 0 reply-agent lines; and only `events:unknown_person` (or the dev-campaign quiet path) on gtm-ingest for dev-e2e campaigns.

### F23 · One approval, one dispatch per batch (same as today)

- **What:**
  - A round dispatches all its lanes together after Luka approves. There is no separate later pass for sales (2026-10-26).
  - **The verdict.** Luka reviews in Attio: he edits or rejects sales email 1s and the other lanes' drafts alike. Then he says "approved" (Claude Code), or Grok relays today's one line form (Cursor).
  - **approve_drafts (today's behaviour, plus the stale rule).**
    - `approve_drafts.py <PD> <B>... [--apply]` flips every remaining draft of the batch to approved, per-lead magnet drafts included. Rejected stays rejected; approved stays approved.
    - It never flips a stale per-lead draft: send_vars `_batch` must equal B, and the person must be in `rendered_ids` (F15). Stale ones are counted and listed.
    - It refuses an archived batch (F24.1).
    - It refuses a batch that has per-lead drafts with `_batch` == B but no complete applied review report (missing, or `partial: true`): `REFUSED: <B> has per-lead drafts but no matching review report: re-run review render --apply` (F23.11).
    - The existing output line keeps its shape, because round_dispatch parses it. A second line follows: `per-lead: approved fresh, not enrolled <n> · rejected <r> · stale <s>`.
  - **Dispatch.**
    - Then the DRY_ONLY gate, then one `dispatch.sh <PD> <B>` (or `round.py dispatch … --apply`, which runs approve_drafts, the gate and dispatch per batch). Every lane's picks are in the one routing.
    - dispatch.sh always passes `--batch $b` to `dispatch execute`. It refuses the same missing or partial review report case before the dry run (F23.11).
    - Each per-lead push is read back at once, and a mismatch pauses only that lead (F15.11). Nothing waits for a send window.
  - **Report names and one way to find them (frozen).**
    - Dispatch: `<T>-<B>-dispatch.json` (dry `-dispatch-dry-check`, retry `-dispatch-retry`, a rerun written as `-2` by write_report).
    - `tools/ingest/report.py` gains `newest(kind, batch)` and `all(kind, batch)`, with kind in {review, dispatch}, plus a CLI `python3 -m tools.ingest.report newest --kind K --batch B [--since <epoch>] [--dry] [--print <key>]`. Its rules:
      - only `applied: true` counts (`--dry` selects the dry-check reports instead);
      - the label stem is exactly `<batch>-<kind>`, plus an optional `-retry` and an optional `-N` collision suffix. So `-dry` or `-dry-check` never counts as an apply;
      - reports are ordered by their own `started`, then by N, never by mtime (Cursor reports arrive by git pull, and `-10` sorts before `-9`);
      - the CLI prints the file path. `--print <key>` also prints `d['report'][<key>]` for a dotted key under the nested `report` key (a list prints its length), plus the top-level `partial` flag.
    - Every reader uses it: per_lead_stale and approve_drafts (review), readback, F15.6, F15.7, batch_log, open_ids, round_dispatch and dispatch.sh.
  - **Persisted report fields (frozen).** A run report keeps each tool's data under a nested `report` key (`{tool, label, started, applied, …, 'report': {…}}`), and dispatch persists only a fixed whitelist there. So:
    - dispatch adds to that whitelist `per_lead: {sends: [{record_id, email, campaign_id, campaign, hook_id, magnet_id, config_version, subject_1}], held: {<code>: n}, paused: [{email, field}]}` and `pushed_by_lane: {<lane>: n}` (built from by_campaign and `lane_of`);
    - every reader (rendered_ids, readback, approve_drafts, open_ids, the activate and canary guards, F23.6) reads `d['report'][…]`, never the top level (F23.10).
  - **dispatch.sh finds its own report.**
    - After each apply it looks up the report with `report newest --kind dispatch --batch $b --since <this apply's start>`.
    - If there is none, it runs the `-retry`. If there is still none, it prints `NO REPORT, see /tmp/gtm-disp-$b.log` and never prints an older report's summary.
    - The one-dry-run gate reuses a `-dispatch-dry-check` report from the last 60 minutes only when it is newer than the batch's newest review report, so a fix after the dry check forces a fresh one.
  - **Cursor.**
    - `round.py dispatch --approval 'Luka approved round <L>, batches b1,b2: "<words>"' --apply` is the one form, as today. The negation check stays.
    - The round state keeps `approval {text, at}` and `dispatch[b] {status, report, runs: [{at, report}]}`. The first dispatch is `runs[0]`; a rerun appends and never overwrites it, so F15.6 keeps the first time. `already_done` is checked per batch, as today.
    - **Gate counts** (round_dispatch.py joins ORC-CUR, with test_round_dispatch.py): per-lead picks join today's counts. `approved` includes the fresh approved per-lead picks. The listed per-lead classes are subtracted and printed. Every other hold stays an unexpected hold and fails the gate.
    - **Listed per-lead classes:**
      - `push:per_lead_invalid` is a Luka hold (his edit broke the Subject split), listed for him;
      - `push:readback_paused` is a Luka hold (the per-push read-back paused the lead, F15.11), listed for him;
      - `push:magnet_already_sent`, `push:campaign_retired`, and `push:per_lead_stale` where send_vars `_batch` ≠ B, are expected and listed.
    - **Stale that is never expected (frozen).** A per-lead pick with `_batch` == B that is missing from rendered_ids, or a batch with no complete applied review report, fails the gate and is refused by dispatch.sh and approve_drafts (F23.11). Without this, a crashed render would make every sales email "stale", the gate would balance, and the batch would close with no sales email sent and no alarm.
    - **Rerun mode (frozen).** `--rerun` runs the gate with resumed=True: earlier pushes held `push:already_enrolled` count as pushed, and the push-count check takes the earlier runs' pushes from `report.all('dispatch', B)`.
  - **Firms stay held while a round waits.** open_ids holds batch B (candidates started 2026-10-26 or later) until B has an applied dispatch report or is archived. It uses `report.newest`. Archiving (scrapping) releases it.
  - **Stragglers: the explicit rerun.** A per-lead email held `push:per_lead_invalid` that Luka fixes after the dispatch is sent by a rerun on his word (D10):
    - Claude Code: run `dispatch.sh <PD> <B>` again (after approve_drafts and a fresh DRY_ONLY gate);
    - Cursor: `round.py dispatch --rerun --approval 'Luka approved round <L>, batches b1: "<words>"' --apply`, which passes `already_done` and runs the gate in rerun mode. Without `--rerun`, a dispatched batch is skipped as today;
    - `already_enrolled` makes the rerun idempotent, and write_report labels it `<B>-dispatch-2`. READBACK covers every dispatch report (`report.all`).
    - A lead paused by the per-push read-back is not a straggler. It stays enrolled and is fixed with `unpush --fix --resume` (D18), never by a rerun.
  - **Stale drafts never send.**
    - per_lead_hold refuses with `push:per_lead_stale` unless send_vars `_batch` equals `--batch` AND the person is in `rendered_ids`.
    - approve_drafts uses the same rule.
    - Canaries carry their own label and review report (F22.7).
- **Rulings:**
  - 2026-10-26: "Dispatch: 'all dispatch is done by approving. same as it is now'. A round dispatches all its lanes together after Luka approves; there is no separate later pass for sales." (It overrides the 10-25 line "only the new sales emails wait for Luka's verdict" and the 10-26 "the sales emails wait for Luka's verdict", which now means the whole round waits for his one verdict.)
  - 2026-10-25: "Approved emails dispatch as they are even if a week late"; "Unapproved emails: nothing changes and nothing expires."
  - 2026-10-25: "Luka approves every email in an Attio view."
  - 2026-10-25: "Dispatch trigger stays as today: Luka tells the round's agent to dispatch."
  - 2026-10-25: "Rounds run on demand, started when Luka is ready to approve."
  - two-batch-systems: the Cursor relay is one strict line, and round.py refuses negation words.

**Acceptance criteria**

- **F23.1** One approval flips every fresh draft, sales included, and nothing stale.
  - Check: `PYTHONPATH=. python3 context/process/workflows/batch/test_approve_drafts.py`
  - Evidence: `all approve_drafts tests passed`, covering:
    - one run flips the podcast hook-only draft and the per-lead magnet drafts of the batch;
    - rejected stays rejected, approved stays approved;
    - a stale per-lead draft (another `_batch`, or missing from `report.newest('review', B)`) is never flipped and is counted as stale;
    - the existing line shape is unchanged, and the `per-lead:` line is printed;
    - an archived batch is refused (F24.1).
- **F23.2** One dispatch carries every lane.
  - Check: `python3 -m tools.ingest.test_dispatch_scope; python3 -m tools.ingest.test_sales_dispatch; PYTHONPATH=. python3 context/process/workflows/batch/test_dispatch_sh.py`
  - Evidence: pass lines, covering:
    - a routing holding podcast, content, LinkedIn and per-lead picks pushes all of them in one run, with the podcast payload byte-identical to today;
    - `--batch` is passed through by dispatch.sh, and a routing with per-lead picks and no `--batch` is refused before Attio is built;
    - the report label `<B>-dispatch`.
- **F23.3** Cursor runs one dispatch per batch, and its gate counts per-lead picks.
  - Check: `python3 context/process/workflows/batch-cursor/test_round_dispatch.py | tail -1; python3 context/process/workflows/batch-cursor/test_round.py | tail -1`
  - Evidence: pass lines, covering:
    - the one relay line runs approve_drafts, the gate and dispatch for every lane;
    - the gate passes with per-lead picks counted in `approved`, and lists `per_lead_invalid`, `readback_paused`, `magnet_already_sent`, `per_lead_stale` (other batch) and `campaign_retired`;
    - any other hold fails the gate, and so does a same-batch stale pick or a missing review report (F23.11);
    - `--rerun` passes `already_done`, and without it a dispatched batch is skipped;
    - a rerun after `done`, with N earlier pushes now `already_enrolled` plus 1 fixed straggler, gives gate PASS, 1 pushed, `runs` of length 2, and `runs[0].at` unchanged;
    - an archived batch is refused.
- **F23.4** A waiting round's firms are held until it is dispatched or archived.
  - Check: `test_pick` `test_open_ids_window_archive_dispatch`.
  - Evidence: the pass line, showing the batch held before its dispatch report, released after it, and released by an archive.
- **F23.5** Stale drafts never send.
  - Check: test_sales_dispatch and test_review cases.
  - Evidence: pass lines, covering two cases:
    - an old-round draft, for a person stopped this round, is held `push:per_lead_stale` and never approved;
    - on a re-run where the verifier now stops X, X's first-run draft is not sent.
- **F23.6** Live, each stage-2 and stage-3 batch has one dispatch carrying every lane.
  - Check: `python3 -m tools.ingest.report newest --kind dispatch --batch <B>` (it prints the path), then `python3 -c "import json,sys;r=json.load(open(sys.argv[1]))['report'];print(len(r['per_lead']['sends']), r['per_lead'].get('paused',[]), r['pushed_by_lane'])" <that path>`.
  - Evidence: one applied report holding both per-lead sends and the other lanes' pushes (`pushed_by_lane` with the podcast, advice, content and LinkedIn counts). Before it: PERSON for one waiting sales pick shows `hook_status: draft`, and `pick.py --pool-only --today <T>` counts the batch in `held back as in an unsent round`.
- **F23.7** There is one way to find a batch's report.
  - Check: `python3 -m tools.ingest.test_report`, with these cases:
    - `-10` is newer than `-9`;
    - a dry `review render` (`applied: false`) never becomes the newest review report;
    - `-dispatch-dry-check` never counts as an apply;
    - a rerun `-dispatch-2` and a `-dispatch-retry` both count as dispatch reports, and `all` returns them in `started` order;
    - order follows `started`, not mtime (files touched in reverse order);
    - `--since` drops older reports;
    - the canary labels `e2e-s2-canary-review` and `e2e-s2-canary-dispatch` resolve for batch `e2e-s2-canary`;
    - `--print review.renders` on a fixture prints the count read under the nested `report` key, and `--print` of a missing key exits non-zero.
  - Evidence: `all report tests passed`.
- **F23.8** dispatch.sh never mistakes an older report for this run's.
  - Check: `PYTHONPATH=. python3 context/process/workflows/batch/test_dispatch_sh.py`, run against a fake dispatch, with these cases:
    - an archived batch gives REFUSED and exit 2, and the fake dispatch is never called;
    - an apply that writes no report, while an older dispatch report exists, retries, then prints `NO REPORT` and never prints the older summary;
    - a dry check older than the batch's newest review report never satisfies the one-dry-run gate;
    - a rerun writes `-dispatch-2` and prints that report's summary.
  - Evidence: the pass line.
- **F23.9** A fixed straggler sends on a rerun, and only it.
  - Check: test_round_dispatch, test_dispatch_sh and test_sales_dispatch cases:
    - after the dispatch, a `per_lead_invalid` person whose Subject Luka fixed is pushed by the rerun;
    - the rerun pushes only that person (everyone else is `already_enrolled`);
    - READBACK reads both reports;
    - the Cursor round state keeps `runs[0]` and adds `runs[1]` (F23.3).
    - Live, if it happens: READBACK `<B>` after the rerun, with Luka's quoted word before it.
  - Evidence: the pass lines, and (live) every lead equal across both runs.
- **F23.10** The dispatch report keeps what its readers need, and every reader finds it under `report`.
  - Check:
    - `python3 -m tools.ingest.test_sales_dispatch` and `python3 -m tools.ingest.test_report`: a dispatch apply written to disk and loaded again holds `d['report']['per_lead']['sends']` (with every frozen field), `held`, `paused` and `d['report']['pushed_by_lane']`; a file with these keys at the top level only is never read as holding them;
    - `python3 -m tools.ingest.sales_campaigns --selftest`: READBACK against a loaded report file finds the sends, so `in Smartlead, not in any report` stays 0;
    - live: the F23.6 command.
  - Evidence: the pass lines, and the F23.6 output.
- **F23.11** A missing or partial review report stops the batch loudly; it never reads as "everything stale".
  - Check:
    - `python3 -m tools.ingest.test_review`: a render that raises after 2 Attio writes leaves an applied report with `partial: true` and those 2 renders;
    - `PYTHONPATH=. python3 context/process/workflows/batch/test_approve_drafts.py` and `test_dispatch_sh.py`: with per-lead drafts of `_batch` == B and no complete review report, both print `REFUSED: <B> has per-lead drafts but no matching review report: re-run review render --apply`, exit non-zero, and the fake dispatch is never called;
    - `python3 context/process/workflows/batch-cursor/test_round_dispatch.py`: the same batch fails the gate, while picks with another `_batch` stay listed as expected stale.
  - Evidence: the pass lines.

### F24 · Retired and scrapped rounds can't send

- **What:**
  - **Archive refusal.**
    - dispatch.sh, `dispatch execute --batch`, `round_dispatch.dispatch` and `approve_drafts.py` refuse any batch that is a key of `context/process/workflows/batch/archived-batches.json`, before any Attio or Smartlead call: `REFUSED: <B> is archived (<reason>); nothing read or sent`, exit 2.
    - A call that names several batches is refused whole.
    - This is what stops content picks (template copy, no approval) from sending.
    - Cursor VMs see the archive only on origin/main (F1.4), and `round.py cmd_dispatch` pulls first (F1.8).
  - **`reject_drafts.py <PD> <B>... [--apply]`**, the twin of approve_drafts, for archived batches (a retired, stage-1 or scrapped round):
    - For the batch's picks it sets `hook_status` to `none` (an existing schema option), not `rejected`: Email hook-only picks, per-lead picks, and the LinkedIn picks, approved ones included. The people were never sent, so a later re-pick must re-research them. `rejected` stays reserved for Luka's own per-person rejections, which the planner treats as permanent (`research:hook_rejected`).
    - `none` still blocks every send: it fails preflight, per_lead_hold and the archive refusal.
    - **Ownership guard (frozen).** It touches a person only when their rid is in B's final-routing `people` (or B's LinkedIn picks), has no enrollment created after B's candidates file started (someone else sent them since), AND one of these holds:
      - the pick is hook-only (podcast or mentorship `outreach_hook`, no per-lead copy, so render wrote no send_vars), or a LinkedIn pick; or
      - send_vars `_campaign` equals the plan row name for the pick's `campaign_row`, taken from the final plan's `allocation.groups[].rows[]`. Routing `person_campaign` holds ids, never names. For per-lead picks, `_batch` == B is also required.
    - It reads back, and it works on archived batches only.
    - Line shape: `<B> cleared now <n> (hook_status -> none) | read-back {...}`.
  - **Unqueue, for archived batches only.** `reject_drafts.py --unqueue <PD> <B>... [--apply]`:
    - the candidate ids are every Email and LinkedIn pick in B's final plan;
    - it refuses a batch that is not archived;
    - it prints `<B> picks on Campaign queue: Email k of n · LinkedIn k of n`;
    - with `--apply`, it removes their campaign_queue entries the way `dispatch._remove_entry` does, skips any id that is a pick of a non-archived batch, and reads back;
    - the cover is the 2026-10-26 retirement ruling, the stage-1 "nothing sent" ruling, and Luka's scrap word for any other round (D15).
  - **Scrapping a round** (Q1, answered 2026-10-26) = archive, plus `reject_drafts --apply` and `reject_drafts --unqueue --apply`, in the same turn. Nothing else. The unqueue is part of "rejects its drafts": content picks carry no draft to reject, so only leaving the Campaign queue stops a whole-queue dispatch from sending them. If the dispatch already ran, `unpush` follows on his word (D18).
- **Rulings:**
  - 2026-10-26: "retired whole. Nothing from it sends, and its firms become re-pickable."
  - 2026-10-25: Luka "may scrap the round"; "A scrapped round needs no cleanup: people who were never sent stay pickable."
  - 2026-10-26: "Scrapping a round: Luka says 'scrap round <L>'; the agent archives its batches and rejects its drafts in the same turn (PRD default Q1); nothing else."

**Acceptance criteria**

- **F24.1** Archived batches are refused everywhere.
  - Check: `python3 -m tools.ingest.test_dispatch_scope` (`archived batch refused before Attio is built`), `test_round_dispatch.py`, `test_approve_drafts.py`, `test_dispatch_sh.py` (archived case, fake dispatch never called), and `bash -n context/process/workflows/batch/dispatch.sh`.
  - Evidence: pass lines.
- **F24.2** reject_drafts clears the right people only, and they stay pickable.
  - Check: `PYTHONPATH=. python3 context/process/workflows/batch/test_reject_drafts.py`, plus the planner case below.
  - Evidence: pass lines, covering:
    - draft and approved both go to `none`;
    - a hook-only podcast draft with no send_vars goes to `none`;
    - an approved LinkedIn pick goes to `none`;
    - a person whose routing id is 4086413 and whose send_vars `_campaign` is that row's name is cleared (no id-vs-name mismatch);
    - a person whose `_campaign` names another row is skipped;
    - a per-lead person whose `_batch` is another batch is skipped;
    - a person with an enrollment created after B started is skipped;
    - a non-archived batch is refused;
    - read-back;
    - the planner case (`python3 -m tools.planner.test_planner`, or the research suite): a cleared podcast person, re-picked, reaches `research:hook_pending`, never `research:hook_rejected`; a cleared LinkedIn person is re-researched and its new hook is queued by `linkedin_approve_queue`.
- **F24.3** The unqueue is narrow.
  - Check: `PYTHONPATH=. python3 context/process/workflows/batch/test_reject_drafts.py` (the `--unqueue` cases).
  - Evidence: a pass line, covering:
    - a dry run removes nothing;
    - a non-archived batch is refused;
    - apply removes only the listed Email and LinkedIn ids;
    - ids that are picks of a non-archived batch are skipped;
    - read-back.
- **F24.4** Live evidence: F1.5 and F1.6 for cursor-oct23a; and, at the stage-1 exit, the archive, `reject_drafts --apply` and `reject_drafts --unqueue --apply` for the stage-1 batch and `e2e-s1-x` (and `e2e-s3-x` before stage 3), each with its read-back `Email 0 of n · LinkedIn 0 of n`.

### F25 · The batch HOLD is a banner, and each test round runs on Luka's own line

- **What:**
  - The HOLD is a banner only, not enforced in code (2026-10-26). There is no HOLD file and no HOLD gate in pick.py, batch.py or round.py.
  - The banner sits at the top of 8 files: `AGENTS.md`, `context/process/batch-runbook.md`, `context/history/status.md`, `context/process/box-batch-prompt.md`, and the batch-cursor `AGENT-round.md`, `AGENT.md`, `README.md` and `prompt-for-grok-round.md`. Step 0 adds it to the last two of those that lack it.
  - Each banner carries one exception line: `Exception: a test round Luka launches himself ("Luka launches round <label>"), quoted in the chat that runs it.`
  - Claude Code: the coordinator quotes Luka's launch message in the turn before the pick.
  - Cursor: Grok puts Luka's exact line at the top of the agent's launch prompt, and the agent's banner tells it to run only with that line. Luka also tells this conversation that he launched it, so the loop can quote him.
  - **Go-live keeps every banner (2026-10-26).** The HOLD stays after phase 1 goes live, until phase 2 content is final. Go-live removes nothing. It adds one line under each of the 8 banners, in one commit after Luka's final approval:
    `Phase 1 live <date>: hook x magnet plumbing in production. The HOLD stays until phase 2 content is final; only ~10-account test rounds Luka launches himself run, on test content.`
    - The headline and the exception line stay word for word.
    - status.md's top line becomes `Phase 1 live <date>: hook x magnet plumbing; rounds held until phase 2 content`.
    - Nobody tells Grok that rounds are back, no real P totals are set, and the TEST rows stay Live for those test rounds. Lifting the HOLD (D16) and the real P totals (D17) are phase 2.
- **Rulings:**
  - 2026-10-25: the HOLD on both systems; the leash ("Always waits for Luka: … lifting the batch HOLD"); "This means lifting the batch HOLD for that one round."
  - 2026-10-26: "The HOLD stays a banner only, not enforced in code."
  - 2026-10-26: "After phase 1 goes live, the HOLD stays until phase 2 content is final. Only the roughly 10-account test rounds run on test content."

**Acceptance criteria**

- **F25.1** All 8 banners carry the exception line.
  - Check: `for f in AGENTS.md context/process/batch-runbook.md context/history/status.md context/process/box-batch-prompt.md context/process/workflows/batch-cursor/AGENT-round.md context/process/workflows/batch-cursor/AGENT.md context/process/workflows/batch-cursor/README.md context/process/workflows/batch-cursor/prompt-for-grok-round.md; do echo "$f $(git show origin/main:$f | grep -c -e 'HOLD (Luka, 2026-10-25)' -e 'Exception: a test round Luka launches himself')"; done`
  - Evidence: 8 lines, each ending `2`.
- **F25.2** Each test round ran under Luka's own line.
  - Check: before each stage's pick, Luka's launch message quoted in the turn. For Cursor, also the round state's `created` time (or the candidates file's `started`).
  - Evidence: his quoted message with its time, earlier than the pick's `started`.
- **F25.3** Go-live keeps all 8 banners and adds the `Phase 1 live` line to each.
  - Check:
    - the F25.1 loop over the same 8 files, grepping `-e 'HOLD (Luka, 2026-10-25)' -e 'Exception: a test round Luka launches himself' -e 'Phase 1 live'`;
    - `git show origin/main:context/history/status.md | head -1`;
    - `git show --stat <go-live commit>`;
    - `git log <base sha>..origin/main -G 'HOLD \(Luka, 2026-10-25\)' --format='%h %s'`, to list every commit that touched a HOLD line.
  - Evidence: 8 lines, each ending `3`; the status line `Phase 1 live <date>: hook x magnet plumbing; rounds held until phase 2 content`; a go-live commit touching only the 8 banner files and `context/process/decisions.md`; and no loop commit that removed a HOLD line (done-statement 8).

### F26 · Loop evidence, Luka gates and the digest

- **What:**
  - **Evidence lives in the conversation.** A box flips only in a turn that pastes the exact command and its trimmed output. The `evidence/` folder (on main, F1.11) is the record, never the proof.
  - **Verifier re-checks are read-only** (see "How to read"). The verifier never runs `--apply`, a deploy or a Send, never invokes a Lambda except the two read-only kinds, and never opens a D-door.
  - **The verifier's return is fixed (F26.5).** The coordinator pastes it word for word next to the builder's evidence.
  - **Guards are mutation-checked (F26.4).** A guard's own test must fail when the guard is switched off, so a test that asserts nothing can't pass for it.
  - **The digest.** `loops/sales-hook-magnet/digest.sh` is read-only, with no `--apply` anywhere.
    - **Repeatable or recorded (frozen).** Each criterion is tagged in digest.sh. Some criteria hold only at one moment and later steps undo them by design: F17.3 (canary 2's row at `Draft in Slack`, removed by F17.4 and F22.3 in the same stage), F6.5 (held back 0 before the first round), F18.2 (`Waiting on the magnet` before delivery), F1.2b (shared-checkout drift), and F18.9 once real magnet yeses exist. A recorded criterion prints `RECORDED F#.n <VERIFY time>` from the VERIFY block pasted when its box flipped (its evidence file), and is never re-run. F17.3's Re-check reads the history (the SLACK draft card and THREAD `drafted_at`), never today's list.
    - It re-runs every repeatable Re-check: the suites, `check --s3`, inspect, READBACK, magnet-check, LAMBDA, THREAD on the kept canary, the north-star line (F22.11), and the banner grep (F25).
    - It also prints a deploy-drift line: LAMBDA gtm-ingest and gtm-reply-agent, each with `GTM_COMMIT` present, on origin/main, and equal to the last sha in `evidence/deploys.txt`. After a recorded `--rollback`, `<prod-0 sha>` is accepted instead (it is on `pre-loop-prod`, not on origin/main). A deploy from another session shows up as FAIL.
    - It prints one line per criterion: `PASS|FAIL|GATED|WAITING|RECORDED F#.n <key output>`.
    - The loop runs it in the final turn of each /goal.
  - **Luka gates.** At each Luka door, the loop makes the BLOCKED stop described in "How to read". It runs one /goal per rollout step (§5), so each step stays inside its turn budget.
  - **Vendor waits.** At a vendor clock, the loop makes the WAITING stop (F26.6), never a BLOCKED stop and never an idle loop.
  - **Approval evidence:**
    - Claude Code doors: quote Luka's own message from this conversation (time and words) next to the command it unlocks;
    - Cursor: `git show origin/main:tools/planner/runs/<D>-<L>-round-state.json`, printing `approval {text, at}` and `dispatch[b].runs[*].at`, plus Luka's launch message quoted here;
    - the sheet Live flip is the loop's own write on its TEST rows, shown by before-and-after reads and the F2.7 compare (F2.4).
- **Rulings:** 2026-10-25 Build-loop truth; "/goal budget: 80 turns"; "A BLOCKED report contains what was tried and why each failed, the best theory, and the one thing needed; no Slack ping".

**Acceptance criteria**

- **F26.1** The digest is read-only and complete.
  - Check: `grep -c -E -- '--apply|lambda invoke|deploy-clean' loops/sales-hook-magnet/digest.sh; bash loops/sales-hook-magnet/digest.sh | tail -4`
  - Evidence: `0`, the deploy-drift line PASS, and a summary `PASS n · FAIL 0 · GATED g · WAITING w · RECORDED r` in which every GATED line names its door, every WAITING line names its system and time, and every RECORDED line names its VERIFY time.
- **F26.2** The final turn of each /goal pastes the digest output in full.
- **F26.3** Every door that ran has Luka's quoted words (or the Cursor round-state lines) in the same turn, with a time before the command.
- **F26.4** Every one-way-door guard fails its own test when switched off.
  - The guards and their tests:
    - the archive refusal: test_dispatch_scope, test_approve_drafts and test_dispatch_sh archived cases;
    - the activate name, READBACK and after-approval guard: sales_campaigns selftest (F14.4);
    - the `[MAGNET LINK]` Send refusal (`delivery_refusal`): test_magnet_reply (F18.4, F18.5);
    - `push:per_lead_stale`, `push:campaign_retired`, and the per-push read-back pause with its fence: test_sales_dispatch (F15.11);
    - the missing or partial review report refusal: test_approve_drafts and test_dispatch_sh (F23.11);
    - set-magnet's refusal of an unknown or already-sent magnet: sales_campaigns selftest (F13.12);
    - the canary one-lead and after-approval rules, the canary-clean fence and the render-test Attio-person refusal: sales_campaigns selftest (F22.7, F22.9, F22.13);
    - `magnet_list.remove`'s slug fence: magnet_list selftest;
    - reject_drafts' ownership guard: test_reject_drafts;
    - the deploy-clean prod gates and the deploy.sh guard: test_deploy_clean and test_deploy_guard.
  - Check: per guard, the verifier makes a scratch worktree (`git worktree add /tmp/mut-<n> origin/main`), switches the guard off with a one-line edit (printed as a diff), runs the named test, then removes the worktree (`git worktree remove --force /tmp/mut-<n>`). Nothing is committed.
  - Evidence: per guard, the diff line, the failing case name, and a non-zero exit; then the unmodified run passing.
- **F26.5** Every flipped box carries the verifier's fixed return.
  - The verifier returns exactly:
    ```
    VERIFY F#.n · verifier <agent label> (not worker W<k>) · at <UTC time>
    cmd: <exact command>
    exit: <n>
    output:
    <raw trimmed output>
    ```
  - The verifier is never the worker that built the code under check.
  - Evidence: the block, pasted word for word next to the builder's evidence. A box flips only when both outputs show the criterion's expected line.
- **F26.6** Vendor waits are WAITING stops.
  - Each WAITING stop names the system, the UTC time it waits for, how that time was computed (for step 1's first send after activation, the `sales_campaigns inspect` schedule line; for the PROBE-0 Microsoft leg, the REPLY time plus 75 minutes), the criteria waiting, and the resume it set (CronCreate id or Monitor). No WAITING stop ever waits for a dispatch window: dispatch has none (F15.11).
  - Evidence: each WAITING stop's text, and the resumed turn starting at or after that time.

---

## 4. Non-goals

- **Phase 2 content:**
  - the final hooks and magnets, which 3 magnets go Live, and the roughly 6 hook x magnet pairs Luka judges (2026-10-25);
  - the matrix that covers every persona;
  - final subjects, magnet lines, emails 2-3, Reply context and Reply notes;
  - next steps per magnet per persona;
  - whether magnets that need more than 5 days (a 7-day study) can ever go Live.
  - Phase 1 runs on test content only.
- **Other lanes:**
  - podcast, advice/mentorship and content copy and code;
  - the LinkedIn engine and LinkedIn sales rows;
  - researched hooks (they stay podcast/advice only);
  - Jev.
- **The firm-level reply rule** (`context/process/19-firm-reply-rule.md`, options A/B/C). It is deferred, and the 11 people mid-sequence keep running.
- **Measurement:**
  - no auto-scoring, dashboards or Smartlead analytics;
  - A/B results come from our own analysis, reported qualitatively, only on request;
  - the "engaged replies per person" judgement is phase 2.
- **Magnet production:** making the magnet itself (Luka now, coding agents later).
- **Automating delivery:** no auto-detection of a delivery sent from Smartlead, no overdue alerts, no digest labels.
- **The 721 paused old-sales leads:** no resume, no unsubscribe, no follow-ups. (A campaign-level resume after a failed F14.8 probe keeps every lead paused.)
- **Lane volumes:** how many people go to each lane is still set by Share % and P, not by hooks.
- **Opt-out line and postal address:** unchanged. There is no opt-out line in any email (2026-10-21).
- **Same-level re-touch after 90 days.** It hits `push:already_enrolled` from about late January 2027 and needs a later cycle-suffixed campaign.
- **Paid inbox placement tests.**
- **A code-enforced HOLD** (2026-10-26: banner only).
- **A send-window rule for dispatch** (withdrawn 2026-10-26: each push is read back and a mismatch is paused instead).
- **Hive-side work** (out of scope in gtm-hub sessions).

---

## 5. Rollout: build, three test stages, go-live

**How the loop runs it:** one /goal per step (Step 0 plus Step 1, Stage 1, Stage 2a, Stage 2b, Stage 3), each with its own turn budget. Each ends with the digest (F26), a BLOCKED stop at a Luka door, or a WAITING stop at a vendor clock.

**Step 0 · Base (before any build merges)**
- **Entry:** Luka's rulings (done 2026-10-26).
- **Work:**
  - The commits, in order. Each is made from a temp worktree of origin/main with the files copied in as-is, and pushed with `git push origin HEAD:main`:
    1. the 10-23 LinkedIn engine fixes (F1.9);
    2. the 10-24 prod WIP (F1.1), whose sha is `<base sha>`;
    3. the loop folder with `base-sha.txt`, plus the two pause reports (F1.11). From here on, every loop commit carries `Loop: sales-hook-magnet`.
  - The `pre-loop-prod` branch and `prod-0-sha.txt` (F1.10). The rollback zips, kept outside git (F1.3). The F1.2 checks with the first-deploy delta list. The cursor-oct23a archive entry on origin/main (F1.4).
  - The live worktree: `git worktree add --track -b live ../gtm-hub-live origin/main`, plus a `.env` symlink (F3.8).
  - **The suite pin**, made by hand in full mode:
    - in a worktree of `<base sha>`, run every spec §6.1 suite (vitest and finder included);
    - record each failing (suite, exact FAIL label) in `tools/test_known_failures.json`, and commit it as a test-only commit (F21.5);
    - `tools/test_all.py` does not exist yet. Once TEST-0 merges, test_all in full mode on a `<base sha>` worktree (with test_all.py copied in) must print exactly the pinned labels as KNOWN.
  - The chase baseline (`reply_agent chase --env prod > evidence/BASE-0/baseline-chase-prod.txt`). It is a record only; F18.9 diffs code against code.
  - The HOLD banner added to `context/process/box-batch-prompt.md` and `prompt-for-grok-round.md`, and the exception line in all 8 files (F25.1). No HOLD file.
  - **PROBE-0 hand tests** (falsify-contract-by-hand-first):
    1. Smartlead 3-step per-lead sequence with delay 0;
    2. InboxKit reply threading;
    3. the 3 treg calls, under $0.01;
    4. the paused-campaign and paused-lead probe, as redesigned in F14.8: the S3 webhook markers; three legs (campaign and lead paused, lead paused in an ACTIVE campaign, an active control), each with one Google and one Microsoft sender; and the outbound leg. The Microsoft legs are a WAITING stop of up to 75 minutes. If only the campaign-pause leg fails, the loop resumes the 4 legacy campaigns by hand with leads paused, counting before and after (2026-10-26). If the lead-pause or outbound leg fails, BLOCKED;
    5. the sales calendar URL with `?month=YYYY-MM&date=YYYY-MM-DD` opens on that date (a Playwriter read of the page, F16.12).
  - Nothing dispatches until F24 and the `push:campaign_retired` fence merge.
- **Exit:**
  - F1.1 to F1.4, F1.9 to F1.11, F3.8 and F25.1;
  - the pin file;
  - `evidence/PROBE-0.md` with five PASS or FAIL lines, plus the F14.8 resume output if line 4 failed.

**Step 1 · Build and integrate**
- **Entry:** Step 0 exit.
- **Work:** up to 6 parallel workers, each in its own worktree and branch, build against spec §2 and this PRD's frozen clarifications. They return evidence text to the coordinator (F1.11). Merges follow the spec §4 INT-1 order into `sales-magnet`, then main; the loop may merge and push after each verified item (2026-10-25 leash).
- **Live setup.** The coordinator does these alone, one step at a time, from `../gtm-hub-live`, with no Luka stop:
  1. the schema apply (3 enrollment fields), add-only;
  2. the Magnet needed list (F17.1);
  3. the sheet (the loop's own TEST rows only; Luka's rows are never edited):
     - the F2.7 before-read of the 4 read tabs, saved to `evidence/sheet-before/`;
     - structure edits (F2.1: the Signal and Link columns and the How-it-works rules);
     - the TEST rows written as Idea, with their copy, ticks and Signal values: H90, H91, H92, H93, magnets 90 and 91, asset 90 (F2, F2.2);
     - the F2.4 status read, then the Live flip of H90, H91, 90, 91 and asset 90 (H92 and H93 stay Idea);
     - the after-read and the F2.7 compare (`Luka's cells changed: 0`);
     - STALE (F5.2);
     - `export --apply` (F2.3, F3.3, F5.1);
  4. the planner rows appended (F14.7, rows only; the Live flip is D8 at stage 1 entry);
  5. `campaign_reconcile --only <4 names> --apply` (F14.1, DRAFTED);
  6. the legacy inspect baseline `evidence/INT-1/inspect-before.txt` and its diff (F14.3);
  7. the dev deploy (`deploy-clean.sh <sha> dev`), the first-deploy smoke on both dev functions (F21.8), and the switch-keep check (F21.10);
  8. the dev campaigns, including `dev-e2e/sales/unpush-check` and the ACTIVE 24/7 `dev-e2e/sales/readback-check` (F15.11);
  9. cursor-oct23a retired in full: `reject_drafts.py --apply`, then `--unqueue --apply` (F1.5, F1.6).
- **Exit:**
  - F21.5 all green (0 new failed) on main sha C;
  - F3.3 and F5.1 FRESH, with S3 matching;
  - F14.1: four DRAFTED campaigns;
  - F14.6: the dev seed thread;
  - F7.2: coverage ok on all 4 levels;
  - F1.5, F1.6, F1.8 (b);
  - F2.1 to F2.5, F2.7; F6.9 (tests);
  - F11.10 (tests);
  - F13.12 (selftest);
  - F14.4, F14.8;
  - F15.9 (dev), F15.11 (tests and dev leg), F15.12 to F15.15;
  - F16.17 to F16.19 (tests), F18.12 (tests);
  - F21.8, F21.9 (dev), F21.10 to F21.13;
  - F22.13 (selftest part);
  - F23.1 to F23.5, F23.7 to F23.11;
  - F24.1 to F24.3, F25.1, F26.1, F26.4.

**Stage 1 · Dev, Claude Code, 1 batch, nothing sent to prospects**
- **Entry:**
  - Step 1 exit;
  - both dev Lambdas on sha C (F21.8);
  - test-day P set (F22.6);
  - one BLOCKED stop asking Luka for three things at once:
    - the D8 go (`sales_campaigns status --to Live --archive-legacy --apply`, F14.7);
    - his launch line `Luka launches round <label>` (D9);
    - stopping the cursor-oct23a Cursor agent (F1.8 a).
  - His words are quoted before the pick (F25.2).
- **Run:**
  - The full batch (one batch, `pick.py --apply --accounts 10`, F6.9) through the runbook and v5. All lanes are researched and written, up to the Attio review render (drafts only). No `dispatch.sh`, no `linkedin_approve_queue --apply`.
  - For one person per (level, Live pair) present: `sales_campaigns render-test --person <RID> --campaign magnet --to lukaeric+e2e-d1-<lvl>-<pair>@naironapp.com --allow-draft --apply`. Seeds are never Attio people (F22.13).
  - The pair exerciser (`exercise-plan --stage s1`, F22.10), so each of the 4 Live pairs (H90x90, H90x91, H91x90, H91x91) gets a verified email 1 and a dev thread. At least one seed is L1 or L2.
  - `set-magnet` on one exerciser canary, the pre-dispatch path (F13.12, live part 1).
  - Start `python3 -m tools.ingest.dev_relay --campaigns <dev magnet id>` in loop mode as a background job (45 s interval, each check under 60 s) before any dev reply.
  - Dev replies from the seed inbox:
    - `Yes please` per Live magnet: one on the no-work magnet 90 and one on the work magnet 91 (one of them from an L1 or L2 seed);
    - `How much does this cost?`;
    - `Who are you?` on H90 (the direct hook);
    - `That's not our listing.` on H91 (the listing hook);
    - a second `yes thanks!` on one yes thread (F16.18).
  - For each yes thread, SLACK dev's first line (the parent card) is read for its Hook and Magnet sections (F16.16).
  - The chase track with `--as-of`, including the open-draft case (F18.10). Stop the relay at the end.
- **Exit (pasted; copies in `evidence/E2E-1/`):**
  - F6.1, F6.9 (live line), F8.3, F9.2, F9.4, F11.2 to F11.10;
  - F13.1 to F13.3, F13.12 (live part 1); F13.8 if anything was re-run;
  - the render-test threads: 3 messages each, text equal to send_vars;
  - F16.3 and F16.4 (dev formula), F16.5, F16.12 (live lines), F16.14 (dev L1/L2 thread), F16.16 (dev cards), F16.18 (dev), F18.3 to F18.7 (dev), F19.4;
  - F22.10 and F22.12: every Live pair has a verified email 1 and a dev thread plus a reply, or is listed "not exercised" and carried to stage 2;
  - F22.13: 0 `+e2e-` lines in the prod reply agent's log since the stage started;
  - Luka's quality read of the drafts, recorded as "needs eyes" (his words);
  - the batch and `e2e-s1-x` archived, with `reject_drafts.py --apply` and `--unqueue --apply` run on both and the read-back `Email 0 of n · LinkedIn 0 of n` pasted. D11 and D15 apply, and the 10-26 "dev with 1 batch (nothing sent)" ruling covers it. After this, nothing from it can be approved, queued or dispatched (F24.4).
- **On a FAIL:** fix, then re-run from the write phase (`resume_from 'contact'`) under the same label. Luka's edits survive (F13.8).

**Stage 2a · Prod, Claude Code, 10 accounts, full lanes: round, approval, dispatch, activation**
- **Entry:**
  - Stage 1 exit;
  - the prod deploy of both Lambdas from a clean worktree of the origin/main sha that runs in dev (F21.3, F21.4, F21.7; the loop's, 2026-10-26);
  - F16.1 and F16.9 green;
  - Luka's launch line, quoted (D9);
  - test-day P sized for the 10 accounts (F22.6).
- **Run:**
  1. The full round on real prospects (`pick.py --apply --accounts 10`). The pick prints `git: pick files committed and pushed to main` (F6.8).
  2. **Luka's one verdict:** he reviews the round in Attio, edits at least one email 1 (F13.4), rejects what he doesn't want, names any magnet swap (then `set-magnet`, F13.12), and says "approved" (D10).
  3. **One dispatch per batch:**
     - `approve_drafts.py <PD> <B> --apply`;
     - `DRY_ONLY=1 dispatch.sh <PD> <B>` (F15.1);
     - `dispatch.sh <PD> <B>`, with each sales push read back at once (F15.11);
     - writeback (F15.7).
     - The campaigns are DRAFTED, so no sales email sends yet. Podcast, advice, content and LinkedIn go out normally (F20.4).
  4. READBACK `<B>` all equal (F15.2). A mismatch or a paused lead makes the BLOCKED stop with the lead list (D18).
  5. **Canary push** (after Luka's approved dispatch): `sales_campaigns canary --stage s2 --magnet <id> --level <L> --apply` for:
     - each level whose campaign got no real lead;
     - each Live magnet not yet covered (at least one canary is L1 or L2);
     - the extra `+e2e-s2-swap-…` canary.
     - Then `set-magnet` and `unpush --fix` on the swap canary (F13.12, live part 2), READBACK `e2e-s2-canary` all equal (F22.7), and the north-star line (F22.11, before).
  6. **Activation by the loop:** `sales_campaigns activate --env prod --batch <B> --batch e2e-s2-canary --apply`, with both READBACKs pasted in the same turn (F14.4, F15.10). F14.1 now reads `status ACTIVE` on all 4; any `skipped … 0 leads` line means a canary is missing, so push it and run activate again.
  7. WAITING stop until the campaigns' next sending window opens, so step 1 goes out (F15.4, F26.6), with the schedule printed from `sales_campaigns inspect`. This waits on Smartlead's own schedule after activation; dispatch never waits for a window (F15.11).
  - **Scraps:**
    - before approval: archive, plus `reject_drafts --apply` and `--unqueue --apply` (Q1). Nothing sends;
    - after the dispatch: `unpush` on his word, before activation (D18).
  - **If he rejects every sales email and approves the rest:**
    - the other lanes dispatch, and the dispatch report still carries its `per_lead` section, so the canary and activation guards pass;
    - the campaigns hold only canaries;
    - F15.2 to F15.4 are proven on READBACK `e2e-s2-canary`, and activate is run with `--batch <B> --batch e2e-s2-canary` (the lead lines come from the canaries);
    - F13.4 waits for stage 3.
- **Exit (pasted; copies in `evidence/E2E-2/`):** F6.2 to F6.4, F6.8, F6.9, F11.10 (live), F12.4, F13.4, F13.12 (live part 2), F15.1 to F15.3, F15.6, F15.7, F15.10, F15.11 (live line), F20.4, F22.1, F22.7, F23.6, F23.10 (live), and F14.1 ACTIVE.

**Stage 2b · Prod canary leg, after step 1's sending window opens**
- **Entry:** Stage 2a exit and the WAITING time reached.
- **Run:**
  1. HISTORY step 1 for one real lead per campaign used and for each canary (F15.4); seed placement for all 4 campaigns (F22.5).
  2. Each canary sends a yes: F16.3, F16.4, F16.14 (the L1/L2 canary), F16.16 (the parent card), F17.2, F18.2. One canary then sends a second `yes thanks!` (F16.18, prod).
  3. Canary 2:
     - `reply_agent magnet-draft --env prod --lead <canary 2> --apply` (F17.3, F18.3);
     - a dry `reply_agent digest --env prod` lists it (F18.12);
     - its Send invoke is refused (F18.4);
     - Edit plus Send delivers it (F18.6, F17.4).
  4. One canary is kept for its real day-3 draft (a non-blocking watch).
  5. `canary-clean` (F22.3), the writeback adjust (F22.4), and the north-star line again (F22.11).
- **Exit (pasted; copies in `evidence/E2E-2/`):** F15.4, F16.2 to F16.4, F16.14, F16.16, F16.18 (prod), F17.2 to F17.4, F18.2, F18.3 (prod, canary 2), F18.4, F18.6 (prod part), F18.12 (live), F19.2, F22.2 to F22.5, F22.11.

**Before stage 3 · the TEST hook swap: H90 -> H93 and H91 -> H92 (two hooks out, two in)**
- The loop sets H90 (direct) and H91 (listing) to Idea and H93 (who I am) and H92 (hiring) to Live (four Status cells in one write; the H92 and H93 ticks are already in place), runs the F2.7 compare, and exports (F2.6, F5.1, F16.1). Never more than 2 hooks and 2 magnets Live; H93 carries coverage for all 4 levels.
- It runs `exercise-plan --stage s3` (label `e2e-s3-x`, seeds `+e2e-d3-…`) with the writer, the verifier, a render-test thread and a yes per pair: H93x90, H93x91, H92x90 and H92x91 (F22.10).
- It then archives `e2e-s3-x` with `reject_drafts --apply` and `--unqueue --apply` (F24.4).
- **Exit:** F2.6, F2.7, F5.1, F14.5, F16.1, F22.10 (s3), F24.4 (s3-x).

**Stage 3 · Prod, Grok (Cursor), 10 accounts, full lanes**
- **Entry:**
  - stage 2 dispatched or archived (F12.5);
  - the swap exported and the H92 and H93 pairs exercised in dev;
  - TREG_TOKEN and TREG_ORG in Cursor Secrets (Luka, 2026-10-26);
  - Luka's line `Luka launches round cursor-<date>a` to Grok, quoted here (F25.2);
  - test-day P.
- **Run:**
  - Grok launches ONE Cursor agent with Luka's line at the top of its launch prompt, for one batch of 10 accounts (`round.py init --batches 1 --accounts 10`).
  - `round.py next` runs to WAITING FOR APPROVAL, with the hook x magnet table and checks 1 to 7. The hiring step runs, because H92 is Live.
  - The coordinator pulls, reads `email1_tables.py` per batch and posts any rule hits.
  - Luka's relayed line `round.py dispatch --approval 'Luka approved round <L>, batches b1,b2: "<words>"' --apply` dispatches every lane together, whenever it comes. The campaigns are ACTIVE, and each sales push is read back at once; a mismatch pauses that lead (F15.11).
  - Then writeback, then READBACK all equal. A mismatch or a paused lead makes the BLOCKED stop (D18).
  - If a magnet campaign is still DRAFTED (it shouldn't be after stage 2a), run `activate --batch <B> --apply` after READBACK.
  - Stage-3 canaries, if used, are new people (`+e2e-s3-…`).
- **Exit (pasted; copies in `evidence/E2E-3/`):**
  - F5.4, F6.9, F8.8 (live), F10.1 to F10.3, F10.6, F10.7;
  - F11.4, F11.5 (Cursor form), F11.7, F11.10 (live), F12.2, F12.3;
  - F15.2, F15.6, F15.7, F15.11 (live line), F16.2, F23.6;
  - the round report's `System: Cursor round v3` and Config lines;
  - the round's Config showing `live: 2 hooks · 2 magnets` (H92, H93, 90, 91) and its pair table drawing only on `H93x90`, `H93x91`, `H92x90` and `H92x91` (no H90 or H91 pair);
  - every Live pair exercised across stages 1 to 3, or accepted by Luka as not exercised;
  - the kept prod canary's real-date draft (the F18.3 watch), reported if it landed and never blocking. Canary 2 and the dev legs prove F18.3 to F18.7.

**Go-live (phase 1 done; the HOLD stays)**
- **Entry:** all three stages passed, and Luka's final approval in chat (2026-10-25: "Final approval comes only after all three").
- **Work:**
  - Run `outreach_copy check --s3` (FRESH) and the dry export, and paste its `live:`, pair and coverage lines. The TEST rows stay Live for later test rounds; Q12 is moot because the HOLD stays. Luka's rows are still untouched (the F2.7 compare, run once more).
  - Reword the 8 banners as in F25: keep the headline and the exception line, and add the `Phase 1 live <date>` line. No banner is removed.
  - Set the status.md top line to `Phase 1 live <date>: hook x magnet plumbing; rounds held until phase 2 content`.
  - Add a decisions.md entry quoting Luka.
  - Commit only those files, and push (F25.3).
  - Restore every test-day P cell to its old value (F22.6).
  - Do not tell Grok that rounds are back. Lifting the HOLD and setting the real P totals are phase 2 (D16, D17).
- **Phase-1 done statements** (spec §10, adjusted):
  1. F5.1 FRESH, with S3 dev and prod matching, on the go-live check.
  2. F21.5 all green, 0 new failed against the BASE-0 pin, plus the chain test.
  3. F14.1 and F14.3: the 4 campaigns ACTIVE (activated by the loop after READBACK all equal); legacy as recorded (paused, or resumed with every lead paused after F14.8).
  4. F15.2 READBACK all equal (paused 0) for the stage-2 batch's dispatch (or its canaries), with at least one `luka_edit: yes` line (F13.4) across stages 2 and 3.
  5. F21.3 and F16.2: both prod Lambdas on one sha that is on origin/main and runs in dev, 0 missing.
  6. F18.6 in dev: `delivered send True`, with `auto_sends 1` from F16.3.
  7. F15.2 for the stage-3 round, and its `System: Cursor round v3` line.
  8. The banners stay up and reworded on origin/main: F25.3 prints 8 lines ending `3`; status.md's top line reads `Phase 1 live <date>: …`; and the go-live check prints `coverage: L4 ok · L3 ok · L2 ok · L1 ok`.
  9. F16.16: the Slack reply alert's parent card shows a Hook section and a Magnet section with the sheet names of the hook and magnet the lead got, on the stage-2b prod canaries (and the stage-1 dev seeds), and is unchanged for leads without ids.

---

## 6. One-way doors and who decides

**The loop may do these on its own** (2026-10-25 leash, plus 2026-10-26):
- everything the table below marks "Loop";
- deploy to dev;
- merge to main and push after each verified item;
- set a small test-day P, and restore it.

**Each door below needs the named decider's line in chat, quoted in the same turn as the command it unlocks (F26.3), and recorded in `evidence/approvals.md`.**

| # | Door | Why it can't be undone cleanly | Decider |
|---|---|---|---|
| D1 | Commit the 10-24 live WIP and the 10-23 LinkedIn fixes to origin/main | History on main | Ruled yes (2026-10-26); loop does it first |
| D2 | Outreach Copy sheet structure edits (the Signal and Link columns, the How-it-works rules) and the loop's own TEST rows (hooks H90+, magnets 90+, asset 90+, all named `TEST · …`) | Luka's working sheet | Loop (2026-10-26), writing as crm@: appended columns, new rows under a new `SALES` section row, and the How-it-works rules only. Luka's rows (H1-H8, magnets 1-24, his assets) are never edited, shown by the F2.7 compare |
| D3 | Flip the TEST rows Live, the exports, and the TEST hook swap (H90 and H91 out, H92 and H93 in) | Puts copy in front of prospects | Loop (2026-10-26); prospects see it only after Luka's approval (D10) |
| D4 | Attio schema creates: 3 enrollment fields, the Magnet needed list and its attributes | Attributes are permanent | Loop (add-only, leash) |
| D5 | Canary company and people in prod Attio | Permanent records | Loop (2026-10-26); cleanup off lists each test (canary-clean) |
| D6 | Create the 4 prod campaigns as DRAFTED | Smartlead objects | Loop (leash) |
| D7 | Activate the 4 campaigns | Starts sending; Smartlead can't go back to DRAFTED | Loop (2026-10-26). Only via `sales_campaigns activate`, after READBACK all equal in the same turn, and only after Luka's first approved dispatch (an applied report started after the campaigns' `created_at` with at least one `per_lead` send into a magnet campaign). It can be re-run, and it skips empty campaigns |
| D8 | Planner Campaigns tab: append 4 rows, then in one step flip them Live and archive the 5 legacy rows | Changes routing for every round | Luka |
| D9 | Run one test round despite the HOLD banner; two rounds on one day | Spends money, marks firms | Luka's launch line per round |
| D10 | Any dispatch to real prospects (`dispatch.sh` without DRY_ONLY, `round.py dispatch --apply`), and a straggler rerun (F23.9) | Emails can't be unsent | Luka approves the round, once per round; a rerun needs its own quoted word |
| D11 | Archive a round and clear its drafts (archived-batches.json plus `reject_drafts.py --apply`) | Hides drafts from approval | Loop for stage 1 and the exerciser labels (ruled "nothing sent"); Luka's "scrap round <L>" otherwise (Q1, answered) |
| D12 | Paid spend: pick pre-check, find, bank, `hiring --apply` | Money | Covered by Luka's launch line; hiring prints its price first |
| D13 | Prod deploy of gtm-ingest and gtm-reply-agent (one zip, including the first-deploy delta, F1.2c) | Changes the live webhook and reply paths | Loop (2026-10-26, Q2 answered), after dev passes on both dev functions, rollback zips saved first |
| D14 | Anything that unsubscribes leads or edits a live campaign | Live sequences | Luka. Two exceptions: the legacy resume after a failed F14.8 probe (ruled 2026-10-26), and dispatch's own pause of a lead it just pushed with a mismatch (F15.11, ruled 2026-10-26) |
| D15 | Prod Attio list-entry deletes beyond Magnet needed delivery and cancel, canary cleanup, and the archived-batch `reject_drafts --unqueue` | Data loss | Loop only for canaries, the 10-26 retirement and the stage-1 and exerciser batches; otherwise Luka (a scrap word covers its round's unqueue) |
| D16 | Remove the HOLD banners for good | Re-opens rounds on both systems | Luka, in phase 2 (2026-10-26: the HOLD stays until phase 2 content is final). At phase-1 go-live the loop only rewords them (F25.3), after Luka's final approval |
| D17 | Set real P totals | Daily volume | Luka, in phase 2 |
| D18 | `sales_campaigns unpush` of real prospects: from a DRAFTED campaign (scrap after dispatch, a readback fix), `--active-ok` / `--fix` on not-yet-SENT leads in an ACTIVE campaign, `--fix --resume` of a lead paused for a mismatch, and `unpush --fix` after a post-dispatch `set-magnet` | Deletes leads, changes enrollment outcomes, edits or resumes leads in a live campaign | Luka for real prospects; loop for canaries and dev |

**Rollback map**
- **Reply, soft:** `MAGNET_REPLY=off ./tools/ingest/deploy/deploy-clean.sh <sha> prod`. It keeps the `[MAGNET LINK]` refusal and the magnet-campaign draft-only rule (F16.7). Later deploys keep the switch off until `--switch-on` (F21.10).
- **Reply, hard (F21.9), in this order:**
  1. `reply_agent magnet-check --env prod --supersede-delivery-drafts --apply`;
  2. `REPLY_AUTOSEND=off ./tools/ingest/deploy/deploy-clean.sh <prod-0 sha> prod --rollback`. deploy-clean merges `GTM_COMMIT`, `MAGNET_REPLY=off` and `REPLY_AUTOSEND=off` into the env (F21.13);
  3. only if the deploy path is broken: pause the 4 campaigns, then `aws lambda update-function-code --zip-file fileb://<saved zip>` per Lambda, and confirm each CodeSha256.
- **Sales sends:**
  - pause the 4 campaigns in Smartlead, then `sales_campaigns status --to Planning --apply` (Luka);
  - before activation: `unpush` (D18);
  - after activation: `unpush --active-ok` for not-yet-SENT leads (D18);
  - a single mismatched lead is already paused by dispatch (F15.11).
- **Rounds:** the HOLD banners, which stay up after go-live.
- **Config:** re-export. Old versions stay in git. A deleted row is refused (`oc:row_removed`), so in-flight leads keep resolving. The loop never edited Luka's rows (F2.7), so there is nothing of his to put back; its TEST rows are set to Dropped, never deleted.

---

## 7. Open questions (only what the rulings don't answer; a default applies until Luka answers)

**Still open:** none.

**Answered by the newest rulings** (2026-10-26, the last block of the rulings file; applied above)

- **Q5 · May a hook's Subject use the listing name?** No: "Subject lines never use the listing name (rule 11)." Today's sales subject is `{{listing_name}}`; the spec allows only `{{first_name}}` and `{{company}}` in subjects and flags a subject that names the listing (F2, F11).
- **Q8 · Stage 1 batch size.** "The dev test batch is 10 accounts, plus the pair exerciser so every Live pair runs at least once": one batch of 10 accounts (`pick.py --accounts 10`, F6.9), plus `exercise-plan` (F22.10).
- **The test rotation:** "test some other, more compatible combinations". Applied as the who-I-am TEST hook H93, swapped in for H90 before stage 3 together with H92 for H91 (F2, F2.6, F22.10, A129).

**Settled by Luka's 10-26 ruling** (first settled by the coordinator on 2026-10-26; the last block of the rulings file now settles it)

- **Q13 · "2 hooks and 2 magnets" against the coverage rule and both signal hooks.**
  - Coverage needs one signal-none hook for all 4 levels, so only one signal hook can be Live at a time. Phase 1 must still prove both the listing and the hiring plumbing, and the TREG secrets ruling names "the H2 check in Grok rounds".
  - **Settled by Luka (2026-10-26):** "Together they exercise the listing signal, the hiring signal, a no-signal direct hook and a who-I-am hook, plus a no-work magnet and a work-promising magnet. No more than 2 test hooks and 2 test magnets are Live at any one time. They are dedicated TEST rows (H90+, 90+); Luka's rows are never edited." So the test content is dedicated TEST rows the loop creates, never Luka's rows (F2):
    - from Step 1 through stage 2: H90 `TEST · Direct` (signal none) plus H91 `TEST · Slow listing`, with magnets 90 (a yes that needs no work) and 91 (a yes that promises work, delivered as a link within 5 days), ticked 2 x 2;
    - before stage 3, the loop flips H90 -> H93 `TEST · Who I am` and H91 -> H92 `TEST · Hiring leasing agents` (two hooks out, two in), so stage 3 runs H93x90, H93x91, H92x90 and H92x91, and the dev exerciser runs those four pairs before the Grok round (F2.6, F22.10);
    - at no time are more than 2 hooks and 2 magnets Live, and every level L4 to L1 always has an always-fit pair (H90 through stage 2, H93 in stage 3).
  - Revision 4's plan (Luka's H3, H1, H2 with magnets 11 and 24, and the named overwrites of 11 and 24) is withdrawn: it needed edits to Luka's cells (A103).

**Answered since revision 3** (2026-10-26, applied above)

- **Q11 · Dispatch into an ACTIVE campaign:** "Read-back runs right after each push, comparing Smartlead to the approved Attio text. A mismatch pauses that lead before its send; the small send window is accepted." The send-window rule is withdrawn (F15.11).
- **Q12 · Which test rows stay Live after go-live:** moot. "After phase 1 goes live, the HOLD stays until phase 2 content is final. Only the roughly 10-account test rounds run on test content." The test rows stay Live for those test rounds, and no production round runs on them (F25, §5).

**Answered since revision 2** (2026-10-26, applied above)

- **Q1 · Scrapping:** "the agent archives its batches and rejects its drafts in the same turn (PRD default Q1); nothing else" (F24; the cleared status is `none`, F24.2).
- **Q2 · gtm-ingest deploys:** "The loop may deploy both Lambdas … from a clean main commit after dev passes, with rollback zips saved first" (F21, D13).
- **Q3 · In-thread lines:** "No extra Slack lines, not even in-thread" (F19).
- **Q4 · The frame:** `Hi {{first_name}},` / hook line + magnet line in one paragraph / `Best,` / `Luka`, no opt-out line.
- **Q6 · LinkedIn fixes:** committed as-is in their own commit, no Convex deploy (F1.9).
- **Q7 · Sheet edits and the Live flip:** "Claude creates the test rows in the sheet, flips them Live and runs the export during the build, without stopping for Luka" (F2).
- **Q9 · assets.json:** "stays as is for the other lanes; magnet-lane replies take links from the sheet's Follow-up assets" (F16).
- **Q10 · Waiting sales emails against P:** moot. Under one dispatch per round, nothing waits except its own round, as today; revision 2's refusal is withdrawn.

---

## Appendix A · Where this PRD departs from engineering-spec.md (the rulings win)

One line per delta; the detail lives in the feature named. Withdrawn entries keep their number.

- **A1 · Test stages (spec §6.2-§6.4).** Three runs, full lanes (2026-10-26): dev 1 batch nothing sent, then archived; prod Claude Code 10 accounts (as 2a and 2b); prod Grok 10 accounts. Not the spec's "stage 2 dispatches the dev batch of 25".
- **A2 · Canaries (spec §9 Q7, CANARY-1).** Allowed (2026-10-26); new people per stage, never reused (F22).
- **A3 · Hiring hook (spec SIG-H2).** TREG secrets now; the TEST hiring hook H92 Live in stage 3 after the swap, exercised in dev first (F2.6, F22.10, Q13).
- **A4 · No-fit persons (spec §9 Q9).** The Fallback chain via `magnet_fit` (F8.5); `email1:no_pair_fits` is only a safety net.
- **A5 · Luka's approved text (spec DS-1 `per_lead_hold` item 6).** Only the structural split; emails 2-3 checks stay; no content checks on his edit.
- **A6 · Delivery wording (spec RA-4b).** A link, never an attachment, in the gate and refusal texts.
- **A7 · Slack lines (spec RA-2, RA-4b, 🧲 line, RA-2 test 1).** No extra lines, even in-thread (answered 10-26); RA-2 test 1 asserts no 🧲 (F19.5); the parent card gains Hook and Magnet sections (A82).
- **A8 · HOLD banners (spec BASE-0 step 4).** Add `box-batch-prompt.md` and `prompt-for-grok-round.md`; one exception line in all 8 (F25.1).
- **A9 · cursor-oct23a (spec: archive and reject only).** Its picks leave the queue (F1.6), ids from the final plans (F24.3); the old agent is stopped (F1.8).
- **A10 · Every Live pair run through.** The exerciser (A42) and a "not exercised" report that blocks go-live unless Luka accepts it.
- **A11 · Small facts.** Local main 690 behind (spec: 689); the rename to 21 stands; the pause reports are committed (F1.11).
- **A12 · Archive in code (spec PLN-3).** Four refusers plus `reject_drafts.py`; the old F1.5 evidence could never pass (content needs no approval) (F24).
- **A13 · One approval, one dispatch per batch (spec §1.3 step 8, §6.3, §6.4).** Ruled 10-26 (F23). Withdraws revision 2's `DISPATCH_LANES`, `--lanes`, `dispatch:other_pass`, `-dispatch-sales`, `approve_drafts --sales/--all-drafts`, `round.py dispatch --sales`, `sales_approval`, `dispatch_sales`, `gate(pass=)`.
- **A14 · round_dispatch.py joins ORC-CUR** with its test (F23.3).
- **A15 · `push:per_lead_stale` (spec DS-1).** `_batch` == `--batch` and in `rendered_ids` (A79); approve_drafts uses it.
- **A16 · Luka's edits kept on re-render (spec RV-1 7-8).** Detected per A45; `outcome: luka_edit_kept`, a flag, never a stop (F13.8).
- **A17 · open_ids (spec PLN-3).** Until an applied dispatch report or an archive (F23.4); `fill:awaiting_approval` withdrawn.
- **A18 · Canary contract (spec CANARY-1, §7).** Values (A52), the 1-person command after Luka's approved dispatch, labels `e2e-s<k>-canary-review`/`-dispatch`, the account-level exemption, off pool, fill and north star (F22).
- **A19 · Delete sites (spec §2.10).** Three exist today; this phase adds exactly `magnet_list.remove`, `canary-clean`, `reject_drafts --unqueue` (F17.5).
- **A20 · Hiring facts (spec §2.5, §5.3).** facts.py to W3; `hiring_category` in `DERIVED_NAMES`; one set by found_at (F10.8); in every plan call (A80).
- **A21 · Asset references (spec §2.2, §2.4, RA-1).** `[asset <id>]`, derived `assets`, `oc:asset_*` errors and warning; `links()` = sales calendar + named assets (F3, F16).
- **A22 · Criteria value shape (spec §2.4)** frozen as in F3.
- **A23 · Fallback interface (spec §3, §2.7).** `magnet_fit` into `allocate` (F8).
- **A24 · Legacy rows (spec DS-8, §6.2).** One D8 step; Share % from the named rows; Archived, never Planning (F14.7).
- **A25 · Readback (spec DS-8, DS-5).** `html_field` equality, raw subject, `per_lead.sends` gains `email`, `luka_edit`, enumerated from the systems against `report.all('dispatch', B)`; selftest covers `&`, `<`, a triple blank line (F15).
- **A26 · One-line verifier note (spec §2.8, §2.9)** and a format-then-parse test (F11.8, F13.9).
- **A27 · "No link" (spec RA-1).** The model's lines only; the code-built times block keeps the calendar link, starting at `times_from` (A77, A115).
- **A28 · Export home (spec CFG-3, §7, INT-1).** `../gtm-hub-live`; HEAD == origin/main + clean paths, no branch rule; the pull hint (F3, F5.6).
- **A29 · Work-promising test magnet (spec COPY-0).** TEST magnet 91, delivered as a link within 5 days; `oc:promise_over_5_days` (F2, A125).
- **A30 · `oc:row_removed` (spec §2.2, §2.3).**
- **A31 · Delivery draft supersedes an open draft (spec RA-4b step 3 "else skip")** and answers it (F18.10).
- **A32 · F1.2 (spec BASE-0 step 3).** Zip vs tree, commit vs tree, the delta list, the F21.8 smoke.
- **A33 · deploy-clean prod (spec RA-6 step 1).** Ancestor of origin/main; both dev functions at the sha (A70, A85).
- **A34 · Rollback safety (spec §7, RA-2, RA-4b).** Two rules always on; `--supersede-delivery-drafts`; F21.9 deploys `<prod-0 sha>` (A87); switches kept (A60).
- **A35 · HOLD (spec BASE-0).** Banner only (10-26); revision 2's HOLD file, gates, allow lines and `--launch` withdrawn (F25). It stays after go-live (A100).
- **A36 · Known failures (spec TEST-0, DS-3, §10.2).** The BASE-0 pin; "0 new failed" (F8.6, F21.5, A74).
- **A37 · Loop model (spec §5.4).** Evidence in the turn, `digest.sh`, one /goal per step, BLOCKED and WAITING stops (F26).
- **A38 · Slack proof (spec RA-2, RA-4b).** `reply_agent thread`, the F19.1 grep, a fake-Slack count.
- **A39 · Prod list and delivery proof (spec CANARY-1).** Canary 2 forced in stage 2b; the real-date canary is a watch.
- **A40 · `chase --as-of` (spec RA-4b "dev only").** Refused in prod only with `--apply` (F18.8, F18.9).
- **A41 · Approval evidence (spec §7).** Quoted words, Cursor round state; the sheet flip is the loop's write (A75).
- **A42 · Pair exerciser (spec §6.2).** `exercise-plan --stage s1|s3` with `pin_pair` (F22.10, A55).
- **A43 · Repair before activation (spec §6.3).** `unpush [--fix]`; READBACK gates the loop's activation (F15.9, F15.10); D18.
- **A44 · File ownership additions (spec §5.3; revision 4 additions included; revision 5 moves 3 items to the file's real owner, checked on origin/main 4c51b412):**
  - **Moved in revision 5:** `sales_send.readback_lead` to W4 (sales_send.py is W4's file); the `bank_referral` id carry to W5 (`referrals.py:518`), with W6 passing the ids at its call site; `AwsCliStore.get_text` to W7 (`chase.py:754`). `S3Store.get_text` stays with W6 (`reply_handler.py:62`). `events.py` (`slack_alert_blocks`, :461) has no owner, so the card sections stay inside `reply_agent.parent_blocks` (W6). `HOSPITABLE_LINE` is in `cal.py:74` (W7).
  - **W1:**
    - round_dispatch.py and test: the single-dispatch gate, `--rerun` in rerun mode with `dispatch[b].runs`, `push:readback_paused` as a Luka hold, the all-stale gate failure, and the missing/partial review report refusal;
    - `cmd_dispatch` pull and re-exec, and `round.py init --accounts`;
    - round_report.py rule checks and test (F9.6);
    - batch-listings.md window lines (F9.5);
    - AGENT-round.md's set-magnet and activate lines;
    - prompt-for-grok-round.md keeps the single relay form.
    - No `--in-window`.
  - **W2:**
    - pick.py: `open_ids` until dispatched or archived, canary exclusion, the `commit_pick` upstream rule, and `--accounts`;
    - tools/planner: canary exclusion, `magnet_fit`, daily_review exclusion, hiring facts in plan calls, and `sheet demand --day`;
    - v5: `LISTING_RULES` without a window, hiring facts in plan calls, and `email1 prepare --batch`;
    - batch_log canary exclusion.
  - **W3:**
    - facts.py;
    - listings.py (window, `_METHOD`);
    - prepare inputs, facts from `facts_paths`, the fill split, `--batch`, and `prompt_n`;
    - `pin_pair`;
    - `email1:bad_input`.
  - **W4:**
    - approve_drafts.py (stale rule, `per-lead:` line, missing review report refusal) and test;
    - reject_drafts.py (`none`, guard, `--unqueue`) and test;
    - dispatch.sh (time-scoped lookup, dry-check freshness, `--batch`, the missing/partial review report refusal) and test. No window check;
    - dispatch: `--batch`, `per_lead_stale`, `campaign_retired`, `_history` skipping `Never sent`, the per-push read-back and pause with its fence, `push:readback_paused`, and the persisted `per_lead`/`pushed_by_lane` fields;
    - `sales_send.readback_lead` (moved from W5);
    - report.newest/all, `--print` and test;
    - the canary preflight exemption;
    - RV-1: `luka_edit_kept` flag, render `outcome`, fill values, top-level batch, `campaign_mismatch`, and the review report written in `finally`.
  - **W5:**
    - sales_campaigns: `canary` (per-level, donor fallback), `canary-clean`, `exercise-plan`, `unpush` (`--resume`), `set-magnet`, `activate` (after-approval proof, 0-lead skip, re-run), `inspect --lead`, `render-test` (Attio-person refusal, `--force-mismatch`), readback (`Never sent` skip, paused count, ≥1 lead line), and `rows`. No `window-check`;
    - `SmartleadProvider.resume_lead`;
    - the `bank_referral` id carry in referrals.py (moved from W6);
    - canary.py;
    - test_all.py;
    - docs: the runbook auto-reject, set-magnet and activate lines, and the tools/ingest/CLAUDE.md deploy lines.
  - **W6:**
    - `reply_agent thread` (with top-level kind and lead);
    - `--supersede-delivery-drafts` and the supersede;
    - the placeholder rule as `delivery_refusal`;
    - asset tokens;
    - passing the referral ids at its call site;
    - `times_from`, magnet-branch autobook, pointer skip, magnet_yes, the repeat-yes draft, replay registration, the delivery reconcile, the parent card sections;
    - `get_text` on S3Store.
  - **W7:**
    - deploy-clean.sh: ancestor check, both dev functions, `--rollback` prod-0 with the env merge, post-deploy check, switch keep, and the private zip;
    - the deploy.sh guard and `GTM_ZIP`;
    - test_deploy_guard.sh and test_deploy_clean.sh;
    - cal.py `not_before`, and the date-floored link without `HOSPITABLE_LINE` in magnet threads;
    - `get_text` on AwsCliStore in chase.py (moved from W6);
    - fast-reply.md: the rollback order and the replay command.
  - **W0:**
    - the Step-0 commits, `pre-loop-prod`, the loop folder, `../gtm-hub-live`, the pin file, the sha files and the banners;
    - PROBE-0 (including the F14.8 redesign and line 5);
    - the sheet work: the structure edits, the TEST rows and the swap, never Luka's rows; `loops/sales-hook-magnet/sheet_compare.py` (F2.7); and the exports;
    - activation;
    - digest.sh (repeatable vs recorded tags);
    - the go-live banner reword.
- **A45 · Luka-edit detection (spec RV-1 step 8).** The spec's header rebuild never matches; compare `parse_review_email(stored)` with send_vars after `review._norm`, headers never compared.
- **A46 · Batch identity (spec DS-1, RV-1 step 3).** `--batch` required and always passed; `per_lead_hold(batch=, rendered_ids=)`; top-level `batch` (F15.13), set by `email1 prepare --batch` (A106).
- **A47 · One report resolver (spec DS-5, PLN-3).** `report.newest/all`, kinds review and dispatch, applied only, exact stem, by `started`, `--print` (F23.7).
- **A48 · Cursor gate (spec ORC-CUR).** Per-lead picks in `approved`, expected holds listed (F23.3); revision 2's per-pass gate withdrawn.
- **A49 · reject_drafts writes `none`, with an ownership guard** (F24.2).
- **A50 · Fill values (spec DS-1, RV-1 step 4, §2.8).** One `values` dict; RV-1 fills only `{{first_name}}` in subject_1 and email_1, never via `lead_payload`; never `company_name` (F13, F13.11).
- **A51 · Prepare inputs (spec §2.8).** One `by_ids`; facts from `facts_paths`; `campaign_ids[0]`; allocation-row name; the fill split; `review:campaign_mismatch` (F11.9, F13.11).
- **A52 · Canary values (spec CANARY-1).** `11-50`, `In ICP`, `Verified`, Attio persona options; canary.py; a qualify_coded test (F22.1).
- **A53 · Planner rows (spec DS-8).** `target_level` and `niche` set and asserted (F14.7).
- **A54 · Listing window follows the sheet (spec §2.5 "listings.py unchanged").** The union of `listing_days`, default 30/70, the warning (F9.4, F3.11); agent rules too (A83).
- **A55 · Exerciser pins (spec §6.2).** Canaries under `e2e-` labels only, inside the fit options (F22.12).
- **A56 · dispatch.sh lookups (spec DS-5, §6.1).** Time-scoped, a fresh dry check, `NO REPORT`; test_dispatch_sh joins §6.1 (F23.8).
- **A57 · Withdrawn in revision 3** (the sales-pending refusal, Q10).
- **A58 · Readback from the systems (spec DS-8).** The two "not in" counts block "all equal" (F15.2).
- **A59 · Withdrawn in revision 4.** It was revision 3's send-window rule: the whole batch outside the window, and the in-window flag. Replaced by A99.
- **A60 · Switches survive deploys (spec RA-6)** (F21.10).
- **A61 · Withdrawn in revision 3** (the two verdict forms).
- **A62 · Referrals keep the magnet (spec RA-1, RA-2)** (F16.10).
- **A63 · Withdrawn in revision 3** (the "Waiting for you · sales" status).
- **A64 · Stragglers.** An explicit rerun on Luka's word, idempotent, written `-2` (F23.9), with the rerun gate (A110).
- **A65 · Pick commits from the live worktree (spec PLN-3)** (F6.8).
- **A66 · Canaries off the north star** (F22.11).
- **A67 · cursor-oct23a closed fully.** Email and LinkedIn unqueued; people to `none`; F1.4 on origin/main; agent stopped; `cmd_dispatch` pulls (F1.6, F1.8).
- **A68 · Retired campaigns fenced (spec DS-6)**, paused or resumed (F15.12).
- **A69 · Asset tokens (spec RA-1 `block()`)** replaced before the prompt, guarded after (F16.11).
- **A70 · Prod deploy needs the dev sha (spec RA-6)** on both dev functions; `--rollback` only `<prod-0 sha>` (F21.7).
- **A71 · Read-only re-checks (spec §5.4).** Two read-only invoke kinds allowed.
- **A72 · Live negatives can't open doors** (F14.4, F3.6).
- **A73 · Loop-scoped diffs.** The trailer; LOOPDIFF in F11.1, F16.8, F17.5, F19.1, F20.2, F20.3.
- **A74 · Label-level pin at Step 0, full mode (spec TEST-0, §6.1).** `--fast` never gates.
- **A75 · F2.4 evidence.** The loop's write, before-and-after reads, STALE, the export commit.
- **A76 · F16.3 timing (spec RA-2).** `max(REPLY + 180 s, receipt + 30 s)` ± 60 s; 180-330 s a watch; `dev_relay` first.
- **A77 · Call times from the Reply context (spec RA-1, cal.py).** Ruled 10-26: `times_from`, `Cal.days(not_before=)`, draft when missing or past, no rule in code (F16.12).
- **A78 · Subject and magnet-line fill split (spec §2.8 `frame`, RV-1 step 4)** (F13.11).
- **A79 · `rendered_ids` and `luka_edit_kept` (spec DS-1, RV-1).** From `report.review.renders`; rows carry `outcome`; a flag in `REVIEW_FLAGS` (F13.8, F15).
- **A80 · Hiring facts in the final plan (spec §1.3, v5, batch.py)** (F8.8).
- **A81 · `Never sent` in dispatch history (spec DS-1)** (F15.14).
- **A82 · Parent card Hook and Magnet sections (spec RA-2 `parent_blocks`).** Ruled 10-26 (F16.16).
- **A83 · Window in agent rules and the auto-reject (spec §2.5, ORC-CUR round_report)** (F9.5, F9.6).
- **A84 · Stage-1 isolation (spec §6.2)** (F22.13, F24.4).
- **A85 · Both Lambdas checked after deploy (spec RA-6)** (F21.3, F21.12).
- **A86 · deploy.sh guard (spec RA-6)** and the digest's deploy-drift line (F21.11, F26.1).
- **A87 · True pre-loop rollback point (spec RA-6, §7).** `<base sha>` carries the delta; `--rollback` deploys `pre-loop-prod` (F1.10, F21.9).
- **A88 · Magnet-branch reply rules (spec RA-2)** (F16.13 to F16.15).
- **A89 · Delivery reconcile (spec RA-4b `_magnet_step`)** (F18.11).
- **A90 · Loop folder on main, zips outside git (spec §5.4)** (F1.11, F1.3).
- **A91 · Verifier return and mutation checks (spec §5.4)** (F26.4, F26.5).
- **A92 · Cursor writer/verifier proof (spec ORC-CUR)** (F11.5).
- **A93 · WAITING stops; stage 2 as 2a and 2b (spec §5.4)** (F26.6).
- **A94 · Test content (spec COPY-0).** The loop's own work; 2 hooks and 2 magnets; the swap (F2, Q13). Since revision 5 it lives in dedicated TEST rows (A125).
- **A95 · Activation (spec §2.11 "Luka activates in the UI, never code").** The loop, via `activate`, after READBACK and Luka's first approved dispatch (F14.4, D7).
- **A96 · Legacy campaigns (spec §2.11, DS-6).** Paused 10-26; the paused-reply probe; resume with leads paused on failure (F14.8).
- **A97 · LinkedIn fixes (spec §9 Q6).** Committed below base, no Convex deploy (F1.9).
- **A98 · Withdrawn in revision 4** (the go-live Live set, Q12): moot, because the HOLD stays after go-live (A100).
- **A99 · Per-push read-back and pause (spec DS-1, DS-8, §6.3, §6.4).** Ruled 10-26 (Q11 answered; replaces A59).
  - `sales_send.readback_lead` runs right after each `add_lead`, with one 5-second retry and failing closed.
  - A mismatch gives `pause_lead` (fenced to the 4 magnet names and `dev-e2e/`), outcome `Paused`, `push:readback_paused`, `per_lead.paused`, and `PER-LEAD paused <n>`.
  - A failed pause gives `!!!`, stops further per-lead pushes, and exits non-zero.
  - `resume_lead`, `unpush --fix --resume` and `render-test --force-mismatch` are new.
  - No `DISPATCH_IN_WINDOW`, `--in-window`, `window-check` or window WAITING stop (F15.11).
- **A100 · HOLD after go-live (spec §10 done-statements).** Ruled 10-26: the banners stay, reworded with a `Phase 1 live` line; "Sales relaunched", the Grok "rounds are back" message, the real-P handback and the Q12 re-export are dropped; D16 and D17 move to phase 2 (F25.3, §5).
- **A101 · `set-magnet` (spec: none).** Ruled 10-26: dry by default, refusals, send_vars ids plus emails 2-3 plus the `Pair:` line, and after dispatch the enrollment ids, the thread cache and the list entry, with Smartlead fixed through `unpush --fix` (F13.12).
- **A102 · No new API usage (spec §1).** Ruled 10-26: the finder's OpenRouter calls stay; a LOOPDIFF grep proves nothing new (F11.1).
- **A103 · Withdrawn in revision 5** (revision 4's named sheet overwrites of magnet 24's Criteria and magnet 11's Levels and Who it's for). The loop never edits Luka's rows; the test content is TEST rows (A125). Magnet 24's shifted cells only warn while it is Idea, and F2.7 now means "Luka's rows untouched". Spec COPY-0's "magnet 24's shifted row" repair is not done by the loop.
- **A104 · Test-round size (spec PLN-3).** `pick.py --accounts N`, split evenly, default 12/13; `round.py init --accounts N`; one batch of 10 per test round (F6.9, Q8).
- **A105 · Persisted report fields (spec DS-1, DS-5).** Data sits under `report`; dispatch persists `per_lead` and `pushed_by_lane`; every reader reads `d['report'][…]`; the F23.6 and F13.2 commands are corrected (F23.10).
- **A106 · Batch label into prepare (spec §2.8, ORC-CC, ORC-CUR).** `email1 prepare --batch B` is required; top-level `batch` is a string; the chunk number is renamed `prompt_n` (F11.10).
- **A107 · Reply stores read text (spec RA-1 `load(store, key)`).** `get_text` on S3Store, AwsCliStore and the test store, with the env prefix (F16.17).
- **A108 · READBACK counts (spec DS-8).** Skips `Never sent` (printed as `unpushed`); a `paused` count; "all equal" needs at least 1 lead line (F15.15, READBACK).
- **A109 · Missing or partial review report (spec RV-1, DS-1).** The report is written in `finally` with `partial`; dispatch, the gate and approve_drafts refuse; a same-batch pick missing from rendered_ids fails the gate, so "every per-lead pick stale" can no longer pass silently (F23.11).
- **A110 · Cursor rerun gate (spec ORC-CUR).** Rerun mode counts earlier pushes and `already_enrolled`; `dispatch[b].runs` keeps the first `at` (F23.3, F23.9).
- **A111 · Activation details (spec §2.11).** It skips a campaign with 0 leads, can be re-run, stage 2a pushes a canary per empty level, and later test rounds re-run it when a campaign is still DRAFTED (F14, F14.4).
- **A112 · After-approval guards (spec CANARY-1, §2.11).** The activate and canary guards need an applied non-`e2e-` dispatch report started after the campaigns' `created_at` with a `per_lead` section, so October's 354 old reports can't satisfy them (F14.4, F22.7).
- **A113 · Repeat yes (spec RA-2 test 10 "no-op").** "Successful registration" means created this turn; a repeat yes becomes a draft with the dates unchanged (F16.18).
- **A114 · Missed yes (spec RA-2).** `replay --apply` registers from the original reply time; fast-reply.md names it; the fallback alert is unchanged (F16.19).
- **A115 · Date-floored calendar link (spec RA-1, cal.py).** The link carries Cal.com's `month`/`date` for times_from, with no `HOSPITABLE_LINE` in magnet threads; checked by hand in PROBE-0 line 5 (F16.12).
- **A116 · Delivery drafts in the digest (spec RA-4b "after send_refusal").** `delivery_refusal` is a separate check, never inside `send_refusal` (F18.12).
- **A117 · F14.8 probe (spec PROBE-0 line 4).** S3 webhook markers instead of log lines; three legs (campaign and lead paused; lead paused in an ACTIVE campaign; an active control), each with one Google and one Microsoft sender, with 15- and 75-minute windows; an outbound leg; resume the legacy campaigns only when the first leg fails and the second passes; BLOCKED when the lead pause or outbound fails (F14.8).
- **A118 · Private deploy zip and rollback env merge (spec RA-6).** `GTM_ZIP` in a private temp dir; under `--rollback`, `/tmp/gtm-ingest.zip` is removed first and the merge writes `GTM_COMMIT`, `MAGNET_REPLY=off` and `REPLY_AUTOSEND`; the drift line accepts prod-0 after a rollback (F21, F21.12, F21.13).
- **A119 · Recorded vs repeatable digest lines (spec §5.4).** Recorded criteria print from their evidence file; the summary adds RECORDED; the F17.3 Re-check reads history (F26.1).
- **A120 · F19.2 reader.** Top-level posts print kind and lead; only new kinds and extra canary posts count (F19, F19.2).
- **A121 · P lives on the month tab (spec §6.2).** The P-CELLS read through `sheet.read_demand`; restored after the last test round (F22.6).
- **A122 · Send-window margin (round-4 gap).** Moot, because the window rule is withdrawn (A99).
- **A123 · Canary donors (spec CANARY-1).** The stage batch's verified file first, then the newest exerciser verified file; same pair, same level where possible (F22).
- **A124 · Delivery and repeat-yes in the Slack proof (spec RA-2 test 1).** F19.5 adds the repeat yes; F18.12 adds the digest listing.
- **A125 · Dedicated TEST rows (spec COPY-0; CFG-1 "fill H1=listing, H2=hiring, H3=none, H4=none, H5=listing").** Coordinator decision 2026-10-26, inside the "Claude creates the test rows" and "2 hooks and 2 magnets" rulings:
  - the loop creates hooks H90 `TEST · Direct`, H91 `TEST · Slow listing`, H92 `TEST · Hiring leasing agents` and H93 `TEST · Who I am`, magnets 90 `TEST · Walkthrough link` (no work) and 91 `TEST · Custom after-hours check` (work, a link within 5 days), and asset 90 `TEST · Demo walkthrough`, under a second `SALES` section row at the bottom of each tab;
  - 2 x 2 ticks, all 4 levels covered by H90; H92 replaces H91 and H93 `TEST · Who I am` replaces H90 before stage 3 (A129);
  - Signal is filled on the TEST rows only; Luka's rows (H1-H8, magnets 1-24, his assets) are never edited, proven by a keyed before-and-after compare (F2, F2.2, F2.7, F3, Q13).
- **A126 · The Slack reply alert sections as a done statement (spec §10).** Ruled 10-26: the parent card's Hook and Magnet sections with the sheet names, live in dev and prod, unchanged for leads without ids. Done-statement 9 (F16.16, §5).
- **A127 · File ownership moves (spec §5.3).** `readback_lead` to W4, the `bank_referral` carry to W5, `AwsCliStore.get_text` to W7; the card sections stay in `parent_blocks` (A44).
- **A128 · Revision 5 assembly.** Revision 3's full text plus revision 4's tail (§4 to A124), with the round-4 fixes written into F1-F26: F2.7 (redefined), F6.9, F11.10, F13.12, F15.11 (redefined), F15.15, F16.17-F16.19, F18.12, F21.13, F23.10, F23.11, and the rewritten F14.4, F14.8, F19.2, F22.6, F25.3, F26.1.
- **A129 · The newest 10-26 rulings (spec COPY-0, §6.2, §9).** Q5 answered (subjects never name the listing, rule 11) and Q8 answered (dev batch of 10 plus the exerciser). The TEST rotation gains H93 `TEST · Who I am` (signal none, L4 to L1, Subject `leasing calls`, created as Idea, ticked with 90 and 91); Q13 is settled by this ruling; before stage 3 H90 and H91 go to Idea and H92 and H93 go Live, so stage 3 runs H93x90, H93x91, H92x90 and H92x91 and the s3 exerciser runs those four. Still 2 hooks and 2 magnets Live; no code change (TEST rows are ordinary rows) (F2, F2.2, F2.6, F22.10, §5).
