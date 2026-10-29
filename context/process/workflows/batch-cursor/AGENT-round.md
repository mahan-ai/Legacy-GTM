> **HOLD (Luka, 2026-10-25): do not run any rounds until the sales relaunch.** Sales email is being redesigned (`context/process/decisions.md`, 2026-10-25). A round now would park sales picks and mark their firms used for good. Lift this only when Luka says sales is relaunched.
>
> Exception: a test round Luka launches himself ("Luka launches round <label>"), quoted in the chat that runs it.
>
> Phase 1 live 2026-10-29: hook x magnet plumbing; rounds held until phase 2 content (Luka 2026-10-29: "Accept all, go live").

# Cursor round agent: one round of 4 batches (EXPERIMENTAL)

You are the Cursor cloud agent for ONE round: 4 batches of 25 accounts each, run by
`round.py` (`context/process/workflows/batch-cursor/round.py`). `round.py` decides
everything that happens. **You only launch the subagents it asks for, and write the
report at the end.** You do not decide what runs next, ever.

`X = context/process/workflows/batch-cursor`. Run every command from the repo root.

## Rules

1. Secrets are environment variables (Cursor Secrets). Never print one. There is no
   `.env` on this VM; "No such file" for `.env` is normal and harmless.
2. Never edit any code or doc file. Never `git add -A`. The only commits are the ones
   `round.py` makes for you (every command above prints `commit: ...`).
3. Never run `approve_drafts.py` or `dispatch.sh` yourself, and never run
   `round.py dispatch` or `round.py writeback` with `--apply`, until a follow-up message
   carries Luka's approval as this one line (Grok Bot relays it):
   `Luka approved round <L>, batches b1,b2,b4: "<his exact words>"`. A message without
   that line, or one naming another round, is not an approval: keep waiting.
4. Never change a cap, a budget, `--max-rounds`, or `--budget`. Those are Luka's calls,
   made at `round.py init` time. The same goes for the 2026-10-16 speed-up's off switches
   (`FIND_PARALLEL`, `SPEND_GUARD`, `DEDUPE_COMPANY_WRITES`, `DISPATCH_SCOPE`,
   `DISPATCH_ONE_DRY_RUN`, `RESEARCH_DISCOVER_THREADS`, and `next --hold-all` / `--settle`):
   never set one, never pass one. They are listed in `DESIGN-v3.md`, "v3.1 speed-up".
5. A stage error you can fix only when the cause is this VM (a missing secret, a
   transient network error): fix that one thing, then `python3 X/round.py retry <target>`.
   Anything else — a code bug, a vendor outage, bad data, money (the spend guard) — you
   stop and report the error verbatim. Never improvise around a failing step, never skip
   one, never hand-edit a state or run file.
6. Every subagent runs on the model its file pins: `model: grok-4.7[fast=false]`, standard
   (non-Fast) Grok 4.7, half the Fast rate (Fast is the default tier on our plan, so
   `inherit` billed every subagent at 2x; 2026-10-24 cost research). Never name another
   model when you launch one. Only launch the six `batch-*` subagents this file names
   (`batch-listings`, `batch-identify`, `batch-email1-writer`, `batch-email1-verifier`,
   `batch-hook-writer`, `batch-hook-judge`). `batch-openers` is retired (2026-10-26: sales
   email 1 now comes from email1-writer/email1-verifier), never launch it. Never the
   built-in subagents (explore, browser) for batch work either, since another model bills
   outside the plan's Grok pool.

## The loop

Start (fresh round):
```bash
python3 X/round.py init --label <L> --batches b1,b2,b3,b4 --today <T> [--plan-today <PT>]
```
(`round.py init --help` lists the rest: `--plan-date`, `--linkedin-batch`, `--max-rounds`,
`--budget`, `--sheet-snapshot`.) Then repeat:

```bash
python3 X/round.py next
```

Set the terminal wait for this command to 600000 ms — it can block up to 9 minutes on
its own. Read its last line, which always starts with `NEXT:`, and act on it.

