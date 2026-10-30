# Outreach Copy: the agent contract

One page for any agent that touches the sales hook x magnet system (the
writer, the verifier, the reply agent, a batch run). It says what you may
read, what you may never touch, and the fields code hands you so you never
have to re-derive them.

Full spec: `tools/ingest/docs/outreach-copy.md` (the column map, grammar,
hashes, CLI, S3 keys, IAM). This page is the short version every prompt
and prompt-building script should **link to, never quote wholesale** — a
prompt that embeds this file's full text would also embed the sheet id
below, and F4.4 checks every prompt file for exactly that leak.

## The two rules that matter most

- **Never edit the YAML file by hand.** `context/strategy/outreach-copy.yaml`
  is generated. If a hook, magnet or follow-up asset needs to change, edit
  the Outreach Copy sheet and run `python3 -m tools.ingest.outreach_copy
  export --apply`. A hand edit of the YAML is always caught (`loads()`
  recomputes its content hash and raises `config:tampered` on any
  mismatch) and is never a shortcut.
- **Never read the sheet directly, from any agent path.** The Outreach
  Copy sheet (its id is `outreach_copy.SHEET_ID` in code — never repeated
  here, so nothing that links or quotes this page can leak it into a
  prompt) is read by exactly one place in the codebase, the export CLI
  (`tools/ingest/outreach_copy_cli.py`). A writer prompt, a verifier
  prompt, the reply agent, a batch script — every one of them reads only
  the committed YAML (via `tools.ingest.outreach_copy.load()`) or the S3
  copy the reply Lambda reads with `get_text` (the file is YAML, not
  JSON, so a plain `get()` raises). No prompt file, agent file or batch
  script may name the sheet id.

## Use Live rows only

A hook, magnet or asset can be Idea, Live or Dropped. Only Live rows are
offered to a real person: `OutreachCopy.live_pairs(level)` already filters
to Live x Live x a shared level, so if you are choosing a pair, call that
— never filter by status yourself. Idea and Dropped rows still exist in
the YAML (rows are never deleted, `oc:row_removed`), because leads already
sent a now-retired pair still need to resolve it; `cfg.hook(id)` and
`cfg.magnet(id)` return a row of any status for that reason, but nothing
new is ever offered from one.

## Code hands you the ids; you never choose them

By the time a hook line gets written, the planner has already picked the
`(hook_id, magnet_id)` pair for that person (`tools/planner/pairs.py`,
split evenly across fitting Live pairs, never the same magnet twice to one
person). The writer prompt, the verifier prompt and the reply agent all
receive `hook_id` and `magnet_id` already resolved. Never infer a pair
from content; never pick a different one because it "reads better."

## Writer rules (email 1's hook line)

- Write **one hook line only**. Everything else in the email — the
  greeting, the magnet line, the sign-off — is fixed text you never
  change or repeat.
- The magnet's `copy` cell is sent **word for word**. It is not a
  suggestion; do not paraphrase it, shorten it, or "smooth the join" by
  editing it.
- The subject is the hook's `subject` cell. It is never invented and
  never names the listing (`oc:subject_placeholder`).
- Never the word "ai" added by the writer. Luka's own sheet copy may say
  it and is kept as written (Luka 2026-10-28; `oc:says_ai` is a warning,
  `(?i)\b(ai|a\.i\.)\b`).
- No em or en dashes. 1-2 sentences, 25 words at most, no `?` and no ask
  (the magnet line carries the ask).

## Verifier rules

The verifier is the last reader before Luka. It reads the whole assembled
email (hook line + magnet line, inside `EMAIL_1_FRAME`) as the recipient,
never only the hook line in isolation, and judges whether who is writing
and why is clear, whether it could read as a renter or job-applicant email
and never a sales one, and whether Luka would send it from his own
account. Verdicts: `pass` (never while a required fix is open), `fix`
(rewrite **only** the hook line — the subject, magnet line and sign-off
never change), `hold` (the person gets no email). Always give reasons,
including on a pass.

## Reply agent fields

