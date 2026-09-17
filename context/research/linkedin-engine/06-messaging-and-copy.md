# Messaging and copy on Unipile: component research for the LinkedIn engine

Component research for the messaging layer of Nairon's LinkedIn outreach engine on Unipile.
Reads first: `../../strategy/linkedin-sequences-2026-09-16.md` (the 8 live campaigns, their
variables, and the connection-request-then-3-message shape), `../../strategy/outreach-copy-principles.md`
(the voice rules the rendered text must keep), and the messaging rows of
`../unipile-reliability-2026-09-17.md` and `../unipile-prior-art-2026-09-17.md` (already-verified
endpoints, rate limits, and the accept-detection mechanics). This file does not re-derive what
those already established; it goes one layer deeper, into the send calls themselves and the
rendering and timing decisions that sit on top of them. All Unipile pages below were read
2026-09-17. No accounts were opened, no forms were submitted, nothing here required a live
Unipile account.

---

## 1. Facts table

| # | Question | Answer | Source |
|---|---|---|---|
| 1 | Invitation endpoint (v2) | `POST /v2/{account_id}/users/me/relation-requests`, body `user_id` (required, the `ACo...` provider id, never the public profile URL or a `public_identifier`) and optional `message` | developer.unipile.com/v2.0/reference/createrelationrequest, developer.unipile.com/v2.0/docs/linkedin-manage-invitations |
| 2 | Invitation endpoint (v1, legacy) | `POST /api/v1/users/invite`, body `provider_id`, `account_id`, optional `message` (schema `maxLength: 300`), optional `user_email` | developer.unipile.com/reference/userscontroller_adduserbyidentifier, developer.unipile.com/docs/invite-users |
| 3 | Sending without a note | Omit the `message` field entirely. It is optional on both v1 and v2; there is no separate "send blank" flag | same two pages as #1-2 |
| 4 | Note length, paid/Premium account | Up to 300 characters | developer.unipile.com/docs/provider-limits-and-restrictions; corroborated by our own `../unipile-reliability-2026-09-17.md` |
| 5 | Note length, free/Basic account | 200 characters | same as #4 |
| 6 | Monthly cap on noted invites, free account | **5 per month.** Unipile's own words, fetched today: *"For a Basic free account, you should be able to send approximately 150 invitations per week... Also, only 5 invitations with custom messages are allowed per month. For a Premium paid account, you should be able to send from 200 to 250 invitations per week, without any limitations on custom messages."* | developer.unipile.com/v2.0/docs/linkedin-manage-invitations (page dated 2026-06-15) |
| 7 | Does LinkedIn's own documentation agree with the "5/month" figure | **No.** Two different LinkedIn Help pages state 3/month and 5/month respectively for the same limit; both agree Premium is unlimited | secondary, RevenueFlow's cross-check of both live LinkedIn Help pages, checked 2026-08-12, itself citing LinkedIn Help directly. Not independently re-verified against linkedin.com here |
| 8 | Error when the note is refused for length | `400` / `errors/too_many_characters` on the v1 endpoint | developer.unipile.com/reference/userscontroller_adduserbyidentifier |
| 9 | Error when the weekly/monthly invitation ceiling is hit | LinkedIn returns `422` / `cannot_resend_yet`. *"We don't enforce any limits on our side, so you'll have the exact same limit in the LinkedIn UI... the LinkedIn error message only appears at the last step, so you can still start the process and think the invitation will be sent, but it fails at the end."* | developer.unipile.com/docs/provider-limits-and-restrictions |
| 10 | Whether an email is required to invite an out-of-network profile | **Not documented.** v1's optional `user_email` field is described only as *"The email address of the user when it's required (LinkedIn specific)"*, with no further explanation of when. v2's `createRelationRequest` dropped the field entirely: *"Body param `user_email` is removed as it is not applicable in all cases."* | developer.unipile.com/reference/userscontroller_adduserbyidentifier; developer.unipile.com/v2.0/docs/migration-users-api |
| 11 | Starting a chat with a 1st-degree connection (v2, generic) | `POST /v2/{account_id}/chats/send`, body `text` (required) and `users_ids` (single id for 1:1, array for group) | developer.unipile.com/v2.0/reference/startchat |
| 12 | Starting a chat with a 1st-degree connection (v2, LinkedIn specifically) | LinkedIn "uses the inbox concept," so the correct v2 call is `POST /v2/{account_id}/inboxes/{inbox_id}/chats/send` (`inbox_id` e.g. `CLASSIC_PRIMARY`), not the generic Start a Chat | developer.unipile.com/v2.0/docs/linkedin-send-messages; developer.unipile.com/v2.0/reference/startchatfrominbox |
| 13 | Starting a chat (v1, legacy) | `POST /api/v1/chats`, multipart, `account_id`, `text`, `attendees_ids` (provider id, prefixed `ACo` classic / `ACw` Sales Navigator / `AE` Recruiter) | developer.unipile.com/reference/chatscontroller_startnewchat |
| 14 | Sending in an existing chat | v2: `POST /v2/{account_id}/chats/{chat_id}/messages/send`, body `text`. v1: `POST /api/v1/chats/{chat_id}/messages`, multipart | developer.unipile.com/v2.0/reference/sendmessage; developer.unipile.com/reference/chatscontroller_sendmessageinchat |
| 15 | "attendees" vs "provider id" | The v2 field is `users_ids` (v1's `attendees_ids` renamed). The value must always be the LinkedIn-internal provider id, never a public identifier or profile URL | developer.unipile.com/v2.0/docs/migration-messaging-api |
| 16 | Plain text vs formatting | *"It's recommended not to use HTML or Markdown"* for both Start a Chat and Send a Message, on every provider. One documented exception: LinkedIn Recruiter accepts a small HTML tag set (`<strong>`, `<em>`, `<a href>`, `<ul>`, `<ol>`, `<li>`) in its chat body. Not documented for Classic or Sales Navigator | developer.unipile.com/v2.0/reference/startchat; developer.unipile.com/reference/chatscontroller_startnewchat |
| 17 | Message length limit | **Not documented anywhere in Unipile's own docs.** Third-party (non-Unipile, non-primary) sources converge on LinkedIn's own 8,000-character 1st-degree DM limit, but none of the pages fetched link a live, checkable LinkedIn Help page for that number | secondary, multiple 2026 outreach-tool blogs (ConnectSafely, TextCountify, Lifa.st); not a Unipile fact and not independently confirmed against linkedin.com |
| 18 | Links and attachments | Fully supported (base64 or multipart, images/voice/video on LinkedIn) but out of scope by our own design; we send none | developer.unipile.com/v2.0/reference/sendmessage |
| 19 | Messaging a non-connection without InMail | *"With LinkedIn, unless InMail, you can start new chats only with your Relations."* No specific documented error *type* for this exact case was found; the general error-type list shown on the error-responses page (`api/invalid_parameters`, `provider/method_not_allowed`, etc.) does not name one for it | developer.unipile.com/docs/send-messages; developer.unipile.com/v2.0/reference/error-responses (partial list only) |
| 20 | InMail | Start a chat with `linkedin.inmail = true` (exact field path varies slightly between the v1 multipart form `linkedin[inmail]=true` and the v2/SDK `options.linkedin.classic.inmail` shape shown in different doc pages, worth a smoke test if ever used). Free InMail to Open Profiles capped at **~800/month per account** by LinkedIn. **Non-goal for us**: every message we send follows an accepted connection, so InMail never fires in our flow | developer.unipile.com/v2.0/docs/linkedin-send-messages; developer.unipile.com/docs/provider-limits-and-restrictions |
| 21 | Template engine / merge fields inside Unipile | **Not documented, and absent by omission.** Every code sample for `message`/`text` across every page fetched shows a literal, fully-resolved string. No page in the API reference or docs index describes a variable-substitution or mail-merge feature. Contrast: Instantly resolves `{{variable}}` syntax server-side (`../../process/06-instantly-dispatch.md`); Unipile does not | absence confirmed across developer.unipile.com/v2.0/reference/* and developer.unipile.com/v2.0/docs/* pages fetched for this file |
| 22 | Does the `message.new` webhook distinguish an API-sent message from one typed manually in the LinkedIn app | **No.** *"Sent messages are included in message_received, they can be sent by the connected user from another device or from API."* The only field offered, `is_sender`, is boolean: true means "sent by the connected account," by any means. It does not separate our API call from a human typing in the LinkedIn inbox | developer.unipile.com/docs/new-messages-webhook |
| 23 | Can Unipile label or tag LinkedIn chats for humans | **No.** *"On WhatsApp for Business only, you can set labels on chats using Update a Chat method... Labels must be created on the WhatsApp application before, as Unipile does not support creating labels through the API."* The provider-feature matrix does not list label support for LinkedIn at all | developer.unipile.com/v2.0/docs/mute-conversations; developer.unipile.com/v2.0/docs/list-provider-features |
| 24 | Which chat-state actions does LinkedIn support | Mark-as-read/unread and mute: yes, explicit *"(WhatsApp & LinkedIn only)"*. Archive and pin: explicitly *"(WhatsApp only)"*. Label: WhatsApp only. So the only native chat-state signal available to a human working two LinkedIn seats is read/unread and mute, nothing else | developer.unipile.com/reference/chatscontroller_patchchat |
| 25 | Detecting an accept (already established) | `relation.new` webhook up to 8 hours delayed; real-time only for note-carrying invites via `message.new`; periodic diff otherwise | `../unipile-reliability-2026-09-17.md` section 2.3, restated here only for the timing section below |
| 26 | Send message 1 immediately on accept, or delay it | **No Unipile or LinkedIn documentation either way; this is entirely a human-behavior question.** Every practitioner source found (a LinkedIn post by a working operator, its comment thread, and multiple 2026 vendor guides) says instant sends read as bot behavior and recommend waiting; none recommend sending instantly | secondary, see Timing section below for full citations |
| 27 | Business hours: lead's timezone or the seat's | **Recipient-local timezone consistently outperforms sender-local** across five independent 2026 practitioner analyses; LinkedIn publishes no stated policy tied to send time, only pattern-detection risk inferred by vendors | secondary, see Timing section |
| 28 | Identical message text as a ban risk | **Not a documented LinkedIn policy anywhere found.** LinkedIn's own published restriction causes are qualitative (*"many invitations sent in a short time," "ignored, left pending, or marked as spam"* per `../unipile-prior-art-2026-09-17.md`). The "identical text gets fingerprinted" claim is universal across roughly 10 independent 2026 vendor/practitioner sources but traces to none of LinkedIn's own pages | secondary, see Variation rule section |

---

## 2. What the facts mean for the send layer

**Two calls per invite, same as the connection flow already documented.** A profile fetch
converts our finder's public identifier into the `ACo...` provider id, then the relation-request
call fires. Nothing new here beyond what `../unipile-reliability-2026-09-17.md` section 2.2
already covers; restated because the note itself depends on the same provider id.

**Free vs Premium note economics only matter if either seat is on a free LinkedIn account.**
Assume both seats (Luka, Mahan) are Premium or better, since a free account's 5-notes-a-month
ceiling would break 4 of our 8 campaigns (the `note` variants) inside the first day. **Open
question below**: confirm both seats' plan tier before go-live on the `note` campaigns.

**LinkedIn specifically needs the inbox-aware chat endpoint, not the generic one.** If we build
on v2 (already recommended in `../unipile-reliability-2026-09-17.md` for the webhook signature
and rate-limit reasons), message 1 must call `startChatFromInbox` with the seat's Classic inbox
id, not `startChat`. Using the wrong one is a real implementation trap since both take nearly
identical bodies and both appear in the docs' general messaging guide before the LinkedIn-specific
page clarifies the split.

**The out-of-network email field is a dead end on v2 and undocumented on v1.** Since every
message we send follows an accepted invite (we never message someone we are not connected to),
this gap does not block us. Flagged as open question 1 below only so nobody rediscovers it
mid-build.

---

## 3. Personalisation: no template engine, so we own rendering

Confirmed by absence (fact #21): Unipile takes a finished string and sends it. There is no
merge-field syntax, no template object, nothing that resolves `{{first_name}}` on Unipile's
side. Every `{{variable}}` in `../../strategy/linkedin-sequences-2026-09-16.md` must be fully
rendered to plain text by our own code before the `message` or `text` field ever reaches
Unipile. This is the inverse of Instantly, which resolves its own `{{variable}}` syntax
server-side (`../../process/06-instantly-dispatch.md` item 6). With LinkedIn, if we forgot to
render a variable, Unipile would send the literal brace characters to a real prospect. That
failure mode does not exist on Instantly and is new here.

### Rendering rules

1. **Missing `{{outreach_hook}}` on a hook lane (podcast, mentorship): do not send that person.**
   Both `note` and `no-note` variants of those two lanes open message 1 with
   `{{first_name}}, {{outreach_hook}}` per the sequences file. A blank hook renders a sentence
   that starts mid-thought. This is the same "no findable presence -> demote" rule already
   codified in `outreach-copy-principles.md`'s tier cascade; applying it here just means the
   pre-flight gate (already built for email, `../../process/06-instantly-dispatch.md` item 1)
   must check the LinkedIn hook lanes for a non-empty `outreach_hook` before a person is ever
   enrolled, not only before dispatch.
2. **Missing `{{first_name}}`: fall back to no greeting, never a placeholder.** Sales and
   content lanes open with a plain sentence that happens to start with the name
   (`{{first_name}}, we build AI systems that...`). If the name is missing, drop the
   leading `{{first_name}}, ` clause entirely and let the sentence start at the next word,
   capitalised. Never substitute "there," "friend," or any other filler. Since first name is
   sourced from the same profile fetch that produces the provider id needed to send at all,
   a genuinely missing first name should be rare; treat it as a data-quality signal worth
   logging, not just silently patching.
3. **Never leave a brace in the text.** After rendering, run a hard gate: if the final string
   matches `\{\{|\}\}`, refuse the send and raise, the same posture as the existing "resolvable
   variables" pre-flight check for email. This is cheap insurance against a variable name typo
   in future copy edits.
4. **Company name and sender first name have no missing-value story documented in this file's
   scope**, since they come from the account and CRM record and are not researched per-lead
   the way `outreach_hook` is. If either is ever empty, the safer default is the same as rule 1:
   pull that person out of the send queue rather than render a broken sentence, since every
   sales/content message references `{{company_name}}` at least once.

### The copy-variation rule

The task asks for either light variation or timing variation. The evidence points to text
variation as the stronger lever, with an important caveat about what kind of variation actually
helps.

**LinkedIn itself publishes nothing about identical text** (fact #28). Its own restriction
language is qualitative: too many invitations in a short time, or invitations "ignored, left
pending, or marked as spam" (`../unipile-prior-art-2026-09-17.md`). But roughly ten independent
2026 vendor and practitioner sources, none citing a LinkedIn primary source, converge on the same
claim: identical message bodies sent to many recipients are fingerprinted as templated bulk, and
this is treated as a real operating hazard by every serious LinkedIn-automation vendor (PhantomBuster,
LinkedInsider, bereach.ai, multiaccountops, socialscalr). This is secondary evidence, not
documented policy, but it is unusually convergent and it lines up with LinkedIn's own qualitative
"many invitations... marked as spam" language, so treat the hazard as real even though no vendor
can point to LinkedIn's own text of the rule.

**The nuance that matters for us**: several of these sources explicitly warn that superficial,
merge-field-only personalisation does not remove the risk. PhantomBuster: *"Superficial
personalization still reads as a repetitive message sequence if structure, pitch, and timing
remain identical... Real variation requires different opening contexts and relevance triggers,
not just merge fields."* multiaccountops: *"if 60 accounts are all sending messages starting with
'I noticed you recently posted about [X]'... that template gets associated with spam patterns...
this isn't a reason to stop personalizing, it's a reason to actually vary the personalization
structure, not just the variable insertions."*

This matters directly for two of our four lanes. Podcast and mentorship already vary by
`{{outreach_hook}}`, a real per-person research finding, so those two lanes are naturally
non-identical the way the sources above want. Sales and content only vary `{{first_name}}` and
`{{company_name}}`; once those are substituted, every other word in the message is byte-identical
across the whole campaign, which is exactly the pattern the sources call out as still
fingerprintable.

**Recommendation: light structural variation on the sales and content lanes, not timing alone.**
Give each message slot (request note, message 1, message 2, message 3) 2 to 3 interchangeable
opener or closer phrasings that carry the same meaning and pass the same voice rules
(`outreach-copy-principles.md`, `human-copy` skill), and assign a variant to each lead
deterministically (e.g. a hash of the lead's id modulo the variant count) so the same lead always
gets the same variant on retries, and so the assignment is reproducible for review and testing.
This is meaning-preserving variation, the kind the sequences file's own approval process already
covers (each campaign is Luka-approved in the Google Doc), just multiplied by 2 to 3 pre-approved
phrasings per slot rather than one. Timing variation should still be layered on top (see below)
because it protects against a different signal (burst/cadence detection, not text-fingerprint
detection); it is not a substitute for text variation.

---

## 4. Human-in-the-loop: stop rules and manual-message detection

The two senders read and reply from LinkedIn's own inbox; Unipile's own docs are explicit that
there is no inbox UI on their side (`../unipile-reliability-2026-09-17.md` section 2.2). Two
separate problems follow from fact #22.

**Stop rule.** The moment a `message.new` webhook arrives on a campaign chat with `is_sender:
false` (fact #22's inverse case, a message from the prospect, not the seat), the engine must
cancel every remaining scheduled step for that enrollment (message 2, message 3, and the 7-day
accept-check if still pending) and mark the enrollment `replied`. This mirrors Linked Helper's
own "Check for replies" mechanism, the closest documented analog found (a third-party tool, not
Unipile, but describing the same problem): once a reply lands, the default behavior across every
serious tool in this space is to stop the sequence for that person, not to keep pushing scheduled
follow-ups into a chat a human is now reading.

**Recognising the human's own manual message.** This is the harder problem, because fact #22
means Unipile cannot tell us. `is_sender: true` fires identically whether the engine's own API
call sent the message or Luka typed it by hand in the LinkedIn app; the webhook explicitly warns
that sent-message events include ones sent "from another device," which is exactly the manual
case. The only reliable fix is for us to own the distinction: both `sendMessage` and `startChat`
/ `startChatFromInbox` return a `message_id` in their success response (facts #11, #14). Keep a
ledger of every `message_id` our own calls produced. When an `is_sender: true` webhook event
arrives whose `message_id` is not in that ledger, it is a manual message from the seat's own
human. Treat that exactly like a stop-rule trigger: the engine must never send message 2 or
message 3 into that chat again, because a human has already personally engaged, not just because
the automated cadence would look wrong. A prior-art code sample seen in research for this project
(`../unipile-prior-art-2026-09-17.md` is the file; the sample itself is third-party, not ours)
made the naive version of this mistake, comparing only "is the sender our own account" and
treating every such match as an event to ignore outright, which would also suppress a genuine
manual reply from being logged as a stop trigger. The ledger-based check above is the fix: not
"is this from our account" but "is this a message_id we ourselves generated."

**Tagging chats for the humans.** Fact #23-24 close this off cleanly: Unipile supports
read/unread and mute for LinkedIn chats, nothing else. No labels, no pins, no archive, no custom
tags. Anything a human needs to see at a glance (which lane a chat belongs to, whether it is
mid-sequence or stopped) has to live in our own layer (`tools/web-uploader`'s planned inbox,
already flagged as a build item in `../unipile-reliability-2026-09-17.md` package 7), not in
Unipile or in LinkedIn's own UI.

---

## 5. Message timing

### Message 1: immediate vs a randomised delay

No Unipile or LinkedIn documentation addresses this at all; it is purely a human-perception
question, and the evidence found is anecdotal but consistent. A working LinkedIn operator's own
post (2026-03-16, 1,900+ reactions' worth of engagement per the thread captured) states plainly:
*"Stop sending DMs the second someone accepts your connection request... They immediately assume
you're a bot... Just wait a few hours. Or maybe send it the next day."* A second independent post
(2025-12-03) makes the identical recommendation: *"you should absolutely time delay your message
going to them after they accept."* No source found recommends sending instantly. The task's
proposed 10 to 90 minute window sits inside this consensus (better than instant) but on the short
end of what the strongest anecdotal evidence suggests (some operators explicitly wait hours or a
full day). Recommend keeping 10 to 90 minutes as the floor, since it is cheap to implement and
already better than instant, but treat 1 to 4 hours as an easy future tuning knob if reply quality
data ever suggests the shorter window still reads as automated.

This delay matters differently by campaign type given our own accept-detection latency (fact #25,
already established in `../unipile-reliability-2026-09-17.md`): the four `note` campaigns detect
an accept in real time via `message.new`, so without an artificial delay message 1 really could
land in seconds, the exact failure mode the practitioner evidence above warns against. The four
`no-note` campaigns already inherit up to an 8-hour random lag from Unipile's own polling
(`relation.new` webhook), which happens to already produce the "not instant" effect the evidence
wants, for free. So the randomised-delay requirement binds hardest on the `note` variants.

### Business hours: lead's timezone or the seat's

Five independent 2026 analyses (LinkedInsider, Narrow, ScaliQ, Konnector, ProspectZero) agree
recipient-local timezone consistently beats sender-local for reply rate, and that off-hours sends
carry a secondary, unquantified automation-detection risk on top of the reply-rate cost.
LinkedInsider states this plainly: *"LinkedIn does not publish an enforcement policy tied
specifically to send times. The practical risk is that out-of-hours sends... produce activity
patterns that resemble automated bulk operations."* None of this is Unipile or LinkedIn
documentation; it is secondary, but unusually convergent and consistent with the already-adopted
quiet-hours design in `../unipile-prior-art-2026-09-17.md` (09:00-18:00 Mon-Fri, seat-local,
writes only).

We know the lead's US state, so a state-to-IANA-timezone lookup is enough to compute the lead's
local business-hours window without any new data source. **The open design question is what
happens when the lead's window and the seat's own working hours (Luka or Mahan's actual day)
don't overlap.** A seat in Eastern time messaging a lead in Pacific time has roughly a 4-hour
overlap (seat's noon-4pm ET is the lead's 9am-1pm PT); a seat and lead in the same zone have full
overlap. Recommend gating every write (invite, message 1/2/3) on the **intersection** of the
seat's own quiet hours and the lead's local 9am-6pm Mon-Fri window, and queuing to the next day
that intersection exists rather than sending in a window that satisfies only one side. This
intersection logic does not exist yet anywhere in the repo and is new scope for whoever builds
the pacer.

### 3-day and 7-day follow-up delays, in business days

Not documented by Unipile or LinkedIn; this is our own scheduling design. `../../process/11-linkedin-heyreach.md`
currently states the gaps as calendar days ("message 2 after 3 days," "message 3 after 7 days").
Recommend converting both to **business-day counts** (skip Saturday and Sunday when counting
forward), for the same reason the existing quiet-hours rule already excludes weekends: a
calendar-day gap can land message 2 on a Saturday depending on which weekday message 1 went out,
forcing a choice between sending on a weekend (against the already-adopted quiet-hours rule and
against the timing evidence above) or silently drifting the gap by an unpredictable 1 to 2 days.
Counting in business days keeps every follow-up landing Monday through Friday by construction,
with no drift and no weekend-send exception to special-case.

---

## 6. Messaging spec for the PRD

**Send operations**

- Invitation: `POST /v2/{account_id}/users/me/relation-requests`, `user_id` = provider id from a
  preceding profile fetch, `message` omitted for no-note variants, present (rendered, gated) for
  note variants.
- Message 1 (new chat): `POST /v2/{account_id}/inboxes/{inbox_id}/chats/send` (LinkedIn's
  inbox-aware endpoint, not the generic Start a Chat), `users_ids` = the same provider id,
  `text` = rendered message 1.
- Messages 2 and 3 (existing chat): `POST /v2/{account_id}/chats/{chat_id}/messages/send`,
  `text` = rendered message, no `quote_id`, no attachments.
- No HTML, no Markdown, in any of the above. No attachments. No InMail path (non-goal).

**Limits to respect**

- Note length: 300 chars ceiling on paid accounts, 200 on free; confirm both seats are on a
  paid plan before the `note` campaigns go live (open question 2).
- Note volume: unlimited on paid; 5/month on free. Irrelevant if both seats are paid, but a
  hard blocker for the 4 `note` campaigns if either is not.
- Weekly connection volume and daily pacing: already governed by the existing 40/seat/day design
  in `../../process/11-linkedin-heyreach.md`; nothing here changes it.

**Rendering rules (enforced before any send call)**

1. Missing `outreach_hook` on podcast/mentorship: exclude the person from that send, do not
   render a broken sentence.
2. Missing `first_name`: drop the leading `{{first_name}}, ` clause, capitalise the next word,
   never substitute filler text.
3. Missing `company_name` or `sender_first_name`: exclude the person, same as rule 1, since every
   sales/content message body depends on `company_name` being present.
4. Post-render hard gate: reject any string matching `\{\{|\}\}` before it reaches Unipile.

**Variation rule**

- Podcast and mentorship lanes: already non-identical via `outreach_hook`; no further change
  needed.
- Sales and content lanes: 2 to 3 pre-approved, meaning-preserving opener/closer variants per
  message slot, assigned deterministically per lead (hash of lead id modulo variant count).
- Timing variation (the randomised delay in section 5) layers on top of text variation; it does
  not replace it.

**Stop rules**

- Any `message.new` webhook with `is_sender: false` on a campaign chat: cancel all remaining
  scheduled steps for that enrollment, mark `replied`.
- Any `message.new` webhook with `is_sender: true` whose `message_id` is not in our own
  sent-message ledger: treat as a manual message from the seat's human, cancel all remaining
  scheduled steps the same as a reply.

**Timing**

- Message 1: randomised 10 to 90 minute delay after accept detection, minimum; consider widening
  to 1 to 4 hours if reply-quality data later supports it. Binds hardest on the 4 `note`
  campaigns; the 4 `no-note` campaigns already inherit a comparable effect from Unipile's own
  up-to-8-hour polling lag.
- All writes (invite, message 1/2/3): gated to the intersection of the seat's own quiet hours and
  the lead's local 9am-6pm Mon-Fri window, derived from the lead's known US state. Queue to the
  next day the intersection exists.
- Message 2 and message 3: 3 and 7 **business days** after the prior step, not calendar days.

---

## 7. Test list

1. **Note-length gate.** Render a note for a lead with a long `outreach_hook`; confirm our own
   code truncates or rejects before 300/200 chars, rather than letting Unipile's `400 /
   errors/too_many_characters` be the first signal.
2. **Blank-brace gate.** Force a missing `outreach_hook` through the podcast/mentorship rendering
   path; confirm the person is excluded from the send queue, not sent with an empty clause or a
   literal `{{outreach_hook}}`.
3. **First-name fallback.** Force a missing `first_name` through the sales/content rendering
   path; confirm the sentence starts cleanly at the next word, capitalised, with no filler word.
4. **LinkedIn-specific chat start.** Confirm `startChatFromInbox` (not the generic `startChat`)
   is the call actually used for message 1, against a real Classic inbox id.
5. **Manual-message detection.** From the throwaway account used in `../unipile-reliability-2026-09-17.md`'s
   own test plan, manually type a message into a campaign chat from the LinkedIn app itself (not
   our API). Confirm the resulting `message.new` webhook has `is_sender: true` and a `message_id`
   absent from our sent-message ledger, and that our stop-rule logic correctly classifies it as
   manual and halts the sequence.
6. **Stop-rule race.** Schedule message 2, then have the test recipient reply between message 1
   and message 2's scheduled send time; confirm message 2 never fires.
7. **Non-connection send.** Attempt `sendMessage`/`startChat` against a provider id that is not a
   1st-degree relation and has no InMail set; capture the actual HTTP status and error `type`
   returned, since fact #19 found no documented one. This closes an open question below.
8. **Timezone intersection.** Pick a lead in a US state 3 hours off the seat's own timezone;
   confirm the pacer only writes inside the computed overlap window, and correctly queues to the
   next day when the current day's overlap has already closed.
9. **Business-day follow-up math.** Send message 1 on a Thursday; confirm message 2 lands on the
   Tuesday 3 business days later (skipping the weekend), not the calendar-day Sunday.
10. **Variant assignment stability.** Re-render the same lead's message 1 twice (e.g. on a retry
    after a transient failure); confirm the same opener/closer variant is chosen both times.

---

## 8. Open questions

1. **Are both seats (Luka, Mahan) confirmed on a paid LinkedIn plan?** The 4 `note` campaigns
   depend on it; a free account's 5-notes-per-month ceiling breaks them almost immediately. Not
   established anywhere in the files read for this research.
2. **What error type actually fires when messaging a non-connection without InMail?** Not found
   in Unipile's documentation (fact #19); needs the smoke test in section 7, item 7, before we
   can build error-handling logic around it.
3. **Is the out-of-network `user_email` requirement ever going to matter to us?** Currently no,
   since every send follows an accepted invite, but the field's total disappearance on v2 with no
   replacement is worth a one-line confirmation from Unipile support if we ever add an
   InMail-based lane later.
4. **What is LinkedIn's actual 1st-degree DM character ceiling, from a primary LinkedIn source?**
   Every number found (8,000 characters) is third-party and none of the fetched pages linked a
   live, checkable LinkedIn Help page. Not currently a binding constraint since our longest
   message is under 300 words, but worth a five-minute primary-source check if message bodies
   ever grow.
5. **How many opener/closer variants is enough, and does variant count need to grow as volume
   grows?** The 2 to 3 recommended in section 3 is a starting point, not a researched optimum;
   no source found ties a specific variant count to a specific fingerprint-detection outcome.
