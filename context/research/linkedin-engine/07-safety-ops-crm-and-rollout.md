# 07 · Safety ops, CRM state and rollout for Nairon's own LinkedIn engine on Unipile

Component research for internal use only: Mahan's throwaway seat first, then the two daily-driver seats
(Luka, Mahan), then two or three more team accounts. This file assumes the build described in
`context/research/unipile-reliability-2026-09-17.md` and the prior art, numbers and governor table in
`context/research/unipile-prior-art-2026-09-17.md` (not repeated here except where a number is load-bearing
for a design decision below). Grounding read before writing: `context/process/01-crm-schema.md`,
`context/process/11-linkedin-heyreach.md`, and `tools/ingest/CLAUDE.md`'s events.py / sweep_completed
sections (the WP14 webhook-and-sweep design, now in `tools/ingest/docs/webhooks.md`, and the WPL4 HeyReach event lifecycle map, section (a)).

Method: LinkedIn's own Help Center pages, fetched directly, and Exa web search for credible practitioner
sources where LinkedIn itself publishes no number. Every fact below carries a URL and a date. Where no
LinkedIn-sourced number exists, that is stated as "not documented," not filled in with a guess. Practitioner
sources are labeled by how much skin in the game the author has, the same credibility convention the prior
art file uses (High = LinkedIn's own docs, Medium = a vendor or operator who eats the cost of a restricted
account, Low = a blog or an unaudited claim).

No accounts were opened, no forms were submitted, nothing was committed.

---

## 1. Restriction classes and recovery

### 1.1 What LinkedIn itself publishes

Two LinkedIn Help Center pages, fetched directly, carry essentially everything LinkedIn says about this in
its own words.

**"Types of restrictions for sending invitations,"** `linkedin.com/help/linkedin/answer/a551012`, last
updated per the page "9 months ago" (fetched 2026-09-17):

- Why it happens: "You've sent many invitations within a short amount of time," "Many of your invitations
  have been ignored, left pending, or marked as spam by the recipients," or "If you send an excessive number
  of invitations and we suspect the use of an automation tool, we may suspend or restrict your account."
- "Most restrictions will automatically be removed within one week. LinkedIn won't be able to remove
  invitation restrictions upon request."
- "For your privacy, LinkedIn Support cannot disclose any additional information regarding the type or
  reason for the invitation restriction on your account."
- "You can't buy or acquire more invitations while you've been restricted, or otherwise."
- "After you withdraw an invitation, you won't be able to resend an invite to the same recipient for up to
  three weeks."
- "If your account is suspended for automated activity, it will automatically be re-enabled at the time
  specified in the suspension notice. Repeated suspensions may result in permanent restriction of your
  LinkedIn account. If you use any third-party applications or browser extensions that copy data from,
  automate activity, or otherwise interact with LinkedIn in violation of LinkedIn's User Agreement, we
  request you to disable it."

**"Prohibited software and extensions,"** `linkedin.com/help/linkedin/answer/a1341387` (fetched 2026-09-17):
this is the page the automation clause of the User Agreement (section 8.2) points to. It bans "crawlers,
bots, browser plug-ins, or browser extensions that scrape, modify the appearance of, or automate activity on
LinkedIn's website," names the specific 8.2 prohibitions (scraping, bots that "add or download contacts,
send or redirect messages," bypassing access controls or use limits), and states the consequence plainly:
"Any member who uses tools for such purposes is in violation of the User Agreement. This means that they
risk having their accounts restricted or shut down. They also risk the possibility that any prohibited tools
they're using may become non-operational without notice."

Nothing on either page distinguishes API-based automation (Unipile, HeyReach) from a browser extension, and
nothing distinguishes internal use from a commercial product. The prohibition is on the *activity*
(automating LinkedIn), not on the *business model* behind it. See section 5 below.

### 1.2 The four classes, evidenced and rated

LinkedIn does not publish a named, closed taxonomy of restriction types. The four-class structure below is
the practitioner consensus (three independent write-ups converge on the same shape:
`linkedapi.io/guides/linkedin-account-restricted`, 2026-07-27; `swarmhit.com/blog/linkedin-account-restricted`,
2026-08-02; `genflows.com/blog/linkedin-account-restricted-recovery-playbook-2026`, undated, all fetched
2026-09-17) built entirely out of quotes from LinkedIn's own pages. Treat the class names as ours, the quoted
language as LinkedIn's.

