# Sales sequence: drawing-board brief (2026-10-25)

**Next:** answer Q1 to Q5 in section 4 (about 10 minutes). The 4 level sequences get drafted from those answers, for your review.

**Where things stand:** new sales email is on hold since 10-25 (decisions.md:862). People already in a sequence finish. This brief changed nothing and sent nothing.

---

## 1. Why sales email 1 failed (ranked)

1. **It looked like a renter writing in, not a vendor.**
   - Every subject was the listing name (1,184/1,184), and the first line named that listing (1,160/1,184).
   - No first line said who we are (0/1,184), and no email body said "Nairon" (0/2,509).
   - 7 of the 19 people who wrote back by hand answered about the unit: 4 thought we were a renter, including an L4 President ("When you like to tour this property"), and 3 said "not our unit".
2. **The ask was a project, not a yes.**
   - Email 1 offered a 30-day pilot: swap a phone number, share a calendar. It got 1 interested out of 732 L3/L4 people.
   - The podcast email went to the same kind of L4, from the same 46 mailboxes, on the same dates (Oct 6-22). It got 9 human replies out of 205, with 3 yeses. Sales got 4 of 419 at L4, with 0 yeses (p=0.0004 on engaged replies).
   - Our only sales yes (Tyler, L3) answered the smallest ask: "Want me to send a short video of it booking a tour?"
   - A free 30 days is what every competitor offers (Zuma, ShowMojo, Tenant Turner).
3. **It gave them nothing new and nothing for themselves.**
   - In a sample of 100, every first line restated the reader's own listing.
   - Across all 1,184, 63% only said the unit was available. At L1 it was 99%, at L2 98%.
   - Caveat: podcast first lines also restate things the reader knows (their episode) and still worked. The real difference is that the podcast line is about the person and offers them a win.
4. **Our own rules forced that shape, and nothing checked the meaning.**
   - The opener rules allowed only a listing fact. No questions (openers.py:209). L1/L2 may "only say the listing is up" (:211). Never say how we found it (:213). No two openers may start with the same 3 words (:214).
   - "Never a question" and "L1/L2 light fact only" were rules from the AI persona panel, but the code tags them as yours.
   - The checks only tested format. "Approved all" passed "Ashford Court Apartments in Houston is ask for price."
   - One reader judged 36 of 100 sampled openers unnatural.
5. **The proof was borrowed and stale.**
   - Carroll (in 31% of email 1s) comes from a 2021 vendor podcast. The page is gone, Carroll moved to Funnel in 2023, and "answered every call" was our own addition.
   - The after-hours stat (in 365 emails) is on every competitor's homepage, and 156 of those emails named RentEngine, a competitor.
   - This ranks last because our data cannot show these lines hurt: Tyler's email had Carroll in it.

**What it was not:**
- Not mailbox reputation: the same mailboxes sent the podcast email that worked.
- Not format: plain text, 59-94 words, tracking off.

**Not ruled out:**
- Spam filtering triggered by the content. Opens were not tracked, 15 of 1,184 were blocked (vs 1 of 205 podcast), and one reader found us in spam.
- Which single part failed. Subject, first line, ask and offer all differed from the podcast at once.
- The 1,325 follow-ups got 0 positives.

---

## 2. Rules: keep, change, drop

**Keep (your rules, with dates)**

| Rule | Origin | Why it stays |
|---|---|---|
| No em dashes | 09-03, "the biggest rule" | Still the top tell that a machine wrote it |
| Plain spoken: capitals, apostrophes, one claim per sentence, nothing figurative or clever, no "not X, Y" | 09-07 | A 2-3 sentence email has nothing else going for it |
| Never explain their business. Ask instead | 10-05, "very arrogant" | The Question direction is built on this |
| Short company name only | 10-12 | Enforced in code on `{{company}}` |
| No opt-out line | 10-21, "giving it away" | Kept, but see the legal question (Q7) |
| No generic discovery verbs. A true, simple source is fine | 09-07 | The Trigger direction uses it ("found your opening on Indeed") |
| Never name where the proof came from | 10-08 | So the proof has to stand on its own. Carroll doesn't |
| Offer facts only from the confirmed list and the landing page | 10-06/08/09 | Nothing new gets promised |
| Claude researches, you approve what's personalized | 10-05 | Report and Question have no free-text slot: you approve 2 templates, not 1,000 lines |
| 3 sales emails, day 0/3/8. Business-only sources. Leasing roles only | 10-05, 10-10, 10-08 | Unchanged |
| L1/L2 never get the video, they get the intro ask | 10-12 (reply lane) | Extend it to cold email (Q9) |