Every magnet carries its own `reply_context`: how we deliver, what, who,
by when, likely answers, and a `[asset <id>]` token (case-insensitive,
`\[asset\s+(\d+)\]`) naming which follow-up asset to send and when. Every
hook carries its own `reply_notes`, for replies that react to the hook
itself ("who is this?", "not my listing"). The reply agent reads both —
never a hard-coded rule of its own. `times_from` (the earliest day the
reply agent may offer a call) comes from the Reply context's own timing
language, read, never computed in code: the magnet's `deliver_by` date
when the Reply context names a delivery timeline (today, only the two
test magnets do), and today's date when it carries no timing rule at all.

## Placeholders

| Where | Allowed placeholders |
|---|---|
| A hook's `subject` | `first_name`, `company` |
| A magnet's `copy`, `email_2`, `email_3` | `first_name`, `company`, `listing_name` |

Aliases `firstName`/`firstname` -> `first_name` and
`companyName`/`company_name` -> `company` are rewritten at export time;
anything else unrecognised is `oc:placeholder_unknown`. `company` is
always the **short** firm name (`reply_text.short_company_name`) — a full
legal entity name never appears in an email (`oc:placeholder_unknown`
check happens before this; the short-name fill happens in code, never in
the sheet).

## Email 1 by pair (Luka 2026-10-30)

Email 1 is written **once per hook x magnet pair, by Luka**, on the sheet
tab `Email 1 by pair`. Code changes nothing but the slots. Why: stitching a
hook's Example to a magnet's Copy broke on about 4 of 10 launch pairs (M92
opens "That's why...", M93 says "this property"), and no agent smooths the
join.

- **Header row:** `Hook | Magnet | Subject | Email 1 | Notes`. Notes is free
  text, never read. Magnet ids take an optional `M` (`M92` = `92`).
- **Email 1 is the whole body as sent:** greeting to sign-off. It is not put
  in the frame.
- **Slots** (the only `{{x}}` allowed in Subject and Email 1), each filled by
  code from the person's research facts:

| Slot | Filled with |
|---|---|
| `{{first_name}}` | kept as is; filled at send |
| `{{company}}` | the short firm name (`reply_text.short_company_name`): "Atrium", never "Atrium Management Company" |
| `{{listing_name}}` | the `listing_name` fact |
| `{{listing_age}}` | from `listing_days`: whole weeks, rounded down (35 -> "5 weeks", 41 -> "5 weeks"); under 14 days, the day count ("9 days") |
| `{{hiring_role}}` | the `hiring_title` fact, as the job post words it |

- **No value, no email.** If a slot's fact is missing for a person, nothing is
  invented: the person is held (`email1:config_copy`, detail
  `slot_missing:<slot>`) and never sent a blank.
- **The writer never rewrites it.** It reads the filled email and answers
  only `ok`, or `hold` with a reason (a fact looks wrong, a slot reads badly).
  If it returns any email text that differs from the code-filled text by even
  one character, that person is stopped. The verifier may pass or hold; a
  "fix" that changes the text stops the person too.
- **Validator** (`export`): every ticked pair whose hook and magnet are both
  Live needs a row with a Subject and an Email 1 (`oc:pair_email_missing`).
  A slot outside the table is `oc:pair_slot_unknown` (error on a Live pair,
  warning otherwise). The same pair twice is `oc:pair_email_duplicate`. A row
  for an unknown or unticked pair is the warning `oc:pair_email_unused`.
- **Version:** the pair emails are in the config version. Any edit to a
  Subject or Email 1 changes it. Notes never do.
- **Old exports:** a config exported before the tab existed has no pair
  emails and loads unchanged. Every pair then keeps the frame path above
  (Example + Copy, near-verbatim) until the tab is filled and re-exported.
  The pick step's freshness check (`require_fresh`) keeps accepting such an
  export; `outreach_copy check` reads every tab and reports it STALE, so
  one `export --apply` picks the pair emails up. From then on, any edit to a
  pair email makes the export stale until it is exported again.

## Out of scope

This config and everything above apply to the **sales** lane only.
Podcast, advice, content and LinkedIn copy are untouched by this system:
they keep their existing hooks, templates and payloads, read none of this
contract, and are not exported into `outreach-copy.yaml` (only rows under
a `SALES` section row are).
