# LinkedIn sequences — 2026-09-16

**History only.** Never approved; superseded on 2026-10-08 by `linkedin-copy-2026-10.md` (12 sections, approved by Luka), which is `copy_doc.LINKEDIN_COPY_DOC`. No code reads this file.

Eight LinkedIn sequences, one per campaign, per the 2026-09-16 18:16 decision (`context/process/decisions.md`) to go live today. Voice per `human-copy` and `outreach-hooks` skills; body copy adapted from the live email campaigns in `context/strategy/campaign-copy-review-2026-09-15.md` (podcast, mentorship, sales/Ops/L4/Owner owner-reporting, content/Ops/L2/Manager sections). Each of the 8 campaigns has its own copy end to end — no shared bodies, including between the no-note/note pair within a lane.

**Shape.** Connection request (blank for `no-note`; a note under 280 characters for `note`) then message 1 on accept, message 2 three days later, message 3 seven days later. Message 1 stays under 60 words with no links and one ask; follow-ups stay under 40 words. Podcast and mentorship open message 1 with `{{first_name}}, {{outreach_hook}}` exactly like the email copy; sales and content use a plain opener. Every message signs off `{{sender_first_name}}` so each seat (Luka, Mahan) signs as itself; the connection note carries no sign-off, since a signed one-liner note reads templated on LinkedIn.

**Variables used, no others:** `{{first_name}}`, `{{company_name}}`, `{{outreach_hook}}`, `{{sender_first_name}}`.

**Approval.** Each section below carries an `Approve: yes / changes` line in the companion Google Doc — this file is the source of record, the Doc is the review surface.

---

## li/podcast/L4/Owner/no-note

**Variant:** L4 Owner, podcast, no-note
**Ask:** Short call to get to know each other, angled at a podcast invite.

**Request**
```
(blank — no note, plain connection request)
```
- chars: 0 | words: 0
- variables: none

**Message 1**
```
{{first_name}}, {{outreach_hook}} It's a new show about AI in property management, real operators only, no vendor fluff. Would you be up for a short call, just to get to know each other?

- {{sender_first_name}}
```
- chars: 211 | words: 34
- variables: first_name, outreach_hook, sender_first_name

**Message 2**
```
Figured I'd add context in case the first note was thin. It's a 25 minute chat on how you built what you run and what's actually useful about AI versus hype. Still open to a quick call?

- {{sender_first_name}}
```
- chars: 210 | words: 39
- variables: sender_first_name

**Message 3**
```
Last one from me here. If the timing's off, all good. Know anyone who'd make a great guest for a show like this?

- {{sender_first_name}}
```
- chars: 137 | words: 25
- variables: sender_first_name

---

## li/podcast/L4/Owner/note

**Variant:** L4 Owner, podcast, note
**Ask:** Short call to get to know each other, angled at a podcast invite.

**Request**
```
{{first_name}}, working on a podcast about AI in property management, told by the operators actually running it. Would love to connect.
```
- chars: 135 | words: 21
- variables: first_name

**Message 1**
```
{{first_name}}, {{outreach_hook}} I make content for property managers curious about AI, and the podcast is where operators say what they actually think. Would you be up for a short call just to get to know each other?

- {{sender_first_name}}
```
- chars: 243 | words: 39
- variables: first_name, outreach_hook, sender_first_name

**Message 2**
```
More on me, I've spent the last year running a small property management company for our family's units. That's where the passion for this came from. Still up for that quick call?

- {{sender_first_name}}
```
- chars: 204 | words: 34
- variables: sender_first_name

**Message 3**
```
I'll stop here, three notes is enough from a stranger. If podcasts aren't your thing, who would you point me to as a great guest instead?

- {{sender_first_name}}
```
- chars: 162 | words: 28
- variables: sender_first_name

---

## li/mentorship/L4/Owner/no-note

**Variant:** L4 Owner, mentorship, no-note
**Ask:** Short call to get to know each other, angled at advice/mentorship.

**Request**
```
(blank — no note, plain connection request)
```
- chars: 0 | words: 0
- variables: none

**Message 1**
```
{{first_name}}, {{outreach_hook}} I'm building AI for property management and want operators like you shaping it, not vendors. Not selling anything, just want the advice. Up for a short call to get to know each other?

- {{sender_first_name}}
```
- chars: 242 | words: 37
- variables: first_name, outreach_hook, sender_first_name

**Message 2**
```
Just to be clear, nothing to sell here. It's me sharing what I'm building and you telling me where AI actually helps your people. Any chance you have time this week?

- {{sender_first_name}}
```
- chars: 190 | words: 33
- variables: sender_first_name

**Message 3**
```
Last note from me. If mentoring isn't your thing right now, no worries at all. Know an operator with strong opinions on AI I should be talking to instead?

- {{sender_first_name}}
```
- chars: 179 | words: 31
- variables: sender_first_name

---

## li/mentorship/L4/Owner/note

**Variant:** L4 Owner, mentorship, note
**Ask:** Short call to get to know each other, angled at advice/mentorship.

**Request**
```
{{first_name}}, building AI for property management and want it shaped by operators, not vendors. Would love to connect and hear your take sometime.
```
- chars: 148 | words: 23
- variables: first_name