**Change**

| Rule today | Intent | Change to | Why |
|---|---|---|---|
| Subject = listing name (your 10-06 suggestion, phrased as a question) | Personal and unique | A short topic subject (Q3) | 7 of 19 human repliers answered about a unit |
| Slow listing under 70 days, used as the first line | Relevance, with the pain behind it | The listing picks who gets the email and which listing a demo uses. Keep the 70-day cap | The vendor case study behind it (Hemlane) used the listing to pick who to email. Every PM firm always has live listings |
| Identity ban: "never I run Nairon" (from the podcast era) | Don't read as a pitch | Sales says who and why (Q2) | Sales is a pitch, and hiding that caused the renter misreads |
| Problem-first in every offer email (10-12) | Never solution-only | A magnet email 1 skips the problem line (your 10-24 rule). Problem-first moves to email 2 and replies (Q4) | The two rules clash |
| Every email ends on the question | A clear ask | A magnet email may end "Just say yes and I'll send it." | Your own model line ends that way |
| First 3 words must vary across openers | Avoid the template feel | Applies only where a free-text line exists | It produced "Among the move-in ready residences in Boca Raton is..." |
| "Approved all" bulk approval | Keep the system moving | Approve each template once. Trigger lines get a recipient's-eye check first: would this read as a renter? Is it really their listing? | Bulk approval passed garbled lines |
| Several levels per firm, same day | One person per level per account | Stagger levels and lanes (Q8) | 91 firms got both podcast and sales. No measured penalty (1.6% vs 1.5%), but it's cheap to fix |

**Drop**

- **"Openers never ask a question."** It came from the AI persona panel at 16:28 on 10-06. The spec had said "a fact or a question" until then. You never ruled on it. Confirm in Q4.
- **"L1/L2 only say the listing is up."** It came from an AI persona, and it produced the 98-99% empty lines.
- **"Never say how the fact was found."** It goes against your own 09-07 rule that a true source makes outreach feel less forced.
- **Carroll and the generic after-hours stat.** Stale, borrowed, and the stat is the same line competitors use.
- **The 30-day trial in email 1.** Your magnet sheet already lists it as a follow-up offer (row 18).

**Clean-up after you rule (bookkeeping, not decisions):**
- Fix the false "Luka" tags in openers.py:63-65 and :459, outreach-hooks SKILL.md:301, and test_openers.py:285.
- Renumber human-copy's duplicate rules 8-11.
- Remove "Noticed / Came across / Caught" from outreach-copy-principles.md:62-66. It contradicts that file's own ban at :47.

---

## 3. Three directions for email 1

The three directions differ only in **what email 1 leads with**. They all share the same subject and signature, so the test changes one thing at a time.

### A. Report first: the yes gets them something

- **Principle:** a tiny first ask, and their own win (where they rank). They say yes, then we do the work. This is your 10-24 line.
- **Evidence for it:**
  - Our one yes came from a "want me to send you X?" ask (n=1).
  - Large practitioner datasets (30MPC and Gong): asking for time is the worst way to end a cold email, and offering something they keep beats asking if they're interested. The direction holds, the size of the effect does not.
  - EliseAI has sent "see how your company performed" call-test reports to this market since 2023.
  - The podcast, which offers their own win, got 3 yeses from 205.
- **Evidence against it:** free call tests are now common (Kaspen, Domos, Terris, Kreedl). One high-volume sender (Abraham) says yeses to a free asset are hard to turn into meetings. That is his opinion, not data.

**L4**
```
Subject: leasing calls at {{company}}

Hi {{firstName}},

For the next 7 days I'm testing how fast 20 property managers in {{metro}} pick up when a renter calls. Would you like me to add {{company}} and send you the report? Just say yes and I'll send it.

Best,
Luka
Nairon, ai that answers leasing calls
```
**L3**
```
Subject: leasing calls at {{company}}

Hi {{firstName}},

This week I'm calling 20 property managers in {{metro}} as a renter, once during the day and once after 6pm, to time who picks up and who calls back. Want me to add {{company}} and send you the results? Just say yes and I'll send them over.

Best,
Luka
Nairon, ai that answers leasing calls
```
- **Email 2 (day 3), proof inside:** the real early numbers, with peers unnamed. Example: "8 of 20 went to voicemail, 2 called back by morning." Then "want me to add {{company}}?"
- **Email 3 (day 8):** L4 gets a pointer ask: "is this one for you, or for whoever runs leasing at {{company}}?", naming the head of leasing if research finds one. L3 gets a different magnet: a test number our ai answers for one of their listings.
- **After a yes:** the report, plus one question about them. The 30-day trial comes after the report is delivered, written problem-first.
- **Needs:** first name, short company name, and a real metro with 20+ firms in our ICP (Tampa, not a suburb like Brandon). The test calls must run before email 2 goes out.
- **Never:** any listing, unit, address or rent. Their own result before they say yes. Recordings. Peer firms' names next to their results.
- **Risk:**
  - A commodity format.
  - Real work: about 40 calls per metro.
  - We are calling their peers as a renter.
  - Recording without consent is illegal in CA, FL, PA, WA, IL, MD, MA, MT and NH, so we send timestamps only.

