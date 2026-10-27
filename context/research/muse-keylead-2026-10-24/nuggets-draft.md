# Tim's Muse playbook: what carries over to Nairon

**Next action:** pick 2 of the experiments below for the next L4/L3 batch. The best pair is #1 (tiny ask) with #3 (say who we are), because both are copy-only changes. Then add #4 (proof in step 2).

I rechecked the base numbers myself from All_Contacts.csv:
- 14,461 delivered rows, which is 10,921 unique people.
- 733 reply rows, which is 605 unique people. Of these replies, 554 are on rows marked delivered.
- 364 unique people replied positively.
- 12 paid. That is 0.11% of delivered people, about 1 payer per 2,700 DMs.

Every claim below is one that survived the skeptic pass, or its corrected version.

---

## The 3 things Tim's data says about our sales lane vs our podcast lane

1. **We ask people to fix something. Tim and our podcast offer them something.**
   - Tim: 86% of his logged intros (573 of 669) pitch "exposure & leads" for the agent's own brand and listings.
   - Ours: podcast L4 is the only lane that pulls interest. Smartlead counts 5/205 (2.4%), and our thread count is 7/205. Sales L3+L4 got 1/732 (0.14%). Fisher p≈0.002.
   - The podcast gives the operator a stage. The sales email asks them to admit a gap and change how they run leasing.
   - Caveats: the lists and roles differ, and podcast L3 got 0/88, so a stage alone is not enough at L3.

2. **Our yes is expensive, even though we call it "free".**
   - Tim's yes costs one word and commits to nothing. About 31% of his positives with logged words are a bare "Yes", "Sure" or "Yessss". He explains the offer only after the yes.
   - Ours reads as a project: a 30-day pilot, 10 listings, then (in step 2) "swap the phone number… share your tour calendar".
   - Saying "free" does not create replies. Tim never says free and still gets a 3.8% reply rate. We say free 3 times and got 1 interested reply.
   - Free also brings its own trouble. About 4% of Tim's repliers assumed or asked for free, and about 7 of his 10 money objections came before any price was quoted.

3. **Tim's reader knows who is writing before reading a word. Ours doesn't.**
   - Tim sends from media-brand handles (@houses, @listings, @keylead_media) and names Keylead in the one question he asks. Only about 1% of his repliers asked "who are you / what is Keylead".
   - Our subject is just `{{listing_name}}`. 4 replies thought we were a renter.
   - Our podcast subject, "guest on my podcast?", says exactly what the email is. It is our working lane.

---

## Nuggets that transfer, ranked by expected impact

### 1. Make the first ask tiny. Explain after the yes.
- **Principle:** the first email earns one cheap yes. The next message does the explaining.
- **Tim's evidence:**
  - His intro is always the same 26 words and 2 lines: a compliment, then "Are you interested in promoting this deal to get more exposure & buyer leads on Keylead?"
  - It has no price, no link and no call ask.
  - About 70-85% of human replies came straight after the intro. Per message, the intro yields 5-9x more positives than any follow-up.
  - Price shows up only after a yes, when the lead asks "How much is it?"
  - Caveat: Tim only ever ran this one template, so there is no proof that short copy causes the replies.
- **Our version:** sales step 1 at about 40 words. It states the problem, names who we are, and asks one yes/no question. The pilot, the number swap and the 30% bar move into the reply after a yes, written as the five-step hamburger.
  ```
  Subject: after-hours calls at {{company_short}}

  Hi {{firstName}},

  {{outreach_hook}}

  Most leasing teams miss the calls that come in after 6pm, and those renters tour somewhere else.

  We built an AI that answers them and books the tour. Worth a look for {{company_short}}?

  Luka, Nairon AI
  ```
- **How to measure:**
  - Run it as variant B against the current step 1, in the same campaign, same L3/L4 list and same days.
  - Use about 400 people per arm and read the result at 14 days.
  - Success bar: at least 5 interested out of 400. Against today's 1/732, that is p≈0.02.
  - Also track the human reply rate and unsubscribes.

