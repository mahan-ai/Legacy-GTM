# Test batch run: loop-oct10t-b1 (plan date 2026-10-10)

The first batch driven by Grok Bot (Outreach Coordinator) orchestrating Claude Code on the shared box (`/home/box/src/gtm-hub`). It ran from 10 Oct 20:40 BST to 11 Oct 09:15 BST.

## Outcome
- 10 accounts went through the pipeline. 79 people were found and 78 saved to Attio. 17 were picked for email, and 10 drafts passed review.
- Luka approved the drafts. The 9 with emails were pushed live to Smartlead on 11 Oct, with 0 errors.
- Executed is logged in the Outreach tracker (`Oct 2026` tab) under **11 Oct**: W3 Podcast 2, W4 Mentorship 1, W5 Sales 6. It is not under 10 Oct, because writeback counts by enrollment date.
- Vendor spend was about $1.50. Claude Code usage was about $11 at list price, billed to Luka's Max subscription (claude.ai login, not the API).

## Timeline (BST)
| Time | Event |
|---|---|
| 10 Oct 20:40 | Head of Sales asked for a read-only study of gtm-hub. Pulled `d3b99e1` (09-16) to `6907aab` (10-10), 440 commits. |
| 20:47 | New operating model: Grok Bot drives Claude Code as the orchestrator. Order: setup, then quota, then a 10-account test batch that stops at Attio review. |
| 20:49 | **Setup audit.** Claude Code 2.1.266 was installed. The box `.env` had no `SENDING_PROVIDER` (the code default is Instantly), no Smartlead key, none of the 5 finder keys, and no Unipile, Convex, Engine or Slack keys. Added `SENDING_PROVIDER=smartlead` and symlinked `~/bin/gsheets`. Quota was 0 because P was blank from 10 Oct. |
| 21:23 | Copied Luka's `.env` (51 vars) onto the box and merged in the box-only `HEYREACH_API_KEY`, with backups. Still missing: `CONVEX_DEPLOY_KEY` and `CONVEX_DEPLOYMENT` (`.env.local`). |
| 21:34 | Luka: "Add about 20 contacts for today. Aiming for 10 accounts." Built the gsheets wrapper and wrote P for 10 Oct. |
| 21:38 | Claude Code's OAuth had expired, so the batch was blocked. Luka chose `context/strategy/outreach-copy-principles.md` in place of the `outreach-hooks` and `human-copy` skills, which are missing on the box. |
| 21:40 | Luka: Grok Bot ONLY orchestrates Claude Code. Claude Code runs the process. |
| 21:46 | Luka signed Claude Code in on the box (luka@rhetoraai.com, Max). |
| 21:47 | Launched Claude Code headless (`claude -p`, session `0cd90eb2-3dce-4e81-beb4-19d946137f4a`). |
| 22:17 | The run died mid email-lookup: "Background tasks still running after 600s; terminating." |
| 22:37 | Resumed the same session with `CLAUDE_CODE_PRINT_BG_WAIT_CEILING_MS=0`. |
| 23:17 | The review workflow finished (10 agents, 0 errors). Claude Code then hung on its own journal watcher, which was stopped at 23:23. |
| 23:24 | Reported to Luka that 10 drafts were in Attio for review. |
| 23:24–23:54 | Luka questioned 10 drafts from 10 accounts (see the funnel below). Decision: no new rules, follow the repo rules. Luka: "Approved." |
| 23:54 | Claude Code ran approve (all 10 drafts set to `approved`), then a dispatch dry run. |
| 11 Oct 00:10 | **The gate failed.** The dry run included 4 unreviewed content-template picks, which bumped 3 approved drafts under `--max-push 10`. Nothing went live. |
| 09:00 | Luka: "Push only my 9 reviewed drafts, leave the content picks out." |
| 09:15 | Claude Code built a restricted routing file (`*-final-routing-reviewed9.json`, no code edit). The dry run had exactly 9 people, the gate passed, then apply and writeback. 9 pushed, 0 errors. |

## Box setup changes (not in git)
- **`.env`:** now Luka's full env with `SENDING_PROVIDER=smartlead`. Backups are `.env.bak-20261010` and `.env.bak-20261010-2`.
- **gsheets wrapper:** `/home/box/bin/gsheets-compat`, with `~/bin/gsheets` pointing at it. The repo calls `gsheets get <id> "'Tab'!A1:B2"` and `update <id> "'Tab'!A1" '<json>'`. The shared helper `/home/box/.local/bin/gsheets` expects `get <file> <tab> <range>`. The wrapper translates between the two forms and adds `sheet-id` and `batch` for `sort_tab.py`.
- **Exa MCP config for Claude Code:** `/workspace/cc/exa-mcp.json`.
- **Claude Code:** logged in on the box as luka@rhetoraai.com.