### B. Question first: one honest question, no pitch

- **Principle:** the podcast shape. A peer identity plus one question they can answer in a line. It follows the rule "ask, don't tell", and it draws out the pain you asked for on 10-05.
- **Evidence for it (weak):**
  - Old emails that ended on a question drew twice the human replies of offer endings: 13 of 608 vs 6 of 576 (p=0.10, and level is mixed in).
  - Podcast variant 2 (peer line plus "Up for it?") got all 3 yeses (p=0.12).
  - A former EliseAI sales VP says the after-hours question opened the calls that booked meetings. That is his own account.
- **Evidence against it:**
  - The mentorship lane (a question with no win for the reader) got 1 engaged reply from 190.
  - After-hours is every vendor's pitch.
  - "We reply within 24 hours" is a dead-end answer.

**L4**
```
Subject: leasing calls at {{company}}

Hi {{firstName}},

I run a small property management company for my family's units. When a renter calls {{company}} after the office closes, where does that call go right now?

Best,
Luka
Nairon, ai that answers leasing calls
```
**L3**
```
Subject: leasing calls at {{company}}

Hi {{firstName}},

I run a small property management company for my family's units. Across your listings, how do you find out how many leasing calls nobody picked up last week?

Best,
Luka
Nairon, ai that answers leasing calls
```
- **Email 2 (day 3), proof inside:** the new real 60-90 second recording of a tour being booked (your 10-24 ask). One problem line from their seat, then "useful at night for {{company}}?"
- **Email 3 (day 8):** the report magnet from A, as the last ask.
- **Any answer they send:** a value reply with no calendar ask in the first answer (your value-before-call rule).
- **Needs:** first name and short company name only.
- **Never:** stats, "most firms...", listing facts, any number we don't have.
- **Risk:** the weakest evidence of the three. It also depends on the new recording existing.

### C. Trigger first: a reason to write now, plus a demo on their own listing

- **Principle:** the list is the message. Something public says calls are a problem right now. Your slow-listing idea is used to pick who gets the email, and the offer is a demo on that listing.
- **Evidence for it (weak):**
  - Among L3/L4, listing hooks that showed a slow-leasing sign drew 5 human replies from 159, against 6 from 573 for plain ones (p≈0.07). That includes the only yes.
  - Practitioners (Crawford, Lavender) say tie the trigger to the problem. That is opinion, not tests.
- **Evidence against it:**
  - Few people qualify: only 234 of 732 L3/L4 hooks had any slow-leasing sign.
  - 3 of 19 repliers said "not our unit".
  - It uses a per-person line again, the kind that garbled before.

**L4 (listing trigger, data we already research)**
```
Subject: leasing calls at {{company}}

Hi {{firstName}},

Your 2-bed at Kenyon Square has been up since August. I'd like to put our ai on its calls for a day and send you the number, so you can call it like a renter would. Want it? Just say yes and I'll set it up.

Best,
Luka
Nairon, ai that answers leasing calls
```
**L3 (hiring trigger, a new data source that needs your OK)**
```
Subject: leasing calls at {{company}}

Hi {{firstName}},

I was looking at leasing teams in Columbus and found your opening for a leasing agent on Indeed. While you hire, want a number for one of your listings that our ai answers, so you can call it and hear it book a tour? Just say yes and I'll set it up.

Best,
Luka
Nairon, ai that answers leasing calls
```
- **Email 2 (day 3):** the recording, as proof inside.
- **Email 3 (day 8):** the report magnet from A, or a pointer ask for L4.
- **Needs:** one verified trigger. Either a listing the firm really runs that has been up under 70 days, or an open leasing role on a named job board. Plus the listing's short name.
- **Never:** unit numbers, rent or price-cut recitals, reviews that name staff, personal sources, a trigger a colleague also got.
- **Risk:**
  - Wrong listing.
  - Approval load, since every email has a personal line.
  - Feels stalkerish.
  - Depends on a demo number we can set up per listing within a day. That capability is not confirmed.

