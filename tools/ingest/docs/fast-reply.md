# Fast reply: replies, chase, referrals, objections, unsubscribe

What it covers: the whole fast-reply system (one Slack thread per lead, auto-send and draft gating, Cal.com booking, the reply sheet, Smartlead categories, objections, unsubscribe, follow-ups, the chase, referrals, the Microsoft inbox check, state, env, dev vs prod) and its prod rollout runbook.
Moved verbatim from `tools/ingest/CLAUDE.md` on 2026-10-10; the rules an agent needs every turn stay in that file.
"Above" and "below" in the moved text refer to sections of the old single file; the `## Docs` table at the end of `tools/ingest/CLAUDE.md` says where each one lives now.

## Fast reply (2026-10-08)

Luka's ask: every lead conversation lives in one Slack thread, and a lead
gets an answer within 5 minutes. Design: `context/flowcharts.html` tab 11;
decision: `context/process/decisions.md` 2026-10-08. **Deployed to DEV
only.** Prod is unchanged until `REPLY_AGENT_FUNCTION` is set on `gtm-ingest`.

**Flow.** Webhook → `events.apply_event` → (Jev) → `events.REPLY_HANDOFF`
(installed by `lambda_handler.py` when `REPLY_AGENT_FUNCTION` is set: an
async `lambda.invoke`) → `deploy/reply_handler.py` → `reply_agent.Agent`.
- Every `reply_received` from a resolved person is handed off, with ids,
  Smartlead ids (`stats_id`, `reply_message.message_id`, `sl_email_lead_id`,
  `app_url`), the reply, Jev's answer, `is_positive` (the SAME rule as
  today's alert, `_is_engagement`), `is_auto_reply`, and `needs_reply` =
  positive OR a Jev `question` (top answer `question`, or its probability
  >= 0.5; never an auto-reply; Luka 2026-10-08). The result carries
  `reply_handoff: true/false` (absent when the hook is not installed).
  **Questions are positive** (Luka 2026-10-09, Bill Sisson "Please send me
  info on who you are?": "all these questions are all positive!"): a Jev
  question is `is_positive` everywhere (`_is_engagement`): Attio task,
  Engaged freeze, "Replied - positive" status. The hand-off also carries
  `is_question` (positive only because of the question), which keeps the
  agent's turn DRAFT-ONLY (gate "question: needs your call"); category 5.
- Hook installed: `_engage` posts no Slack DM for replies (the agent owns
  Slack); the Attio task and the Engaged freeze still happen. A failed
  hand-off (hook raised or answered False) falls back to the DM.
- **No failure is silent** (2026-10-09). Failed hand-off: flag
  `events:reply_handoff_failed`; a non-positive human reply gets "⚠️ Reply ·
  fast reply never got it" (no task); auto/empty stay silent. A reply webhook
  that raises answers 200 + "⚠️ Reply ingest failed for <lead> (<campaign>):
  <reason>" (`events.short_reason`: no links, keys or reply words). The agent
  Lambda's `CrashGuard`: an escaped exception, a crashed turn/Send, or 20 s
  before the 300 s limit -> "⚠️ Fast reply crashed for <lead>: <reason>" (lead's
  thread, else top-level). `reply_agent health --env prod|dev` (read-only):
  last fastreply log, open drafts, 24 h errors (`logs:FilterLogEvents`, own group).
- **Their words only** (Luka 2026-10-09: "dont include trimmings of their
  email signature" / "i just want to know what text they wrote and sent").
  `reply_text.reply_body(text, first, last)` (stdlib, shared by events and
  the agent; `html_to_text` lives there too) cuts at the first quoted-history
  line ("On ... wrote:", "From:", "-----Original", ">"), "Sent from my",
  "--"/"__", a disclaimer (NOTE TO RECIPIENT, CONFIDENTIAL, "This email and
  any attachments"), a phone/Ph/Tel/Fax/Cell line, a bare email/URL line, or
  a short signature line with their name ("W.L. Sisson <><"); a sign-off
  line (Thanks, Best, Regards, ...) is kept, the rest goes. Never empty.
  Used for: the text Jev classifies (Bill read question 0.42 whole, 0.95
  trimmed), the alert parent, "*Name replied:*", the compact threads, the
  referral card quote, the Attio task, the sheet's G. The model still reads
  the full Smartlead thread. `python3 -m tools.ingest.reply_agent
  rebuild-parents --env prod|dev [--days 7] [--apply]` (Lambda kind
  `rebuild_parents`, dry by default, idempotent) redraws recent alert
  parents whose quote still carries a signature, footer kept (`_set_status`
  now keeps `status` on the thread state; older threads derive it).
- Agent: no thread + `needs_reply` → opens the thread (parent = today's
  alert via `events.slack_alert_blocks`, header "🚨 Positive email reply"
  for every opened thread, questions included, + a "Fast reply: <status>"
  footer it keeps updated); no thread + neither → the objection path below
  (never silent for a human reply); thread exists → posts
  "*Name replied:*" + quote; auto-replies stop there. An empty reply (no
  visible text, no attachment; Naresha Wallace, 2026-10-08) is an
  auto-reply: ingest hands it off with `is_positive`/`needs_reply` false and
  no Attio task (flag `events:empty_reply`; the old fail-open alert stays
  only when the hook is not installed), and the agent posts nothing, calls
  no model, writes no category, and logs one sheet row (Type "empty
  reply", How "no reply needed"). Then one OpenRouter
  call (structured output, `reasoning.effort high`, 150 s) with the static
  pack `context/reply-agent/` (nairon, luka, strategy, voice, the lane's
  playbook, assets) + the CRM record + the whole Smartlead thread (sorted
  by time; queued SENT items have `time: null` and sort last).
- Auto-send only when ALL hold: the reply that triggered this turn is
  positive (a question, or any non-positive reply in a thread, is
  draft-only: gate reason `question: needs your call`), intent
  `yes`/`later`, model `auto_send_ok`,
  the lane's next step is configured (its calendar link, or for a sales
  lead who wants the video, `tour_video_url`), fewer
  than `REPLY_MAX_AUTO_SENDS` auto-sends in the thread, `REPLY_AUTOSEND=on`,
  and `text_guards` pass (no dash, no placeholder, no link that is not an
  asset, the asset link present for `yes`, ≤1,600 chars, no sign-off the
  model wrote itself: "model wrote a sign-off"), nothing of ours
  still queued, and no reply of ours after theirs. Otherwise a draft with
  Send (`fastreply_send`, value = draft id, confirm dialog) + Open in
  Smartlead, headed "📝 Draft, needs your OK · <intent> · <the model's
  reason>" (the gate list goes only to the sheet's Notes). Any failure
  posts "Couldn't draft: reason" in the thread.
- **One open draft per thread** (Luka 2026-10-08, after Sam's thread kept
  a stale draft live next to a sent one). The thread state holds
  `open_drafts` and `last_draft_at`. A new draft, an auto-send or a
  Send-button send supersedes every older open draft: its Slack message
  is deleted with `chat.delete` (Luka: "if there are two emails from the
  lead (rare) then delete your draft above"; the bot's own message,
  `chat:write` covers it), the record is kept with status `superseded`
  and `deleted: true`, and its sheet row gets column J only ("replaced by
  newer draft" / "replaced by newer reply"). If the delete is refused, the
  message is greyed out instead: buttons gone, header "↓ Replaced by a
  newer draft" (or "↓ Replaced: a newer reply was sent"), text kept. A
  Send click on a superseded draft, on one not in `open_drafts`, or on one
  created before the thread's last send or newest draft sends nothing and
  posts nothing; a still-visible one is updated to "Already replaced — use
  the newest draft" (no ephemeral messages: the bot has no scope for
  them). The last check covers drafts made before this rule existed.
- Calendar (Luka 2026-10-08, `cal.py`). Every lane's next step is a call
  on its own Cal.com event (`context/reply-agent/assets.json` ->
  `calendars`): sales = team `nairon-ai` / `nairon-demo-call`; podcast,
  mentorship, content = Luka's own `luka-eric-vuqogn` / `podcast-guest-call`,
  `mentor-call`, `content-advice-call`. **The model writes only 1-3
  opening lines** (no sign-off, no times, no links except the sales tour
  video) and sets `offer_times`; code then appends the availability block
  and "Best,\nLuka":

      Would any of these times work for you?
      Fri Oct 9, 8:30-10am ET
      Mon Oct 12, 8:30-10am or 11:30am-3pm ET

      If not, grab any time here: <the lane's link>

      Or if you'd rather send me your calendar link, I'm happy to book whenever works best for you.

  Source: `GET https://api.cal.com/v2/slots?{teamSlug|username}&
  eventTypeSlug&start&end&timeZone=America/New_York&format=range`, header
  `cal-api-version: 2024-09-04`, no key. Ranges that touch are merged; next
  10 days, nothing sooner than now + 20 h, up to 3 days, up to 2 ranges a
  day. A failed or empty fetch logs `kind=calendar` and the block becomes
  the link + the hospitable line; it never fails the reply. What we offered
  is kept on the thread state (`offered`). Guards: a clock time in the
  model's own lines drafts ("a time in the model's own lines").
- Booking (`REPLY_AUTOBOOK`, dev `on`, prod default `off`). The model also
  returns `booking.kind` for their latest reply. With autobook on and a
  calendar for the lane:
  - `offered_range_time` / `new_time_with_tz`: code re-checks the time is
    free, then `POST https://api.cal.com/v2/bookings` (header
    `cal-api-version: 2024-08-13`, no auth; `username` for Luka's events,
    `teamSlug` for the team one; attendee in their zone). Success is a 2xx
    AND `data.status == "accepted"`, then "📅 Booked …" in the thread, the
    uid kept on the thread, and the confirmation ("Booked, the invite is on
    its way for Mon Oct 12, 9am ET") auto-sends. Inside an open range but
    taken (409, "already has booking"): fresh times, auto-sent ("That time just got
    taken"); any other refusal drafts (below).
    A transport error: a draft and a warning, never a confirmation.
  - **Fixes (2026-10-09).** Only a positive, non-question reply books on its
    own; a question or non-positive reply naming a time is a Book it draft.
    Free = inside any `/v2/slots` range at any minute (12:15 books); outside
    them, or a day with no slots, drafts that day's ranges (else the next days).
    First `cal.Cal.bookings_for(email)` (read-only, `CAL_API_KEY`; the filter is case-sensitive,
    so as given + lower-cased): an upcoming booking drafts, a failed check holds; Book it re-checks.
  - **Booking-sends (2026-10-09, audit).** Send stays instant (Luka).
    - The model's read decides too: intent not `yes`, `auto_send_ok` false, or a clock time in its
      lines = a Book it draft, never an auto-booking. The confirmation is its lines + "Booked, the
      invite is on its way for …" (`Thanks Dana.` only when it wrote none), like a Book it draft.
      A Book it draft keeps the model's lines only for a `yes` or `question` read; `later`,
      `objection` or `other` opens `Thanks Dana.` (review 2026-10-09: "I'll reach back out on the
      19th." sat above "Booked…", and Luka can only tap Book it).
    - A colleague names the time: Book it books THEM as the attendee, the lead in Cal.com `guests`
      (2024-08-13 body); both addresses are checked for an existing booking first.
    - "That time just got taken" only on a 409 or Cal.com's "already has booking at this time"
      (`cal.is_taken`; Cal.com answers 400 with that message). Anything else (out of bounds,
      pending) is a draft + ⚠️: "Sorry, <time> doesn't work for me." + that day's other times with
      the refused slot cut, else the next days without it (`_other_times_draft(exclude=)`; review
      2026-10-09: it used to keep the model's "Monday works great" over a block offering the
      refused time again). The fresh times leave out the refused slot (`cal.without`).
    - Stale times at Send (`stale_times`): a draft's first offered range starting before now +
      2 h, or a Book it time already PAST (review 2026-10-09, "when i send send, it sends
      instantly": "can we do 11 today?" at 8:30 books; Cal.com's own minimum notice decides,
      its refusal is a ⚠️ with nothing sent). Send re-fetches `/v2/slots` and replaces ONLY the
      code-built block (found by `cal.block_text` of the stored labels; the model's lines never
      change); the "Sent" message shows the exact text + "🔄 … fresh times at Send". A past Book
      it time, ranges written into a sentence, or a failed/empty fetch: refused "⚠️ Times went
      stale, redraft", the draft stays pending. The digest marks such drafts "⚠️ times went stale".
    - Shown ranges (`cal.tidy`): starts rounded up to :00/:30 ("8:40-10am" → "9-10am"), and
      nothing before 8am in the lead's zone (`cal.lead_zone`: person `primary_location`, else
      company, state → `tools/linkedin/timezones.py`; else ET). Labels stay ET. Both deploy zips
      ship `linkedin/timezones.py`; without it every lead reads ET.
  - `offered_day_no_time`: asks which time, with that day's ranges.
  - **A day and a window, no exact time (`day_window`, Luka 2026-10-27, Brandy: "Friday morning?? I'm central
    time so anything before 1PM would work").** The model fills `day`, `tz`, `window_start`/`window_end`;
    `cal.window_pick` takes the first open time in it (:00/:30, never before 8am theirs) and books it like a
    named time. Nothing open: a **Book it** draft proposing a time inside it, 2 h before its end on the hour
    ("before 1pm" -> 11am), `book.override`; the tap books it as the owner past the open hours
    (`allowConflicts` + `allowBookingOutOfBounds`, CAL_API_KEY, cal-api-version 2026-02-25). A held turn
    (question, not auto-sendable) gets the same pick as a Book it draft.
  - `new_time_no_tz`: a draft with a **Book it** button (`fastreply_book`,
    read as ET); the click books first and sends only when accepted.
  - `their_calendar_link`, `cancel_or_reschedule`: a draft for Luka.
  Autobook off: any named time drafts "booking a time needs Luka".
  `/v2/slots` can show a just-booked slot for about a minute, so the
  booking POST's own answer decides. `cal.Cal.cancel(uid)` exists for ops
  and tests only.
- **One sign-off** (send hygiene, 2026-10-09). `strip_signoff` cuts any
  sign-off the model wrote anyway before `compose` adds "Best,\nLuka": a last
  line "Luka" / "Luka Eric" (a "-", "–" or "—" before it allowed) plus the
  short closing line above it ("Talk soon,", "Best regards", "Thank you,", or
  any line of up to 4 words ending in a comma), "Best, Luka" on one line, or a
  known closing left last with its comma ("Best regards,"). The chase's
  `finish_text` uses the same rule. `text_guards(..., model_text=)` adds
  "model wrote a sign-off" when the model's own lines had one, so that
  auto-send becomes a draft (normal turn, objection / other, chase touch).
  Sample of 11 real Opus 5.5 turns on 2026-10-09: none signed off, even when
  the lead asked it to. Live on dev 2026-10-09 (lukaeric+sh1, campaign 4102456): a yes
  whose real model text was given "Talk soon,\nLuka Eric" drafted with the one gate
  reason "model wrote a sign-off"; Send delivered one "Best,\nLuka" (read in
  the test inbox).
- The reply sheet (Luka 2026-10-08, "a simple google sheet with all the
  replies and responses from us"): spreadsheet
  `1lmqrTyC8lY5zuK_Le3rF7MsioZdEZ6jtYEtHe_fH8fU`, tab `REPLY_SHEET_TAB`
  ("Replies" = prod, "Dev tests" = dev), columns A-O: Date (ET) · Lead ·
  Company · Email · Campaign · Lane · Their reply (their words only, ≤600) · Type
  (model intent, else Jev: out of office / left company / bounce / not
  interested / referral / other) · Our response ("DRAFT: " prefix for a
  draft) · How (auto (scheduled) / draft waiting / no reply needed / failed:
  …) · Sent at (ET) · Minutes to reply · Slack thread
  (`https://naironai.slack.com/archives/<channel>/p<ts without the dot>`) ·
  Status · Notes (follow-up date, gate reasons). One row per reply the agent
  receives, quiet and auto-replies included, never a duplicate:
  `values.append` on `'<tab>'!A:O`, RAW, INSERT_ROWS, Status sent as null
  (skipped). **Column N, Status, is Luka's dropdown: nothing here ever
  writes it.** The row number (from `updates.updatedRange`) is stored on the
  draft (a replay or a redraft adds no row: its draft gets the lead's
  existing row, below), and a Send-button send updates only `I<row>:L<row>` (sent text,
  "sent by <user> via Slack", sent at, minutes). Auth: stdlib OAuth refresh
  as crm@naironai.com (`grant_type=refresh_token` at
  `https://oauth2.googleapis.com/token`), the access token cached per warm
  Lambda until a minute before expiry. Off unless `REPLY_SHEET_ID`,
  `REPLY_SHEET_TAB` and the three `GSHEETS_*` values are set. A failure
  logs `kind=sheet_failed` (`invalid_grant` = Luka must re-consent the
  crm@ token) and never blocks a reply.
- Timing (Luka 2026-10-08, "we need to wait minimum 3 mins"): an auto-send
  carries `scheduled_time = max(their reply + REPLY_SEND_DELAY_SECONDS
  (180), now + 30 s)` and is posted as "Scheduled · goes out ~<time> (N min
  after their reply)". Smartlead's queue adds ~0-90 s, so it lands 3-4.5
  min after their reply. A second reply inside that window drafts, because
  our first answer is still queued (SENT with `time: null`). The Send
  button sends now (no `scheduled_time`; Luka 2026-10-09: "when i send
  send, it sends instantly": never schedule it to the lead's morning).
- Send: Slack → `tools/web-uploader/api/slack-action.ts` (signature checked
  with `SLACK_SIGNING_SECRET`, 5-minute window) → async invoke
  `{kind: "slack_action"}` → `handle_action`: draft `pending→sending→sent`
  (a double tap is a no-op), send now, draft message updated to "Sent by
  <user> at <time>", the sent text posted in the thread.
- Speed to lead (Luka 2026-10-09): the message showing our sent text gets a
  context line, "⏱ Speed to lead: ~3m 05s · auto-reply" (their reply → the
  `scheduled_time`, "~" for Smartlead's 0-90 s queue; booking confirmations
  and "That time just got taken" included) or "19h 20m · sent by luka"
  (their reply → the moment Send succeeded). `<1 h Xm YYs`, `<48 h Xh YYm`,
  else `Xd Yh`. No line for a follow-up on a promised date (draft `followup`
  or the thread's `follow_up.draft_id`) or referral campaign sends. Each
  send appends `{at, seconds, by}` to the thread state's `speed_to_lead`;
  the sheet's L is `round(seconds / 60)` of the same number
  (`speed_seconds`); a Send keeps the sent message's ts as `sent_message_ts`.
- Status reactions (Luka 2026-10-09): one bot reaction per parent (alert, compact, referral `card.parent_ts` or old `card.ts`): ✅ answered / queued, 🟠 open draft, unanswered reply or card awaiting a click, ⚪ closed after a second no, nothing pending or sent, skipped / stale.
  Pure mappings `status_reaction(state)` / `referral_reaction(rec)`, synced from `_set_status` (not mid-turn) and referral post / Approve / Skip: add new, remove old, name kept as `reaction` (same = no call).
  Needs `reactions:write` (granted 2026-10-09); any refusal logs `kind=reaction_failed`, never blocks a reply.
  Backfill: `python3 -m tools.ingest.reply_agent reactions --env prod|dev [--apply]` (Lambda kind `reactions`, dry by default, idempotent; run dev 16 / prod 7, 2026-10-09).

**Smartlead lead categories (Luka 2026-10-08: an out-of-office is not a
reply; he wants unique POSITIVE replies).** Smartlead's raw reply count
cannot change, but its interested/positive filters read lead categories,
which nobody set. With `SMARTLEAD_CATEGORY_WRITES=on` the agent sets one
after every reply it receives (quiet ones included):
- From the model's intent when it ran, else Jev (confidence >= 0.6):
  yes/later → 1 Interested; a time they named that we did not book (draft,
  Book it pending, slot taken) → 1; **2 Meeting Request only when Cal.com
  accepted a booking** (the same moment Attio reads "Meeting booked"), and
  a successful Book it click upgrades the lead to 2; question/objection → 5 Information Request (an objection Jev
  reads as not interested → 3); Jev only: left company / wrong person /
  referral → 7, not interested / unsubscribe → 3, bounce → 9. **Out of
  office gets no category** (2026-10-08): Smartlead's autoReactivateOOO
  restarts those leads itself (commit 60d6cf9). Objection-path replies (hard
  no, soft no, objection) → 3.
  **4 (Do Not Contact) is never written by code** (`set_category` refuses it).
- Read first (`GET /leads/?email=` → `lead_campaign_data[].lead_category_id`),
  write only when it is empty or the one we wrote last
  (`reply-categories/<email>.json` under the state prefix): a category a
  human set stands. Ours never downgrades: a later auto-reply (6, 7, 9)
  keeps a person's reading (1, 2, 3, 5), and a plain yes keeps Meeting
  Request. Write: `POST /campaigns/{cid}/leads/{lead_id}/category`
  `{"category_id": N, "pause_lead": false}` → `{"ok": true}` (falsified by
  hand on dev lead lukaeric+t6, 2026-10-08: read back 7). A failure logs
  `kind=category_failed` and never blocks the reply.
- **Smartlead's own AI writes Out Of Office (6)** (Luka 2026-10-09, "turn
  it on"; set 2026-10-10, `runs/2026-10-10-smartlead-ooo-categorise.json`).
  The switch is `ai_categorisation_options: [6]` on `POST
  /campaigns/{id}/settings` (read back `[{"id": 6, "label": "Out Of
  Office"}]`, `smartlead.OOO_CATEGORY_ID`, in `build_smartlead_config` for
  every new campaign). NOT `autoCategorizeOOO`: Smartlead 400s it beside
  `autoReactivateOOO` ("mutually exclusive"), and `autoReactivateOOO` only
  restarts a lead whose reply carries category 6; with the list empty, 17
  production OOO replies on 10-08/09 ended COMPLETED, uncategorised. A
  settings write leaves the campaign status alone (15 read back). Ours never
  overwrites a 6 ("kept: set by someone else"), and its
  `LEAD_CATEGORY_UPDATED` echo is unmapped: `events:ignored_event`, no DM,
  no Attio write, no hand-off (selftests in both modules).
- Smartlead echoes a category change as `LEAD_CATEGORY_UPDATED` (webhook
  855794 subscribes it; none had arrived ~5 min after the hand-test).
  While `REPLY_HANDOFF` is installed, `events.apply_event` records an
  Interested / Meeting Request / Not Interested echo quietly: status values
  written, no Attio task, no Slack alert, no company write, flag
  `events:category_quiet`. Without the hook it behaves as before.
- The first 8 prod replies (Replies tab, Oct 6-7): `python3 -m
  tools.ingest.reply_agent backfill-categories` (dry: one GET each, prints
  now → target) / `--apply` (one async invoke of `gtm-reply-agent` per lead,
  kind `category`, same empty-or-ours rule). Greg, Clint → 1; Sharee,
  Jonathan, April, Adriane → 7; Jody, Kathleen → 6. Dry run 2026-10-08: all
  8 empty, all 8 would be written. NOT run.

**Objections (Luka 2026-10-08: "turn neutral/light objections/not
interested into conversations, at least 25% of the time").** A human
non-positive reply with no thread (not an auto-reply, not empty, not a
referral / left-company / out-of-office / bounce, not a "talk to my
colleague <address>") gets one model call with the context pack and
`OBJECTION_INSTRUCTIONS` / `OBJECTION_SCHEMA` (kind, reason, timing,
reply_text). Kinds:
- `hard_no` (hostile, rude, a flat no): quiet, never answered; sheet Type
  "hard no", Notes "consider DNC"; category 3. An explicit stop request is
  an opt-out instead (below): DNC is automated for that only.
- `soft_no` / `objection`: a compact thread in #alerts, no siren: a 2-line
  parent ("🟡 Soft no · Name (Company) · campaign" or "🟡 Objection:
  <reason> · …" + "Draft in thread ↓"), their reply, and a DRAFT with Send
  (gate "objection: draft only"; "no off-ramp line" flags a draft without
  "I won't keep emailing"); sheet Type "soft no" / "objection: <reason>";
  category 3. The draft answers the reason only from the lane playbook's
  Objections section; sales may offer the tour video.
- `question` (Luka 2026-10-09: "who are you?", "send me info", "what is
  this?"): the normal reply flow, exactly like a positive question: the 🚨
  thread, a draft from the lane playbook, draft-only (`objection_read:
  question` in the log). The podcast playbook answers "who is Luka / send me
  info" with one or two lines + `podcast_info_url`
  (https://naironai.com/podcast/guest, a top-level asset so the guards allow
  it; the model sees it as "Info page").
- Named links (Luka 2026-10-09, `LANE_LINKS`): top-level assets `demo_url`,
  `faq_url`, `security_url`, `trust_center_url`, `about_url`,
  `voice_agent_url` (sales) and `academy_url` (podcast, mentorship, content),
  listed per lane under "Named links" in the user message; the playbook maps
  question to link; `cal.asset_links` allows them. Never the homepage or the
  Carroll / Hyro case study; link a page, never restate it (nairon.md).
- `other` (not a no, not a question: "Thanks!", "ok"): a compact thread
  with a DRAFT too (Luka 2026-10-09: "it should have been responded to"):
  "🟢 Reply · Name (Company) · campaign" + "Draft in thread ↓", their words,
  a draft (gate "reply: draft only", no off-ramp needed); thread kind
  `reply` (no one-no rule); sheet Type "other", no category 3.
- Never answered: `hard_no`, auto-replies, empty replies.
- One objection reply per thread, ever: a second non-positive human reply in
  that thread is a quiet hard stop (no model call; Type "hard no (second
  no)"). A positive reply or a question is answered as usual.
- Re-engagement: when the objection draft was SENT and the lead replies again
  (not an auto-reply, not a second no), the new row's Notes say "re-engaged
  after objection reply" and the original row's Notes get "re-engaged".
  `python3 -m tools.ingest.reply_agent objection-stats --env prod|dev`
  (Lambda kind `objection_stats`, reads the thread states): drafted / sent /
  re-engaged / closed / rate (goal 25%).
- Live check, 2026-10-08 (read-only): John (john@hifipm.com, campaign
  4086413, "No thanks, not interested right now.") reads soft_no, timing,
  draft "John, totally get it… When would be a better time for me to check
  back? Either way, I won't keep emailing.", guards clean, $0.03.
- **Silent paths (2026-10-09).** A colleague address counts only in their words (`reply_body`), never a signature. A human referral with no card (no address, other domain, personal lane, referrals off) falls back to the objection call + `REFERRAL_FALLBACK_EXTRA`: 🟢 thread, draft asking for the intro or the email (personal-lane note kept). Objection-model failure: top-level "couldn't draft" (`objection_failed`). `lane_of("referral/...")` = sales.
- **Generic-inbox referrals are ignored (Luka 2026-10-09, Daisey Alvarez: "CONTACT THE NEW POINT OF CONTACT ... CALL 214.265.7227 OR INFO@MAYFAIRMGT.COM").** A referral that points ONLY to a shared or role mailbox (`referrals.ROLE_MAILBOXES`, any domain) or a phone number, naming no person (`referrals.generic_only` over the extraction; a person's name, a personal address, or a personal address in their words the model missed all count as a person), automated or human: no Slack, no draft, no reaction, action `referral_ignored`; one sheet row (Type "referral (generic inbox)", How "ignored", Notes the addresses then phones); category 7; no Attio write of ours (lead lists skipped). An out-of-office (return date, stand-in, Jev out_of_office) is never this. With referrals off the extraction still runs, only when their words hold an address, a phone or a wrong-person line. A named person without an address still gets the 🟢 draft; a personal address the card. A thread state marked `ignored: {at}` reads ⚪ (`status_reaction`) until they write again.
- **Wrong-person replies are a person, not an auto-reply (Luka 2026-10-09, Jaazyel Benzant: "Good afternoon Luke I do not work at that property I think you have me confused"; "we need to take advantage of these!").** Ingest marks Jev `left_company` >= 0.6 auto; the agent re-reads only that case (`_human_reread`): their words look like a person's (`looks_human`: a greeting / first person / a wrong-person line, and nothing `looks_automated` flags: "automatic reply", "out of office", "no longer ... as of", "not monitored", an all-caps notice) AND the extraction (now also `automated`, `wrong_person_human`) says `automated: false`. Then the whole turn treats it as a person. A wrong-person human naming no one opens the normal 🚨 thread with a DRAFT (never auto-sent; `WRONG_PERSON_EXTRA`: thank, sorry for the mix-up, then sales asks who handles leasing there and their name or email, other lanes a better fit only if natural); sheet Type "wrong person", category 7. Their words alone (`wrong_person_words`) add the same hint in an existing thread and on a `replay --draft-only`. Naming a person or a personal address: the referral path; a generic inbox only: ignored. **Jev's own `wrong_person` (Luka 2026-10-12, Jennifer Millican: "I do not oversee those communities..." read `not_interested` 0.61):** Jev now has a `wrong_person` option (works there, not theirs to handle: another property, region, department), separate from `left_company` (the data problem). A confident reading (>= 0.6, `jev_wrong_person`) makes the reply a referral candidate (`REFERRAL_JEV_TYPES`), counts as wrong person even when the extraction misses it, and opens the same wrong-person draft in a thread; Slack shows `Jev: wrong_person`, Smartlead category 7, Attio enrollment `Wrong person` (`events.py`), never `Replied - negative`.
- **Named pointer ask (Luka 2026-10-12: "this type of 'Hey does John run leasing? intro?' approach i want for most responses like this from l3s and l4s. it requires research and then to look very genuine").** `pointer.py` (pure) + `Agent._pointer_ask` / `_pointer` / `_pointer_research`. Who: a sales-lane reply (lane read in `_answer`) that is a wrong person (`routed["wrong_person"]`), or any reply on the thread path from an L1/L2 sender (`pointer.replier_level`: Attio `person.target_level`, dev fixture `target_level`, else `enrich.target_level(job_title)`). Never on an objection thread, a timing answer, an opted-out thread or a follow-up; `REPLY_POINTER=off` disables (Config `pointer`, default on, both deploy scripts). Research, Opus 5.5 through `complete_json`: Attio first (`attio.referencing("people", "company", [company_id], target_object="companies")`, read-only; dev: the fixture company's `colleagues`), minus the sender and do-not-contact, kept only when a head of leasing or operations (persona Head of leasing / Head of operations, or an L3 leasing/operations title, `pointer.is_head_title`; Luka 2026-10-12: "i wouldn't go soo high to csuite. i'd ask an into to the head of leasing or head of operations": never C-suite, L4, CEO/COO/CFO/chief/president/owner/founder/partner/principal) and never a property or community manager; the prompt prefers a head of leasing over a head of operations; `pointer_pick` returns a candidate ref or null + one web query. Null with an Exa key: one Exa search (5 results, 1,500 chars each), `pointer_web` reads it; code refuses a name not written in the result it cites, a title that is not a head of leasing or operations (an executive, owner or partner included: Atrium's "Adam Wonus, Partner" from the 2026-10-12 dev e2e is refused), a property/community manager, the sender. Nobody qualifies: no pointer, and a wrong person gets the generic ask, which names the company by its short name ("who runs leasing at Atrium?", `WRONG_PERSON_ASK`); an L1/L2 gets the intro ask without a name (`pointer.intro_extra`: "who runs leasing at Pure? would you mind pointing me to them?", gate `INTRO_ASK_NOTE`, always a draft, Slack "🔎 No head of leasing or operations found: asking who runs leasing"; Luka 2026-10-12: "we dont want to send videos to agents ... we want to ask for intros to their managers etc."). **No tour video for L1/L2 or a wrong person in sales:** `without_video(assets)` takes it out of the whole prompt (assets.json included) on the reply turn, the objection turn (`Agent._leasing_staff`: the thread's `replier_level`, else their CRM record) and the chase touches (`state["replier_level"]`, set on the thread's first L1/L2 turn); `REPLY_POINTER=off` restores the old turns. Nobody on file and no Exa key: no model call at all. Found: the reply prompt gets `POINTER_EXTRA` (a wrong person's "who handles leasing" hint is replaced by it; an L1/L2's is added): name as written, never he/she, one question "is <name> the one who runs leasing there, would you mind introducing us", no pitch/video/link; the gate gets `pointer: <name>, <title> (Attio | web: <url>)` so it is ALWAYS a draft (autobook skipped); Slack shows "🔎 Asking about <name>, <title> (Attio)" over the draft; sheet Type stays "wrong person" (category 7) or is "pointer ask" for an L1/L2. The thread state keeps `pointer` (or `{"name": null}` after a no-fit), so a thread is researched once; a failed call remembers nothing and the turn goes on exactly as before. Log `kind=pointer` (found, source, candidates, searched, results, refused; never names or reply text). People-finder roster pulls (Apify) are not in it: Attio already holds the finder's output. **Every intro ask is Luka's 5-part hamburger (2026-10-12: "intro like 3 bulletin points short. and action oriented final CTA asking them for the intro question. remember needs to be personalized to their role/level"):** `pointer.HAMBURGER` in `pointer_extra` (named), `intro_extra` (L1/L2, nobody named) and `wrong_person_sales_extra` (a sales wrong person, nobody named; replaces `WRONG_PERSON_EXTRA` there): one intro line, three `- ` bullets opening with a verb, facts from nairon.md only, aimed at the sender (`pointer.sender_title` + level: `ROLE_ANGLES` L1/L2 their day on the desk, L3 the operation, L4 the business), then the ask. `compose` keeps consecutive `- ` lines one paragraph (one `<p>` with `<br>`s). **Problem first (Luka 2026-10-12, Angela Johnson's referral card: "lead with the problem. then offer our solution ... across the board ... perosna specific, not generic"):** voice.md rule 10 and the sales playbook's "Problem first, by persona" (L1-L4 map) reach every draft; the intro ask's lead-up names `pointer.ROLE_PROBLEMS[level]` before the solution bullets; the referral rewrite (`REWRITE_INSTRUCTIONS`) is problem first and never offers an L1/L2 the video (its bump asks who runs leasing). **`referrals rewrite-card --env prod --y EMAIL [--title T] [--apply]`** (Lambda kind `rewrite_card`): a PENDING card's email written again under today's rules, `--title` correcting Y's title and level (the Exa lookup can match a namesake: Angela Johnson read as an LA real estate agent), the card updated in place so Approve queues the new text; dry prints the text only. **No email carries the opt-out line (Luka 2026-10-21: "lets remove the if its not a fit line in our emails, its giving it away"; bumps lost it 2026-10-12):** `referrals.without_opt_out` on every referral body and bump (card, rewrite-card, Approve's `ref_body`/`ref_bump`).
- **Short company names in every email (Luka 2026-10-12: "PLEASE NEVER USE THE ENTIRE COMPANIES NAME!!! THIS SHOULD BE just 'leasing at Atrium'").** `reply_text.short_company_name` ("Atrium Management Company" -> "Atrium", "Burton Carol Management (formerly Consolidated Mgmt)" -> "Burton Carol"; a parenthetical and a dba tail dropped, trailing legal/business words stripped, a generic-only name kept as is) and `fix_company_names` (every longer form -> the short one, case-insensitive, whole words, never inside a URL or an address). Applied where each model answer comes back, so every `compose` after it is covered: `_answer` (every reply, booking and pointer path), `_objection_model` (objection and "other" threads, redrafts), the chase/follow-up touch, the referral rewrite (`ref_subject` / `ref_body` / `ref_bump`). Names come from `turn_companies` (the event's `company_name`, the thread state's, now stored at thread open, and the CRM lead's company); every prompt gets `company_line` ("Their company: call it \"Atrium\"..."), `pointer_extra` uses the short name, voice.md rule 8 says it, and `text_guards` flags a full name that got past ("uses the company's full name": a draft). Same day, voice.md rule 9 and the pointer openings: never a line about how fast or slow they replied (the Brittany dev draft said "appreciate you getting back to me so fast" to "Sorry for the delayed response!"). Old threads opened before 2026-10-12 carry no `company_name`, so their chase touches rely on the prompt alone.
- Objection thread: a reply naming a time (`timing_answer`: "Q1", "January", "next year"; not with stop/never) is the normal turn + `TIMING_ANSWER_EXTRA` (later, follow-up date, draft), not the second-no stop.
- Colleague / CC'd writer: hand-off `reply_from {email, name}` + `reply_cc` (`replyReceivedFrom`/`to_email`, `to_name`, `cc_emails`; inbox check: Graph `ccRecipients`). The agent prefers Smartlead's REPLY `from`/`cc` (verified live), tells the model whom to greet (`WRITER_EXTRA`); `_send` cc = REPLY_CC first, then writer + their cc (not the lead or its +tag base, not our mailbox domain; max 5; on the draft for Send).

**Unsubscribe is systematic (Luka 2026-10-09; replaces "never automate DNC" for explicit opt-outs only).**
Before any other path, a human reply's words (`their_words`) go through `opt_out_words` (stop on its own line, unsubscribe, remove me, take me off, do not / don't contact or email, no more emails, opt out; never "stop by"); a hit asks the objection model too (`opt_out` in `OBJECTION_SCHEMA`; the objection path's own call can raise it alone).
- **Nothing in Slack** (Luka 2026-10-09: "i dont want unsubscribe alerts in slack"): no ⛔ line, no card, no reaction for an opt-out of either kind.
- Both agree: `SmartleadProvider.unsubscribe_lead` (global, IRREVERSIBLE, over the agent's transport), Attio `do_not_contact = true` (person by email, merged by record id), every `campaign_queue` entry deleted (`GET /objects/people/records/{id}/entries`), the thread state gets `opted_out` (follow-up dropped, open drafts deleted, Send refused; no thread: a state with no conversation, kind `unsubscribe`, no Slack parent; their own thread: their reply not posted, the parent's status "⛔ unsubscribed" ⚪), sheet Type "unsubscribed" / How "no reply (opt-out)" (a failed step in Notes and the `opt_out` log line), category 3, lists intent unsubscribed (Stopped - unsubscribed). Never an email; a later reply in their own thread is posted, never answered. Dev skips Attio.
- Only one agrees, or someone other than the lead wrote it (`_possible_opt_out`): a hard no, NOT unsubscribed. Quiet, never answered, never chased, category 3; sheet Type "hard no", Notes "possible opt-out (keyword | model | keyword, model failed | written by <address>, not the lead), not unsubscribed"; lists intent hard no (Closed - said no). No thread: nothing kept. Their own thread: open drafts deleted, `chase_status` Stopped (reason never says "unsubscribed"), `possible_opt_out` on the state, the parent ⚪ until they write again.
- The old "Unsubscribe?" card is never posted now. Its buttons (`fastreply_unsub` / `fastreply_unsub_no`, `_handle_unsub_action`, `unsub_confirm` on the state) still work on an old card (none in prod): Unsubscribe = the above by the clicker; Not an opt-out = the reply re-run as a draft (`opt_out_cleared`), its sheet row updated (H-J).
- `is_opted_out(state)` is the check every send/chase path must honour. events: `LEAD_UNSUBSCRIBED` sets do_not_contact unless already set.

**Follow-up dates (2026-10-08).** A reply that promises "I'll reach back out
around X" (an auto-sent `later`, or a draft with a follow-up date sent by
Send) stores `follow_up {date, promised_at, sheet_row}` on the thread.
Weekdays 13:00 UTC (9am ET) EventBridge rule `gtm-reply-agent-followups`
invokes the agent `{"kind": "followups", "apply": true}` (created
idempotently by `deploy.sh`; dev has no rule, run it by hand):
`python3 -m tools.ingest.reply_agent followups --env prod|dev [--apply]`.
Every thread whose date has come (ET), not yet drafted, and with no reply
from them since the promise (`last_reply_at`) gets a follow-up written by
the model from the whole thread ("you said to try back this week…"),
posted as a DRAFT with Send in the lead's existing thread (gate
"follow-up: draft only"); the original row's Notes get "follow-up drafted";
`follow_up.drafted_at` makes it once. Threads that promised a date before
this shipped carry no `follow_up`; register those by hand:
`python3 -m tools.ingest.reply_agent add-followup --lead EMAIL --campaign ID
--date YYYY-MM-DD [--apply]` (Lambda kind `add_followup`; dry unless
`--apply`). With no thread yet it saves a minimal state (alerts channel, no
Slack message); when the day comes the run opens a compact parent ("🗓
Follow-up due · Name (Company) · lane" + "Draft in thread ↓") and drafts in
its thread. Clint Thomas (Portico, 4091647, "I'll circle back next week",
2026-10-07) is the first: date 2026-10-13.

**Morning digest (Luka 2026-10-09, "morning digest of all drafts. and they can be in the threads").**
EventBridge `gtm-reply-agent-digest`, `cron(0 7 * * ? *)` (8am UK in summer time, 7am after the clocks go back; `deploy.sh`, `DIGEST=off` disables it) → `{"kind": "digest", "apply": true}`; by hand `python3 -m tools.ingest.reply_agent digest --env prod|dev [--apply]` (dry by default).
ONE top-level #alerts message "☀️ Morning: N drafts waiting", nothing when N = 0. Lines oldest first: `Name (Company) · reply draft|follow-up|objection|referral|unsubscribe? · waiting 14h · <thread link>` (`slack_thread_link`).
Counted: each thread's `open_drafts` whose record is `pending` and not older than the thread's last send/draft (Send's own stale rule); `referrals/` records `pending`; and any record whose `kind` starts `unsub` with `status: pending` (the thread state, a dict on it, its open draft, or a referral record).
Not seen: a draft Luka answered by hand in Smartlead (it stays pending, so it is listed).

**The chase (2026-10-09, `chase.py`; tab 13).** The weekday run above IS the chase now (a promised date is touch 1): up to 4 DRAFTED touches. Cadence (Luka: "2 / 5 / 10 / 20 days, touch 4 lands about 3 weeks after our answer"): touch n is due a FIXED `chase.OFFSETS[n-1]` = 2 / 5 / 10 / 20 days after OUR ANSWER to their latest reply (`chase.answer_at`, kept as `chase_answer_at` and on each touch), NOT gaps between touches; ET days. "Later with a date": touch 1 ON their date, touches 2-4 5 / 10 / 20 days after that date. A due date on a Saturday, a Sunday or a US holiday moves FORWARD to the next workday (`next_workday`), never back to Friday: a touch never comes before its offset (audit 2026-10-09: Greg's Thursday answer got touch 1 the next day; a Thursday answer now gets touch 1 on Monday). Never on the day of our previous email either (then the next workday). `chase.US_HOLIDAYS`: observed US federal holidays 2026-2027 (New Year, MLK, Presidents', Memorial, Juneteenth, Independence, Labor, Thanksgiving, Christmas; Columbus and Veterans Day left out, PM offices stay open); extend it before 2028. Touch links never repeat one of ours (audit 2026-10-09, Bill Sisson got the podcast guest page in our answer and touch 1 would have sent it again): "used" = this chase's touch assets + every link in OUR SENT bodies in Smartlead's thread (`chase.sent_urls`; read fresh by `_gather` for the draft, by the run for the listing and Attio's next step, kept on the record as `sent_urls`; compared without ?query, trailing slash or case). Touch 1 whose lane link was already sent takes the next unused asset of touch 2's list (podcast: the academy; sales: the tour video), else no link. `chase.OFFSETS` is the one definition: `lead_lists` reads the chase through `chase.plan`.
Any human reply resets to touch 0 (`_chase_on_reply`); Booked / soft no (Closed - said no) / a second no and opted out (Stopped) never chased; touch 4 sent = Closed - no answer after 4. The chase reads no stop words of its own: `reply_agent.is_opted_out(state)` (the unsubscribe package) is checked on every chase / follow-up draft path (`chase` run, `_chase_turn`, `add-followup`) and Send refuses; a pending "Unsubscribe?" card = Waiting on our answer (nothing drafted); "Not an opt-out" chases again.
Before a draft: Smartlead (`is_unsubscribed`, a REPLY newer than our last email the agent never handled, a queued SENT) + Cal.com (`GET /v2/bookings?attendeeEmail`, Bearer `CAL_API_KEY`, accepted, upcoming or last 30 days); an unreadable check drafts nothing. Touch 1 = bump + `demo_url` (sales) / `podcast_info_url` (podcast) / `academy_url` (content, mentorship), never a booking page (no link while empty); 2 = an unused asset the lane may link (`LANE_LINKS`; tour video sales-only and first when set, else the FAQ); 3 = one question; 4 = ends "Either way, I'll stop emailing." (code adds the link / stop line when the model leaves it out).
**Touch threading (2026-10-09, Greg Paielli's touch 1 quoted his "Sure, sounds interesting." and the cold email, not our answer with the times).** A chase touch or a date-based follow-up (draft `followup` / `chase_touch`) is a bump on OUR last email: Send reads Smartlead's history fresh and targets OUR latest SENT (`touch_target`: its message_id, time, email_body, stats_id); an answer to a reply still targets THEIR message. Our latest SENT queued (`time: null`) or without a message id, or the history unreadable: the draft's own target (their REPLY), `kind=touch_target_fallback`. CC unchanged (REPLY_CC first). Verified live on dev 2026-10-09 (luka.eric+t9, campaign 4102459): 200, same Gmail thread, our previous email quoted. Smartlead labels the quote "On <time> <lead name> <lead address> wrote:" even when the quoted text is ours.
**Our own quote on a touch (2026-10-09, same day: that header put "Greg Paielli ... wrote:" above Luka's own words).** When the target is OUR SENT (`touch_target` marks it `ours`), `_send` passes `reply_message_id` + `reply_email_time` but NO `reply_email_body`, so Smartlead appends no quote, and ends `email_body` with `our_quote(target)`: Gmail's format, "On Thu, Oct 8, 2026 at 11:18 AM EDT Luka Eric &lt;<SENT `from`>&gt; wrote:" (US Eastern, labelled EDT/EST; name = the SENT's `from_name`, which Smartlead never returns, else `SENDER_NAME` "Luka Eric", every mailbox's from_name) over `<blockquote class="gmail_quote" style="margin:0 0 0 .8ex;border-left:1px #ccc solid;padding-left:1ex">` holding Smartlead's stored `email_body` of that SENT. Smartlead stores our body WITH this quote, so touch 2 quotes touch 1 with its quote nested (Gmail-style); `html_to_text` cuts at `gmail_quote`, so the model never sees the nesting. Answers to a reply and the fallback (their REPLY) keep `reply_email_body` (Smartlead's quote correctly names the lead). Hand-tested live on dev 2026-10-09 (t9, Google sender): 200, same Gmail thread, ONE quote, "Luka Eric ... wrote:", no lead header; Smartlead accepts the message id + time without the body.
State on the thread: `touch` (sent since their last reply), `chase_status`, `chase_next_due`, `chase_next_step`, `last_touch_at`, `chase_answer_at`, `chase_touches`; mirrored via `lead_lists.sync_lead` (same switch as the lists, `config.lead_lists`), one Attio write per reply / Send (the lists' own hook). A Send marks the touch sent (`_handle_action` hook).
`python3 -m tools.ingest.reply_agent chase --env prod|dev [--as-of YYYY-MM-DD]` is a LOCAL read-only dry run (aws CLI store refuses writes; no model, no Slack); `--apply` invokes the Lambda (kind `chase`). Dry 2026-10-09: Greg touch 1 due 10-10 (drafted Mon 10-12), Clint 10-13, Bill 11-02, John closed, Alison stopped. Dry 2026-10-09 after the chase polish: Greg touch 2 due 10-13 with the academy (touch 3 lands Mon 10-19, not Fri 10-16); Bill touch 1 11-02 with the academy (his 10-09 answer already carried the guest page); Clint 10-13 the academy.

**Replay a past no as an objection:** `python3 -m tools.ingest.reply_agent
replay --lead EMAIL --campaign ID --draft-only --objection [--apply]` sends the
reply through the objection path (soft no / objection → compact thread +
draft; hard no → nothing). A replay is deduped on its own key
(`replay:<message id>`), so a live reply already processed never blocks it
and a second replay of the same message is a no-op.
- **Redraft any unsent thread draft** (2026-10-09): `replay --lead EMAIL
  --campaign ID --draft-only --redraft [--apply]` without `--objection` on
  a normal (or `reply`) thread re-runs the normal reply turn for their
  LATEST reply (the full thread to the model), posts the new draft in the
  same thread (one-open-draft rule deletes the old one), no "replied" post,
  no new sheet row (the old draft's row gets I-L + "redrafted <date>"; an
  old draft with no row, a replay's, uses the lead's existing row).
- **Replays and redrafts fill the lead's row** (2026-10-09: Greg's and
  John's rows never showed the answer Luka sent from a replay draft).
  `ReplySheet.find_row(email, campaign)` reads A:O once and takes the LAST
  row whose D is the email (any case) and E the campaign name;
  `_existing_row` uses it only when that row is still unanswered (I empty or
  "DRAFT: "), so a Send never writes over a logged answer. A replay's draft
  (and its objection, for the re-engaged note) gets that row and its Notes;
  the objection and thread redrafts fall back to it. A failed read logs
  `kind=sheet_failed` ("row lookup ...") and never blocks the draft. Column N
  is never written.
  Refused with no thread, no open draft, a sent/sending draft, a reply of
  ours after their latest (state or Smartlead history), a follow-up thread;
  deduped per minute. An objection thread (or `--objection`) gets the
  objection redraft below.
- **Objection redraft** (2026-10-08, new soft-no rules): `--redraft` replaces an
  UNSENT objection draft under the current pack. One sync invoke (Lambda kind
  `redraft`, so an older Lambda refuses it; dry = read-only, no model call); `--apply` re-runs the objection
  call and posts the new draft in the SAME thread via `_deliver`, so the
  one-open-draft rule deletes the old one; `objection.draft_id/type/reason`
  updated, no new sheet row (the objection row shows the new draft, Notes
  "redrafted <date>"). Refused with no thread, on a non-objection thread, or
  once the objection reply was sent. hard_no / other now: nothing changes.
  Deduped per minute only (`redraft:<mid>:<minute>`). Dev: `--function
  gtm-reply-agent-dev`.

**Referral follow-up (Luka 2026-10-08).** A reply saying "X left, contact
Y" or "talk to my colleague Y" (Jev left_company / out_of_office /
referral, or another address at the lead's domain) gets one extraction
call. Only when the original campaign's lane is in `REFERRAL_LANES`
(default `sales`; Luka: podcast, mentorship and content are personal asks)
does it go on: Exa for Y's title (dev: the fixture's title) → level
(`enrich.target_level`), one rewrite of X's original email for Y, and a
card in Slack. **Only when X left within the last 90 days** (Luka 2026-10-09;
`referrals.STALE_LEFT_DAYS`): the extraction returns `left_date` (only when
the reply states it); an older one (Shinel Fairchild's 2020 auto-reply ->
Debbie Reed) gets no lookup, no rewrite, no card, Notes "Referral not
pursued: X left <date>, over 90 days ago", log `kind=referral_stale`, and a
`stale` record so a later auto-reply from X posts nothing; no date = as before.
The card is two messages (Luka, 2026-10-08: "much smaller"):
a top-level line ("🔁 Referral · X left Company → Y (scope) · title ·
L2 → referral/Leasing/L2" + "Email + approve in thread ↓") and, in its
thread, the subject, the email, the labelled bump and the buttons. A click
updates both (the record keeps `card.ts` = the thread message and
`card.parent_ts`); a card from before this change (no `parent_ts`) is
updated in place as before. `python3 -m tools.ingest.referrals
rebuild-cards --env prod|dev [--apply]` (dry by default, idempotent) turns
every PENDING old card into the compact layout in place: the email card is
posted in the old message's thread (`detail_ts`), then the old message is
updated to the 2-line parent. Never deleted, so replies in its thread stay. If the thread message cannot be posted, the
parent is deleted and nothing is saved. The buttons are
Approve & queue / Skip (or Queue as L1..L4 when no title was found).
Approve adds Y to the level's referral campaign with `ref_subject`,
`ref_body`, `ref_bump` (bump 4 days later), starts a DRAFTED campaign, and
updates the reply's sheet Notes. The rewrite (Luka, 2026-10-08) opens
"<Y first name>, <X first + last name> suggested I reach out to you" (plus
"about <scope> at <company>" when the reply said), then the original's
angle and ask. It never mentions an auto-reply, an out-of-office, a
mailbox, or that X left / is "no longer with" the company. X's full name
is the CRM name unless it is one word or ends in an initial, then
Smartlead's first + last. Checked in code (`referrals.rewrite_text_problems`
plus the reply guards: no dash, no time, only the original's links); a
failing rewrite is retried once with the problems fed back, and if it still
fails the card shows them and offers Skip only. Any other lane: the sheet row's Notes say
"Referral not pursued (personal lane): Y <email>", with no Exa call, no
rewrite and no card. Role mailboxes, a delegate while X is away, and Y
already in Smartlead get no card. State: `referrals/<email>.json`; a
second card for the same Y is never posted. `referrals backfill` now
defaults to PMC (Sharee) only: TAM and Stellar came from podcast and
content campaigns.

**Referral title lookup, banking and safety net (Luka 2026-10-08, "go ahead").**
- Lookup on detection: the dev fixture title (dev only), then Attio (free,
  read-only: Y by email, else the one same-name person at X's company, the
  rule banking uses; its `job_title` and `target_level`), then the people
  finder's LinkedIn source (`tools/finder`'s `ApifyClient` +
  `harvestapi~linkedin-company-employees` with X's company page from Attio
  and `searchQuery` = Y's name, Short profiles, at most 5; the title is taken
  only when the name matches and the position is at that company, via
  `finder.pulls._choose_position`, else `referrals.company_matches` (word
  sets without Inc/LLC/Apartments, one inside the other: "PMC Property
  Group, Inc" ~ "PMC Property Group Apartments"; positions often carry no
  page URL); a miss logs each rejected candidate's name/title/company and
  why; `finder.budget.Budget`, $0.05 cap), then
  one Exa search, then the level buttons. Cost logged per lookup
  (`kind=title_lookup`). The deploy zips ship `finder/` (apify, budget,
  models, pulls, config.json) beside `ingest`; the agent needs `APIFY_TOKEN`.
  Real case, 2026-10-08: Alexandra Haughey → "Leasing Agent" at PMC Property
  Group, Inc → L1; Shareve Davis → not on LinkedIn (no match with or without
  the company page) → buttons stay.
- `python3 -m tools.ingest.referrals refresh-cards --env prod|dev [--apply]`
  re-runs the lookup for PENDING cards with no level and, when a level is
  found, updates the record and both card messages in place (Approve & queue
  replaces the level buttons). Dry unless `--apply`, but a dry run still pays
  the lookups (~$0.01-0.03 each). Idempotent.
- Bank on Approve (`REFERRAL_ATTIO_WRITES`, prod default on): Y goes into
  Attio through the pipeline's own banking code (`resolve.Resolver`, by email
  first, then `write.Writer.write_row`) linked to X's company, with title,
  seniority, role and level from `enrich`, `found_via = referral` (a text
  field, nothing minted); Y's campaign_enrollment like dispatch writes one
  (provider smartlead, `smartlead_campaign_id`, `smartlead_lead_id`,
  Active, Email); a note on Y and on X ("Referred by X (x email), scope: …").
  Idempotent: Y resolved by email, the enrollment looked up first, notes
  already posted skipped. When Y is not in Attio by email but the finder
  already banked a same-name person at X's company, the pipeline's own
  name + company rule for name-identity rows decides: exactly one such
  person with no conflicting LinkedIn is Y (`adopted_by_name`), and Y's
  email is added to that record (Alexandra Haughey is one, record
  dbfc4eb5…); two or more stay the review case, nothing merged.
- `attio.py`'s 2026-10-16 create rule reaches this Lambda at its next
  deploy (gtm-hub-78 owns deploys): Y's person or enrollment create that
  gets a 5xx or no answer raises `AttioCreateUnconfirmed` instead of being
  sent again. The Approve handler catches it (`reply_agent.py`, the
  `referral_attio_writes` block) and the card notes `Attio not updated
  (AttioCreateUnconfirmed)`. The record may exist anyway; banking again is
  safe, since `bank_referral` resolves Y by email and looks the enrollment
  up first.
- X's company: the event's company id, else X's Attio person by X's email ->
  their company, else the company whose domain is X's (then Y's) email
  domain (read-only). Its id and LinkedIn page are stored on the referral
  record (`company_id`, `company_linkedin`) for the lookup and for banking.
  Backfilled referrals carry no Attio ids; this is how they find PMC.
- Safety net in ingest: a reply from a person Attio does not know, in one of
  the `REFERRAL_CAMPAIGNS_JSON` campaigns (the ingest Lambda now carries that
  env too, `events.REFERRAL_CAMPAIGN_IDS`), is handed to the reply agent with
  Smartlead's ids only, no Attio write. Precedence for any unmatched reply:
  (1) referral campaign → the agent; (2) empty or an auto-reply → a quiet
  `events:unknown_person` (addresses still printed to the Lambda log);
  (3) anything else → the "Reply not matched in Attio" alert
  (`events:unmatched_reply`, commit 9668633).

**Slack Block Kit (prod PMC card, 2026-10-08).** The first prod referral
card failed `invalid_blocks`: Exa found no title, so the card had four
"Queue as Ln" buttons sharing one `action_id`, which Slack refuses. Level
buttons are now `fastreply_ref_level_L1`..`_L4` (the Vercel route accepts
them). Every post and update goes through `validate_blocks` (Block Kit
limits, unique action_ids with a `__n` suffix, no empty text), and a post
that still gets `invalid_blocks` falls back to one section with the same
buttons, then to text only, so a card is never lost. A card that cannot be
posted at all saves nothing, so the referral is not marked done.

**Replay a past reply as a draft** (Luka, 2026-10-08, Greg Paielli):
`python3 -m tools.ingest.reply_agent replay --lead EMAIL --campaign ID
--draft-only [--apply]`. Dry prints the latest REPLY it found; `--apply`
invokes `gtm-reply-agent` (kind `reply`) with the event rebuilt from
Smartlead plus `force_draft` and `replay`: the thread opens in Slack with
a draft headed by gate reason "replay: draft only", nothing auto-sends or
auto-books, and no sheet row is added (the old reply already has one). The
event has no Attio ids, so the agent works from the Smartlead thread alone.

**Every reply CCs Luka** (2026-10-08, "be sure that EACH reply CCs my main
email luka@naironai.com ... ALL replies!"): `_send`, the only place a
reply-email-thread call is built, adds `cc = REPLY_CC` (comma-separated)
for every path: auto-send, Send, Book it, booking confirmations, objection
and follow-up drafts, replays. Prod `REPLY_CC` defaults to
luka@naironai.com in `deploy.sh`; dev uses lukaeric@naironteam.com (a test
inbox). Referral campaign emails are campaign sends, never cc'd. Luka
2026-10-09: "dont mention the cc": the CC stays as it is (no BCC, no
display-name change).

**Attio lead lists (Luka 2026-10-09, `lead_lists.py`).** `replied_leads` = every human reply, `interested_leads` = yes / later / question; one entry per person (by email), 11 entry attributes (`lead_lists schema --apply`, create-only, live since 2026-10-09). Contract: `sync_lead(state, *, email, attio=None, now=None, extra=None)`: values derived from the thread state (lane, campaign, Slack link, last email from us, and the chase view from `chase.plan`, the one cadence: Waiting on Luka / Scheduled + "Follow-up n if no reply" due 2 / 5 / 10 / 20 days after our answer / Booked / Closed / Stopped), `extra` (slug keys) always wins, never raises (`kind=lead_lists_failed`), not in Attio = no entry.
- Chase status words are mapped at the sync boundary (`lead_lists.attio_status`): Chasing / Waiting for their date -> Scheduled; Waiting on our answer, or any draft pending -> Waiting on Luka; Stopped -> Stopped - unsubscribed (opted out / unsubscribed in Smartlead) or Closed - said no (a second no). Only the 6 existing options are written; code never creates an option.
- Hooks: end of every reply turn (`_lead_lists_reply`: their words, time, intent, touch 0; an opt-out writes intent unsubscribed), every Send / Book it, the Unsubscribe click, and the chase run (`_chase_sync`). "Stopped - unsubscribed" is sticky unless `extra` sets `chase_status`; touch is the plan's touches sent (`extra` wins).
- Switch: on when the agent has `ATTIO_API_KEY` and no `DEV_FIXTURES`; `LEAD_LISTS=off` disables. Backfill: `python3 -m tools.ingest.lead_lists backfill [--since 2026-10-06] [--apply]` (sheet + prod thread states + Smartlead histories + Cal.com; Jev for Smartlead-only replies; idempotent). Run 2026-10-09: 5 human leads, 8 entries (Greg, Clint 10-13, Bill 11-02 in both; John Closed - said no; Alison Stopped - unsubscribed).

**Microsoft senders: the 2-minute inbox check** (Luka chose option (b),
2026-10-08). Smartlead looks for replies on Outlook mailboxes only every
30-60 min; the promise is 5. `inbox_check.py`, in the ingest Lambda:
- EventBridge `gtm-ingest-inbox-check`, `rate(2 minutes)` → gtm-ingest
  `{"kind": "inbox_check", "apply": true}` (`deploy.sh`, switch
  `INBOX_CHECK=off` disables the rule; the ingest role may list
  `inbox-check/*`). Dev: no rule, `python3 -m tools.ingest.inbox_check --env
  dev [--apply]`, pinned to luka.e@naironscale.com / campaign 4105368.
- Mailboxes: Smartlead OUTLOOK accounts that send for an ACTIVE campaign
  (cached 30 min), mapped to InboxKit uids by address (6 h); read 4 at a
  time with InboxKit MCP `list_email_threads` (gives Graph messages with
  `internetMessageId`, body, from, received time). Cursor per mailbox in
  `inbox-check/state.json` (dev `dev/inbox-check/`); first run looks back
  15 min. A message counts when its sender is a lead of a campaign that
  mailbox sends for; warmup mail never matches.
- Matching (fixed 2026-10-08: a stale lead cache handed ms2's reply as
  ms1): exact address → no hit, re-read the campaigns' lead lists past the
  cache (once a run each) and try exact again → only then the base address
  without its +tag, several of those told apart by our SENT subject. Then
  the subject check: a reply whose subject (Re:/Fwd:/[EXTERNAL] stripped,
  case and spacing ignored) is none of that lead's SENT subjects is skipped.
- Skipped when Smartlead already has the reply (a REPLY within 3 min, or the
  same Message-ID) or there is no SENT to answer. Otherwise the EMAIL_REPLY
  shape `dev_relay.build_payload` builds (stats_id = the lead's latest
  SENT, message id = `internetMessageId`) goes through `events.handle`:
  Jev, Attio, the hand-off, exactly like a webhook.
- The agent answers on our SENT's stats_id only (no `reply_message_id`, time
  or body: verified live 2026-10-08, lands in the lead's same thread), so
  Smartlead quotes nothing: `_send` ends the body with OUR quote of THEIR
  message (audit 2026-10-09; `their_quote_source` + `our_quote`, Gmail's
  format "On <time ET> <Name> <address> wrote:" over the InboxKit body,
  plain text made HTML with its own quoted history cut (review 2026-10-09:
  InboxKit's text is the whole message, so our earlier email sat flattened
  inside the quote); no name known: "<address>", never "Luka Eric"), and
  does not add the "not in Smartlead's history yet" note, so a clear yes
  auto-sends as usual. A SECOND reply found this way is answered as itself:
  `_gather` never falls back to their older Smartlead REPLY for an
  inbox-check event (2026-10-09: it answered the first reply's words and
  quoted it).
- Never twice: `events.handle` marks `reply-mid:<Message-ID>` and the
  source's minute (`reply-t:<inbox|webhook>:<lead>:<campaign>:<minute>`);
  Smartlead's later webhook for the same reply is a duplicate on the same
  Message-ID, or on the same lead + campaign within 3 minutes from the
  other source. Two webhooks never collide on time alone.

**Smartlead contract (verified live 2026-10-08 by the orchestrator).**
`GET /campaigns/{cid}/leads/{lead_id}/message-history` → `history[]`, NOT
chronological; REPLY items carry the SAME `stats_id` as the SENT they answer,
`from` is the lead's base address (key on the webhook's lead email, never
`from`). `POST /campaigns/{cid}/reply-email-thread` `{email_stats_id,
email_body (html), reply_message_id, reply_email_time, reply_email_body,
add_signature: false, scheduled_time?}` → 200 with a bare string body
("Email added to the queue, will be sent at …"), not JSON. Delivered in the
same Gmail thread with Smartlead appending the quote; queue lag ~0-90 s on
top of `scheduled_time`. Google
senders are detected in ~45 s; Microsoft senders poll every 30-60 min.

**State (S3, `INGEST_BUCKET`, prefix `REPLY_STATE_PREFIX`).**
`reply-threads/<quoted email>.json` (channel, thread_ts, auto/manual send
counts, processed message ids, parent blocks), `reply-drafts/<id>.json`. A
reply's message id is claimed before any work: a duplicate is a no-op. The
role needs `s3:ListBucket` on the prefix so a missing key is 404, not 403
(a 403 raises; it must never read as "no thread", which would reset the
cap). The reply-agent Lambda runs with async retries 0 (at most once).
**Concurrency (2026-10-09).** Writes are conditional (`put_state`): create
`IfNoneMatch='*'`, update `IfMatch=<etag>`; a 412 re-reads, re-applies ours
(`merge_state`: counters add, lists union) up to 3 times, then a ⚠️ in the
thread. A message id claimed elsewhere = duplicate; a thread opened meanwhile =
our parent deleted, the reply joins theirs. An auto-send claims `sending` first
(a send or newer reply since our read = draft); a Send click claims the draft.
Fallback: old botocore sends the headers via a hook; S3 501 = plain writes.

**Env.** Reply agent: `INGEST_BUCKET`, `REPLY_STATE_PREFIX`,
`SLACK_BOT_TOKEN`, `SLACK_ALERTS_CHANNEL`, `SMARTLEAD_API_KEY`,
`OPENROUTER_API_KEY`, `REPLY_AGENT_MODEL` (default
`anthropic/claude-opus-5.5`), `REPLY_AUTOSEND` (`on`/`off`, default off),
`REPLY_SEND_DELAY_SECONDS` (180; 0 = no `scheduled_time`), `REPLY_MAX_AUTO_SENDS` (2),
`REPLY_ASSETS_JSON` (overrides `context/reply-agent/assets.json`),
`REPLY_CONTEXT_DIR` (optional), `DEV_FIXTURES`, `REPLY_SHEET_ID`,
`REPLY_SHEET_TAB`, `GSHEETS_CLIENT_ID`, `GSHEETS_CLIENT_SECRET`,
`GSHEETS_REFRESH_TOKEN` (deploy-dev.sh reads the last three from
`~/.config/gsheets-oauth.json` and `~/.config/gcp/crm-bot-token.json`),
`REPLY_AUTOBOOK` (`on`/`off`, default off; `CAL_API_KEY` for its bookings check), `SMARTLEAD_CATEGORY_WRITES`
(`on`/`off`, default off), `REFERRAL_CAMPAIGNS_JSON` (`{"L1": id, ...}`;
empty = referrals off), `REFERRAL_LANES` (default `sales`),
`REFERRAL_FIELD_FORMAT` (`html`), `REFERRAL_ATTIO_WRITES` (default off),
`EXA_API_KEY` (title lookup for a referred person). Ingest
Lambda: `REPLY_AGENT_FUNCTION`, `WEBHOOK_SEEN_PREFIX` (default
`webhook-seen/`), `DEV_FIXTURES`. Vercel: `REPLY_AGENT_FUNCTION`,
`SLACK_SIGNING_SECRET`, `SLACK_BOT_TOKEN` (opens the Edit modal, 2026-10-13).

**Edit (Luka, 2026-10-13: "is there a way that i can edit in there?").**
Every draft carries Send, then Edit. Slack's trigger_id lives 3 seconds,
longer than a cold agent, so `api/slack-action.ts` opens a "Loading the
draft…" modal itself (`views.open`) and hands the agent its view id; the
agent fills it with the draft minus "Best, Luka" (`views.update`). Save
comes back as a `view_submission` (an empty text is refused in the modal):
the agent writes the text + "Best, Luka" onto the pending draft (a
conditional write on `reply_text`, refused when the draft is being sent,
sent or replaced), re-renders the message with "✏️ Edited by luka" (and
any guard hit: a dash, an unknown link, a full company name) and keeps
Send + Edit. Send then sends the edited text; stale times still refresh
when the availability block is left intact. **Every edit is kept** (Luka:
"save these changes so we can get a feel for how i like to change
content"): `<prefix>reply-edits/<date>/<draft>-<n>.json` = lead, lane,
intent / chase touch, before, after, the removed and added lines, guard
hits. Read them in bulk:

```bash
python3 -m tools.ingest.reply_agent edits --env prod [--days 30] [--json]
```

Review them every so often with Luka and turn repeated edits into rules in
`context/reply-agent/` (voice.md, the playbooks), each logged in
`context/process/decisions.md`.

**Dev vs prod.**

| | Dev (deployed) | Prod (not deployed) |
|---|---|---|
| Lambdas | `gtm-ingest-dev`, `gtm-reply-agent-dev`, role `gtm-dev-role` | `gtm-ingest` + `gtm-reply-agent` (role `gtm-reply-agent-role`), prepared in `deploy.sh`, not deployed |
| Ingress | `https://gtm-ingest-dev.vercel.app/api/webhook?source=smartlead&k=<WEBHOOK_SECRET_DEV>` | unchanged |
| CRM | `DEV_FIXTURES=1`: `fixtures/dev_reply_leads.json`, no Attio key shipped | Attio, read-only in the agent |
| Slack | the bot's DM with Luka `D0C49NXN9UL` (#test C09TG5V2GKV is archived) | `#alerts` (`SLACK_ALERTS_CHANNEL` from .env) |
| Auto-send | `on`, 180 s delay, the real per-lane calendars, placeholder tour video | `on` (switch `REPLY_AUTOSEND`); tour video `https://naironai.com/voice-agent#video` (Luka, 2026-10-09) |
| Booking | `REPLY_AUTOBOOK=on`: real bookings on Luka's Cal.com for test leads | `off` until Luka says |
| Categories | `SMARTLEAD_CATEGORY_WRITES=on` (dev campaigns only) | `on` |
| Referrals | `REFERRAL_LANES=sales`, dev-referral/L1..L4 (4103561/5/6/7) | `sales`; off until `REFERRAL_CAMPAIGNS_JSON` is in .env |
| S3 | `dev/` prefix of the prod bucket | `prod/reply-threads/`, `prod/reply-drafts/`, `prod/referrals/`, `prod/reply-categories/` (webhook-seen stays at the root) |
| Reply sheet | tab "Dev tests" | tab "Replies" (Luka backfilled Oct 6-7 there by hand) |

`deploy/deploy-dev.sh` (idempotent; `--no-vercel`, `--no-smoke`,
`--rotate-web-key`) builds one zip (ingest package without `runs/` and
`fleet_credentials.csv`, both handlers, `reply_context/` from
`context/reply-agent/`), creates/updates both Lambdas, the IAM user
`gtm-web-dev` (invoke on the two dev functions only; the dev Vercel
project's AWS identity), the dev Vercel env, deploys `tools/web-uploader`
from a temp copy (the prod `.vercel/` link is never read), and runs one
smoke: a synthetic EMAIL_REPLY for the fixture's "DEV SMOKE TEST" lead with
fake Smartlead ids, which must open a labelled thread and post the
Smartlead failure. Prod: see "Fast reply — prod rollout" below.

**Dev replies come through a relay, not a webhook.** Smartlead delivers
every campaign's events to the user-level prod webhook (855794) and never
to a campaign-level one while a user-level one exists (verified with `GET
/campaigns/{id}/webhooks/summary`, 2026-10-08; campaign-level dev webhooks
901977/901978/901980 never fired). Prod stops the dev test leads as
`events:unknown_person`, which is correct. So for dev, run:

```bash
set -a && . ./.env && set +a
python3 -m tools.ingest.dev_relay                         # every 45 s until Ctrl-C
python3 -m tools.ingest.dev_relay --once --lookback-minutes 20
```

It lists the leads of the dev campaigns (default 4102456 4102459 4102460),
reads each lead's message history, and POSTs every REPLY newer than
start - `--lookback-minutes` (default 30) to
`https://gtm-ingest-dev.vercel.app/api/webhook` in Smartlead's EMAIL_REPLY
shape (`to_email`/`sl_lead_email` = the lead's Smartlead address,
`reply_message`, `sent_message` of the SENT it answers, `stats_id`,
`sl_email_lead_id`, ...). `event_id` (also X-Request-Id) is a uuid5 of
campaign:lead:message_id, so a re-relay is dropped by the ingest seen-store,
and the agent skips any message id its thread state already processed.
Relayed keys live in `./.dev_relay_state.json` (gitignored; `--state` to
move it), marked only on a 2xx. It refuses any ingress that is not
`gtm-ingest-dev`, and prints only lead id, campaign and HTTP status.
It is gentle on Smartlead's rate limit (a 429 storm, 2026-10-08): campaign
names cached 10 minutes, a quiet COMPLETED lead's history is not re-read,
and a 429 ends the pass and waits (`Retry-After` when sent, else 30, 60,
120 s).

**Test.** `python3 -m tools.ingest.dev_relay --selftest` (fakes, plus the
payload pushed through the real `events.handle` hand-off) and
`python3 -m tools.ingest.reply_agent --selftest` (Slack, Smartlead,
OpenRouter and S3 faked: thread open + auto-send, question → draft,
follow-up in thread, auto-reply, quiet, duplicate, cap, kill switch,
missing asset, guards, model failure, Send, double Send, a question opening
a thread as a draft, a question in a thread, the 3-minute schedule, a
second reply inside the window, the availability block and per-lane
calendars, calendar down, a time in the model's lines, booking (accepted,
not free, 409, pending, transport error, a day without a time, another
zone, Book it and a refused Book it, their calendar link, reschedule),
referrals (personal lanes noted only), Smartlead categories, the reply
sheet: row shape, Status never
written, Send updating only I-L, token caching, invalid_grant and a sheet
outage never blocking a reply, one open draft per thread: delete on a new
draft and on a send, the grey-out fallback, clicks on a stale draft
sending nothing, the speed-to-lead line: auto, Send, none on a follow-up,
the 1 h / 48 h formats) and `python3 -m
tools.ingest.events --selftest` ("fast reply hand-off" block, including a
category echo recorded quietly), `python3 -m tools.ingest.cal --selftest`
and `python3 -m tools.ingest.referrals --selftest`. Live: add a
lead to a `dev-fastreply/<lane>/...` campaign with a `+tag` test address
(the fixture matches the base address; each `+tag` gets its own thread).

**Review fixes (2026-10-09, `_review_selftest` + two chase checks).**
- Send and the morning digest share one rule, `send_refusal`: unsubscribed;
  stale (superseded, not the open draft, older than a send or a newer
  draft); or they wrote after the draft (`last_reply_at > created_at`, a
  pending Unsubscribe? card, a closed objection). An unreadable thread
  state refuses the click (fail closed).
- Before sending, Send reads Smartlead's history (`_answered_in_smartlead`):
  a SENT newer than the draft, or one queued, refuses it (Luka answered by
  hand). A draft written while one of ours was queued is not checked. An
  auto-send or Send that failed with no answer or a 5xx flags the draft
  `send_uncertain_at`; its next click checks from that moment and refuses
  when the read fails.
- Turns that end without a draft supersede the thread's open drafts: a
  possible opt-out (`POSSIBLE_OPT_OUT_HEADER`), a second no, a failed model
  call (`REPLACED_BY_REPLY`).
- A reply's `last_reply_at` is written with its message-id claim; a failed
  Slack post alerts top-level (`_orphan_failure`). A failed turn (`ok:
  False`) never changes the chase status.
- Auto-book holds as a Book it draft on any `guard_notes` (a reply of ours
  queued, already answered in Smartlead) or a colleague writer; the
  booking gate carries the guard notes. The confirmation greets "Thanks."
  when the name is an address or a title.
- The opt-out is automatic only when the LEAD wrote it: a colleague's
  stop request is a quiet hard no (since Luka's "no unsubscribe alerts in
  slack": no card; the lead NOT unsubscribed; sheet Notes "possible
  opt-out (written by <address>, not the lead), not unsubscribed"; lists
  Closed - said no). Our own "Either way, I'll stop emailing." is
  stripped before the keyword check. Out-of-office / bounce counts as a
  machine only at Jev confidence >= 0.6 (`is_machine_reply`).
- Links are per lane (`lane_allowed_links`): the lane's calendar, info
  page, `LANE_LINKS`, and the tour video for sales. A spaced hyphen and a
  `{first_name}` placeholder are guarded.
- The chase posts one ⚠️ in the lead's thread for a Smartlead REPLY fast
  reply never got (`unhandled_alerted`), and one top-level ⚠️ per run when
  it couldn't check leads (a dead Cal.com key). Its Cal.com check passes
  the key and Smartlead's spelling of the address.

### Fast reply — prod rollout (prepared 2026-10-08, NOT run)

Everything is in `deploy/deploy.sh`, one command, plus three inert steps
that go first. `deploy.sh` is the switch: until it runs, prod behaves
exactly as today. Verified by running `deploy.sh` against a stubbed `aws`
CLI (no AWS call): it creates `gtm-reply-agent-role` and `gtm-reply-agent`
BEFORE it points `gtm-ingest` at the agent, and the three variants below
produce exactly the env described.

**What `deploy.sh` does now** (switches read from the shell or `.env`):
- `FAST_REPLY` (default `on`): creates/updates role `gtm-reply-agent-role`
  (logs + S3 get/put on `prod/reply-threads/*`, `prod/reply-drafts/*`,
  `prod/referrals/*` and `prod/reply-categories/*`, ListBucket on those
  prefixes only, FilterLogEvents on its own log group, nothing else) and function
  `gtm-reply-agent` (python3.12, `reply_handler.handler`, 300 s, 512 MB,
  async retries 0, same zip + `reply_handler.py` + `reply_context/`). Its
  env: `ATTIO_API_KEY`, `SMARTLEAD_API_KEY`, `OPENROUTER_API_KEY`,
  `SLACK_BOT_TOKEN`, `SLACK_ALERTS_CHANNEL` (#alerts, from .env),
  `INGEST_BUCKET`, `REPLY_STATE_PREFIX=prod/`, `REPLY_AUTOSEND` (default
  on), `REPLY_SEND_DELAY_SECONDS=180`, `REPLY_MAX_AUTO_SENDS=2`,
  `REPLY_AGENT_MODEL=anthropic/claude-opus-5.5`, `REPLY_SHEET_ID`,
  `REPLY_SHEET_TAB=Replies`, `REPLY_AUTOBOOK` (default off),
  `SMARTLEAD_CATEGORY_WRITES` (default on), `REFERRAL_LANES` (default
  `sales`), `REFERRAL_CAMPAIGNS_JSON`, `REFERRAL_ATTIO_WRITES` (default
  off), `EXA_API_KEY`, and the crm@ Google OAuth values read from
  `~/.config/gsheets-oauth.json` + `~/.config/gcp/crm-bot-token.json`. No
  `DEV_FIXTURES` (asserted). Then `gtm-ingest`'s env gains
  `REPLY_AGENT_FUNCTION=gtm-reply-agent`, and `gtm-ingest-role` may invoke
  `gtm-reply-agent` (that permission is added on every run; it does
  nothing without the env var).
- `REPLY_STATE_PREFIX` is `prod/`, not "": it mirrors dev's `dev/`, keeps
  every fast-reply key under one prefix the agent's role is scoped to, and
  gives a later lifecycle rule one target.
- Why a switch and not a hand edit: `deploy.sh` replaces gtm-ingest's
  whole environment on every run, so a hand-removed `REPLY_AGENT_FUNCTION`
  would quietly come back on the next deploy.

**Steps, in order** (Luka; nothing here has been run):

1. `.env`: add `SLACK_SIGNING_SECRET` (api.slack.com/apps → the
   nairon_ai_agent app → Basic Information → Signing Secret). Check the
   two `~/.config` Google files exist. Run the dry checks:
   `python3 -m tools.ingest.reply_agent --selftest` and
   `python3 -m tools.ingest.events --selftest`.
2. IAM, the prod Vercel user may invoke the agent (its existing
   `invoke-ingest-only` policy is untouched):
   ```bash
   aws iam put-user-policy --user-name gtm-web --policy-name invoke-reply-agent-only \
     --policy-document '{"Version":"2012-10-17","Statement":[{"Effect":"Allow","Action":"lambda:InvokeFunction","Resource":"arn:aws:lambda:us-east-1:751127636682:function:gtm-reply-agent"}]}'
   ```
3. Vercel prod (project `gtm-ingest`, linked in `tools/web-uploader/.vercel`),
   two env vars and a deploy that ships `api/slack-action.ts`:
   ```bash
   cd tools/web-uploader
   printf '%s' gtm-reply-agent | vercel env add REPLY_AGENT_FUNCTION production --force --yes
   (set -a && . ../../.env && set +a && printf '%s' "$SLACK_SIGNING_SECRET" \
     | vercel env add SLACK_SIGNING_SECRET production --sensitive --force --yes)
   vercel deploy --prod --yes
   ```
4. Slack app, by hand: Interactivity & Shortcuts → On → Request URL
   `https://gtm-ingest.vercel.app/api/slack-action` → Save. One URL per
   app: dev drafts' Send buttons then reach the prod route, where an
   unknown (dev) draft id is a no-op.
5. The switch: `./tools/ingest/deploy/deploy.sh`. From here, positive and
   question replies open threads in #alerts, clear yeses auto-send 3 min
   after the reply, every reply lands in the "Replies" tab.

**Post-deploy check** (no synthetic reply in prod: there is no
fixture-free fake lead, and a fake one would post to #alerts and write
the Replies tab):
```bash
aws lambda get-function-configuration --function-name gtm-ingest \
  --query 'Environment.Variables.REPLY_AGENT_FUNCTION'          # "gtm-reply-agent"
aws lambda get-function-configuration --function-name gtm-reply-agent --query \
  'Environment.Variables.{channel:SLACK_ALERTS_CHANNEL,prefix:REPLY_STATE_PREFIX,autosend:REPLY_AUTOSEND,delay:REPLY_SEND_DELAY_SECONDS,tab:REPLY_SHEET_TAB,fixtures:DEV_FIXTURES}'
aws lambda get-function-event-invoke-config --function-name gtm-reply-agent   # MaximumRetryAttempts 0
python3 -m tools.ingest.reply_agent --selftest
aws logs tail /aws/lambda/gtm-reply-agent --follow --format short | grep fastreply
```
Then watch the first real reply: a `fastreply {"kind": "reply", ...}` log
line, the thread in #alerts, the row in the Replies tab (Status blank).
These queries print only non-secret values; never dump the whole env.

**Rollback, one line:** `FAST_REPLY=off ./tools/ingest/deploy/deploy.sh`.
gtm-ingest loses `REPLY_AGENT_FUNCTION`, so positive replies alert in
#alerts exactly as before (the agent stays deployed, idle). Put
`FAST_REPLY=off` in `.env` to keep it off across later deploys. Softer:
`REPLY_AUTOSEND=off ./tools/ingest/deploy/deploy.sh` keeps the threads
and drafts but sends nothing on its own.

**Left for Luka:** the signing secret (step 1), the Slack URL (step 4),
the go; the tour video URL in `context/reply-agent/assets.json` (set
2026-10-09 to `https://naironai.com/voice-agent#video`, approved by Luka:
a sales lead who asks for the video can auto-send, and it is sales touch
2 of the chase, the FAQ once it was used); whether
prod books on its own (`REPLY_AUTOBOOK=on` in .env; default off); after
the go, the categories backfill for the first 8 replies (`python3 -m
tools.ingest.reply_agent backfill-categories --apply`). Not changed by this rollout, but worth
doing: the prod zip still ships `tools/ingest/runs/` and
`fleet_credentials.csv` (mailbox passwords), which nothing at runtime
reads; `deploy-dev.sh` already leaves both out.

## Booked conversations (Cal.com webhook, 2026-10-19)

Luka: "i'd expect the cal.com event booked to have logged ... very dangerous to send follow ups when meetings are
booked. i also need a list in attio ... with conversations booked" and "leads can have multiple meetings ... attio
has meetings object we can use?". Joel Worcester booked as joel@worcester-investments.com; we had emailed
joel@wc-kc.com, so nothing matched and his chase kept going.

- **Webhook:** Cal.com (user-level webhook `c920bedd…`, triggers created / rescheduled / cancelled, signed with
  `CAL_WEBHOOK_SECRET`) → `api/cal-webhook.ts` (verifies `X-Cal-Signature-256`) → reply agent kind `booking`
  (`Agent.handle_booking`). The old n8n webhook (`e7126592…`) is left as it was.
- **Matching** (`bookings.match_lead`): an attendee's address, else the link's `metadata.lead`, else a full name
  exactly one thread carries. No match: one line in #alerts.
- **On the thread:** `bookings` (cancelled ones move to `bookings_cancelled`), chase `Booked` (a cancellation
  with nothing left booked returns it to Chasing), a 📅 line in the lead's Slack thread, reaction and Attio lead
  lists refreshed.
- **Attio:** the booking address is added to the person; the person's row on the **Booked conversations** list
  (`booked_conversations`: Meeting at, Booking status, Event, Lane, Campaign, Booked with, Booked at, Meeting
  link, Slack thread; `python3 -m tools.ingest.bookings schema --apply`); the **meeting itself is Attio's own
  Meetings object** (synced from Luka's calendar) and is linked to the person and company
  (`bookings.link_meeting`, `PATCH /v2/meetings/{id}` linked_records). A lead can have many meetings. The calendar
  sync can lag the webhook: the daily digest run re-links (`Agent.link_booked_meetings`).
- **Chase safety net:** before any touch the chase checks Cal.com by address AND by the lead's full name
  (`cal.Cal.bookings_by_name`, `Agent._chase_booked_by_name`).
- **Team event webhook (closed 2026-10-19):** the API can't create one on a team event ("User is not the owner"),
  so Luka added it by hand on the Nairon AI team (`https://gtm-ingest.vercel.app/api/cal-webhook`, secret =
  `CAL_WEBHOOK_SECRET`). Verified 2026-10-19 12:06 UTC: a test demo booking and its cancellation each reached
  the agent once. A NEW team event type needs the same hand step; Luka's own event types are covered by his
  user-level webhook.

## Lead magnets (2026-10-26)

Sales email 1 can carry a lead magnet (RA-1 to RA-6, F16 to F21). A clean
yes on a magnet campaign gets an instant reply, then a human delivers the
magnet by hand inside the normal 5 day promise, then the normal day based
nudges pick back up.

**Rule (Luka 2026-10-28, on M92/M93 yes replies: "Draft in Slack, I send"):** every reply on a magnet thread is a Slack draft Luka sends with Send, never auto sent or auto booked (`MAGNET_ONLY_YES_NOTE`); a clean yes still registers the magnet (Magnet needed), a link magnet's draft carries exactly its Reply-context link, and his Send delivers it. Where the flow below says "auto sends", read "drafts for his Send".

**The flow**

1. Lead replies with a clean yes (no question, no doubt) on a magnet
   campaign. The reply agent auto sends "on it", plus a short call offer
   when the model's `offer_times` comes back true (the Reply context's
   own rule decides this, same as any other reply), about
   `REPLY_SEND_DELAY_SECONDS` (default 180 seconds) after the reply, not
   within it (the send is scheduled for that many seconds later, so it
   goes out at least that long after, never sooner). When a call offer is
   made, times start on or after `times_from`, the date the magnet's
   Reply context in the sheet allows (never a code constant).
2. The lead is added to the **Magnet needed** Attio list the same turn.
3. Normal chase nudges pause while the magnet is open (status `needed` or
   `drafted`).
4. On day 3 (`draft_due`: the last workday on or before yes plus 3 days,
   floored at the earliest workday at or after yes) the chase drafts a
   delivery email in the lead's Slack thread with the slot `[MAGNET
   LINK]` in place of the real link.
5. **Send is refused** while that slot is still in the text. Luka opens
   the draft with Edit, pastes the real link in place of `[MAGNET LINK]`,
   and Sends.
6. The send marks the magnet **delivered**: it leaves the Magnet needed
   list. No new Slack message of any kind marks this (frozen, F19/A7):
   the thread gets no "delivered" line, the delivery is read off the
   Magnet needed list's Stage and the thread's `magnet` state instead.
7. The 2, 5, 10 and 20 day chase nudges resume, counted from the
   delivery date, not from the original yes.

A yes plus a question, or any doubt, still registers the magnet (so steps
2 to 7 still happen) but is drafted for Luka like a normal reply, never
auto sent.

**Thread state (`magnet` on the thread record)**

`{id, name, hook_id, hook_name, config_version, source, yes_at,
yes_message_id, times_from, draft_due, deliver_by, status, draft_id,
drafted_at, delivered_at, delivered_via, delivered_by, cancelled_at,
cancel_reason, person_id, replaced_drafts}`. `replaced_drafts` is a list
of superseded draft ids, appended on a re-open (`_magnet_reconcile`).
`status` is one of `needed`, `drafted`,
`delivered`, `cancelled`. Only an opt out or a second no cancels an open
magnet (the same `stop_reason` that ends the chase); a booking after the
yes does **not** cancel it, the magnet promise still stands (F18.8). A
reply that supersedes an open delivery draft re opens it (back to
`needed`, `draft_id` and `drafted_at` cleared).

**Dates**

- `draft_due` = the last workday on or before yes plus 3 days, floored at
  the earliest workday at or after yes. Usually that floor gives the
  draft at least one full business day after yes, but a holiday sitting
  inside that 3-day window can floor `draft_due` all the way down to the
  yes day itself (for example a Thursday yes right before Thanksgiving).
- `deliver_by` = yes plus 5 calendar days (Luka's promise, not workday
  shifted).
- `chase_answer_at` is re anchored to the delivery time once the magnet is
  delivered, so the 2, 5, 10 and 20 day nudges count from delivery, not
  from the yes.

**The Magnet needed list** (Attio, slug `magnet_needed`, name "Magnet
needed"): one row per open magnet, with Magnet, Hook, Said yes at, Draft
due, Deliver by, Stage (`Needed` or `Draft in Slack`), Campaign, Slack
thread. A row comes off only on delivery or cancel; nothing else in the
codebase is allowed to delete a Magnet needed row, outside the fenced
canary cleanup (`sales_campaigns canary-clean`, canary leads only).

**CLIs** (`python3 -m tools.ingest.reply_agent ...`, `--env dev|prod` on
every one below except `replay`, which takes `--function` instead)

- `thread --lead E`: a lead's Slack thread, one line per message, read
  only. After the messages it prints the thread's magnet line (`magnet:
  <id> <status> yes <date> due <draft_due> by <deliver_by> via
  <delivered_via>`) when one exists.
- `magnet-check (--lead E... | --campaign CID...)`: each lead's hook and
  magnet ids resolved (the enrollment's own fields first, then send_vars,
  only when its campaign still matches this one), read only. Prints `N
  leads · N resolved (enrollment a / send_vars b) · m missing · u unknown
  magnet`.
- `magnet-draft --lead E [--apply]`: the lead's delivery draft right now,
  whatever its date. Dry by default; `--apply` invokes the agent Lambda
  once (kind `magnet_draft`) and posts the draft.
- `magnet-delivered --lead E --apply`: marks a magnet delivered by hand,
  for when Luka sends the link straight from Smartlead instead of through
  the Slack draft.
- `chase --apply --as-of D`: dev only. Plans the chase as of day `D`
  instead of today, so a magnet's day 3 draft or its 2, 5, 10 and 20 day
  nudges can be tested without waiting on the calendar. In prod, `--as-of`
  together with `--apply` is refused (exit 2); a dry `--as-of` is allowed
  in prod.
- `replay --lead E --draft-only [--apply]` (`--function`, not `--env`):
  the code refuses `replay` without `--draft-only`, since a replay is
  always a draft, never a send. When the reply agent missed a reply on a
  magnet campaign (an invoke failure or a timeout; Luka's normal fallback
  alert still fires as before), `replay` registers the magnet yes from
  the original reply time (the thread record's `yes_at`; the Attio list
  shows the same moment as "Said yes at"), so `draft_due` and
  `deliver_by` still start from when they actually said yes, not from
  when it was replayed (F16.19).

**Dev testing by invoke:** the dev Lambda honours `DEV_FIXTURES=1` and the
`as_of` payload field, so `magnet-draft`, `magnet-delivered`,
`magnet-check --supersede-delivery-drafts --apply` and `chase --apply
--as-of D` can all be rehearsed against dev fixtures (`gtm-reply-agent-dev`)
with no live Smartlead or Slack side effect reaching a real lead. The same
commands against `--env prod` only ever dry run or invoke the real prod
agent; there is no prod fixture overlay.

**The kill switch**

`MAGNET_REPLY=on|off` (Lambda env, default on). With it off: no magnet
content goes into a reply, no auto "on it", no new magnet gets
registered onto the Magnet needed list, and the parent Slack card drops
its Hook and Magnet sections entirely; the old sales playbook and the
tour video keep working exactly as they do today, byte for byte. It also
turns off the day-3 delivery draft for a magnet that is already open:
`_magnet_step` logs "no delivery draft: magnet replies are off" instead
of drafting, and leaves the row at `needed`. Chase nudges for that row
stay paused the whole time too (step 3 above: `chase.plan` keeps reading
"Waiting on the magnet" whether the switch is on or off), so an open
magnet whose `deliver_by` lands while the switch is off just sits on the
Magnet needed list: nobody drafts it until the switch is back on, or
Luka sends the link by hand and runs `magnet-delivered --lead E --apply`
to close the row out (that command is not gated by the switch; it is the
one manual way to mark a magnet delivered while `MAGNET_REPLY=off`).
(With the switch on there are no new Slack *lines* either, delivery
included: see "the send marks the magnet delivered" above; the switch
changes whether the card shows the Hook/Magnet sections at all, and
whether any of the registration/draft machinery above runs.) The
`[MAGNET LINK]` Send refusal and the draft only rule for a magnet
campaign both stay on even with `MAGNET_REPLY=off`.

**Switches survive a deploy.** `deploy-clean.sh` reads a switch's live
value first and keeps it unless the caller sets it, for both
`MAGNET_REPLY` and `REPLY_AUTOSEND`. "The caller sets it" means the
variable is set on the command line, for example `MAGNET_REPLY=on
./deploy-clean.sh <sha> prod --switch-on`; `--switch-on` alone, with no
`MAGNET_REPLY=on` on the command line, is not enough. Turning an off
switch back on needs both together: the deploy call refuses `on` over a
live `off` unless `--switch-on` is also passed, and passing `--switch-on`
without setting the variable just keeps the live value (it prints
`MAGNET_REPLY off (kept: live value)`), so it fails safe rather than
silently flipping on. A later deploy with no flag and no variable set
never silently flips it back on either way.

**The hard rollback order (F21.9), in this order:**

1. `python3 -m tools.ingest.reply_agent magnet-check --env prod
   --supersede-delivery-drafts --apply`: supersede every open delivery
   draft first, so nothing holding a live `[MAGNET LINK]` slot can be
   Sent by accident once the old code is back.
2. `REPLY_AUTOSEND=off ./tools/ingest/deploy/deploy-clean.sh <prod-0 sha>
   prod --rollback`: deploys the exact pre-loop tree and merges
   `GTM_COMMIT`, `MAGNET_REPLY=off` and `REPLY_AUTOSEND=off` into both
   functions' live env.
3. Only if the deploy path itself is broken: pause the 4 magnet campaigns
   in Smartlead, then `aws lambda update-function-code --zip-file
   fileb://<saved zip>` for each Lambda, from the zip `deploy-clean.sh`
   saved before it touched anything, and confirm each one's CodeSha256
   matches.