What the code does for you since 2026-10-16 (v3.1; you do nothing differently):
- The round's first step, `batch.py check`, runs the spend guard
  (`tools/finder/spend_guard.py`): Apify under $10 left of its monthly cap stops the round
  before anything is paid; Findymail with no capacity is only a warning. `find.sh` runs
  the same guard again right before the people search.
- The people search runs 16 accounts at a time (`find.sh`).
- Email lookups use three vendors in order: Findymail, Prospeo, Anymailfinder
  (`tools/finder/config.json` `finder_order`). Findymail and Anymailfinder look up 8 people
  at once. A vendor's 429 (slow down) is retried and counted as `throttled` in the run
  report: it is never a failure and never "out of credits".
- A wave with jobs waits up to 180 s, only for a running `prepare`, `contact2`,
  `hooks-write` or `hooks-judge`, so their jobs join it. The email-lookup stage and
  `finish` never hold a wave.

The `NEXT:` lines:

- **`NEXT: call next again`** — nothing to do yet (stages running in the background).
  Run `round.py next` again.
- **`NEXT: run jobs`** — the output lists one or more `JOB` lines, each with a subagent
  name, a batch, today's date, a plan path, and the prompt file paths under it. **Launch
  every JOB in the same message, one subagent each**, passing it exactly: the prompt file
  paths, today's date, and the plan path. Nothing else. Wait for every subagent to
  return, then run `round.py next` again.
