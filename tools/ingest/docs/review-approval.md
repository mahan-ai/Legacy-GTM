# Research facts and approval (R4/R7)

What it covers: the `send_vars` / `review_email` approval gate, which picks are gated, `review render`, dispatch's `push_hold`, run order and tests.
Moved verbatim from `tools/ingest/CLAUDE.md` on 2026-10-10; the rules an agent needs every turn stay in that file.
"Above" and "below" in the moved text refer to sections of the old single file; the `## Docs` table at the end of `tools/ingest/CLAUDE.md` says where each one lives now.

## Research facts and approval (R4/R7, 2026-10-05)

Spec: `context/process/16-research-driven-allocation.md` (R4 dispatch, R7
approval in Attio), as Luka confirmed it in decisions.md 2026-10-05,
"Send-time variables live on the person as one `send_vars` field" ("Yes,
build it"). Which campaign a person gets, and what it says, depends on
per-account research. **Exactly two person fields carry it, ever:**
`send_vars` and `review_email` (`schema.DESIRED`). `hook_status` is the one
approval switch; there is no `review_status`.

- **The routing file still carries the planner's facts** in two reserved
  keys skipped by `normalize_routing`: `person_vars` (`{record id:
  {variable: value}}`, e.g. `listing_name`, `listing_days`,
  `l3_first_name`) and `person_vars_expire` (`{record id: earliest
  expires_at}`, a date read as 00:00 UTC or an ISO datetime). **Only
  `review render` reads them. Dispatch never sends them.**
- **`send_vars`** (text): one JSON object, every per-pick variable plus
  `_campaign` (the campaign name, i.e. the row name, it was written for)
  and `_expires_at` (from `person_vars_expire`). Keys starting with `_` are
  never sent. A new variable needs no new field. Spec 16 R4 names the
  expiry key `_found_at` (+48 h); the routing file carries only the
  earliest `expires_at`, so the key is `_expires_at` and dispatch holds at
  `now >= _expires_at`, the same moment for a listing fact.
- **Which picks are gated.** `dispatch.uses_pick_vars`: the campaign's copy
  uses a per-pick variable (`dispatch.PICK_VARS` = the planner's
  `WALK_FACT_NAMES`: `listing_category`, `listing_name`, `listing_days`,
  `l3_first_name`). Hook-only copy ({{outreach_hook}}, no per-pick
  variable) keeps today's rule: pre-flight's `gate:hook_not_approved`, no
  second approval. Plain copy is never gated. LinkedIn picks are not
  gated (the render covers email copy only).
- **The send.** An Email pick's variables come from `send_vars_for(person,
  campaign name)`: its `send_vars` only when `_campaign` is this campaign,
  else `{}` (an older cycle's variables never ride another email).
  `lead_payload(..., send_vars=)` merges `sendable(send_vars)` into
  `custom_variables` on top of `flatten()` (its keys win a clash);
  `required_for`/`resolve_required` see them like any custom variable, and
  `cannot_go` gets them too, so a pick routed on its facts still claims its
  company slot. The `send_vars` and `review_email` fields themselves never
  ride a send.
- **The gate** (`review.push_hold`, called by dispatch for gated picks).
  The pick pushes only when its `send_vars` were written for this campaign
  and have not expired, `hook_status` is `approved`, and dispatch's own
  render of the email (from the judged campaign's `steps`, with the
  payload it is about to send) equals the stored `review_email`. Else:
  no `send_vars` for this campaign, not approved, or a different text
  stops `push:review_pending`; rejected stops `push:review_rejected`;
  expired stops `push:fact_expired`. An approval never carries over to
  text Luka did not see: a render that failed to land, a run with no
  render, copy edited at the provider, all hold.
- **Push order:** no `send_vars` for a gated pick (`push:review_pending`),
  missing variable, already enrolled, the gate, then the enrollment write.
  Counts: `held_review`, `held_fact_expired`. `dispatch.verdict` counts
  both as moved, so a day where nobody is approved yet (or every pick's
  facts went stale) never exits 1 as `PRE-FLIGHT FAILED` over an unrelated
  held lead.
- **The render** (`review.py`), for each person in `person_campaign`:
  subject + step-1 body (every enabled variant) of their one campaign,
  filled from the same `lead_payload` the push uses, read from the sending
  provider's own `campaign(cid)`.
  - Gated pick: builds `send_vars` from the routing file. Same text as the
    stored `review_email` (line endings and trailing spaces ignored) and a
    status of draft/approved/rejected: the status stands, flagged
    `review:unchanged`, and only fresher `send_vars` are written. **Else, if
    the approval Attio holds is still sendable** (`push_hold` is None on
    the stored `send_vars`), nothing is written, flagged
    `review:approval_kept`: research reruns every day and a with-days
    listing gains a day each time, so without this rule an approved
    slow-listing email would reset to draft on every run and never go out.
    It stands until `_expires_at`. Otherwise writes `send_vars`,
    `review_email` and `hook_status = draft`, flagged
    `review:reset_to_draft` when it was approved or rejected.
  - Hook-only pick: writes `review_email` when the text changed, never
    `hook_status`, so a render never resets a hook approval.
  - A variable the payload cannot fill stays visible as `{{name}}`, flagged
    `review:unfilled_variable`. Stops: `review:not_email`,
    `review:no_person`, `review:no_campaign_copy` (no such campaign, e.g. a
    what-if placeholder id, a failed read, or no step-1 copy),
    `review:not_personalized`, `review:failed` (an Attio read or write
    raised; counted nowhere else).
- **Approval is Luka's, batch by batch.** `hook_status = approved` is set
  only on his approval message (both batch systems check it with one
  parser, `refuse_approval` in
  `context/process/workflows/batch-cursor/round_dispatch.py`, which
  `context/process/workflows/batch/approve_drafts.py --approval` loads).
  Auto-approval is not a standing rule (Luka, 2026-10-16: "not yet").
- **Run order in the loop:** `review render --apply` on the day's routing
  file, then `dispatch execute`. A pick drafted today goes out on a later
  run once Luka approves it in Attio, as long as its `send_vars` have not
  expired: the next render keeps the approval and the next dispatch sends
  exactly that text.
- **Until `schema apply --apply` creates the two fields**, every render
  write stops `review:failed` and every gated pick holds
  `push:review_pending`; hook and plain picks push as before.
- **Tests:** `test_person_vars` (`send_vars` reading, the merge, clash,
  expiry, campaign match, routing facts never sent) and `test_review`
  (render dry/apply, the unchanged and approval-kept rules, hook-only
  renders, the gate, a failed render never sending unseen text, the
  verdict).