### 2. Sell the buyer's own win, not our fix.
- **Principle:** pitch what the person wants for themselves (status, being seen, a benchmark) before we pitch the operations fix.
- **Evidence:** Tim's exposure pitch (86% of his intros) lines up with our only working lane, the podcast stage. Tim's sales are tiny, though. Only 12 of his 364 positive people paid (3.3%), so a self-interest yes is a top-of-funnel tool, not proof of buying.
- **Our version (two options):**
  - **(a) Scale podcast L4 as the front door.** The intro call becomes the first sales conversation. This needs no new process.
  - **(b) A benchmark lead magnet.** Problem-first, and about them:
  ```
  Subject: how fast {{company_short}} answers renters

  Hi {{firstName}},

  {{outreach_hook}}

  Renters who wait more than an hour for a reply usually book elsewhere. We're timing how fast 50 operators in {{metro}} answer a new inquiry.

  Want {{company_short}}'s result when it's done?

  Luka, Nairon AI
  ```
  - Option (b) requires actually sending inquiries to their listings. That is a new research process, so it needs Luka's go first.
- **How to measure:** compare interested per 100 delivered against podcast L4 (2.4%) and sales (0.14%). For (b), also count how many "yes, send it" leads book a call after receiving their result.

### 3. Say who we are in the subject and the first line.
- **Principle:** the reader should know who is writing and why before deciding whether to reply.
- **Evidence:**
  - About 1% of Tim's repliers asked who he was, against 4 renter-confusion replies on our side.
  - Naming a specific listing also backfires a little for Tim: about 1.4-4% of his repliers answered "already sold / not my listing".
  - Sender identity itself was never tested in his data.
- **Our version:** replace `Subject: {{listing_name}}` with a topic subject ("after-hours calls at Atrium"), and sign "Luka, Nairon AI". This is already built into the samples in #1 and #2.
- **How to measure:** renter-confusion replies should fall to 0 out of the next 1,000 sends. Track human reply rate on the same arm as #1.

### 4. Show the proof in the follow-up. Don't offer to send it.
- **Principle:** follow-up 1 should contain the proof itself, not an offer of proof.
- **Tim's evidence:**
  - His N1 follow-up attaches a real reel of a peer's promoted deal: "Hi Farnaz, here's how we're promoting Almal Real Estate's deal with Keylead. Do you want more exposure for your listings and followers for your brand?"
  - 91 of 7,881 nonresponders replied (1.15%). The natural late-reply rate for leads who got no follow-up was 0.12%, so N1 is about 4.5x.
  - 4 of the 5 payers who replied had seen a proof post just before they converted.
  - Caveat: only about half of his N1 sends carried proof, and the with-vs-without comparison is confounded by sender account. Treat proof as a plausible lever, not a proven one.
- **Ours:** we asked "Want me to send a short video of it booking a tour?" and got 0 takers. Steps 2-3 produced 0 interested and only unsubscribes.
- **Our version (step 2):**
  ```
  {{firstName}}, here's a 40 second recording of it picking up a renter's call at 9pm and booking the tour: {{proof_link}}

  Would that help on {{listing_short}}?

  Luka
  ```
  - Keep it plain text, with one link and only in this step, to protect deliverability.
- **How to measure:** compare step 2 interested and unsubscribes against the current step 2 (0 interested). Success is at least 3 interested per 400 people who reach step 2.

