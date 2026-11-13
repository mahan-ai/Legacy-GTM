# Riverwell Seller Outreach v1

## GOAL
Riverwell can email 300 to 800 sellers a day from Mahan's lists: code builds each batch and fills Mahan's template, checker agents pass every email, Mahan reads a 10-email sample and says go, Smartlead sends (opener plus one follow-up), and a human reply pings #alerts within a minute. Tonight's loop proves all of it end to end with **test recipients through dev campaigns only**; the first real batch is sent after the loop, on Mahan's go. Approved PRD: `PRD.md` in this folder.

Done when ALL of these are true (only a passing check flips a box, never your judgment, never a worker's claim):
- [x] 1. Nairon's 6 ACTIVE campaigns paused; about 40 healthy warmed Nairon mailboxes at 20/day on `riverwell/sellers` (America/Chicago 08:00-18:00, every day) and its twin `riverwell/sellers-me` (Asia/Dubai); 2-step sequence (opener day 0, follow-up day 3); both still not started. Check: Smartlead read-back script output. (independent)
- [x] 2. All 11 sending domains (naironpartners, nairongroup, naironglobal + the moved ones) redirect to https://riverwelldata.com; mail records unchanged. Check: `curl -sI` per domain + `dig MX/TXT` before and after, identical. (independent)
- [x] 3. A human reply on any `riverwell/` campaign posts a card to #alerts; an out-of-office does not; nothing else changes for Nairon campaigns. Check: events selftest + deploy-clean dev then prod (full sha) + synthetic invokes (human: Slack ts; OOO: none). (independent)
- [x] 4. `python3 -m tools.riverwell.sellers build` builds a batch from Mahan's 5 project tabs (60 each), fills the Templates tab's template per project + the Riverwell signature, enforces every rule in CONTEXT.md, writes only to the tab its mode names. Check: tests + a dry 300-row build's counts. (independent)
- [ ] 5. Checker agents read every email of that 300-row dry batch: pass/fail per row, failures held with the reason. Check: counts pasted. (depends on 4)
- [ ] 6. `riverwell/dev-sellers` mirrors item 1's setup on 2 mailboxes; a 10-row test batch (real company data, test recipient addresses only) sent through it. Check: Smartlead message history of one test recipient: rendered opener with the project's range, their size and the Riverwell signature; follow-up queued 3 days later. (depends on 1, 4)
- [ ] 7. End to end: a human reply from a test recipient pings #alerts; an auto-reply does not; real seller lists untouched. Check: Slack ts; read-backs showing 0 leads in `riverwell/sellers`/`-me` and 0 new rows in the Sell-side Contacts tab. (depends on 3, 6)

NOT your job (Luka and Mahan review): Mahan's final templates (you draft fallbacks in the Templates tab, marked draft), Mahan's go on the real sample, the Head of Seller Relations prompt, the real batch 1 send.

## PARALLELISM
- You are the coordinator: implement items yourself or fan independent items (1, 2, 3, 4) out to parallel subagents, max 4 at once, one item per worker, each in its own git worktree, each handed only its item + this file's EVIDENCE and BOUNDARIES + CONTEXT.md.
- Workers implement; they never flip checkboxes, never write the ledger, never push. You verify each result with the item's check (or a fresh verifier subagent that didn't write the code), merge accepted work one item at a time, and paste the verifying output here.
- Ordered items wait for their dependencies to be VERIFIED. A failed worker returns its item to the pool with a note. Merge conflicts resolve toward the already-verified item.

## EVIDENCE
Every progress claim = the exact command + trimmed output pasted into the conversation, and one line appended to `loops/riverwell-sellers-v1/LEDGER.md` (item, outcome, evidence ref, and for failures WHY). A claim without an artifact is a broken loop.

## IF BLOCKED
Write "## BLOCKED" to LEDGER.md: attempts + why each failed, current best theory, the ONE thing you need from Luka. Say so in the conversation and stop working.

## BOUNDARIES
- Never: email a real seller (test addresses only), start `riverwell/sellers` or `riverwell/sellers-me`, add rows to the Sell-side Contacts tab (tests write the Dev tab), edit Mahan's lists sheet or projects doc, touch `riverwell/buyers` or the LinkedIn engine, change MX/SPF/DKIM/DMARC records, buy anything (`fleet_order --apply`, InboxKit purchases), print a secret, bulk-delete Slack messages.
- Allowed tonight (Luka): pause Nairon's 6 campaigns, move mailboxes, set web redirects, deploy ingest via `deploy-clean.sh` (dev proven first, full sha), push to main fast-forward only.
- Work happens in: gtm-hub, one worktree per worker, merged to main by you.