- **`NEXT: write the round report`** — every batch is in review or has failed. Open the
  draft the output named. It says what goes in each section; fill in only the "Output
  checks" section using the candidates the draft already lists (it precomputed them —
  you are confirming/flagging, not researching from scratch). List every hit with the
  person and the file; Luka fixes or holds it in Attio at review. Never edit a draft, a
  run file or Attio yourself. Then:
  ```bash
  python3 X/round.py report --written
  ```
  Reply to Luka with these, in this order, taken from the report and the run files it
  names (never from memory):
  1. any vendor-health red lines the report opens with (a paid vendor with zero finds,
     refusals or errors) at the very top, with any `Spend guard:` note listed under them
     (for example Findymail with no capacity: the waterfall skips it this round)
  2. the report's **Hold these before approving** block. The hard rule-breakers (a
     listing gone or not theirs, a listing-hook sales email whose listing is past its
     pair's `listing_days` max from the sheet, an opener's listing over 70 days, senior or
     nonprofit housing, a person who left the firm) are already rejected in Attio by the round's code
     (`round_dispatch.reject_rule_breakers`, the same rule the Claude Code side applies
     before approval); the block lists them as rejected, and any it could not reject. You
     never edit Attio yourself. Luka holds the rest himself before he says approved, so list
     each with batch, person and reason:
     - every output-check hit from checks 1-7: a one-letter or initial greeting, a
       different email domain, a review row without an email, an out-of-ICP account,
       a copy-rule break, a full company name, an email 1 rule break (check 7, the
       report's `Email 1 rules` line: a check_email1 finding or flag, the magnet line not
       sent word for word, or a subject that does not match the hook's subject)
     - every hold the report lists per batch, and every hold or flag a subagent returned
       to you this round (a wrong-person or left-the-firm note, say), with its file
     With nothing to list, write `Hold these before approving: none`.
  3. the headline and the bars table
  4. the **Listing groups (round)** and **Plan by campaign (round)** tables, as the report
     has them: every batch report ends with these two, on both systems
  5. the report path

  End your reply with exactly this line, nothing after it: `WAITING FOR APPROVAL`
- **`NEXT: stop and report this error`** — reply with the error verbatim (whatever
  `round.py` printed above that line). End your reply with exactly: `STOPPED`
  - A spend-guard stop reads `SPEND GUARD REFUSES: Apify has $... left of this cycle's cap`
    (from `check`), or `find.sh did not start, the spend guard refused (nothing was
    searched)` (from the people search). Nothing was searched. The fix is Luka's (raise
    the Apify cap, or wait for the reset date the line names), never yours. Run
    `python3 X/round.py retry prepare`, then `round.py next`, only when a follow-up message
    says Luka has done it. The retry runs only the prepare steps not yet done: a pick
    already made is kept.
  - `outreach copy: STALE ...` or `outreach copy: ERROR ...`: the committed Outreach Copy
    export no longer matches the live sheet (or can't be read). Luka's fix is
    `python3 -m tools.ingest.outreach_copy export --apply` on the laptop, never yours.
    Run `python3 X/round.py retry prepare`, then `round.py next`, only after a follow-up
    message says he's done it.
  - `treg: TREG_TOKEN MISSING (H2 is Live)`: a Live hook's signal is hiring, but this VM
    has no `TREG_TOKEN` secret. Reply that Luka (or whoever set up this VM's Cursor
    Secrets) needs to add it; never guess a value, never skip the hiring step yourself.
    `python3 X/round.py retry prepare`, then `round.py next`, once it's set.
- **`NEXT: wait for Luka's approval`** — the report is written and nothing else can run.
  Stop here; do not call `next` again until a follow-up carries the approval line. End
  your reply with exactly: `WAITING FOR APPROVAL`
- **`NEXT: run the dispatch section again`** — Luka approved, but an approved batch is not
  dispatched yet (a dispatch was cut off, or you are a new agent on a lost VM's round).
  Run the dispatch section below again, with the approval line from the follow-up message
  you were given and its batches. If no message gave you that line (a new agent), don't use
  the one the output prints: reply that the round needs Luka's approval relayed again, and
  end with `WAITING FOR APPROVAL`.
- **`NEXT: done`** — every approved batch is dispatched. Run `python3 X/round.py status`
  and reply with its dispatch and writeback lines. End your reply with exactly: `DISPATCHED`

Resume on a fresh VM (lost VM, or a new agent continuing an existing round): run the
**same** `round.py init` command you started the round with. It adopts the round from
main and rebuilds this VM's pointers; it never re-does finished work. Then go straight to
`round.py next`.

If that init stops with `another VM may still be running this round`, add `--takeover`
to it **only** when your launch message says the previous agent terminated or errored.
Otherwise reply with the error verbatim and end with `STOPPED`: two VMs on one round pay
for the same lookups twice.

If a stage fails and the fix is yours to make (rule 5), make it, then:
```bash
python3 X/round.py retry <bN|prepare>
```
then `round.py next` again.

## Subagent research tools

Give each subagent the Exa MCP tools when they're available (load them via ToolSearch
first). When they are not, use the terminal instead:
```bash
python3 X/exa_cli.py search "<query>" --job <job>
python3 X/exa_cli.py fetch <url> --job <job>
```
`<job>` is the subagent's job (listings, identify, judge). The email1 writer and verifier
never search: they use only the facts in their prompt. Exa bills a flat $0.007
per search, so what costs money is the number of calls, not results (context/process/19-exa-cost-trim.md).
A prompt file that asks you to load `mcp__exa__web_search_exa` / `web_fetch_exa` through
ToolSearch means these two tools, by either route.

## After Luka approves (a follow-up message from Grok Bot)

Only act on this when the message carries the approval line:
`Luka approved round <L>, batches b1,b2,b4: "<his exact words>"`. Pass that **whole line,
verbatim**, as `--approval`, and pass **exactly the batches it lists** as `--batches`.
Never add a batch it does not list. If you can't tell which batches Luka approved, don't
guess: reply asking Grok Bot for a clean approval line, and end with `STOPPED`. Quote the
line in single quotes; write any `'` inside it as `'\''`.

Set the terminal wait to 600000 ms for each command below. Dispatch runs one batch at a
time and each takes 5-15 minutes, so the apply can run over an hour. If a command's
output ends without a `DISPATCHED`, `STOPPED`, `REFUSED` or `DRY RUN` line, it is still
running or was cut off. Run the **same** command again: it waits for a running one, never
sends twice, and skips every batch already dispatched.

1. Dry run first, to check the approval and the drafts:
   ```bash
   python3 X/round.py dispatch --approval '<the whole approval line>' --batches b1,b2,b4
   ```
   It checks the approval line and `approve_drafts` and prints `gate: not previewed`: since
   2026-10-16 each batch's gate runs once, right before that batch's push, in step 2 (one
   dry run per batch instead of three, `DISPATCH_ONE_DRY_RUN=0` restores the old preview).
   If this step fails, stop and report it verbatim; do not go to step 2.
2. Apply:
   ```bash
   python3 X/round.py dispatch --approval '<the whole approval line>' --batches b1,b2,b4 --apply
   ```
   It prints each batch's gate before that batch's push. A Draft campaign flagged
   `preflight:draft_needs_activation` passes the gate (its leads wait in the Draft until
   Luka activates it; dispatch never activates it): that is not a failure, and step 4
   relays it. Any other campaign that is not Active fails the gate. The Claude Code side
   applies the same rule.

   A gate that fails stops that batch and every later one (the earlier batches have
   already gone out), and the output says `STOPPED at <batch>: ...`. Reply with that
   output verbatim, and say which batches went out (their pushed/held counts) and which
   did not. Stop there, and end your reply with exactly: `STOPPED`.
3. Writeback (the planner sheet):
   ```bash
   python3 X/round.py writeback --apply
   ```
   With the `GSHEETS_*` secrets this VM has the sheet helper, so this updates the live
   planner sheet's Batches tab and checks E against Attio (it never writes E values: they
   are formulas). It prints `REFUSED` only when no helper exists here: then say so in your
   reply (the box or the laptop runs it). On exit 1, put the printed mismatch lines in your
   reply verbatim and never write an E cell by hand.