| Class | Trigger (LinkedIn's own words where quoted) | Typical duration | What the account owner must do | What a tool must stop doing | Appeal |
|---|---|---|---|---|---|
| **Temporary invitation restriction** | Sending too fast, too many ignored/pending/spam-marked invites, or a large pending pile | LinkedIn: "most restrictions will automatically be removed within one week." Practitioner-observed range: a few hours (first offense) to up to a month (large pending pile). **High** for the week figure and the month figure (LinkedIn's own page); **Medium** for the "few hours first offense" figure (practitioner-observed, not LinkedIn-stated) | Nothing accelerates it. Withdrawing pending invites does **not** lift an active restriction, per LinkedIn's own page, though it prevents the next one | All sending on that account, immediately. No retry | "LinkedIn won't be able to remove invitation restrictions upon request" (High). No appeal path published for this class specifically |
| **Automated-activity suspension** | LinkedIn "suspects the use of an automation tool" from invitation volume or pattern | "Automatically be re-enabled at the time specified in the suspension notice" (High, exact quote). The notice's date is the only real clock; it cannot be shortened | "Review and disable the software or extension that automates activities" (High, exact quote). Then wait for the printed date. Logging into the automation tool again during the wait is the single most commonly cited way to convert this into a longer or permanent restriction (Medium, multiple independent practitioner write-ups agree) | Disconnect the seat from Unipile entirely, do not just pause the campaign. A paused campaign that still holds an active session is not what LinkedIn's instruction asks for | A "second-look" contact form exists for automated-activity suspensions specifically but LinkedIn describes it as "gradually rolling out" and available only to some members (Medium, `linkedapi.io`, 2026-07-27) |
| **Identity verification lock** | Login from a new device/location, sudden activity spike, profile-detail inconsistency, or suspected compromise | No LinkedIn-published timeline. Practitioner range one to fourteen days once the ID check is submitted (Low to Medium, directional only) | Complete ID verification through LinkedIn's flow (a government ID, sometimes a live selfie, processed via a third-party identity vendor). This is an action only the human account owner can take; no API call resolves it | Nothing to stop except waiting; a tool cannot complete an identity check on the owner's behalf and should not try | Not documented as an "appeal" so much as a completion step; LinkedIn's Permanent restrictions page (below) is the only one that names a formal appeal |
| **Permanent restriction** | LinkedIn names three separate paths to it, not one escalation ladder: (a) certain Professional Community Policy violations "may result in permanent account restriction after a single violation," with egregious categories (CSAM, terrorism, extremely violent content, egregious sexual harassment) ending the account outright on one incident; (b) an identity restriction imposed "either temporarily or indefinitely" from the outset; (c) *repeated* automated-activity suspensions, where LinkedIn's own language is "**may** result in permanent restriction," never a stated count | No published end. "You will not be able to use your account... Other people will no longer be able to find your LinkedIn profile or message you" (High, exact quote, `genflows.com` citing LinkedIn's Permanent account restrictions article) | "Contact us" is the only LinkedIn-published instruction. No reversal path is documented | Everything, on every seat that touches the same identity. Opening a replacement account is itself a fresh User Agreement violation (section 2.2: one account, real name, "not already restricted") | "Follow the onscreen prompts to ask us to revisit our decision," and "you may appeal each decision only once" (High, exact quote). Practitioner consensus: real, but low, recovery odds; multiple sources independently warn that a second account on the same device/IP/ID gets both accounts flagged |

**How many incidents before permanent action: not documented.** LinkedIn's own pages say only "repeated
suspensions may result in permanent restriction," with no number. A cluster of SEO-style guides (e.g. a
"Multilogin ban research" citation reported secondhand by `connectsafely.ai`, 2026-01-05; `mysupplierprofile.com`,
2026-05-07) asserts "three restrictions" or "three warnings" as a hard threshold. None of these cite a primary
LinkedIn source, none agree with each other on what counts as a "restriction" for the purpose of the count, and
the number 3 shows up suspiciously often across unrelated blogs in a way that reads like citation copying rather
than independent observation. **Treat "three strikes" as a widely repeated but unverified folk number, not a
fact.** Design the engine's own incident count (section 2) independently of it: our stop threshold should be
much stricter than "wait for the third restriction," because the second one is already the point at which
"repeated" starts to apply in LinkedIn's own wording.

**Do appeals work: partially documented.** LinkedIn confirms an appeal mechanism exists and confirms the
one-shot rule ("you may appeal each decision only once") but publishes no success rate, no SLA, and no
promise that a genuine error gets reversed. Practitioner guides report "3 to 10 business days" or "24 hours
to 14 business days" review windows (Low to Medium, unaudited, no primary source), and uniformly warn that
multiple appeals, threats, or a second account during the wait actively hurt the case. For an automation
suspension specifically, the notice's own printed date is a faster and more certain path than an appeal, so
the runbook in section 2 treats appeals as a last resort for the identity and permanent classes only, never
for an automated-activity suspension (waiting out the stated date is strictly faster and carries no risk of
"reads as spam" from a duplicate request).

### 1.3 The two things worth carrying into the design

1. **A checkpoint is not a restriction, and Unipile's own checkpoint model is the earliest signal we get.**
   Per `context/research/unipile-reliability-2026-09-17.md` §4.5 (Unipile docs, `status-lifecycle` updated
   2026-08-18 and `linkedin` updated 2026-04-28): Unipile surfaces 2FA, OTP, IN_APP_VALIDATION, CAPTCHA and
   PHONE_REGISTER checkpoints on the connected account itself, before LinkedIn ever issues a human-visible
   restriction notice. A checkpoint is LinkedIn's earliest visible reaction and should be treated with the
   same severity as a restriction in our own runbook, not as a lesser event, because we cannot see which
   checkpoints silently precede a suspension and which don't.
2. **The commercial-use limit on search is not a restriction and should never be confused with one.** It is
   a monthly quota that resets on the first of the month (per `unipile-prior-art-2026-09-17.md` §(g)13 and
   corroborated by `genflows.com`, 2026-09-17 fetch), unrelated to invitation health. Do not let it trip the
   incident runbook below.

---

## 2. Incident runbook

### 2.1 Signals, ranked by how early they arrive

