# LinkedIn copy · Oct 2026 · APPROVED

Shorter LinkedIn rewrite of the approved October email copy (`campaign-copy-2026-10.md`). Luka approved all 12 sections on 2026-10-08 ("other than that its live"), and the 13th, `li/sales/L4/filip/no-note`, on 2026-10-19. This is `copy_doc.LINKEDIN_COPY_DOC`; `linkedin-sequences-2026-09-16.md` is kept as history only.
Every lane: message 1 after they accept, one follow-up 3 days later, no sign-off. `{{outreach_hook}}` is the one personalized line; word counts below exclude it and `{{first_name}}`.
The 50/50 note test: each lane and sender has a `/no-note` section (blank connection request) and a `/note` section (a short note). The two differ only in the request. Each section is its own Campaigns-tab row and its own engine campaign, with the same Share %, so the planner splits people evenly and each person gets exactly one request (`tools/planner/docs/channel-split.md`, "The 50/50 note test").
Each `## ` heading is the join key: the Campaigns-tab row name, the engine campaign name and this heading are the same string.
All three lanes are hook lanes (`render_linkedin.HOOK_LANES`): a person with no approved `outreach_hook` never enrolls. Check with `python3 -m tools.ingest.copy_doc --linkedin --validate`.

---

## li/podcast/L4/luka/no-note