**Message 1**
```
{{first_name}}, {{outreach_hook}} Every AI company here is selling something that replaces the people. I think it works better with people in the loop, and want your take on how to build it that way. Got 20 minutes sometime?

- {{sender_first_name}}
```
- chars: 249 | words: 40
- variables: first_name, outreach_hook, sender_first_name

**Message 2**
```
This is my second company, first was VC backed, ran it three years. Now building AI for property management and know I could get parts of it wrong. Still open to that 20 minutes?

- {{sender_first_name}}
```
- chars: 203 | words: 36
- variables: sender_first_name

**Message 3**
```
I'll stop here, three notes is plenty from a stranger. If there's someone else with sharp opinions on AI here, a name would mean a lot.

- {{sender_first_name}}
```
- chars: 160 | words: 28
- variables: sender_first_name

---

## li/sales/L3/Ops/no-note

**Variant:** L3 Ops, sales-general, no-note
**Ask:** 15 minute look at the AI system across leasing, ops and maintenance.

**Request**
```
(blank — no note, plain connection request)
```
- chars: 0 | words: 0
- variables: none

**Message 1**
```
{{first_name}}, we build AI systems that take on the repetitive parts of leasing, owner reporting and maintenance coordination so operators spend less time on paperwork. Worth a 15 minute look at how it fits {{company_name}}?

- {{sender_first_name}}
```
- chars: 250 | words: 37
- variables: company_name, first_name, sender_first_name

**Message 2**
```
Following up in case this got buried. Happy to keep it to 15 minutes, just showing what the AI actually handles day to day. Worth a look?

- {{sender_first_name}}
```
- chars: 162 | words: 29
- variables: sender_first_name

**Message 3**
```
Last note here. If now's not the time, no worries. If someone else at {{company_name}} owns this, point me their way.

- {{sender_first_name}}
```
- chars: 142 | words: 23
- variables: company_name, sender_first_name

---

## li/sales/L3/Ops/note

**Variant:** L3 Ops, sales-general, note
**Ask:** 15 minute look at the AI system across leasing, ops and maintenance.

**Request**
```
{{first_name}}, we build AI for the ops side of property management, leasing, reporting and maintenance. Would love to connect.
```
- chars: 127 | words: 19
- variables: first_name

**Message 1**
```
{{first_name}}, most property management teams still handle leasing, owner reporting and maintenance coordination by hand. We build the AI that takes that on. Worth 15 minutes to see how it'd work at {{company_name}}?

- {{sender_first_name}}
```
- chars: 242 | words: 35
- variables: company_name, first_name, sender_first_name

**Message 2**
```
Circling back on this one. Keeping it to 15 minutes, just walking through what the AI handles day to day for teams like {{company_name}}. Still worth a look?

- {{sender_first_name}}
```
- chars: 182 | words: 30
- variables: company_name, sender_first_name

**Message 3**
```
Last one from me. If the timing's off, no worries at all. Point me to whoever owns this at {{company_name}} and I'll take it from there.

- {{sender_first_name}}
```
- chars: 161 | words: 28
- variables: company_name, sender_first_name

---

## li/content/L2/Manager/no-note

**Variant:** L2 Manager, content, no-note
**Ask:** A question about where the day actually goes.

**Request**
```
(blank — no note, plain connection request)
```
- chars: 0 | words: 0
- variables: none

**Message 1**
```
{{first_name}}, I'm writing about where property management teams lose the most hours in a day, leasing, owner approvals, maintenance triage. Rather hear it from someone running the day at {{company_name}} than guess. What eats the most of your time?

- {{sender_first_name}}
```
- chars: 275 | words: 41
- variables: company_name, first_name, sender_first_name

**Message 2**
```
No worries if email's more your speed for this. Still curious though, is it leasing, approvals or maintenance eating most of your day?

- {{sender_first_name}}
```
- chars: 159 | words: 25
- variables: sender_first_name

**Message 3**
```
Last one from me on this. If someone else on your team is closer to the ground, point me their way. Otherwise, what's the first fire you put out most mornings?

- {{sender_first_name}}
```
- chars: 184 | words: 33
- variables: sender_first_name

---

## li/content/L2/Manager/note

**Variant:** L2 Manager, content, note
**Ask:** A question about where the day actually goes.

**Request**
```
{{first_name}}, writing about where property management teams actually lose the most hours in a day. Would love to connect.
```
- chars: 123 | words: 19
- variables: first_name

**Message 1**
```
{{first_name}}, curious if I'm getting this wrong. I've been telling people maintenance coordination eats the most time in property management. Someone running the day at {{company_name}} would know better, what's actually eating yours?

- {{sender_first_name}}
```
- chars: 261 | words: 35
- variables: company_name, first_name, sender_first_name

**Message 2**
```
Still curious on this one if you have a second. Is it maintenance, leasing or owner approvals that takes the biggest bite out of your day?

- {{sender_first_name}}
```
- chars: 163 | words: 28
- variables: sender_first_name

**Message 3**
```
Last note from me here. If someone else on the {{company_name}} team would have a sharper answer, point me their way.

- {{sender_first_name}}
```
- chars: 142 | words: 23
- variables: company_name, sender_first_name

---