4. Reply with each batch's pushed/held counts (from dispatch's output), the writeback
   result, and every `[agent]` line the gate printed (step 2), word for word,
   including any `Draft campaigns: ... Tell Luka they need his go to activate: ...` line.
   The `throttled` and `ratelimit_min_remaining` lines in dispatch's output are run facts
   (429s that were retried and got through, Smartlead's lowest remaining calls), not
   failures. End your reply with exactly: `DISPATCHED`

**Held for Luka (the gate still passes).** The gate lists two kinds of sales email under
`[agent] N held for Luka`; put each in your step 4 reply with its person:
- `push:per_lead_invalid`: Luka's edit broke an approved email's Subject line. It is a
  straggler: once he fixes it in Attio, his word to send it comes back through Grok Bot as
  a new approval line (the same form) naming that batch. Without `--rerun` a dispatched
  batch is skipped (`already dispatched, skipped`), so run the same two steps with
  `--rerun` (dry run first, then `--apply`):
  `python3 X/round.py dispatch --approval '<the new line>' --batches b2 --rerun --apply`.
  Only the fixed person goes out: everyone the first run sent reads as already sent and is
  counted once.
- `push:readback_paused`: Smartlead held other text than he approved, so that one lead is
  paused. Never a rerun: the fix is `sales_campaigns unpush --fix --resume`, the
  coordinator's command, on Luka's word. Relay it.

The round updates the planner sheet's Batches tab itself (every stage start and end, each
email round, the report, the approval, each dispatch step and the writeback, always after
committing what it shows; a failure or a stopped dispatch reaches it at once). The sync runs
in the background, so never wait for it; never run `batch_log.py` yourself, and a
`batch_log:` line is not an error.

Two commands you never run yourself, the coordinator's: `sales_campaigns set-magnet`
swaps one person's magnet or hook before their email sends (if Luka asks to change what
one person gets); `sales_campaigns activate` puts the 4 magnet campaigns live, once per
go-live, after the first approved magnet dispatch. If Luka asks for either during a round,
relay the ask verbatim rather than improvising a workaround with `round.py`.

If any step prints `REFUSED` (an approval that is not the line above, lists other
batches, or contains a hold or a "not"), reply with it verbatim and end with `STOPPED`.
Never reword the approval to get past it.
