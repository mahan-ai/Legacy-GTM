No ask-user tool exists in this subagent, so the questions for Luka are in the last section. All numbers below can be rerun with `/private/tmp/claude-501/-Users-lukaeric--superset-projects-gtm-hub/a9be9c6c-d97e-4074-8666-2e1b1a160913/scratchpad/drawing-board/critic/recheck.py`, which reads only local files.

## Wrong or overstated

- **§1 cause #2 misstates email 1.** No email 1 mentions swapping a number (0/1,184). The swap and calendar setup first appears in email 2. And 367 of the 732 L3/L4 email 1s already ended on the tiny ask "Want me to send a short video?". That got 1 yes (Tyler) out of 367, against podcast L4's 7/205 engaged (p=0.004). So the ask was already small for half the sends. The real difference is whose win it was: a video of our product versus something for them. Rewrite #2 that way, and in A's evidence change "n=1" to "1 of 367".
- **B's main statistic falls apart.**
  - The 13 human replies to question endings (out of 608) were 7 stops, 5 misreads (including Brittany, who turned positive only after we corrected her) and 1 wrong person. Nobody answered the question.
  - The offer endings' 6/576 were 3 stops, 1 "no thanks", 1 misread and Tyler.
  - B's L4 question is close to the after-hours or "who's catching calls" questions already sent to 450 people (L3-V2 156, L1-V2 157, L2 137). Those got 0 engaged replies, 6 stops and 5 misreads.
  - The podcast evidence also leaves out that V1 drew as many engaged replies as V2 (3 vs 4).
  - Write "no support in our data" for B.
- **C's "5 of 159 vs 6 of 573" is mostly stops.** The 5 were 3 stops, 1 misread and Tyler. The 6 were 3 stops, 1 no-thanks, 1 wrong person and 1 misread. So the gap is in stop rate: 1.9% vs 0.5% (p=0.12). That is evidence against C. The brief also uses both 159 and 234 for the same "slow sign" pool, from two different classifiers. Pick one.
- **The test metric rewards the failure we're fixing.** The "9 non-stop of 1,184" baseline is 6 misreads, 1 wrong person, 1 "No thanks, not interested" and Tyler. Count as engaged only yes, question, later and referral replies. That puts the baseline at 2/1,184, or about 0.5 per 300; power.py shows 3+ per 300 gives 83% power. Luka's 10-25 wording is "any human reply" (decisions.md, 10-25 entry), so confirm the metric with him. Also, the "10 per 300" podcast bar is an L4 number. Podcast L3 got 0/88.
- **"Short company name, enforced in code on {{company}}" is false for cold email.** dispatch.py:649-654 sends Attio's full name as Smartlead `company_name`. `short_company_name` runs only in reply_agent.py:599-610 and pointer.py:432. 850/1,184 (72%) of sales leads would render the long form, e.g. "leasing calls at Trilogy Residential Management". The shortener also gives odd results ("Progressive Urban", "Apollo Associates"). So "you approve 2 templates, not 1,000 lines" understates the work: {{company}}, {{metro}} and the per-metro numbers in email 2 are all per-prospect values that need checking.
- **The EliseAI "call-test reports since 2023" claim is wrong.** The January 2023 shop tested written inquiries: 4 questions, 11.8-hour average response, sent to their own mailing list (eliseai.com/blog/the-5-top-insights-from-a-nationwide-mystery-shop). Call tests only appear in the 2025 report of 10,000+ calls.
- **30MPC counts free trials as offers.** We already sent a trial offer to 576 people, so this data cannot rank a report above a trial. Add that caveat.
- **Small fixes:**
  - Sales used 81 mailboxes. 1,062/1,184 email 1s came from the 46 shared with podcast. Say "mostly the same mailboxes".
  - The "15 vs 1 blocked" gap is p=0.29.
  - The "1.6% vs 1.5%" figure compares multi-recipient firms with single-recipient firms. For firms that got both lanes it is 3/144 vs 16/1,040.
  - Luka was told about the question ban on 10-06 (16:28 and 16:36) and didn't object. Say "accepted tacitly", not "never ruled".
  - "Every competitor" means 3-4 named competitors.
  - Add CT and NV to the recording-consent list for phone calls.

## Sample emails vs Luka's rules

- **The signature breaks a rule.** "Nairon, ai that answers leasing calls" breaks human-copy rule 8, second copy (SKILL.md:109-111): sales capability claims must be past tense with proof. It also contradicts the brief's own verified finding to keep "ai" out of email 1. C's bodies ("our ai on its calls", "a number our ai answers") have the same problem. Add a Q2 option of "Luka, Nairon" with no capability claim.
- **B opens as a peer and signs as a vendor.** "I run a small property management company for my family's units", then an ai-vendor signature. That is the posing pattern the brief warns about, and it fails the brief's own fix: say who is writing and why in line 1. The mentorship lane (peer line plus a question, no win for the reader) got 1 engaged reply out of 190.
- **C L4 repeats what failed.**
  - The first line is again a listing fact, with a days-on-market recital.
  - The example is made up. Kenyon Square was listed "Now" on 10-06 and went to 4 Trilogy people.
  - Sentence 2 contradicts itself. "Put our ai on its calls" means they forward the line, which is a project. "Send you the number" means a demo line.
  - "Want it? Just say yes" is two asks in a row. Luka's 10-24 note: "you are forcing two lines".
