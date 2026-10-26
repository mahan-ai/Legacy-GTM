> SUPERSEDED by done-statements.md (revision 5). Kept for history.

**Phase-1 done-statements: sales hook x magnet (9 statements)**

Sources: rulings and spec in `/Users/lukaeric/.superset/projects/gtm-hub/loops/sales-hook-magnet/spec/`. Feature criteria F1–F26 come from PRD revision 3 at `/private/tmp/claude-501/-Users-lukaeric--superset-projects-gtm-hub/a9be9c6c-d97e-4074-8666-2e1b1a160913/scratchpad/prd-r3.md`, which has 207 criteria. Revision 4 adds 12 criteria that are not on disk in full: F2.7, F6.9, F11.10, F13.12, F15.15, F16.17–19, F18.12, F21.13, F23.10 and F23.11. I mapped those from the Appendix A lines A99–A124, plus the rev-4 versions of F14.8, F15.11, F22.6, F25.3 and F26.1.

Two notes that apply throughout:
- **ENV** = `cd ../gtm-hub-live && git pull --ff-only -q && set -a && . ./.env && set +a`.
- **Shared checks** PERSON, ENROLL, HISTORY, THREAD, SLACK, READBACK, LAMBDA and LOOPDIFF are as defined in the PRD.

---

**DS1 · The safe base exists and is recorded.** Independent (root).
- **Check:**
  - The base commit:
    - `git fetch -q origin; B=$(git show origin/main:loops/sales-hook-magnet/evidence/BASE-0/base-sha.txt)`
    - `git log origin/main --format='%h %cI %s' -- tools/ingest/call_prep.py | tail -1`
    - `git merge-base --is-ancestor $(git log origin/main -1 --format=%h -- tools/linkedin/convex/send.ts) $B && echo below-base`
  - The pre-loop prod tree: `git rev-parse origin/pre-loop-prod` and `prod-0-sha.txt`.
  - The F1.2 a/b/c diffs.
  - Rollback zips: `ls -l $HOME/gtm-hub-rollback/BASE-0/*.zip; aws s3 ls s3://<bucket>/rollback/BASE-0/`, and the `.zip` count in git.
  - The loop folder listing, and the commit of the pause report.
  - The live worktree: `git -C ../gtm-hub-live rev-parse --abbrev-ref @{u}; test -L ../gtm-hub-live/.env && echo env-linked`.
  - The pin: `git show origin/main:tools/test_known_failures.json`. Then test_all in full mode on a `$B` worktree must print exactly the pinned labels as KNOWN.
  - `git show origin/main:loops/sales-hook-magnet/evidence/PROBE-0.md`.
  - cursor-oct23a:
    - its archived keys;
    - dry `reject_drafts.py 2026-10-06 cursor-oct23a-b1..b4`;
    - dry `--unqueue`;
    - `DRY_ONLY=1 dispatch.sh` for each of b1–b4;
    - the round-state `dispatch, approval`;
    - `pick.py --pool-only --today <T>`.
  - `sales_campaigns inspect --env prod --legacy`.
- **Evidence:**
  - the base sha, with call_prep on origin/main and `below-base`;
  - the two prod-0 shas equal;
  - packaging-only diff lines;
  - 2 zips locally and 2 in S3, with 0 in git;
  - `origin/main` and `env-linked`;
  - the KNOWN labels;
  - 5 PASS/FAIL lines, plus the F14.8 before/after lead counts if line 4 failed;
  - `['cursor-oct23a-b1'…'b4']`;
  - `cleared now 0 | read-back {'none': N}`;
  - `Email 0 of n · LinkedIn 0 of n` for each batch;
  - `REFUSED … archived`, exit 2;
  - `{} None`;
  - `held back as in an unsent round: 0`;
  - legacy campaigns with 0 leads in sequence;
  - Luka's or Grok's quoted words that the old agent is stopped.
