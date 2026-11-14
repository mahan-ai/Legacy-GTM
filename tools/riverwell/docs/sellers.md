# Riverwell seller outreach at volume (v1, 2026-11-13)

Why: Mahan's lists hold 4,336 sellers in 5 projects; the per-row tool (`outreach.py`) sends about
33 a day. This is the batch path: 300 new sellers a day (one constant, `sellers.DAILY_TARGET`),
Mahan's say over the copy, a ping the moment a human replies. Approved PRD and the proof of every
step: `loops/riverwell-sellers-v1/` (PRD.md, LEDGER.md).

## The daily flow
1. `sellers build` (code): reads Mahan's 5 project tabs (READ-ONLY sheet
   `1p1tCFwqojjm65iXwfYavt4dthLxMkjrm045JZ45uT3s`), picks 60 per project, fills the project's template
   from the `Templates` tab of the Sell-side sheet. Dry by default; `--apply` appends the rows to the
   mode's tab (`Contacts` in real mode, `Dev` in dev mode, never the other one).
2. Checker agents read every email (prompt: `docs/seller-checker-prompt.md`, one agent per project
   slice, verdict files in `runs/checks/<batch>/verdicts/`).
3. `sellers check BATCH --verdicts DIR`: code rules plus the agents' verdicts. A row is sendable only
   when both pass; everything else is held with its reason. Writes `...-sellers-check.json`.
4. `sellers sample CHECK.json --n 10`: ten random passed emails for Mahan. Mahan says go.
5. `sellers send CHECK.json --go-by mahan --apply`: re-reads Mahan's tabs first (a row he flagged, removed or
   re-addressed since the build is skipped), then adds the passed rows to `riverwell/sellers`
   (America/Chicago 08:00-18:00) or `riverwell/sellers-me` (Country outside US/Canada, Asia/Dubai
   09:00-18:00). Opener day 0, follow-up day 3, every day.
6. `sellers_setup start --campaign riverwell/sellers --go-by mahan --apply` the first time only.
7. A human reply posts a "Riverwell reply" card to #alerts (`tools/ingest/events.py`,
   `foreign_reply_alert`); an out-of-office or empty reply is logged only. Luka and Mahan answer by
   hand (`outreach.py reply`).

## Build rules (all in `sellers.py`, each with a test and a closed reason code in `reasons.py`)
- Skipped: no email; a non-empty "Check before sending"; already in ANY Smartlead campaign; already
  in the mode's tab; a second executive at a company in the same batch.
- One executive per company (company = website domain), best title first: owner/CEO/President/
  founder, then COO, then CFO/Controller, then IT/CAD/BIM/VP Engineering. The next executive only
  when the first opener is 7 days old and nobody at that domain replied. A row the check held never
  gets an opener, so it does not block its colleagues.
- Ranges (a range for companies like theirs, never a figure for their company): Freight $280K to
  $650K (60 to 150 staff); Manufacturers $300K to $1.2M (60 to 200 staff); Engineering $150K to
  $450K (50 to 150 staff); Contractors $275K to $450K; Game studios $100K to $1M (advertised only).
- Template variables (single braces): `{first_name} {company} {staff} {years} {range} {band} {city}
  {state} {title} {what_they_do}`. A variable with no value holds the row; an unknown variable
  refuses the project. `{company}` is the short name (legal suffixes and "Services", "Solutions",
  "Associates" dropped). `{what_they_do}` is filled for about a quarter of rows: avoid it.
- Real mode refuses a template whose status is not `approved`. Dev mode takes drafts and swaps every
  recipient for a test address (`luka+rw-test-NN@naironai.com` or one of our own mailboxes).
- Every email body = the filled text + `signature/luka-signature.html`; the campaigns send HTML and
  add no mailbox signature of their own.
- A verdict carries the `text_hash` of the words it read. Change the template and every old verdict
  is stale: the rows read `unchecked` until checked again.

## Smartlead (`sellers_setup.py`)
- `riverwell/sellers` 4439097, `riverwell/sellers-me` 4538171, `riverwell/dev-sellers` 4538174.
  48 Google mailboxes on 10 domains at 20 a day each (960 a day): nairongroup, naironglobal, and
  eight moved from Nairon (naironapp, naironbase, naironco, naironhub, naironinc, naironnetwork,
  naironstudio, naironsystems). Held back: luka@naironnetwork.com and luka.eric@naironstudio.com
  (InboxKit bounce over 7%). Follow-ups get half of a day's sends.
- Nairon's six active campaigns were paused 2026-11-13 (ids in `NAIRON_ACTIVE`). The moved
  mailboxes are still attached to them: resuming a Nairon campaign makes those mailboxes send for
  both brands.
- 800 a day needs more mailboxes: 800 openers plus 800 follow-ups is 1,600 sends, the pool does 960.

## Domains (`redirects.py`)
The 11 sending domains (naironpartners + the ten above) answer 301 to https://riverwelldata.com.
It edits each zone's Cloudflare redirect ruleset only, never a DNS record.