### 5. Answer the "how" and "how much" questions directly, the same day.
- **Principle:** after a yes, a human gives a concrete answer and a next step quickly.
- **Tim's evidence:**
  - The most common questions are price (about 14% of repliers with words) and how-it-works (about 12%).
  - 4 of the 5 payers who replied had a human-owned step (an owner offer, a pay link, or Nima's handling) before paying.
  - At least 30 of his positive threads were left unanswered, and positives waited a median of 6 days for the first templated follow-up.
  - Speed alone does not close. @davidluuku got a pay link 11 minutes after asking and never paid.
- **Our version:** this already exists through fast reply. The gap is the answer itself. Our one interested sales lead asked "Live agent or AI agent?", so the reply agent should carry a one-line plain answer for "is it AI", "what does it cost after 30 days" ($2.99/lead) and "what do I have to do" (about 1 hour, live in 48h).
- **How to measure:** time from interested reply to a substantive answer should stay under 3 hours, and booked calls per interested reply should go up. Small n for now, so log it per thread.

### 6. The list moves results more than the copy.
- **Principle:** market and list quality matter more than wording.
- **Tim's evidence:**
  - Dubai replies at about 2.5x the US rate (8.5% vs 3.4% for people contacted by one account), and the gap holds in every sender account.
  - His best pool ran out: fresh-lead reply rates fell by about half between the 10-05 and 10-19 cohorts, before his volume or targeting changes.
  - Payers clustered in Miami and Dubai: 8 of 3,354 delivered people there vs 1 of 6,712 in "Other" markets (p≈0.001).
- **Our version:** find our "Dubai". Cut our interested and human replies by metro, size band (11-50 vs 51-250) and level, and steer the next batches toward the best cell. This uses data we already log, so there is no new process.
- **How to measure:** report reply rate per cell with denominators. Only act on a cell with at least 200 sends.

---

## What does not transfer, and why

- **Volume and "follow up until pay or no".**
  - Tim sends up to 1,000 DMs a day per Muse and up to 10 steps.
  - Cold email has deliverability limits (our Microsoft boxes are still ramping at 2/day), and spam complaints hurt the whole domain.
  - The payoff isn't there anyway. His N3-N5 steps added 9 replies on 4,185 people, and 5 of his 12 payers paid before follow-ups existed.
  - Keep our 2-3 steps. The lesson is the asset in step 2 (#4), not more steps.
- **Self-serve checkout.**
  - A $297 Instagram buy by one agent is a solo, impulse-sized decision.
  - Our yes means a PM firm changes its leasing phone line, with several people involved. 4 of Tim's payers bought with no logged reply, so silent conversion exists for him, but we shouldn't expect it in B2B.
  - The useful lesson is measurement: check Cal.com bookings and site visits from sequenced domains that never replied.
- **Instagram reply norms.** About 56% of Tim's replies land the same day, and replies are tiny. In-app DMs are cheap to answer, and email isn't, so expect our reply rate to stay lower even with the same structure.
- **Staying vague on price.** It got Tim yeses, but also free-seekers and "if we have to pay, not interested". We are already free for 30 days. Keep the short ask, but answer price plainly the moment it's asked (#5).
- **A second sender re-touch.**
  - Tim's rule lets a second account re-intro people the first account didn't hear back from. That re-intro got 55-65% of a fresh lead's reply rate, and no payer can be credited to it.
  - For us that would mean LinkedIn re-touching email non-responders, which goes against Luka's "different people per channel" ruling. It is his call, so I am not recommending it.
- **Greeting tweaks, and the deep listing-price compliment vs the generic one (GOLD vs RELAXED).** Neither is measurable in Tim's data.
  - The "Happy Sunday" lift is entirely the Dubai mix. The non-Dubai part of that cohort replied at 4.8%, the same as nearby days.
  - The two compliment styles can't be compared either: tier is mixed up with sender account and date, and each cell has only 1-6 replies.
  - Don't copy either one.

---

## How far to trust this data

- Intro text is logged for only about 7% of leads, and the text that produced about 97% of replies (sent before 10-19) isn't logged at all. So template-level "winners" can't be read from it.
- 24% of counted replies sit on rows not marked delivered.
- About 29% of replies have no timestamp, so the stage shares (intro vs follow-up) are ranges, not exact figures.
- Payer attribution was done by hand from WhatsApp, which is why the paid=12 analysis rests on anecdotes.
- Only coarse cuts are trustworthy: intro vs follow-up stage, market, and account.

Files are in `/private/tmp/claude-501/-Users-lukaeric--superset-projects-gtm-hub/a9be9c6c-d97e-4074-8666-2e1b1a160913/scratchpad/muse/`; the recheck scripts are in `work/`.