- **Covers:** F1.1–F1.11 (F1.7 through F6.5/F24.2), F3.8, F6.5, F14.8, F24.4 (the cursor-oct23a part), PROBE-0 lines 1–5 (line 5 is F16.12's calendar link), the chase baseline record, and F25.1 (the Step-0 state; its end state is in DS9).
- **Gated:** F1.8(a), asked in the stage-1 BLOCKED stop.
- **WAITING:** the PROBE-0 Microsoft leg, up to 75 minutes.

---

**DS2 · The config chain is FRESH and the test set is valid.** Depends on 1 and 3 (the config code merged).
- **Check:**
  - ENV; `python3 -m tools.ingest.outreach_copy check --s3; echo exit=$?`
  - a dry `outreach_copy export; echo exit=$?`
  - git and both S3 copies: `git show origin/main:context/strategy/outreach-copy.yaml | shasum -a 256`, the same for dev and prod S3, and `git log -1 --format='%h %s' origin/main -- context/strategy/outreach-copy.yaml`
  - `aws lambda invoke --function-name gtm-reply-agent --cli-binary-format raw-in-base64-out --payload '{"kind":"outreach_copy"}' /dev/stdout`, compared with `outreach_copy show --version-only`
  - `env -i PATH="$PATH" HOME="$HOME" python3 -m tools.ingest.outreach_copy show --level L4`
  - F4.2 (import probe), F4.3 (contract-doc grep), F3.5 (tamper check)
  - F2.1 and F2.2 header reads with gsheets
  - `cat evidence/sheet-overwrites.md`
  - F3.6 live negative against the nonexistent bucket
- **Evidence:**
  - `outreach copy: FRESH oc-…`, `s3 dev: match`, `s3 prod: match`, `exit=0`
  - `live: 2 hooks · 2 magnets` and `coverage: L4 ok · L3 ok · L2 ok · L1 ok`
  - pair lines: H3x11, H1x11 and H1x24 through stage 2; H3x11 and H2x11 after the swap
  - each Live magnet's asset line; no `oc:promise_over_5_days`
  - `DRY RUN … unchanged`, and 3 equal hashes
  - the commit subject `outreach copy export oc-…`
  - the Lambda shows `"ok": true` with a version equal to `show`, and its LastModified is unchanged
  - the recorded F2.4 and F2.6 reads before and after, the write, `STALE` exit 2, the Cursor check printing bad, then FRESH
  - headers ending `Signal` and `Link`; N3:N7 reads listing, hiring, none, none, listing
  - the F2.7 old values
  - `ERROR config:tampered`, exit 1
  - `[]`, a count ≥2, and S3 LastModified unchanged
- **Covers:** F2.1–F2.5, F2.7, F3.1, F3.3–F3.6 (live), F3.8, F4.1–F4.3, F5.1, F5.2, F7.2, F14.5, F16.1.
- **Needs eyes (Luka):** the wording of the test copy cells.

---

**DS3 · All code is on main sha C, green against the pin, and every guard is proven.** Depends on 1 (the pin).
- **Check:**
  - In a clean worktree of C: `python3 -m tools.test_all && python3 -m tools.ingest.test_sales_chain`.
  - F26.4 mutation check for each guard:
    - make a scratch worktree;
    - switch the guard off with a one-line diff;
    - the named test must fail with a non-zero exit;
    - the unmodified run passes;
    - remove the worktree.
  - Invariants:
    - F11.1: `git grep -n -i -E 'anthropic|openrouter|api\.openai|complete_json|messages\.create' origin/main -- tools/research/email1*.py tools/research/hiring.py tools/planner/pairs.py tools/ingest/outreach_copy*.py tools/ingest/sales_send.py`, plus a LOOPDIFF grep showing no new API calls (A102).
    - LOOPDIFF on `context/reply-agent/` (F16.8), the delete sites (F17.5), the Slack post sites (F19.1), the hooks-pipeline agents (F20.2), and `tools/linkedin/convex` with `npx vitest run` (F20.3).
    - The F9.5 window grep.
    - The F12.1 and F12.2 openers counts and the `model:` lines.
    - F21.1 `syntax-ok`; F21.6 count `1`.
    - The deploy guard and deploy-clean suites (F21.11–F21.13), plus the tools/ingest/CLAUDE.md deploy lines.
    - The F14.4 live negative: `sales_campaigns activate --env prod --campaign-id 999999999 --apply`.
    - F22.1: render-test to `someone@example.com` is refused.
    - F18.9: dry `chase --as-of` on the base worktree vs the live one, diffed.
    - The F26.1 digest grep.
- **Evidence:**
  - `ALL GREEN: <N> passed, 0 new failed, <k> known (BASE-0 pin) across <S> suites`
  - `sales chain: 9 checks passed`
  - for each guard: the diff line, the failing case and the non-zero exit, then a clean pass
  - empty greps and LOOPDIFFs (other sessions' commits are listed and never counted)
  - `REFUSED: campaign 999999999 not found`, non-zero
  - the chase diff empty, or only canary lines
  - the VERIFY blocks (F26.5)
- **Covers:**
  - F1–F7: F1.8(b), F3.2, F3.6 (fake-git cases), F3.7, F3.9–F3.11, F5.3–F5.6, F6.1, F6.6 (withdrawn), F6.7, F6.8 (test), F6.9 (test), F7.1, F7.3.
  - F8–F12: F8.1, F8.2, F8.4–F8.7, F8.8 (tests), F9.1 (PLN-2 cases), F9.4–F9.6, F10.4, F10.5, F10.8, F11.1, F11.6, F11.8, F11.9, F12.1, F12.2 (tests).
  - F13–F17: F13.5–F13.11, F13.12 (selftest), F14.4, F15.5, F15.8, F15.9 (selftest), F15.11 (tests), F15.12–F15.15, F16.6, F16.7, F16.8, F16.10–F16.19 (tests), F17.5.
  - F18–F21: F18.1, F18.5, F18.8–F18.12 (tests), F19.1, F19.3, F19.5, F20.1–F20.3, F21.1, F21.5, F21.6, F21.11–F21.13.
  - F22–F26: F22.7–F22.9, F22.11–F22.13 (selftests), F23.1–F23.5, F23.7–F23.11, F24.1–F24.3, F26.1 (grep), F26.4, F26.5.
- This statement is also the fence: nothing dispatches until it holds (F24 and `push:campaign_retired`).

---

**DS4 · The prod send structures exist and are wired.** Depends on 1 (the F14.8 result and inspect-before) and 3. The ACTIVE flip happens in DS7.
- **Check:**
  - ENV; `python3 -m tools.ingest.schema apply` (dry)
  - `python3 -m tools.ingest.magnet_list schema`
  - `python3 -m tools.ingest.sales_campaigns inspect --env prod`
  - `inspect --env prod --legacy > /tmp/after.txt; diff loops/sales-hook-magnet/evidence/INT-1/inspect-before.txt /tmp/after.txt`
  - `campaign_reconcile … --only <4 names> --routing-only`
  - `sales_campaigns rows`, plus a dry planner plan
  - `sales_campaigns campaigns --env dev`
  - the F14.6 render-test, read with InboxKit
  - the F15.9 dev leg on `unpush-check`
  - the F15.11 dev leg on the ACTIVE `dev-e2e/sales/readback-check`: `render-test --force-mismatch`, then `unpush --fix --resume`
- **Evidence:**
  - `no_changes`; `{'list': 'present', 'created': [] …}`
  - 4 lines: `status DRAFTED|ACTIVE · delays [3, 5, 0] · subjects [{{subject_1}}, '', ''] · bodies [{{email_1}}, {{email_2}}, {{email_3}}] · senders 138 (diff vs 4086413: 0) · bcc crm@naironai.com · plain_text True · tracking off · window …`
  - settings equal to 4086413
  - the legacy diff empty, or only the F14.8 PAUSED→ACTIVE lines, with 0 leads in sequence
  - 9 row lines:
    - the 4 magnet rows Live, with target_level, niche `Property Management`, Share % copied, the required vars and the Fallbacks;
    - the 5 legacy rows Archived;
    - Luka's D8 words quoted.
  - the dry plan shows 0 `fill:held_planning` on sales rows
  - the dev seed thread: 3 messages in step 1's thread, with no `<p>`, `{{` or dash
  - `removed`, `re-pushed`, `fixed`, `keys 4 · … all equal`
  - `PER-LEAD paused 1` with `push:readback_paused`, then the lead resumed and equal
- **Covers:** F14.1 (structure), F14.2, F14.3, F14.6, F14.7, F15.9 (dev), F15.11 (dev leg), F15.14 (dev line), F17.1, F20.5.
- **Gated:** D8.

---

**DS5 · Both prod Lambdas run one origin/main sha that ran in dev; the switches and the rollback are proven.** Depends on 3. The prod part also depends on 6.
- **Check:**
  - LAMBDA for gtm-ingest, gtm-reply-agent, gtm-ingest-dev and gtm-reply-agent-dev
  - `unzip -l <saved new zip> | grep -c call_prep.py`
  - `ls $HOME/gtm-hub-rollback/*/; aws s3 ls s3://<bucket>/rollback/ --recursive`
  - the three F21.7 dry runs, and the F21.2 dry deploy
  - the recorded F21.8 dev smoke, F21.9 dev rollback rehearsal and F21.10 switch keep
  - `python3 -m tools.ingest.reply_agent health --env prod`
  - the digest's deploy-drift line
- **Evidence:**
  - On both prod functions: `commit` equal, on origin/main, and equal to both dev functions' commit (or the same shipped tree); `sha` equal and equal to the built zip; `magnet: on`; `call_prep: on`; today's LastModified.
  - call_prep count ≥1; 2 zips per deploy, older than the deploy, none in git.
  - `not on origin/main` and `has not run in dev`, both non-zero with no AWS write; then `gtm-ingest-dev runs <sha>: ok` and `gtm-reply-agent-dev runs <sha>: ok`.
  - F21.8: HTTP 200, the bands 5 out and 40/300 in, the no-op line, and the delta list.
  - F21.9: `superseded <n> delivery drafts`; dev shows `autosend: off` and commit = prod-0; the `superseded` refusal; packaging-only diff; dev back on C.
  - F21.10: `MAGNET_REPLY off (kept: live value)`, the `--switch-on` refusal, then restored.
  - F21.13: the private zip and the rollback env-merge lines.
  - health shows no new `*_failed`; deploy-drift PASS.
- **Covers:** F16.7 (live), F16.9, F21.2–F21.4, F21.7–F21.10, F21.13 (live), and D13 run.

---

**DS6 · Stage 1: a dev Claude Code batch ran the whole chain with nothing sent to prospects, then was archived.** Depends on 2, 3, 4 and 5 (dev).
- **Entry:** one BLOCKED stop for D9, D8 and F1.8(a); Luka's words are quoted before the pick (F25.2).
- **Check and evidence:**
  - **The pick and the tables:**
    - `pick.py --apply --accounts 10` prints the re-pick line, `FRESH`, and no `pairs preflight` line.
    - `PYTHONPATH=. python3 context/process/workflows/batch/email1_tables.py --batch <B1>` gives the pair and person tables. Hook counts in each group differ by at most 1, and it prints `Email 1 rules: 0 hits`.
    - A 3-row listing excerpt, plus the p2 facts-needed excerpt.
  - **The writer and verifier run:**
    - the F11.2 prompt head;
    - the F11.3 script prints `people N bad 0`;
    - two distinct agent ids for `email1-write` and `email1-verify`;
    - a status count of verified and stopped, each stop with a reason;
    - `balanced: true`;
    - the verified file's top-level `batch` equals B1;
    - the F4.4 grep prints nothing.
  - **Attio approval:**
    - PERSON for each Live pair: exactly the 9 send_vars keys, the 3 header lines, then `Subject:`, then `Hi <First>,`.
    - `report newest --kind review --batch <B1> --print stages` gives a rendered count equal to the verified count.
    - The Attio "To approve" count, with Luka's confirmation quoted.
    - The `luka_edit_kept` list if anything was re-run.
    - `set-magnet` on one exerciser canary, dry then applied; PERSON shows the new ids, emails 2-3 and the Pair line.
  - **Render-test threads:** one per (level, Live pair), sent to `lukaeric+e2e-d1-<lvl>-<pair>@naironapp.com`. Each has 3 messages whose text equals send_vars.
  - **F22.10 exerciser:** `exercise-plan --stage s1` gives 1 verified row per Live pair, equal to its `pin_pair`, with 0 hits. Each pair gets a 3-message thread and a yes, at least one on an L1 or L2 seed. Any pair it can't run is listed as "not exercised".
  - **The dev_relay loop and the dev replies:**
    - each yes, including one from an L1 or L2 seed:
      - HISTORY shows REPLY then SENT within `max(REPLY+180s, receipt+30s)` ±60 s;
      - THREAD shows `times_from` equal to `deliver_by`, and the first offered time on or after it;
      - the only link is the sales calendar with `month=…&date=…`, and the text never says "attached";
      - THREAD shows `auto_sends: 1`;
      - SLACK shows `Scheduled · goes out ~<t>` with a thread_ts.
    - The cost question, `That's not our listing.` and `Who are you?` each become a draft card.
    - A repeat `yes thanks!` becomes a draft with the dates unchanged.
  - **The chase:**
    - `chase --env dev --apply --as-of <draft_due>` gives `magnet: drafted <id>`, a draft card holding `[MAGNET LINK]` with Send and Edit, and THREAD `drafted`.
    - A Send invoke gives `"status": "magnet_link_missing"`, no new SENT, and the in-thread warning.
    - Edit plus Send gives `sent`, the email in the same thread, THREAD `via send` and `answer==delivered: True`.
    - `touch 1 due` lands at delivery + 2 workdays.
    - In the open-draft case, the old draft is superseded and its question answered.
    - **Headline:** THREAD dev prints `delivered send True` with `auto_sends 1`.
  - **The Slack reader:** SLACK dev prints one line per message (F19.4).
  - **Isolation:** `aws logs filter-log-events --log-group-name /aws/lambda/gtm-reply-agent --filter-pattern '"+e2e-"' --start-time <s1 start>` returns 0 lines. gtm-ingest shows only `events:unknown_person` or the quiet path for the dev-e2e campaigns.
  - **Archive:**
    - B1 and `e2e-s1-x` are archived on origin/main.
    - `reject_drafts --apply` prints `cleared now <n> (hook_status -> none) | read-back {'none': N}`.
    - `--unqueue --apply` prints `Email 0 of n · LinkedIn 0 of n`.
    - DRY_ONLY on B1 is REFUSED.
    - The transcript has no real `dispatch.sh` and no `linkedin_approve_queue --apply`.
- **Covers:**
  - F4.4, F6.1, F6.9, F7.2 and F8.3 (live);
  - F9.1 (the real file), F9.2, F9.3;
  - F11.2–F11.5, F11.7, F11.10;
  - F13.1–F13.3, F13.8 (live), F13.12 (live part 1);
  - F16.3, F16.4, F16.5, F16.12, F16.14 and F16.18 (dev);
  - F18.3–F18.7 (dev), F18.10 (live), F19.4;
  - F22.6 (stage-1 record), F22.10 (s1), F22.12, F22.13 (live);
  - F24.4 (stage 1), F25.2 (s1).
- **Needs eyes (Luka):** his quality read of the drafts, recorded in his own words.

---

**DS7 · Stage 2: a prod Claude Code round of about 10 accounts dispatched every lane after Luka's one approval.** Smartlead holds exactly the approved text, the 4 campaigns are ACTIVE, and the canary legs are proven and cleaned. Depends on 4, 5 (prod) and 6.
- **Gated:** D9 and D10. D18 only if he scraps or a lead needs an unpush.
- **Check and evidence:**
  - **Entry:**
    - the DS5 prod lines;
    - F16.1 and F16.9 green;
    - Luka's launch line quoted;
    - the P values before and after the test-day change.
  - **The pick:**
    - `re-pick: any past firm (Luka 2026-10-25); held back as in an unsent round: <n>`, and `b1: <N> accounts (…; <k> re-picked…)`;
    - the find list has exactly N−k lines;
    - `0 picks contacted inside 90 days`, plus the ledger counts;
    - `git: pick files committed and pushed to main`, plus a commit `<B>: accounts picked`.
  - **Before dispatch:**
    - PERSON shows `hook_status: draft`, and the pool-only pick counts B as held;
    - the report greps for `Config: outreach copy oc-`, the hook x magnet header and `Email 1 rules`, and the two required tables at the end.
  - **Luka's verdict:** quoted with its time. He edits at least one email 1. Any magnet swap he names goes through `set-magnet`.
  - **Dispatch:**
    - `approve_drafts.py <PD> <B> --apply`, plus its `per-lead:` line.
    - DRY_ONLY prints `PER-LEAD n would push · rejected r · invalid 0 · magnet repeat 0 · stale 0 · campaign_retired 0`, where n + r = the rendered sales picks. Every sales key has use_case `magnet`, and the legacy campaigns get 0.
    - `dispatch.sh` prints `PER-LEAD paused 0`.
    - `writeback.py <T> --apply && batch_log.py verify --day <T>` prints `0 mismatch(es)`.
    - The other lanes' pushes equal their allocation, and HISTORY shows a podcast SENT row.
    - `report newest --kind dispatch --batch <B>` shows one applied report, with `per_lead` and `pushed_by_lane` under `report`.
  - **READBACK `<B>`:**
    - every line reads `keys 4 · subject equal · email_1 equal · email_2 equal · email_3 equal · _keys none`;
    - at least one `luka_edit: yes`;
    - `enrolled, not in Smartlead: 0`, `in Smartlead, not in any report: 0`, and paused 0;
    - PERSON shows his edit; ENROLL ids equal the send_vars ids;
    - approval time < report `started` < enrollment `created_at`.
  - **Canaries:**
    - `dry: PER-LEAD 1 would push · 0 other`, then `canary <email> → <campaign> enrolled <id>`;
    - one canary per empty level and per uncovered Live magnet, with at least one at L1 or L2;
    - the swap canary gets `set-magnet` plus `unpush --fix`;
    - READBACK `e2e-s2-canary` is all equal;
    - the canary records hold their frozen values;
    - the north-star line before the canary leg.
  - **Activation (by the loop, one turn):** both READBACKs all equal, then `sales_campaigns activate --env prod --batch <B> --batch e2e-s2-canary --apply`, then inspect shows `status ACTIVE` ×4.
  - **WAITING:** a stop until the send window opens, with the time taken from inspect.
  - **2b:**
    - **Step 1 sent:** HISTORY shows a SENT step 1 for each campaign used and each canary.
    - **Seed placement:** a table of campaign × seed × folder (reported, never a fail), and `grep -c run_inbox_placement_test` = 0.
    - **Canary yeses:**
      - "on it" as in F16.3 and F16.4, with the 180–330 s window as a watch;
      - an L1 or L2 canary gets a SENT row;
      - the first SLACK line reads `Hook: <id> · <name>` / `Magnet: <id> · <name>`;
      - `magnet_list show` holds all 8 values, with deliver_by = yes + 5;
      - a dry chase prints `Waiting on the magnet`;
      - a repeat yes becomes a draft.
    - **Canary 2:**
      - `reply_agent magnet-draft --env prod --lead <c2> --apply` → `magnet: drafted` and stage `Draft in Slack`;
      - a dry `reply_agent digest --env prod` lists it;
      - the Send invoke gives `magnet_link_missing`;
      - Edit plus Send gives `sent` and `via send`, and the list entry is gone.
    - **Slack:** every canary line has a thread_ts, and the top-level list shows only parent cards.
    - **Test leakage:** Dev tests tab rows, plus `call_prep skipped:e2e` log lines.
    - **Cleanup and counts:**
      - `canary-clean` dry, then applied → `0 canary entries` (the kept canary is excepted);
      - `writeback.py <T> --adjust Email:sales=-<N> --note 'e2e canaries' --apply`, then verify prints 0 mismatches;
      - the north-star count is unchanged.
    - **Resolution:** `reply_agent magnet-check --env prod --campaign <4 ids>` → `N leads · N resolved (enrollment N / send_vars 0) · 0 missing · 0 unknown magnet`, and health again.
- **Covers:**
  - F6.2–F6.4, F6.8, F6.9, F11.10 (live), F12.4, F13.4, F13.12 (live part 2);
  - F14.1 (ACTIVE), F14.4 (live);
  - F15.1–F15.4, F15.6, F15.7, F15.10, F15.11 (live), F15.15 (live);
  - F16.2–F16.4, F16.9, F16.14, F16.16, F16.18 (prod);
  - F17.2–F17.4, F18.2, F18.3 (prod), F18.4, F18.6 (prod), F18.12 (live), F19.2, F20.4;
  - F22.1–F22.7, F22.11, F23.6, F23.9 (if a rerun happens), F23.10 (live), F25.2 (s2), F26.6.
- If Luka rejects every sales email, the canary-only path still proves this statement, and F13.4 moves to stage 3.
- **Needs eyes (Luka):** the round's email 1s (his approval is the quality gate), the "on it" reply wording, and the seed folders.

---

**DS8 · Stage 3: after the H1→H2 swap, a prod Grok/Cursor round of about 10 accounts ran the same chain with the treg hiring check and dispatched exactly as approved.** Depends on 2, 5 and 7.
- **Gated:** the TREG secrets in Cursor (Luka), D9 and D10.
- **Check and evidence:**
  - **The swap:**
    - reads before and after, the write, STALE, and the `export --apply` commit;
    - `live: 2 hooks · 2 magnets`, coverage ok, pairs H3x11 and H2x11;
    - FRESH;
    - the Lambda version equals `show`;
    - the inspect diff is empty.
  - **The s3 exerciser:**
    - `exercise-plan --stage s3`, then `email1_tables.py --batch e2e-s3-x` (pins equal, 0 hits);
    - a render-test thread and a yes for each pair;
    - archive, `reject_drafts --apply` and `--unqueue --apply`, reading back `Email 0 of n · LinkedIn 0 of n`.
  - **Entry:**
    - `batch_log.py verify` prints 0 mismatches and no two rounds are open;
    - the pool-only pick prints `held back as in an unsent round: 0`;
    - Luka's `Luka launches round cursor-<date>a` is quoted, with the round state's `created` time later.
  - **The run:**
    - `batch.py check` shows no `treg: TREG_TOKEN MISSING (H2 is Live)` line, and FRESH.
    - Hiring:
      - the dry run prints `hiring: N accounts, estimate $x, cap $0.05 (treg PAYG)`, and the treg balance is unchanged;
      - the real `cost` is ≤ $0.05 × batches, with a matching balance delta;
      - `canary indeed ok, linkedin ok`;
      - the final plan's `facts_paths` includes `<T>-<L>-hiring-facts.json`;
      - 0 matches for a posting date or `still open` in the emails.
    - The written emails:
      - 0 rule hits, and check 7 = 0;
      - the round state shows the email1 and verify1 waves, with verify1 later, on `batch-email1-writer` and `batch-email1-verifier`;
      - the verify1 prompt's commit is later than the email1 response's;
      - `balanced: true`;
      - `True [] True True` comparing the stage-2 and stage-3 verified files.
    - It stops at WAITING FOR APPROVAL with the tables and checks 1–7, and the coordinator posts the rule hits.
  - **Dispatch:**
    - Luka's relayed `round.py dispatch --approval 'Luka approved round <L>, batches b1: "<words>"' --apply`, with approval at < `dispatch[b].at` < enrollment `created_at`;
    - `PER-LEAD paused 0`, 0 writeback mismatches, and READBACK all equal;
    - one dispatch report holding per_lead and the other lanes' pushes;
    - magnet-check shows 0 missing;
    - the round report's `System: Cursor round v3` and `Config:` lines.
  - **Non-blocking watch:** the kept prod canary's real day-3 draft.
- **Covers:**
  - F2.6, F5.1 (after the swap), F5.4 (live), F6.9, F8.8 (live);
  - F10.1–F10.3, F10.6, F10.7;
  - F11.4, F11.5 (Cursor form), F11.7, F11.10 (live);
  - F12.2 (live), F12.3, F12.4 (Cursor), F12.5, F14.5;
  - F15.2, F15.6, F15.7, F15.11 (live), F16.1 (swap), F16.2, F18.3 (watch), F20.4;
  - F22.10 (s3), F23.6, F24.4 (s3-x), F25.2 (s3).
- **Needs eyes (Luka):** the Grok round's emails, and his acceptance of any pair listed "not exercised".

---

**DS9 · Phase 1 is live and recorded, and the HOLD stays, reworded.** Depends on 1–8.
- **Gated:** Luka's final approval in chat, after all three stages.
- **Check and evidence:**
  - His final approval, quoted with its time.
  - `outreach_copy check --s3` prints FRESH, and the dry export prints `live:`, the pair lines and `coverage: L4 ok · L3 ok · L2 ok · L1 ok`.
  - The F25.1 loop over the 8 files, grepping `HOLD (Luka, 2026-10-25)`, `Exception: a test round Luka launches himself` and `Phase 1 live`, prints 8 lines each ending `3`.
  - `git show origin/main:context/history/status.md | head -1` prints `Phase 1 live <date>: hook x magnet plumbing; rounds held until phase 2 content`.
  - A decisions.md entry quoting Luka, and `git show --stat` showing the go-live commit touched only those files.
  - The P cells, read through `sheet.read_demand`, equal their old values, and `evidence/P-changes.md` records each change.
  - Every Live pair was exercised in stages 1–3, or Luka's quoted acceptance covers it.
  - `grep -c -E -- '--apply|lambda invoke|deploy-clean' loops/sales-hook-magnet/digest.sh` = 0.
  - `bash loops/sales-hook-magnet/digest.sh | tail -4` shows deploy-drift PASS and `PASS n · FAIL 0 · GATED 0 · WAITING w · RECORDED r`. The only WAITING line is the kept-canary watch. The digest is pasted in full in the final turn.
  - `evidence/approvals.md` holds one quoted line per door that ran, each timed before its command.
  - Every flipped box has its VERIFY block, and every WAITING stop's text is recorded.
  - Negatives: no commit removes the HOLD lines, no real P totals are set, and Grok is never told rounds are back.
- **Covers:** F22.6 (restore), F25.1 (end state), F25.2 (audit), F25.3, F26.1–F26.3, F26.5, F26.6, and the PRD §5 phase-1 done statements 1–8.
- **Needs eyes (Luka):** the final verdict.

---

**Order of the statements**

DS1 → DS3 → {DS2, DS4, DS5-dev} → DS6 → DS5-prod → DS7 → DS8 → DS9.

DS2, DS4 and DS5-dev don't depend on each other, but the coordinator runs them one at a time from `../gtm-hub-live`.

---

**Build waves (at most 6 workers, no file shared inside a wave)**

**Wave 0 · coordinator only (DS1).** The Step-0 commits (F1.9, then F1.1, then the loop folder), `pre-loop-prod`, the zips, the pin, the banners with the exception line, the archive entry, the live worktree, and PROBE-0.

**Wave 1 · 6 workers; W3 waits so it builds on the real config and pairs modules.**
- **W1:** `outreach_copy.py`, `outreach_copy_cli.py`, their tests and fixtures, the contract doc, `docs/outreach-copy.md`.
- **W2:** `tools/planner/*` (pairs, models, allocate, fill, run, sheet, daily_review, tests), `batch/pick.py`, `test_pick.py`.
- **W4:**
  - in tools/ingest: `sales_send.py` (now including `readback_lead`), `dispatch.py`, `preflight.py`, `review.py`, `reasons.py`, `report.py`, and their tests;
  - in batch/: `approve_drafts.py`, `reject_drafts.py`, `dispatch.sh`, and `test_approve_drafts.py`, `test_reject_drafts.py`, `test_dispatch_sh.py`.
- **W5:** `canary.py` (as its first commit), `schema.py`, `smartlead.py` (html_field, resume_lead), `referrals.py` (now including the `bank_referral` id carry), `copy_doc.py`, `campaign_reconcile.py`, the core of `sales_campaigns.py`, the copy doc, `tools/test_all.py`.
- **W6:** `reply_agent.py` (RA-2, the card sections, `thread`, `replay`, repeat yes), `deploy/reply_handler.py` (`S3Store.get_text`), `dev_fixtures.py`, `fixtures/dev_reply_leads.json`, `test_magnet_reply.py`.
- **W7:** `magnet_context.py`, `magnet_list.py`, `bookings.py`, `chase.py` (now including `AwsCliStore.get_text`), `lead_lists.py`, `cal.py` (not_before, the date-floored link, the HOSPITABLE_LINE switch), `deploy.sh`, `deploy-dev.sh`, `deploy-clean.sh`, `test_deploy_guard.sh`, `test_deploy_clean.sh`.

**Wave 2 · 6 workers; W7 is done.**
- **W1:** ORC-CUR: `batch-cursor/*` (batch.py, round.py with the pull and re-exec and `init --accounts`, round_dispatch.py, round_report.py, tests), `.cursor/agents/*` (the email1 writer and verifier agents, the batch-listings window lines), the AGENT-round.md set-magnet and activate lines, the prompt-for-grok relay form.
- **W2:** ORC-CC: `batch-to-review-v5.js`, `test_batch_hooks.py`, `batch_log.py`, `test_batch_log.py`, `email1_tables.py`, `test_email1_tables.py`.
- **W3:** WV-1 and WV-2: `research/email1.py`, `email1_verify.py`, `facts.py`, `listings.py`, `reasons.py`, `__main__.py`, tests and fixtures.
- **W4:** merges wave 1 into `sales-magnet`, and fixes only its own files.
- **W5:** the rest of `sales_campaigns.py` (canary, canary-clean, exercise-plan, set-magnet, activate, readback counts), then TEST-1 `test_sales_chain.py` and `fixtures/e2e`.
- **W6:** RA-4b in `reply_agent.py` and `test_magnet_reply.py` (magnet-draft, supersede, delivery_refusal, the reconcile, the digest listing, magnet-check).

**Wave 3 · up to 4 workers.**
- **W3:** SIG-H2: `hiring.py`, `test_hiring.py`, `docs/hiring.md`, and the hiring fact set in facts.py.
- **W5:** DOCS: the runbook lines, `box-batch-prompt.md`, `AGENTS.md`, the 3 tool CLAUDE.md files.
- **W7:** RA-5: `docs/fast-reply.md`.
- **W4:** merges, then `sales-magnet` → main sha C. Then the coordinator runs the Step-1 live setup alone.

**Merge order:**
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

`test_all --fast` runs after each merge, and the full `test_all` plus `test_sales_chain` before main. W5a goes before W4 because W4's preflight imports `canary.py` and dispatch uses `html_field`, while W5's sales_campaigns imports W4's sales_send.

**Ownership conflicts in A44, checked against origin/main 4c51b412 and reassigned above:**
- A44 gives `sales_send.readback_lead` to W5, but `sales_send.py` is W4's file. It moves to W4.
- A44 gives the referral carry to W6, but `bank_referral` is in W5's `referrals.py:518`. It moves to W5; W6 only passes the ids at its call site.
- A44 gives `AwsCliStore.get_text` to W6, but `AwsCliStore` lives in W7's `chase.py:754`. It moves to W7. `S3Store` is in `reply_handler.py:62` and stays with W6.
- `events.py` (`slack_alert_blocks` at :461) has no owner, so the card sections stay inside `reply_agent.parent_blocks` (W6).
- `HOSPITABLE_LINE` is in `cal.py:74` (W7).

**Facts checked in the code that need no new work:**
- `writeback.py --adjust` exists, so F22.4 needs no code.
- `dev_relay` already loops, every 45 seconds by default.
- `SmartleadProvider.pause_lead` exists; `resume_lead` does not yet.
- `reject_drafts.py`, `canary.py`, `test_all.py`, the pin file and `outreach-copy.yaml` don't exist yet.
- Banners: 6 of the 8 files have the HOLD line. `box-batch-prompt.md` and `prompt-for-grok-round.md` have none, and no file has the exception line yet.

---

**/goal condition (874 characters)**

1 Base: WIP+LinkedIn commits below base, pre-loop-prod, zips, pin, PROBE-0 5 lines, cursor-oct23a retired
2 Config: check --s3 FRESH, dev+prod match, live 2 hooks·2 magnets, coverage L4-L1 ok
3 Code: test_all 0 new failed vs pin, chain 9 passed, guard mutants fail, LOOPDIFF clean
4 Structures: 4 magnet campaigns right, legacy as recorded, rows Live (D8), fields+Magnet needed, dev twins
5 Deploy: both prod Lambdas on one main sha run in dev, magnet+call_prep on, rollback rehearsed, drift PASS
6 Dev CC: each Live pair verified+threaded+replied, delivered send True auto_sends 1, archived, 0 prod +e2e
7 Prod CC: Luka-approved dispatch, READBACK equal, luka_edit yes, ACTIVE, SENT, canary legs, clean
8 Prod Grok after H2 swap: hiring<=cap, READBACK equal, System: Cursor round v3
9 Go-live: Luka final OK quoted, 8 banners end 3, Phase 1 live, P restored, digest FAIL 0