- **A L3 packs method detail into the magnet line.** "as a renter, once during the day and once after 6pm, to time who picks up and who calls back". Saying "as a renter" in writing to a head of leasing invites the fair-housing-tester reading. It also breaks if Luka picks Q5 A.
- **A's subject and the "7 days" claim:**
  - "leasing calls at {{company}}" suggests we already called their line. Under Q5 C we haven't. CAN-SPAM requires the subject to reflect the content; "{{metro}} leasing test" fits A better.
  - "For the next 7 days" must be true on each send date.
  - Mark the email 2 numbers ("8 of 20...") as placeholders so they never ship.

## Undeliverable as specified, or new process

- **Metro calling load is far beyond "40 calls per metro".**
  - Past L3/L4 recipients sat in 298 HQ cities. Only 1 city (New York) had 20 or more recipient firms; 11 had 10 or more.
  - A random 300 people spans about 169 cities. At 40 calls each that is about 6,800 calls, each batch finished within the 3-day median gap between email 1 and email 2 (n=939).
  - B's email 3, C's email 3 and the L1/L2 sequence also offer the report, so every arm needs its metro tested.
  - Limiting to the top 20 cities covers 265/732 (36%) of past flow. A 300-person A arm would then take about 6 weeks, not 2.
  - `{{metro}}` doesn't exist as a field. `company_primary_location` is the HQ city: Trilogy is Chicago, its listing is in Westerville OH, and it runs 14 cities.
- **Supply is short.** Past yield per firm that got any sales email: L4 0.54, L3 0.40 (773 firms). The 838 uncontacted firms (10-23) give about 450 L4 and 340 L3 at best. At the 74% good-account rate (outbound-kpis.md) that becomes about 335 L4 and 250 L3. That is under the 300 L3 the test needs, before the podcast lane takes L4s under Q8. Options: 200 per arm (81% power vs a podcast-sized jump), or A only.
- **Q6's "simple auto-dialer" is not the smallest build.**
  - A silent dialer can't tell a person from voicemail or an IVR without listening, and that is the report's core number.
  - Callbacks need a voicemail with a callback number.
  - A prerecorded or AI voice counts as an "artificial voice" under the TCPA. Calling cell numbers that way needs prior consent, and the caller must identify the business at the start (FCC 24-17, docs.fcc.gov/public/attachments/FCC-24-17A1.pdf; 47 CFR 64.1200(b)(1)). So no posing as a renter, and statutory damages run $500-1,500 per call.
  - Q6 B (our own voice agent) has the same problem.
  - The smallest compliant option is a person dialing by hand, one metro first. Who places the calls is Luka's call.
- **A also relies on unconfirmed capabilities.**
  - A's L3 email 3 offers "a test number our ai answers". That is the same per-listing demo line the brief flags only under C, and it is not on the confirmed offer list (live 48h after yes).
  - B and C's email 2 use a "real recording of a real prospect". That renter's recording consent (all-party states) and permission to use it in marketing are missing from "Needs".
- **Q10 A contradicts §3.** Shared follow-ups would send B-arm people numbers from a test they were never told about. human-copy:181-185 says a follow-up must never reference email 1's content. So the follow-ups must differ by direction (Q10 B), or be direction-neutral, which drops A's proof-inside email. This blocks the copy.

## Missing

- **No firm-level stop.** At 9 of the 27 firms with a human reply, 13 colleagues got 21 more sales emails afterwards:
  - Prandi's President said "stop" on 10-16. Her L3 got email 2 on 10-20, and an L1 got one on 10-19.
  - HiFi's owner said "No thanks" on 10-08. Three colleagues got 6 more emails, through 10-20.
  - Joel said yes to the podcast on 10-13. His L1 got sales email 2 on 10-19.
  - Q8 needs a rule: any human reply stops every lane at that firm.
- **L1/L2 pointer gaps.**
  - At firms where we already email the L3, the pointer asks about someone we're already writing to. 64% of recipients shared a firm with another recipient. Rule: send the pointer only to firms with no L3 in sequence, or name the L3.
  - The pointer has no comparison arm. Its only support is Brittany, who first misread us as a renter.
- **No placement test before launch.** Content-triggered spam filtering is "not ruled out", but nothing tests for it. Seed tests so far went only to our own domains (deliverability/2026-10-19-microsoft-golive.md:22-24). Add a Google Workspace and Microsoft 365 seed test for each new email 1.
- **No reply plan for a magnet yes.** Nothing says what the fast-reply agent sends after a magnet yes, by when the report arrives, or what happens to colleagues already mid-sequence. The Muse analysis says answer fast and plainly.

## For Luka (the asks that would have gone through ask-user)

1. Should email 1 drop "ai" and the capability tagline?
2. Is the metric engaged replies, excluding renter misreads?
3. Who places the test calls, and how many metros: about 10 metros at about 6 weeks, or 200 per arm?
4. Keep B, given it has no support in our data, or test a second magnet instead?
5. Approve the firm-wide stop on any reply?

Q4(1) doesn't matter for A or B, since neither has an opener slot. Q10 should move into "decide now".