**Lane:** podcast · **Sender:** Luka (Luka's main LinkedIn) · **Targets:** L4 C-suite, L3 Head of leasing / Head of operations

**Ask:** A short intro call, angled at being a guest on Luka's podcast.

**Approved:** yes
**Approved by:** Luka, 2026-10-08

**Request**
```
(blank, no note, plain connection request)
```
- chars: 0 | words: 0
- variables: none

**Message 1**
```
{{first_name}}, {{outreach_hook}}

It's a new show where operators talk about what they've kept human as AI comes into the business. You'd be one of the first guests, and it's 25 minutes on zoom.

We can do a short intro call first. Open to it?
```
- chars: 244 | words: 42 (fixed copy; the hook adds 30 to 45 words)
- variables: first_name, outreach_hook

**Message 2 (+3 days)**
```
{{first_name}}, a bit on me. Five years in AI, and this past year running a small property management company for my family's units.

Would a quick intro call work, or is there someone else you'd point me to?
```
- chars: 208 | words: 37
- variables: first_name

---

## li/podcast/L4/luka/note

**Lane:** podcast · **Sender:** Luka (Luka's main LinkedIn) · **Targets:** L4 C-suite, L3 Head of leasing / Head of operations

**Ask:** A short intro call, angled at being a guest on Luka's podcast.

**Approved:** yes
**Approved by:** Luka, 2026-10-08

**Request**
```
{{first_name}}, I'm starting a podcast where property management operators talk about what they've kept human as AI comes in. Figured I'd connect first.
```
- chars: 152 | words: 23
- variables: first_name

**Message 1**
```
{{first_name}}, {{outreach_hook}}

It's a new show where operators talk about what they've kept human as AI comes into the business. You'd be one of the first guests, and it's 25 minutes on zoom.

We can do a short intro call first. Open to it?
```
- chars: 244 | words: 42 (fixed copy; the hook adds 30 to 45 words)
- variables: first_name, outreach_hook

**Message 2 (+3 days)**
```
{{first_name}}, a bit on me. Five years in AI, and this past year running a small property management company for my family's units.

Would a quick intro call work, or is there someone else you'd point me to?
```
- chars: 208 | words: 37
- variables: first_name

---

## li/podcast/L4/mahan/no-note

**Lane:** podcast · **Sender:** Mahan (Mahan's main LinkedIn) · **Targets:** L4 C-suite, L3 Head of leasing / Head of operations

**Ask:** A short intro call, angled at being a guest on the podcast Luka hosts. Hooks on this seat say "our podcast", never "my podcast".

**Approved:** yes
**Approved by:** Luka, 2026-10-08

**Request**
```
(blank, no note, plain connection request)
```
- chars: 0 | words: 0
- variables: none

**Message 1**
```
{{first_name}}, {{outreach_hook}}

It's a new show my cofounder Luka hosts, where operators talk about what they've kept human as AI comes into the business. You'd be one of the first guests, and it's 25 minutes on zoom.

We can do a short intro call first. Open to it?
```
- chars: 269 | words: 46 (fixed copy; the hook adds 30 to 45 words)
- variables: first_name, outreach_hook

**Message 2 (+3 days)**
```
{{first_name}}, last note from me. Luka would ask you what you'd never hand to AI, and what you'd do differently if you started today.

Would a quick intro call work, or is there someone else you'd point me to?
```
- chars: 210 | words: 38
- variables: first_name

---

## li/podcast/L4/mahan/note

**Lane:** podcast · **Sender:** Mahan (Mahan's main LinkedIn) · **Targets:** L4 C-suite, L3 Head of leasing / Head of operations

**Ask:** A short intro call, angled at being a guest on the podcast Luka hosts. Hooks on this seat say "our podcast", never "my podcast".

**Approved:** yes
**Approved by:** Luka, 2026-10-08

**Request**
```
{{first_name}}, my cofounder Luka is starting a podcast where property management operators talk about what they've kept human as AI comes in. Thought I'd connect.
```
- chars: 163 | words: 25
- variables: first_name

**Message 1**
```
{{first_name}}, {{outreach_hook}}

It's a new show my cofounder Luka hosts, where operators talk about what they've kept human as AI comes into the business. You'd be one of the first guests, and it's 25 minutes on zoom.

We can do a short intro call first. Open to it?
```
- chars: 269 | words: 46 (fixed copy; the hook adds 30 to 45 words)
- variables: first_name, outreach_hook

**Message 2 (+3 days)**
```
{{first_name}}, last note from me. Luka would ask you what you'd never hand to AI, and what you'd do differently if you started today.

Would a quick intro call work, or is there someone else you'd point me to?
```
- chars: 210 | words: 38
- variables: first_name

---

## li/mentorship/L4/luka/no-note

**Lane:** mentorship · **Sender:** Luka (Luka's main LinkedIn) · **Targets:** L4 C-suite, L3 Head of leasing / Head of operations

**Ask:** 20 minutes of advice. Never a podcast invite in this lane.

**Approved:** yes
**Approved by:** Luka, 2026-10-08

**Request**
```
(blank, no note, plain connection request)
```
- chars: 0 | words: 0
- variables: none

**Message 1**
```
{{first_name}}, {{outreach_hook}}

Every AI company in property management is selling AI that will get rid of the human. I believe AI works best with humans in the loop, and I'm stuck on where a renter or an owner should always get a person.

Would you give me 20 minutes to pick your brain?
```
- chars: 291 | words: 51 (fixed copy; the hook adds 30 to 45 words)
- variables: first_name, outreach_hook

**Message 2 (+3 days)**
```
{{first_name}}, I'd ask how you think about AI and your people, and you'd tell me where I'm wrong.

Would you give me 20 minutes, or just tell me in one line what you'd never let AI handle at your company?
```
- chars: 205 | words: 39
- variables: first_name

---

## li/mentorship/L4/luka/note

**Lane:** mentorship · **Sender:** Luka (Luka's main LinkedIn) · **Targets:** L4 C-suite, L3 Head of leasing / Head of operations

**Ask:** 20 minutes of advice. Never a podcast invite in this lane.

**Approved:** yes
**Approved by:** Luka, 2026-10-08

**Request**
```
{{first_name}}, I'm building AI for property management and looking for operators who'll tell me where I'm getting it wrong. Figured I'd connect first.
```
- chars: 151 | words: 23
- variables: first_name

**Message 1**
```
{{first_name}}, {{outreach_hook}}

Every AI company in property management is selling AI that will get rid of the human. I believe AI works best with humans in the loop, and I'm stuck on where a renter or an owner should always get a person.

Would you give me 20 minutes to pick your brain?
```
- chars: 291 | words: 51 (fixed copy; the hook adds 30 to 45 words)
- variables: first_name, outreach_hook

**Message 2 (+3 days)**
```
{{first_name}}, I'd ask how you think about AI and your people, and you'd tell me where I'm wrong.

Would you give me 20 minutes, or just tell me in one line what you'd never let AI handle at your company?
```
- chars: 205 | words: 39
- variables: first_name

---

## li/mentorship/L4/mahan/no-note

**Lane:** mentorship · **Sender:** Mahan (Mahan's main LinkedIn) · **Targets:** L4 C-suite, L3 Head of leasing / Head of operations

**Ask:** 20 minutes of advice. Never a podcast invite in this lane.

**Approved:** yes
**Approved by:** Luka, 2026-10-08

**Request**
```
(blank, no note, plain connection request)
```
- chars: 0 | words: 0
- variables: none

**Message 1**
```
{{first_name}}, {{outreach_hook}}

Every AI company in property management is selling AI that will get rid of the human. My cofounder Luka and I believe AI works best with humans in the loop, and I'm stuck on where a renter or an owner should always get a person.

Would you give me 20 minutes to pick your brain?
```
- chars: 313 | words: 55 (fixed copy; the hook adds 30 to 45 words)
- variables: first_name, outreach_hook

**Message 2 (+3 days)**
```
{{first_name}}, I'd ask how you think about AI and your people, and you'd tell me where we're wrong.

Would you give me 20 minutes, or just tell me in one line what you'd never let AI handle at your company?
```
- chars: 207 | words: 39
- variables: first_name

---

## li/mentorship/L4/mahan/note

**Lane:** mentorship · **Sender:** Mahan (Mahan's main LinkedIn) · **Targets:** L4 C-suite, L3 Head of leasing / Head of operations

**Ask:** 20 minutes of advice. Never a podcast invite in this lane.

**Approved:** yes
**Approved by:** Luka, 2026-10-08

**Request**
```
{{first_name}}, I'm building AI for leasing teams and looking for operators who'll tell me where we're getting it wrong. Thought I'd connect.
```
- chars: 141 | words: 22
- variables: first_name

**Message 1**
```
{{first_name}}, {{outreach_hook}}

Every AI company in property management is selling AI that will get rid of the human. My cofounder Luka and I believe AI works best with humans in the loop, and I'm stuck on where a renter or an owner should always get a person.

Would you give me 20 minutes to pick your brain?
```
- chars: 313 | words: 55 (fixed copy; the hook adds 30 to 45 words)
- variables: first_name, outreach_hook

**Message 2 (+3 days)**
```
{{first_name}}, I'd ask how you think about AI and your people, and you'd tell me where we're wrong.

Would you give me 20 minutes, or just tell me in one line what you'd never let AI handle at your company?
```
- chars: 207 | words: 39
- variables: first_name

---

## li/sales/L4/luka/no-note

**Lane:** sales · **Sender:** Luka (Luka's main LinkedIn) · **Targets:** L4 C-suite, L3 Head of leasing / Head of operations

**Ask:** A short video of it booking a tour, then a free 30-day start on two or three listings.

**Approved:** yes
**Approved by:** Luka, 2026-10-08

**Request**
```
(blank, no note, plain connection request)
```
- chars: 0 | words: 0
- variables: none

**Message 1**
```
{{first_name}},

{{outreach_hook}}

Carroll, the Atlanta apartment operator, booked 40% of its tours with an ai assistant that answered every call.

For 30 days, free, we'll set up one like it that answers every call and books the tour on your calendar. Anything it can't answer goes to your team.

Want me to send a short video of it booking a tour?
```
- chars: 343 | words: 59 (fixed copy; the hook adds 30 to 45 words)
- variables: first_name, outreach_hook

**Message 2 (+3 days)**
```
{{first_name}}, one more thing. It's live 48 hours after you say yes. You swap the phone number on up to 10 listings and share your tour calendar, and we handle the rest.

Want to start with two or three listings?
```
- chars: 213 | words: 39
- variables: first_name

---

## li/sales/L4/luka/note

**Lane:** sales · **Sender:** Luka (Luka's main LinkedIn) · **Targets:** L4 C-suite, L3 Head of leasing / Head of operations

**Ask:** A short video of it booking a tour, then a free 30-day start on two or three listings.

**Approved:** yes
**Approved by:** Luka, 2026-10-08

**Request**
```
{{first_name}}, I work with property management teams on the leasing calls that come in after hours. Figured I'd connect first.
```
- chars: 127 | words: 20
- variables: first_name

**Message 1**
```
{{first_name}},

{{outreach_hook}}

Carroll, the Atlanta apartment operator, booked 40% of its tours with an ai assistant that answered every call.

For 30 days, free, we'll set up one like it that answers every call and books the tour on your calendar. Anything it can't answer goes to your team.

Want me to send a short video of it booking a tour?
```
- chars: 343 | words: 59 (fixed copy; the hook adds 30 to 45 words)
- variables: first_name, outreach_hook

**Message 2 (+3 days)**
```
{{first_name}}, one more thing. It's live 48 hours after you say yes. You swap the phone number on up to 10 listings and share your tour calendar, and we handle the rest.

Want to start with two or three listings?
```
- chars: 213 | words: 39
- variables: first_name

---

## li/sales/L4/mahan/no-note

**Lane:** sales · **Sender:** Mahan (Mahan's main LinkedIn) · **Targets:** L4 C-suite, L3 Head of leasing / Head of operations

**Ask:** A short video of it booking a tour, then a free 30-day start on two or three listings.

**Approved:** yes
**Approved by:** Luka, 2026-10-08

**Request**
```
(blank, no note, plain connection request)
```
- chars: 0 | words: 0
- variables: none

**Message 1**
```
{{first_name}},

{{outreach_hook}}

Carroll, the Atlanta apartment operator, booked 40% of its tours with an ai assistant that answered every call.

For 30 days, free, we'll set up one like it that answers every call and books the tour on your calendar. Anything it can't answer goes to your team.

Want me to send a short video of it booking a tour?
```
- chars: 343 | words: 59 (fixed copy; the hook adds 30 to 45 words)
- variables: first_name, outreach_hook

**Message 2 (+3 days)**
```
{{first_name}}, one more thing. It's live 48 hours after you say yes. You swap the phone number on up to 10 listings and share your tour calendar, and we handle the rest.

Want to start with two or three listings?
```
- chars: 213 | words: 39
- variables: first_name

---

## li/sales/L4/mahan/note

**Lane:** sales · **Sender:** Mahan (Mahan's main LinkedIn) · **Targets:** L4 C-suite, L3 Head of leasing / Head of operations

**Ask:** A short video of it booking a tour, then a free 30-day start on two or three listings.

**Approved:** yes
**Approved by:** Luka, 2026-10-08

**Request**
```
{{first_name}}, my cofounder Luka and I work with property management teams on the leasing calls that come in after hours. Thought I'd connect.
```
- chars: 143 | words: 23
- variables: first_name

**Message 1**
```
{{first_name}},

{{outreach_hook}}

Carroll, the Atlanta apartment operator, booked 40% of its tours with an ai assistant that answered every call.

For 30 days, free, we'll set up one like it that answers every call and books the tour on your calendar. Anything it can't answer goes to your team.

Want me to send a short video of it booking a tour?
```
- chars: 343 | words: 59 (fixed copy; the hook adds 30 to 45 words)
- variables: first_name, outreach_hook

**Message 2 (+3 days)**
```
{{first_name}}, one more thing. It's live 48 hours after you say yes. You swap the phone number on up to 10 listings and share your tour calendar, and we handle the rest.

Want to start with two or three listings?
```
- chars: 213 | words: 39
- variables: first_name

---

## li/sales/L4/filip/no-note

**Lane:** sales · **Sender:** Filip (filip-main, free LinkedIn, so no note) · **Targets:** L4 C-suite, L3 Head of leasing / Head of operations

**Ask:** A short video of it booking a tour, then a free 30-day start on two or three listings.

**Approved:** yes
**Approved by:** Luka, 2026-10-19

**Request**
```
(blank, no note, plain connection request)
```
- chars: 0 | words: 0
- variables: none

**Message 1**
```
{{first_name}},

{{outreach_hook}}

When a renter calls about one of your listings at night and nobody picks up, they move on to the next one, and your unit sits a little longer.

Carroll, the Atlanta apartment operator, booked 40% of its tours with an ai assistant that answered every call.

For 30 days, free, we'll set up one like it that answers every call and books the tour on your calendar. Anything it can't answer goes to your team.

Want me to send a short video of it booking a tour?
```
- chars: 488 | words: 88 (fixed copy; the hook adds 30 to 45 words)
- variables: first_name, outreach_hook

**Message 2 (+3 days)**
```
{{first_name}}, one more thing on the free 30 days. It takes about an hour on your side.

At Nairon we start leasing teams by:
- going live 48 hours after you say yes
- answering every call on up to 10 listings, once you swap the number and share your tour calendar
- sending anything it can't answer to your team, and you see every conversation

Want to start with two or three listings?
```
- chars: 388 | words: 71
- variables: first_name

---