### L1 and L2 (all directions)

- They never get their own office's call results. Test results are used to grade site staff.
- No video.
- **Email 1:** who I am, then "who runs leasing at {{company}}?", naming the head of leasing when research finds one. Our one L1 positive (Brittany) copied in her 2 property managers once we said who we are.
- **Emails 2-3:** your 5-step hamburger written at their level, then the metro report as something they get.

### How we measure

- **A vs B:** 300 people each (150 L4 + 150 L3). Split by firm, same week, same subject, same mailboxes.
- **Metric:** human replies that aren't a stop, out of each 300. Today's email got the equivalent of about 2 per 300 (9 of 1,184).
  - **Keep** a variant at 10 or more (podcast level).
  - **Send 300 more** at 6-9. 6 is enough to beat today, with a 94% chance of catching a real podcast-sized jump (drawing-board/brief/power.py).
  - **Cut** at 5 or fewer.
  - Also count yeses, and flag 6+ stops per 300. Today's stop rate is 10 of 1,184.
- **C, if run:** 150 trigger people, compared with today. It needs 4+ replies, with a 75% chance of catching a podcast-sized jump. Finding 150 means researching about 450 people.
- **Not possible this round:** ranking two decent variants against each other (3% vs 6%) needs about 700 per arm.
- **Supply and time:**
  - 600 L3/L4 people is about 2 weeks at the old pace (732 L3/L4 people from Oct 6 to 22).
  - The fresh pool on 10-23 was 838 uncontacted firms at 11-250 staff.
  - First read on email 1: about 10 days after the first send.
  - Full read: about 4 weeks.

---

## 4. Decisions only you can make

**Decide now (these block the copy):**

1. **Q1. Which email 1s go into the first test?**
   - A) Report vs Question, 300 each (recommended)
   - B) Report vs Question vs Trigger
   - C) Report only
2. **Q2. How does email 1 say who's writing?**
   - A) A signature line: "Nairon, ai that answers leasing calls" (recommended)
   - B) One plain line in the body
   - C) Keep it hidden, as today
3. **Q3. Subject line, shared by every variant?**
   - A) "leasing calls at {{company}}" (recommended)
   - B) "{{metro}} leasing test"
   - C) "who picks up?"
   - D) Keep the listing name
4. **Q4. Two rule changes. (1) Drop "never a question" and "L1/L2 only say the listing is up": the AI panel wrote them, you never did. (2) A magnet email skips the problem line and ends on "Just say yes and I'll send it."**
   - A) Yes to both (recommended)
   - B) Only (1); problem-first stays in every email
   - C) Neither
5. **Q5. How do the test calls work? (In every option: no recordings, timestamps only, peers never named.)**
   - A) Peers only, pickup times only, no posing as a renter
   - B) Peers called as a renter: pickup, voicemail and callback times
   - C) B, plus their own line, but only after they say yes (recommended)

**Decide before anything sends:**

6. **Q6. Who places the calls?**
   - A) A simple auto-dialer that logs pickup and callback times (recommended, the smallest build)
   - B) Our own voice agent
7. **Q7. Legal. The FTC says the US anti-spam law (CAN-SPAM) covers B2B cold email. It asks for a postal address, a way to opt out, and a clear note that the email is an ad, with fines up to $53,088 per email. Today 0 of 2,518 sales emails had an address, and there has been no opt-out since 10-21.**
   - A) Ask a lawyer before the new email ships (recommended)
   - B) Postal address in the signature only
   - C) Address plus a quiet "reply no and I won't write again" in the signature
   - D) Keep as is
8. **Q8. Firms and lanes?**
   - A) One direction per firm, levels 2+ days apart, one lane per firm at a time (recommended)
   - B) One person per firm in email 1
   - C) As today
9. **Q9. L1/L2?**
   - A) Pointer sequence, with the metro report as something they get (recommended)
   - B) Same direction as L3/L4, written at their level
   - C) Pause L1/L2 sales email
10. **Q10. Campaign shape?**
    - A) One campaign per level, with the email 1 variants sharing emails 2-3 (recommended, matches your one-sequence-per-level call)
    - B) One campaign per direction per level, each with its own follow-ups

**Next:** reply with your picks for Q1 to Q5, for example "A, A, A, A, C".