| Signal | Source | What it means |
|---|---|---|
| **Checkpoint** (2FA / OTP / IN_APP_VALIDATION / CAPTCHA / PHONE_REGISTER) | Unipile account-status webhook or a 202 on any call | Earliest possible signal. Not yet a restriction, but every credible source treats it as the same severity |
| **429 / `api/too_many_requests`, or LinkedIn's own `422 cannot_resend_yet`** | Unipile's response codes (per `unipile-reliability-2026-09-17.md` §4.3/§4.5's error taxonomy) | The vendor-side rate limiter has already fired, or LinkedIn has issued its own over-limit signal directly. Per the governor table in the prior art file, a credible open-source implementation charges these at **5x cost** against the day's budget rather than treating them as a simple retry-later |
| **Account status flips to `disconnected` / `errored` / `partial` / `degraded`** | Unipile's own account object (per §4.5) | Session-level failure: could be a checkpoint gone unanswered, a proxy failure, or LinkedIn revoking the session outright |
| **Accept-rate collapse** | Our own rolling 30-day accept rate per seat, computed from invitations sent vs. accepted | A leading indicator LinkedIn does not surface directly, but Expandi's own platform data (28.5% average across 13.2M requests, 2026-08-17) and multiple vendors independently treat sub-20% as "list problem or throttle," not noise |
| **Relation-polling failure or unusual disconnection after a poll** | Unipile's own docs name non-randomized relation polling as a named disconnection cause (`account-lifecycle`, per `unipile-reliability-2026-09-17.md` §4.4) | A poll cadence violation (more than ~4/hour, or a fixed-time pattern) is itself a cause, not just a symptom |
| **A visible LinkedIn banner or restriction notice** | Human observation in the LinkedIn app/web UI (Unipile has no API surface for this) | The confirmed, human-visible event. By the time this fires, the automated signals above should already have halted the seat |

### 2.2 Automatic responses, in order

1. **Halt that seat's lane, immediately, no retry.** This is the cheapest, best-evidenced rule in the entire
   corpus: "retrying through them is what converts a soft warning into a hard restriction" (practitioner
   quote, r/LinkedInTips, 2026-08-15, corroborated by LinkedIn's own instruction to disable the tool rather
   than continue). A checkpoint, a 429, a 422, or a disconnected/errored status all trigger this identically.
2. **Do not automatically halt the other seat.** Per the seat design already in `11-linkedin-heyreach.md` and
   `fleet.py`'s per-seat model, an incident is scoped to the account that triggered it unless the same signal
   fires on a second seat within a short window (which would suggest a shared cause: a proxy problem, a
   webhook outage, or a genuine platform-wide change), in which case it escalates to "halt all seats" below.
3. **Halt all seats** only when: the same signal class fires on two or more seats inside 24 hours, or a
   Unipile-side outage is confirmed (their own status page or support), or Luka/Mahan says so by hand. This
   mirrors the existing `Blocked` precedent in `account_state.py` (the one state a human sets, highest
   precedence, never auto-overwritten): a company-wide halt should be a human-settable state with the same
   posture.
4. **Withdraw pending invitations: age-gated, never a bulk purge.** No open-source project anywhere
   publishes a withdrawal *policy* (`unipile-prior-art-2026-09-17.md` §(g)7): every public withdrawal tool
   is a blind bulk-clicker. Design our own: withdraw only invitations older than 21 days (matching HeyReach's
   own `toBeWithdrawnAfterDays: 21` and the vendor consensus of 3 weeks), 10 to 20 per session, oldest first,
   spread across multiple days, **never** as part of the automatic incident response itself. Withdrawing
   during an active incident does not lift the restriction (LinkedIn's own page says so directly) and costs
   a 3-week re-invite lockout per person withdrawn, so it should run on its own weekly schedule, not as a
   panic response.
5. **Log the incident to Attio and to the run report before anything else returns control to a human.** The
   existing convention (`arrived = passed + stopped`, one report per run under `tools/<tool>/runs/`) extends
   naturally: an incident is a stop, with its own reason code, on the seat's row for that day.

### 2.3 Human steps, for Luka or Mahan

The instruction is deliberately the same regardless of who owns the seat, because LinkedIn's automation
suspension recovery instruction is itself a single, universal step, not a personalized one:

1. **Open the LinkedIn app or web UI directly** (not through Unipile, not through any extension) and read
   the exact banner or notice text. This is the only place the restriction class, and often the exact
   re-enable date, actually appears (Unipile has no API for this).
2. **Screenshot the notice** and drop it in the incident thread. The exact wording matters for classifying
   which of the four classes in section 1 this is.
3. **Do not click anything that promises to "speed up" review**, do not submit an appeal for an
   automated-activity suspension (the printed date is faster and safer), and do not log into any second
   LinkedIn account from the same device during the wait.
4. **If it is an identity verification lock:** complete the ID check personally, from the account owner's own
   device and normal network, not from a shared machine.
5. **Disconnect the seat from Unipile** (not just pause the campaign in our engine) for the duration of the
   restriction. The engine's own halt (2.2 step 1) stops it from sending, but LinkedIn's own instruction is
   to disable the *tool*, and a live Unipile connection that keeps polling relations even while sends are
   paused still exercises the account.
6. **Reconnect only after the printed date has passed, plus 2 to 3 days of the account owner using LinkedIn
   normally** (browsing, a couple of manual connections, maybe a post) before any automated send resumes.
   This mirrors LinkedIn's own restriction recovery framing (High: "most restrictions will automatically be
   removed within one week") layered with the practitioner protocol of never resuming at prior volume
   (Medium: lemlist's published advice, "pause activity for at least 48 hours, then resume conservatively,
   e.g. 5 actions per day").
7. **Ramp after an incident starts at week-1 of the reactivated-seat ramp, not at the seat's pre-incident
   volume**, regardless of how long the seat had been running cleanly before. See the governor table in
   `unipile-prior-art-2026-09-17.md` §(e): "W1: zero automated sends, reads and engagement only. W2: 5 to
   8/day. W3: 10 to 15/day. W4+: 15 to 20/day," gated on accept rate ≥25% and zero checkpoints in the prior
   7 days at each step.

### 2.4 Slack alert texts

Following the existing pattern already in the codebase (`events.notify_slack`, `SLACK_WEBHOOK_URL`, used
today for the positive-reply Slack DM in the HeyReach event lifecycle): plain text, no retry, never logs a
credential or URL.

**Checkpoint or 429/422 detected:**
> :rotating_light: LinkedIn engine, seat `<seat_name>` hit a checkpoint (`<checkpoint_type>`) / rate signal
> (`<code>`) at `<time>`. Sending on this seat is halted automatically, no retry attempted. <@Luka> / <@Mahan>:
> open LinkedIn directly on this account, screenshot whatever it shows, and reply here with what you see.
> Do not reconnect the seat in Unipile until this thread is closed.

**Account disconnected / errored status:**
> :warning: LinkedIn engine, seat `<seat_name>` status flipped to `<disconnected|errored|degraded>` at
> `<time>`. Halted automatically. This can be a checkpoint gone unanswered, a proxy failure, or LinkedIn
> revoking the session. <@owner>: check the LinkedIn app for a banner before doing anything else.

**Accept-rate collapse:**
> :chart_with_downwards_trend: LinkedIn engine, seat `<seat_name>`'s rolling 30-day accept rate is
> `<pct>`%, under the 20% stop floor. Daily cap held at current level, no further increase, pending review.
> This does not halt sending by itself, only blocks a ramp step, but two consecutive weeks under 20% escalates
> to a full halt.

**Two-seat incident (escalation to all-seats halt):**
> :sos: LinkedIn engine, the same signal (`<signal>`) fired on two seats within 24h: `<seat_a>`,
> `<seat_b>`. All LinkedIn seats halted automatically pending a shared-cause check (Unipile status, proxy,
> webhook delivery). <@Luka>: this needs a human call before anything resumes.

**Ramp step passed (a deliberate positive signal, not only bad news):**
> :white_check_mark: LinkedIn engine, seat `<seat_name>` cleared ramp step `<step>` (`<n>`/day, accept rate
> `<pct>`%, zero checkpoints in 7 days). Cap raised to `<next_n>`/day starting tomorrow.

---

## 3. Attio state model

### 3.1 What already exists to build on

Per `context/process/01-crm-schema.md`, the schema pieces this design needs are **already created** but, for
several of them, "nothing" writes them yet (the CRM schema doc's own honest label: "nothing (sweep, planner
so not built)"). That distinction matters: the table below states, per field, whether the write is already
live for LinkedIn today (per the HeyReach event lifecycle map in `tools/ingest/CLAUDE.md`'s WPL4 section) or
is designed but not yet wired.

Relevant existing objects: `people` (email/LinkedIn contact fields, `contact_status`, `do_not_contact`,
`next_eligible`, unused today), `companies` (`sweep_state`, `next_sweep`: schema exists, "nothing" writes
them for the sweep/planner path), `campaign_enrollments` (`channel`, `provider`, `heyreach_campaign_id`,
`outcome`, `interest_status`, counters), and `linkedin_activities` (HeyReach's own custom object: one row
per outbound/inbound/accepted touch, written by HeyReach webhooks today, since this is Attio's only record of an
actual LinkedIn message, since Attio has no write API into its native activity timeline).

### 3.2 Transition → fields written

| Transition | Person (`people`) | Account (`companies`) | Enrollment (`campaign_enrollments`) | `linkedin_activities` | Live today? |
|---|---|---|---|---|---|
| **Enrolled** (planner picks the person, dispatch pushes) | nothing yet (contact_status stays as-is until a real outbound touch) | nothing (by design, see "Invited," below, for why company writes are deliberately deferred) | new row: `person`, `company`, `campaign_name`, `channel = LinkedIn`, `provider = heyreach` (or `unipile` once the engine replaces it), `enrolled_date`, `outcome = Active` | none | Live (dispatch's existing enrollment-row write, channel-aware since WPL2) |
| **Invited** (connection request actually sent) | `last_contacted = today`; `contact_status = In sequence` (only if blank/`Not contacted`, never downgrades a further-along status) | **nothing.** `account_state.account_view()` derives `In sequence` from enrollment recency, not from a direct company write; a write here would race the computed state and could stomp a human's `Blocked` marker | `last_contacted = today`; `first_sent = today` if still blank | new row, `event_type = connection_request_sent` (or `message_sent`/`inmail_sent`, whichever fired first) | Live (WPL4 event lifecycle map, `events.handle_heyreach`) |
| **Accepted** | nothing (acceptance is a touch, not a reply, so no `contact_status` change) | nothing | `last_contacted = today` | new row, `event_type = connection_request_accepted` | Live |
| **Message sent** (message 1/2/3 in the sequence) | `last_contacted = today` | nothing | `last_contacted = today` | new row, `event_type = message_sent`, deduped on message `content` | Live |
| **Replied** | `last_replied = today` | nothing | `replied_date = today`; `replies` incremented | new row, `event_type = message_reply` (via `every_message_reply_received` only, since `message_reply_received` is deliberately ignored to avoid double-counting the same first reply) | Live |
| **Positive tag** | `contact_status = Replied - positive` | nothing (the account keeps running; only this person is marked) | `interest_status = Interested`; `outcome = Replied - positive` | (the reply row above already covers the touch) | Live, plus the shared `_engage` tail: an Attio task on the person and a Slack DM, the same function Instantly's positive-reply path uses so the two channels cannot drift on what "positive" means |
| **Stopped** (accept-rate floor, checkpoint, restriction: this file's section 2) | nothing automatic (a person mid-sequence just stops advancing) | **`sweep_state = Blocked`** if the halt is account-wide and human-confirmed as a restriction, not merely a pause; this is the one write a human should make by hand, matching the existing `Blocked` precedent (rule 1, highest precedence, never auto-overwritten by `campaign_completed` or `_engage`) | `outcome` unchanged (stays `Active`) until a human decides the enrollment itself should close; a seat-level halt is an operational pause, not per-enrollment state, so no enrollment should silently flip to a terminal outcome just because the seat stopped | none | **Designed, not built.** No event today writes a seat-level halt into Attio; this is new surface the incident runbook (section 2) needs |
| **Withdrawn** (a pending invite past the 21-day age gate) | nothing | nothing | **designed, not built:** propose `outcome = Withdrawn` (a sixth outcome value, alongside the existing `Never sent`) so the planner's `tried_use_cases` / re-entry logic can tell "we sent and it never converted" apart from "we pulled it back ourselves" | new row, `event_type = connection_request_withdrawn` | **Not documented as live.** No `withdraw_lead` call exists in the current `heyreach.py`/event map per the files read; this is a genuine gap for whoever wires the withdrawal job in section 2.2 |
| **Completed** (normal close, `campaign_completed` fires) | nothing | `sweep_state = Cooling`; `next_sweep` set | `outcome = Completed - no reply`; `ended_date = today` | none | Live, via the shared `apply_event`/`_campaign_completed` helper HeyReach and Smartlead/Instantly both call, so the three channels cannot drift on what "closed" means |
| **Completed** (straggler, no webhook ever fires: a connection request nobody ever accepted, or the campaign silently finishes) | nothing | `sweep_state = Cooling`; `next_sweep` set | `outcome = Completed - no reply`; `ended_date` = the sweep's own derived completion date (`first_sent + 21 days`), never "today," so the historical backlog doesn't all land in a fresh cooldown dated the sweep-run day | none | Live: `sweep_completed.py`'s 21-day LinkedIn horizon (`LINKEDIN_HORIZON_DAYS = 21`), the straggler net specifically because HeyReach's sequence is a branching tree with no single "this campaign takes N days" number the way an email campaign's flat step list has |
| **Never sent** (the push to the provider itself failed) | nothing | nothing | `outcome = Never sent`, written by the dispatcher's own rollback | none | Live (added WP15, applies to both channels through the same `SendingProvider` contract) |

### 3.3 How the 14-day cooldown and the sweep apply to LinkedIn

The sweep does not compute a per-campaign duration for LinkedIn the way it does for email, and this is a
structural fact, not a missing feature: a HeyReach sequence is a branching tree (`CHECK_IS_CONNECTION` →
`CONNECTION_REQUEST` → a conditional on acceptance → the message chain), so a lead who never accepts never
reaches the message steps at all, and there is no single "N days" to sum. `sweep_completed.py` solves this
by branching `is_linkedin(enrollment)` (checked off `channel` first, `heyreach_campaign_id` second, so a
legacy row survives) immediately after the `first_sent` check and assigning a fixed
`LINKEDIN_HORIZON_DAYS = 21` regardless of how far the lead got: request + 3 days + 7 days + the 7-day reply
window, which is, not by coincidence, the same 21 days HeyReach itself uses as its own withdrawal age. A
LinkedIn row therefore never stops on `sweep:campaign_unknown` (there is no campaign lookup on this path to
fail) and closes on the same `due >= today` test every other row uses.

The 14-day cooldown itself (`companies.sweep_state = Cooling`, `next_sweep` set) is written by the same
shared `_campaign_completed` helper for every channel, so a LinkedIn close and an email close both start the
account's cooldown identically. What is genuinely LinkedIn-specific is only the horizon used to *decide* when
that close should fire (21 days), not the cooldown mechanism that fires once it does.

### 3.4 Enforcement rules: "2 per account per 14 days" and "one channel per person per 14 days"

Neither rule has a stored counter field in the schema today, and per the existing codebase philosophy
(`account_state.py`: "pure, no network," a computed view rather than a maintained tally), neither should get
one. Propose both as query-time checks at the planner's fill step, mirroring how `account_view()` already
derives `sweep_state` from enrollment recency rather than trusting a field a stale write could leave wrong:

- **One channel per person per 14 days.** At fill time, before enrolling a person into a LinkedIn (or email)
  campaign, check that person's most recent enrollment across *either* channel. If `enrolled_date` (or
  `last_contacted`, whichever is later) is within the last 14 days, skip them for this pick regardless of
  which channel that prior touch was on. This is exactly what the unused `next_eligible` field on `people`
  was built for (per the CRM schema doc: "built for cooldown, never wired"); the design fix here is simply
  to start writing it (`enrolled_date + 14 days`) on every new enrollment, on both channels, and to read it
  at the fill gate. No new field, no new object, just turning on a write and a read that already exist in
  the schema.
- **2 per account per 14 days, LinkedIn only.** At fill time, before adding a second (or third) LinkedIn
  pick from the same account, count that account's `campaign_enrollments` rows with `channel = LinkedIn` and
  `enrolled_date` within the last 14 days. Cap the pick at 2. This is a company-scoped query, not a stored
  counter, for the same reason `account_state.py` avoids one: a maintained tally can drift from reality
  after a rollback, a `Never sent`, or a manual Attio edit, while a query over the enrollment rows that
  already exist cannot.

Both checks read data the schema and the dispatch path already produce today (`enrolled_date`, `channel`,
`company`), so neither requires a new Attio attribute, only a new read in the planner's fill logic and one
new write (`next_eligible`) that the schema has been sitting on since the five sweep fields were created.

### 3.5 E, written back to the planner's LinkedIn block: invitations sent, not leads enrolled

`11-linkedin-heyreach.md` already states the KPI stop as "E ≥ P per LinkedIn lane," parallel to the email
lanes. The design question this file was asked to answer is what E should actually count.

**E should be invitations actually sent (connection requests that reached LinkedIn), not people enrolled**,
for three separable reasons, each evidenced:

1. **An enrollment is not a guarantee of a send.** Pre-flight can refuse a person after they are already
   enrolled (missing profile URL, the hook gate, a campaign not live, a seat already at its daily limit) and
   a push can fail at the provider (`outcome = Never sent`, the dispatcher's own rollback, live today per WP15).
   Counting enrollments as E would overstate real LinkedIn volume against a demand number (P) whose entire
   purpose is to gate a safety-relevant quantity: how many invitations are actually landing on a real,
   rate-limited seat.
2. **The pacing governor's own budget accounting only makes sense counted this way.** The single most
   reusable public artifact found in `unipile-prior-art-2026-09-17.md` (§(e), "Budget accounting") counts
   invitation headroom from the vendor's own **synced invitation history**, not from the caller's send log,
   specifically because a human (Luka or Mahan) can also send invitations by hand from inside the LinkedIn
   app, and those count against the same weekly ceiling. An enrollment count would miss every hand-sent
   invite entirely and understate real exposure on a shared seat. E should be sourced the same way: from
   HeyReach's (or, on Unipile, the provider's) own synced sent-invitation count for the period, not from our
   own enrollment table.
3. **It matches how every other governor number in this design is denominated.** The daily/weekly caps,
   the accept-rate floor, and the pending-invitation alarm in section 2 are all counted in invitations sent,
   never in leads picked. Denominating E in enrollments would make the planner's own stop condition
   incomparable to the safety numbers actually governing the seat.

Mechanically: after each push, write E as the count of `linkedin_activities` rows (or the provider's own
analytics call, e.g. HeyReach's `stats/GetOverallStats`, already used by `heyreach.py`'s `analytics()`
method) with `event_type` in the outbound-invitation family, for that lane's campaigns, in the current
planning window. This is the same object already populated live today by the WPL4 event lifecycle map, so
no new write path is needed, only a new read for the planner's own KPI-stop check.

---

## 4. Rollout plan

The numbers below start from the two fixed points already decided (5/day week 1 throwaway, 10 to 15/day
weeks 2 to 3 throwaway) and extend them using the governor table in `unipile-prior-art-2026-09-17.md` §(e),
which is the most evidenced set of numbers available: **15/day ship default, 20/day hard stop** for a single
seat, an **80/week rolling** ceiling, and an accept-rate floor of **30% target / 25% warn / 20% stop**. Every
gate below is a **pass** condition to advance and a **fail** condition to freeze or roll back a step; nothing
here compresses the ramp below what section 2.3's post-incident ramp already requires, because a throwaway
seat's first exposure to automation is not different in kind from a seat resuming after an incident.

| Stage | Seat(s) | Volume | Duration | Pass gate to advance | Fail / stop condition |
|---|---|---|---|---|---|
| **Week 1** | Mahan's throwaway | **5 invites/day.** Reads and profile fetches unrestricted; no messages sent yet | 7 days | Zero checkpoints. Webhook/relation-poll delivery loss under 5% (measured against the accept-detection lag, since this is the largest unmeasured unknown per the prior art file, §(g)4). Accept lag (invite sent → `connection_request_accepted` observed) measured and logged, even with no threshold yet, since no p50/p95 for this exists anywhere in the public record | Any checkpoint (any of the five types). Any 429/422. Account status flips to `disconnected`/`errored`. Any visible LinkedIn banner |
| **Weeks 2 to 3** | Mahan's throwaway | **10 to 15/day**, ramping inside the week, never resetting to 5 between days | 14 days | Rolling accept rate ≥25% for the period. Zero checkpoints across the full 14 days. Pending invitations held under 400 (the alarm threshold from the governor table) | Accept rate drops under 20% at any point (immediate freeze at current volume, no further ramp until it recovers). Any checkpoint (immediate full stop, restart at week-1 ramp per section 2.3). Pending invitations exceed 500 |
| **Week 4** | Mahan's real (daily-driver) seat joins, throwaway seat retired or kept as a permanent canary at low volume | Mahan's real seat starts at **8 to 10/day** (skipping the throwaway's zero-send week, since this is an existing active account with real connection history, not a dormant or brand-new one, per Unipile's own "fewer than ~150 connections may experience delivery issues" caution, which does not apply to a working daily-driver profile) | 14 days | Accept rate ≥25%, zero checkpoints, for the full 14 days, on Mahan's real seat specifically (the throwaway seat's health does not substitute for the real seat's own track record) | Any checkpoint or restriction on Mahan's real seat: this is the seat that matters commercially, so the response is the full incident runbook (section 2), not a quiet ramp-back |
| **Week 6 to 8** | Mahan's real seat ramps to **15 to 20/day** (the governor table's steady-state band). Luka's seat is connected to Unipile in parallel but stays on reads/engagement only, no automated sends yet, starting its own week-1 clock | 2 to 3 weeks, overlapping | Mahan's seat holds 15 to 20/day with accept rate ≥25% and zero checkpoints for 2 consecutive weeks. Luka's seat passes its own week-1 read-only gate (same checkpoint/disconnection criteria as section 4's week 1) | Same as above for Mahan's seat. For Luka's seat: any checkpoint during the read-only phase pauses the whole migration off HeyReach, since it means the account itself, not the automation, is the sensitive one |
| **Luka leaves HeyReach** | Luka's seat | Starts at Mahan's proven ramp entry point (8 to 10/day), not at HeyReach's prior 40/day, since the volume history under one vendor does not transfer to a new one, per section 2.3's post-incident posture applied here as a precaution even absent an incident | Only after Mahan's real seat has held its steady-state band (15 to 20/day, ≥25% accept, zero checkpoints) for at least 2 consecutive weeks, since this is the point where Luka's own outbound stops flowing through a proven vendor and depends entirely on the new one | Same stop conditions as every stage above, plus: HeyReach campaigns for Luka's seat are paused, not deleted, until the Unipile engine has run Luka's real volume cleanly for at least 2 weeks, so a rollback to HeyReach costs nothing but a re-activation |
| **Seats 4 and 5** | Two or three more team accounts | Each new seat runs its **own** full ramp from section 4's week-1 gate, in parallel with each other but never skipping a tier because an earlier seat proved clean | Staggered by however fast a team member becomes available; not gated on a calendar | Every stop condition above, evaluated per seat, never pooled: one seat's incident never resumes another seat's ramp early to compensate |

**Explicit stop conditions, applying at every stage above without exception:**

- Any checkpoint (2FA, OTP, IN_APP_VALIDATION, CAPTCHA, PHONE_REGISTER) on any seat: halt that seat, section 2.2.
- Accept rate under 20% on a rolling 30-day basis for any seat: freeze that seat's cap, do not advance the ramp, escalate to a human review if it does not recover within 7 days.
- Any restriction of any of the four classes in section 1, on any seat: full incident runbook, section 2, restart that seat's ramp at week 1 per section 2.3.
- Pending invitations on any seat exceed 500: stop sending on that seat until the withdrawal job (section 2.2, item 4) has run and the pile is back under 400.
- The same signal firing on two or more seats within 24 hours: halt all seats, section 2.2, item 3.

---

## 5. Compliance for internal use

### 5.1 LinkedIn's User Agreement, section 8.2, and what "internal, not commercial" does and doesn't change

The automation clause (quoted in full at `linkedin.com/help/linkedin/answer/a1341387`, fetched 2026-09-17,
which is the page section 8.2's prohibitions link to) prohibits, verbatim: "use bots or other unauthorized
automated methods to access the Services, add or download contacts, send or redirect messages... or
otherwise drive inauthentic engagement," and separately bars scraping, bypassing access controls, and
overriding rate limits. **Nothing in the clause is conditioned on commercial intent, resale, or scale.** It
is written around the *activity*, not the *purpose*: sending connection requests and messages through an API
rather than a human clicking is the automation the clause names, whether the messages are for a product Luka
sells to customers or for Nairon's own outbound.

What "internal network building, not commercial" **does** change:

- **No secondary customer risk.** A commercial LinkedIn automation product (HeyReach, Ampliflow, Reachium)
  carries the platform-detection exposure of every one of its customers' accounts simultaneously; ours
  carries only our own 2 to 5 seats. A restriction event affects our own pipeline, not a paying customer's,
  which changes the blast radius but not the underlying probability per seat.
- **No terms-of-service exposure beyond section 8.2 itself**, since we are not operating a platform for
  others (Unipile's own terms govern the API relationship; LinkedIn's User Agreement governs each seat).

What it **does not** change:

- **The restriction mechanics are identical.** LinkedIn's detection, per every source in section 1 and the
  prior art file, keys off request volume, pattern regularity, and accept-rate signal on the account itself.
  It has no way to observe "this is an internal tool" versus "this is a product," and nothing in the User
  Agreement carves out an exception for either.
- **The one-account-per-person rule (section 2.2) still applies to Luka and Mahan personally.** Each is a
  real LinkedIn member using their own real account for this; internal use does not create a special-purpose
  account exemption.

### 5.2 Data minimization for the connection data we store

Per the GDPR/B2B guidance surveyed (`toflow.ai`, 2026-08-10; `cegtec.net`, 2026-04-09; `syncgtm.com`,
2026-05-02; `linkedinsider.blog/store-linkedin-prospect-data-privacy`, 2026-05-30, all fetched 2026-09-17,
none of which are LinkedIn-authoritative but which converge on the same practical rule), the working
principle for what we let the engine write into `linkedin_activities` and the person record is: **store what
the outreach and the safety governor actually use, and nothing collected only because it was available.**
Concretely, against the schema already in `01-crm-schema.md`:

- **Keep:** the person's LinkedIn profile URL (already the `linkedin` field, used as the routing key), the
  event type and timestamp of each outbound/inbound touch (`linkedin_activities`), message content actually
  sent or received (needed for the reply-suppression and dedupe logic already in the HeyReach event map, and
  for the human follow-up thread), and the accept/reject fact.
- **Do not add:** anything scraped beyond what personalization already requires (this repo's own copy
  variables, per `01-crm-schema.md`, are name, role, company, location; nothing here calls for connection
  count, mutual connections, or post history, and none of it should be pulled just because Unipile's API can
  return it).
- **The one place this repo already gets this right by construction:** `smartlead.py`'s note that
  `CUSTOM_FIELD_CAP` is unenforced but the fields actually sent are a fixed, small set (~25 keys, all used
  by copy variables), not an open-ended dump. The LinkedIn engine should hold the same posture: a fixed,
  named field list, not "whatever the vendor gives us."

### 5.3 GDPR considerations for US leads (light, per scope)

Our stated ICP is US property-management companies (`context/process/*`, the niche strategy memory), so the
majority of contacts processed are not EU data subjects and GDPR's territorial trigger (processing personal
data of someone in the EU, regardless of where the processor sits) mostly does not apply. Two things worth
naming briefly, without over-building for a regime that isn't our primary exposure:

- **If any contact turns out to be an EU resident** (a US-headquartered PM firm with an EU-based ops hire,
  for instance), the same legitimate-interest basis (GDPR Article 6(1)(f)) that governs our email outreach
  today applies identically to LinkedIn: a B2B message to a professional, in their professional capacity,
  about a professional offer, is the textbook legitimate-interest case (`toflow.ai`, 2026-08-10;
  `infonet.co`, 2026-05-09). This requires no new legal basis, only the same discipline already implied by
  `do_not_contact` and the suppression logic that exists for email.
- **The one thing genuinely LinkedIn-specific**, called out by multiple sources: the risk is in the
  *collection* method, not the *storage*. A scrape or bulk export creates "a copy of personal data with no
  clean record of source or basis" (multiple sources converge on this framing) independent of GDPR, that's
  also a LinkedIn User Agreement violation on its own (section 8.2, scraping). Since this engine sources
  contacts from data we already hold in Attio (not from scraping LinkedIn's own graph), this exposure is
  largely avoided by construction, not by a new control we'd need to add.

### 5.4 Retention

No LinkedIn-specific retention rule is published by LinkedIn itself; the recommendation below is the
practitioner consensus across every GDPR-for-B2B source read (12 to 24 months for an unconverted, unengaged
contact, uniformly, across `toflow.ai`, `cegtec.net`, `syncgtm.com`, `infonet.co`, `linkedinsider.blog`, all
2026, fetched 2026-09-17), applied to what this engine specifically writes:

- **`linkedin_activities` rows and enrollment history:** keep for the life of the relationship; this is
  audit trail (what was sent, when, whether it converted), not marketing data collected beyond its purpose,
  and the existing `campaign_enrollments` object already keeps analogous email history indefinitely.
- **A person with no reply and no meeting across 12 to 24 months of total outreach (email and LinkedIn
  combined) is a candidate for archival**, not because LinkedIn compliance demands it specifically, but
  because this matches the general B2B retention practice already converged on above and keeps the CRM from
  accumulating stale profile data nobody uses.
- **`do_not_contact` and unsubscribe/opt-out records are the one thing to keep indefinitely** on a permanent
  suppression basis, per uniform practitioner guidance, so a person who has objected is never re-enrolled
  years later because their record was archived and lost its flag.

---

## Open questions

1. **How many prior incidents actually trigger LinkedIn's permanent restriction, for the automated-activity
   path specifically: not documented anywhere, including by LinkedIn.** The oft-repeated "three strikes"
   number has no primary source. Our own stop posture (section 4) is deliberately stricter than waiting to
   find out, but this is a genuine unknown, not a solved question.
2. **No measured `relation.new` webhook lag or webhook-loss rate exists anywhere in the public record**
   (carried over from `unipile-prior-art-2026-09-17.md` §(g)4). Week 1's pass gate asks us to measure this
   ourselves because nobody else has published it.
3. **The withdrawal call itself is not confirmed live in `heyreach.py`/the current event map** as read in
   `tools/ingest/CLAUDE.md`. Section 2.2's withdrawal policy and section 3.2's proposed `Withdrawn` outcome
   are a design, not a description of something already built; whoever wires it needs to confirm the actual
   HeyReach (or, post-migration, Unipile) withdrawal endpoint and wire the `linkedin_activities` write for it.
4. **Whether a `Withdrawn` outcome value should be added to the closed `outcome` select, and what the
   planner's `tried_use_cases` logic should do with it, is Luka's call**, parallel to the still-open "Advisor
   vs Mentorship" naming question already on record in `01-crm-schema.md`. Adding a select option is
   one-directional (Attio options cannot be un-created), so this should not be added speculatively.
5. **The identity-verification lock's actual duration is not documented by LinkedIn at all** and the
   practitioner range (1 to 14 days) is wide enough that it should not be assumed for any stage-timing
   decision in section 4.
6. **Whether LinkedIn's weekly invitation ceiling is a rolling window or resets at a fixed time is
   unresolved** even in the prior art file's much larger corpus (§(g)14). The rollout plan above counts
   rolling, which is safe under either reading, but this is worth re-confirming if HeyReach's own "resets
   Monday 02:00 Pacific" behavior turns out to matter operationally before the Unipile migration completes.