## Accounts (10)
- **51–250 employees:** burtoncarol.com, carrprop.com, fortispropertygroup.com, mrprealty.com, burkentinerentals.com
- **11–50 employees:** fbs-pm.com, grovercorlew.com, firstprioritymgt.com, gildredco.com, brickpoint.com

## Funnel: 79 found → 17 picks → 10 drafts → 9 live
1. **Finder: 79 people.** By persona: C-suite 48, Leasing agent 21, Head of operations 7, Leasing manager 2, Head of leasing 1.
2. **Bank: 78 saved.** 1 was dropped by `clean:not_a_person` ("Right Price MRP REALTY").
3. **Planner fill: 86 candidates, 17 picked.** The 86 are the new people plus existing Attio people at these accounts.
   - `fill:level_taken` cut 49. The rules tab sets `max_per_level = 1`, meaning 1 person per seniority level per account. Most of the cuts were extra L4s.
   - `fill:lookup_failed` cut 12 (no email found).
   - `fill:no_persona` cut 8.
4. **Picks per account:**

| Account | Picks (level / function / lane) |
|---|---|
| burtoncarol.com | L4 Ops sales, L3 Ops sales, L1 Leasing sales |
| carrprop.com | L4 Ops podcast, L3 Ops podcast |
| firstprioritymgt.com | L4 Ops sales, L3 Ops sales |
| gildredco.com | L4 Ops content, L1 Leasing content |
| burkentinerentals.com | L4 Ops mentorship, L1 Leasing content |
| brickpoint.com | L3 Ops sales, L1 Leasing sales |
| fortispropertygroup.com | L4 Ops content |
| fbs-pm.com | L4 Ops content |
| mrprealty.com | L4 Ops podcast |
| grovercorlew.com | L4 Ops mentorship |

   **Why the fill was low:** the finder returned almost no L2 and few L3 people. With 1 per level, an account can only get as many picks as it has distinct levels with emailable people, which was 1 to 3 here. Luka decided not to change the rules.
5. **Plan vs fill:** the plan was 20 (podcast 3, mentorship 3, sales 11, content 3). The picks were 17 (sales 7, content 5, podcast 3, mentorship 2).
6. **Review: 10 drafts.** 7 sales listing openers, 2 podcast, 1 mentorship. Blocked: 5 for `review:not_personalized` (the content lane) and 2 for `review:missing_variable`.

## Live push (11 Oct)
| Person | Company | Campaign |
|---|---|---|
| Kevin Anderson | Brickpoint Properties | 4091651 sales/L3/slow-listing |
| Paola Avila | Brickpoint Properties | 4091659 sales/L1/intro |
| Jennifer Millican | Burton Carol Management | 4091651 sales/L3/slow-listing |
| Alex Garcia | First Priority Management | 4091651 sales/L3/slow-listing |
| Rob Risman | Burton Carol Management | 4086413 sales/L4/slow-listing |
| C David Barton | First Priority Management | 4086413 sales/L4/slow-listing |
| Mark Corlew | Grover Corlew | 4091647 mentorship/L4/advice |
| Linda Cogburn | Carr Properties | 4091652 podcast/L3/guest-invite |
| Zach Wade | MRP Realty | 4091646 podcast/L4/guest-invite |

Not pushed:
- The content picks (Hannah Mayberry, Sho Guan, Joel Kestenbaum, Chris De Marco, Lew Gildred). Luka's call: unreviewed.
- Sandra Callahan, who has no email.
- Walter Carr, whose email belongs to the wrong firm.

**Gate checks before going live:**
- Provider is Smartlead.
- Only Luka-approved records, checked read-only in Attio.
- Every campaign is Active.
- One campaign per person.
- At most 2 people per company.

## Sheet state after the run (`Oct 2026` tab)
| Row | 10 Oct P (T) | 10 Oct E (U) | 11 Oct P (V) | 11 Oct E (W) |
|---|---|---|---|---|
| Podcast | 3 | – | – | 2 |
| Mentorship | 3 | – | – | 1 |
| Sales | 11 | – | – | 6 |
| Content | 3 | – | – | – |
| Total | 20 | 0 | 0 | 9 |

## Spend
- **Vendors:** about $1.50 in total.
  - Recorded in the run reports, $1.38: finder $1.08, email lookups $0.23, Exa hooks $0.06, identity check $0.01.
  - Plus about $0.12 of Exa research.
  - Plus about $0.02–0.17 for lookups repeated after the 600s crash.
