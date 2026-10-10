# Content lane campaign copy, three step draft

> **Status 2026-09-15:** the Campaign 1 (L2) copy below is loaded into the three live-flagged content campaigns (`content/Ops|Leasing|Maintenance/L2/…/content`), three subject-line variants on step 1, delays [3, 5, 0]. Campaign 2 (L3/L4) is unused: L3/L4 route to podcast and mentorship. Edit in Instantly or here and re-push before tonight's go.

Status: DRAFT, awaiting Luka's approval
Date: 2026-09-14
Authority: `context/process/decisions.md` (WP0, "Authority for the swarm"),
"Content lane copy: written by the swarm with the human-copy skill into a
campaign doc; Luka approves the doc before the campaign goes live."

**This draft proposes a successor to the two step A/B copy in
`context/strategy/content-campaigns-2026-09.md` (2026-09-03, currently under
review).** If Luka approves this draft, it replaces that doc's sequence and
bodies for both content lane campaigns. Nothing in this file creates or
configures an Instantly campaign, that step waits for a separate go.

Voice: `human-copy` skill. Catch all lane, no researched per lead hook,
personalization is `{{firstName}}` and `{{companyName}}` only, spelled
exactly as the 09-03 doc spells them. CTA is a one line reply, not a call.

---

## Campaign 1: `PM/2026-09/content-advice-l2`

Audience: Manager and IC segments, including plain Property Managers.
Pitch level: their people and their day. No savings or ROI language.

**Subject:** `am i getting this wrong?`

### Body A

> {{firstName}}, I'm writing a piece on where property management teams lose
> the most hours, somewhere between owner approvals and maintenance triage
> most days. For context, i make content for property managers curious about
> AI, so I'd rather print what the people running the day actually deal with
> than what a vendor deck says.
>
> What eats the most of your day?
>
> - Luka

### Body B

> {{firstName}}, quick question from someone who's been wrong before. I've
> been telling people the biggest time sink in property management is
> maintenance coordination. For context, i make content for property
> managers curious about AI, and I'd rather print what operators say than
> what vendors claim.
>
> Someone running the day at {{companyName}} would know better than me,
> what's actually eating your time?
>
> - Luka

### Body C

> {{firstName}}, I'm asking people who actually run property management
> teams a plain question. For context, i make content for property managers
> curious about AI, so I'd rather hear it straight from you than guess.
>
> What's the first fire you put out most mornings, before you've even had
> coffee?
>
> - Luka

### Step 2 (delay: 3 days after step 1)

> {{firstName}}, I'll keep this short. If the property side of your day
> isn't something you want to get into over email, no worries at all.
>
> If it is, who on your team would have the sharpest answer, you or someone
> closer to the ground?
>
> - Luka

### Step 3 (delay: 5 days after step 2)

> {{firstName}}, last note from me on this one. If you'd rather I ask
> someone else on the {{companyName}} team, just point me their way and
> I'll take it from there.
>
> Who should I talk to?
>
> - Luka

---

## Campaign 2: `PM/2026-09/content-advice-l34`

Audience: VP/Director, C suite and Owner/Founder segments not tracked into
the podcast or mentorship lane. Pitch level: margin and process.

**Subject:** `one thing i keep getting wrong`

### Body A

> {{firstName}}, I'm putting together a piece on where PM companies actually
> lose margin. Every vendor deck says one thing, every operator says
> another. For context, i make content for property managers curious about
> AI, so I'd rather hear the real answer from someone running {{companyName}}.
>
> What's the one process your team still does by hand that shouldn't be?
>
> - Luka

### Body B

> {{firstName}}, here's a question I'd normally have to buy you a coffee to
> ask. For context, i make content for property managers curious about AI,
> and i collect real answers from PM leaders around the country to share
> back the patterns.
>
> What's the one thing in your operation you suspect AI could take off your
> team's plate, but nobody's shown you how yet?
>
> - Luka

### Body C

> {{firstName}}, I keep hearing that PM margins get eaten by the same
> handful of manual steps, but nobody agrees on which ones. For context, i
> make content for property managers curious about AI, and {{companyName}}'s
> side of that story is one I haven't heard yet.
>
> Which manual process costs your business the most, in your view?
>
> - Luka

### Step 2 (delay: 3 days after step 1)

> {{firstName}}, keeping this one short. If margin and process isn't a
> conversation you have time for by email, that's fair, just say so.
>
> If it is, who at {{companyName}} sees the real number on where the hours
> go, you or someone on your team?
>
> - Luka

### Step 3 (delay: 5 days after step 2)

> {{firstName}}, last one from me. If someone else at {{companyName}} is
> closer to this than you are, point me their way and I'll ask them
> instead.
>
> Who's the right person?
>
> - Luka

---

## Step delays

Both campaigns: `[3, 5, 0]` across the three steps.

Instantly's `delay` field is the number of days to wait AFTER the step it is
set on, not before it, per the `Instantly step-delay semantics` note in
`tools/ingest/docs/instantly-legacy.md`. That reversed reading is the exact defect that
double sent both September campaigns, so `[3, 5, 0]` reads as: send step 1,
wait 3 days, send step 2, wait 5 days, send step 3, done (the last delay on
a sequence must be 0).

---

## The frame fix (05-personalize.md, open issue 1)

The one human reply the podcast lane got did not ask about the show, it
asked what the business actually is. Every body A, B and C above carries
exactly one plain line answering that before it's asked: "i make content
for property managers curious about AI." Nothing more salesy sits next to
it, no product pitch, no "we build AI for property management companies."

This is a deliberate carryover from the 09-03 doc's identity line, kept and
applied consistently across all three step 1 variants in both campaigns
because of the podcast reply signal. Flagging it here so Luka can overrule
it (drop it, shorten it, or move it) if he reads it differently for the
content lane specifically.

---

## Open for Luka

- **Two steps or three.** The approved 09-03 doc runs a two step sequence
  (one body plus one follow-up). This draft is three step (bodies A/B/C
  plus step 2 and step 3) per the WP7 scope. Confirm which sequence
  actually goes live, this draft does not resolve that on its own.
- **Is the identity line enough, or should the body name the company.**
  Right now the identity line stays generic ("i make content for property
  managers curious about AI") and never names Nairon. Say if that's still
  too vague for the frame fix to land, or if it's the right amount.
- **Daily caps, confirming the carryover.** 200/day for
  `PM/2026-09/content-advice-l2`, 100/day for `PM/2026-09/content-advice-l34`,
  both taken from the 09-03 doc unchanged. Confirm these still hold for the
  three step version, a longer sequence means more mailbox volume per lead
  over time even at the same cap.

---

## Assembled examples

### L2 example: Maria Chen, GreenTree Residential, body A

> **Subject:** am i getting this wrong?
>
> Maria, I'm writing a piece on where property management teams lose the
> most hours, somewhere between owner approvals and maintenance triage most
> days. For context, i make content for property managers curious about AI,
> so I'd rather print what the people running the day actually deal with
> than what a vendor deck says.
>
> What eats the most of your day?
>
> - Luka

### L3/L4 example: Derek Osei, Falcon Ridge Management, body A

> **Subject:** one thing i keep getting wrong
>
> Derek, I'm putting together a piece on where PM companies actually lose
> margin. Every vendor deck says one thing, every operator says another. For
> context, i make content for property managers curious about AI, so I'd
> rather hear the real answer from someone running Falcon Ridge Management.
>
> What's the one process your team still does by hand that shouldn't be?
>
> - Luka
