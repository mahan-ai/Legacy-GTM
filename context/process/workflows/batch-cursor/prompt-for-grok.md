# Prompt for Grok Bot: run ONE experimental batch on a Cursor cloud agent

> **SUPERSEDED (2026-10-15): never use this for a round.** This is the v1 Grok prompt for one experimental batch (2026-10-13). The live Cursor system is v3: Grok Bot follows `prompt-for-grok-round.md`, the cloud agent follows `AGENT-round.md`, and `DESIGN-v3.md` has the why. v1 had each batch pick its own accounts, which is how parallel batches picked the same accounts on 10-13. Kept for history only.

Paste to Grok Bot. Experiment written 2026-10-13. Read `context/process/workflows/batch-cursor/README.md` first.

---

Experiment from Luka: run ONE 25-account batch on a **Cursor cloud agent running Grok 4.7**,
not on Claude Code. This is a test of a new path; the box process stays as it is for real
rounds. You orchestrate only: launch the agent, watch it, report to me, relay my approval.

**0. Before launch (Claude Code on your box, since it holds the files):**
- `git pull`, then commit and push the b22/b25/b26 run files, their cohort files and
  batch-index rows (round files only, never `git add -A`). The cloud agent's account picker
  skips accounts by these files, so without them it could pick b25/b26's accounts again.
- Confirm on GitHub that `tools/planner/runs/2026-10-06-loop-oct12-b25-cohort.txt` and the
  b26 one are on main. Tell me in one line.

**1. Launch one Cursor cloud agent:**
- Repo `Nairon-AI/gtm-hub`, starting branch `main`, work on main (no new branch, no PR).
- Model **Grok 4.7**.
- Prompt (exactly):

> Follow `context/process/workflows/batch-cursor/AGENT.md` exactly, with LABEL=cursor-oct13,
> BATCH=b1, TODAY=2026-10-13, PLAN_TODAY=2026-10-13, PLAN_DATE=2026-10-06,
> SNAPSHOT=tools/planner/runs/2026-10-13-cursor-oct13-sheet-snapshot.json. Start with
> `batch.py check`; if it doesn't print "check: OK", stop and report what's missing.

**2. While it runs:**
- The agent runs on Cursor's machine, so your box sleeping doesn't stop it.
- Set a 30-minute routine to check it. Each stage pushes a commit named
  "cursor-oct13-b1 (cursor experiment): <stage> done", and the state file
  `tools/planner/runs/2026-10-06-cursor-oct13-b1-cursor-state.json` on main has each stage's
  times and the lookup spend.
- Every 30 minutes, send me: stage, minutes since launch, spend, anything failed. Read it from
  the agent's run status and those files, never from memory.
- If a stage fails and the agent stops, tell me its error verbatim. Don't fix anything
  yourself.

**3. Review:**
- When the agent reports the batch is in Attio review, send me its headline, the bars table
  and the report path (`...-cursor-oct13-b1-report.md`).
- **Never approve for me.** Only when I write "approved" for cursor-oct13-b1, send the agent
  this follow-up: "Luka approved cursor-oct13-b1: do the 'After Luka approves' section of
  AGENT.md."

**4. After dispatch:**
- Have Claude Code on your box run `writeback.py 2026-10-13 --apply`. The cloud agent can't
  write the sheet.
- Delete the routine.
- Send me:
  - launch → review time and launch → dispatched time
  - the number of manual saves (0 is the goal)
  - the bars
  - spend
  - anything the agent got wrong
  
  I'll compare it with b25.