- **Claude Code:** about $11.3 list-price estimate across the sessions, on the Max subscription.

## Open issues
1. C David Barton's email went out opening "Hi C,". Fix his first name in Attio before follow-ups.
2. Walter Carr has `walter@cbre.com` (another firm) marked Verified. Clear it.
3. Mark Corlew has a duplicate record, and his name field reads "Mark Corlew - Grover Corlew".
4. Carr Properties, Grover Corlew and MRP Realty were flagged as commercial office firms, not residential property managers. That's an ICP fit question.
5. InboxKit has 0 credits with auto top-up off. The mailboxes are paid only through 17 Oct.
6. The 10 Oct plan of 20 has no E against it, because E landed on 11 Oct. A batch planned against 10 Oct would still see 20 open slots.
7. P is blank from 12 Oct onward. It's needed before the standing 25-account batches.
8. `CONVEX_DEPLOY_KEY` and `CONVEX_DEPLOYMENT` are missing on the box, so LinkedIn `control:status` can't run there.
9. 13 older drafts (send window ended 10-08) are still in the Attio "To approve" view.
10. Prospeo had 128 errors in the last 7 days, per the daily review.
11. Docs are out of date: `context/history/status.md` was last updated 09-16. The `sheet.py` docstring has the wrong row numbers (the runbook's are right).
12. The dry-run banner says "Instantly pushes" even though the provider is Smartlead.

## Bugs and gaps found (no code changed in this run)
- **Content-campaign picks dispatch without review.** They have no `outreach_hook` draft, so the approval check never applies to them. Dispatch should exclude records that aren't approved, or the content lane needs a review step.
- **`dispatch.sh` has no pause between its dry run and apply.** The supervisor has to run the dry run on its own and gate it.
- **`pick.py` has no batch-size flag.** It always picks 12 accounts at 51–250 plus 13 at 11–50. A smaller batch means trimming the cohort.
- **Two steps reject the short run label** the workflow passes, which caused retries.
- **The batch workflow expects `~/.claude/skills/outreach-hooks` and `human-copy`,** which aren't in the repo. This run used `context/strategy/outreach-copy-principles.md` through a copy of the workflow script in `/tmp`, with no repo edit.
- **`--plan-date` and writeback date mismatch.** Writeback logs E by enrollment date, so planning against a past day leaves that day's E empty.
- **Headless `claude -p` stops background work after 600s.** Set `CLAUDE_CODE_PRINT_BG_WAIT_CEILING_MS=0`.

## Orchestrator notes (Grok Bot)
- **Operating model (Luka, 10 Oct):** Grok Bot only orchestrates. Claude Code runs the runbook. Grok Bot gives it the goal and constraints, watches it, unblocks environment problems, and verifies results.
- **Launch pattern:**
  - `set -a && . ./.env && set +a`, then `export CLAUDE_CODE_PRINT_BG_WAIT_CEILING_MS=0`.
  - `claude -p --resume <session> --mcp-config /workspace/cc/exa-mcp.json`, with stream-json output, run under nohup.
  - Log to `/workspace/cc`.
  - After it reports, stop any journal watcher it leaves behind.
- **Dispatch gate (run every time before `--apply`).** Every record in the dry run must be:
  - approved in Attio, and
  - one of the drafts Luka reviewed.

  The provider must be Smartlead, campaigns Active, one campaign per person, and at most 4 people per company. If the push set has to be narrower than what Claude Code planned, restrict it with a routing file (see `*-reviewed9.json`).
- **Never:** `fleet_order --apply`, a sending provider other than Smartlead, approving emails on Luka's behalf, or committing run files.
- **Luka's decisions this run:**
  - Copy guidance comes from `outreach-copy-principles.md`.
  - Follow the repo rules; no new rules.
  - Push only reviewed drafts.
- **Next:** Luka confirms the test was OK and fills in P from 12 Oct. The standing job is then 25-account batches until each day's P − E is met.

## Artifacts
- **Run files, uncommitted, on the box:**
  - `tools/finder/runs/2026-10-10-loop-oct10t-*`
  - `tools/planner/runs/2026-10-10-loop-oct10t-*`
  - `tools/ingest/runs/2026-10-10-loop-oct10t-b1-review.json`
  - `tools/ingest/runs/2026-10-11-loop-oct10t-b1-dispatch*.json`
  - `tools/planner/runs/2026-10-10-loop-oct10t-b1-final-routing-reviewed9.json`
- **Claude Code session:** `0cd90eb2-3dce-4e81-beb4-19d946137f4a`. The logs are on the box at `/workspace/cc/run-2026-10-10*.jsonl`.
