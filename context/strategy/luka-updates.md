# Luka's updates and future wishes

Luka's own running notes on where GTM stands and what he wants next. Newest entry first.

**For agents:** a wish here is direction, not a go. Build only what Luka has explained and
approved ("no new process without Luka"). Numbers Luka gives are tagged **Luka**; numbers
measured from the repo are tagged **measured**, with their source.

---

## 2026-10-14

### Where we are

**Running the system off my machine.** My laptop isn't on all the time, and a prospecting
round needs 3–4 hours of continuous running. Two approaches tried over 10-12 and 10-13:

1. **Grok Bot running Claude Code on its own computer.**
   - Its computer went down too often, and the runs hung.
2. **Grok Bot handing the run to Cursor cloud agents, end to end.**
   - This is the one working now. The first full round of 4 batches finished on 10-14.
   - I haven't compared its performance with Claude Code yet.
   - **Measured** (`tools/planner/runs/2026-10-06-cursor-oct14a-round-report.md`):
     - 2 h 41 m from launch to my review
     - 102 personalised emails in review
     - 157 email picks with a verified email
     - 10 LinkedIn picks
     - $12.96 vendor spend
     - 0 failures

**Costs are a growing concern.**
- The people finder costs a lot. Finding many people per company isn't cheap.
- It only pays for itself after several weeks, once the same account has been swept several times.
- That's a huge upfront cost to load and enrich accounts with leads, and the data can go stale soon.
- I'll keep observing this.
- Unit cost is about **$0.25 per account** (**Luka**).
  - **Measured** on cursor-oct14a: $12.96 for 98 accounts, about $0.13 per account, vendor spend only.
  - The two figures haven't been reconciled yet.

**Early replies are very encouraging.**
- **8 positive-ish replies out of 998 contacted prospects, a 0.8% positive rate** (**Luka**).
- My intended rate was 0.22%.

**Treg experiment.**
- Treg is an open router for data providers: 100+ providers, no subscription, 0% markup.
- It raised people found by about 40% and email search by about 15% (**Luka**).
- Billing is much easier to manage. I'll probably bake it into the whole process later.
- **Measured** in the bake-off (`context/research/treg-bakeoff-results-2026-10-13.md`):
  - L3/L4 sequence-ready leads went from 40 to 50, at the same $0.10 per lead.
  - The gain is in L4 owners and execs (+32%). There was no L3 gain.
  - It brought about 3 wrong people for every real extra one.

**What comes next on the system.** Volume keeps growing, but from now on improvements come
in smaller increments: improving parts of the system here and there.

### Future wishes

#### 1. One central dashboard for the health of the GTM system

**Prospecting.** I need to forecast when the system needs adjusting. I don't want to wake up
one day to "we ran out of leads". We've struggled with that before. Questions it should answer:

- Of all in-ICP accounts, how many have we touched?
- How many people have we contacted in total?
- **Account break-through %**: in the in-ICP accounts, how much of the contacts have we touched so far?
- When do we run out, at today's pace?
- And many similar prospecting questions.

Today's starting point (**measured**, 10-14):
- 841 accounts used in batch cohorts, against the 1,934 accounts in the In-ICP view counted on 10-08. That's about 43%.
- Batch b4 of cursor-oct14a could only get 23 of its 25 accounts.

**Deliverability.**
- Domain health.
- Address placement scores.
- When mailboxes need replacing in the coming weeks. We should get ahead of that, so we don't burn mailboxes and then slow down again while new ones warm up.

Today:
- The weekly `deliverability-report` skill covers DNS, blocklists, warm-up and bounces.
- Placement tests aren't measured.
- There's no mailbox-replacement forecast.

**Costs.**
1. **Continuous monitoring of all 8+ vendors.**
   - On 10-13 I lost 2 hours because Exa credits ran out. That can happen with any vendor we use.
   - Today: `tools/planner/daily_review.py` reads balances for Findymail, Prospeo, Anymailfinder, Enrow and Apify.
   - It doesn't read Exa, Icypeas or OpenRouter.
   - Exa is only probed by the Cursor batch check, right before a run.
2. **Improvements that drive unit cost down** from about $0.25 per account.

#### 2. Keep growing volume

In smaller increments from here, part by part.

#### 3. Hiring signal as another angle (2026-10-23)

Contact In-ICP accounts that are hiring leasing agents, using the job posting as the angle.
Parked for later, and it gets tested before launch. Design, sources and test plan:
`context/strategy/hiring-signal.md`.

- 2026-10-28 (wish, after the sm-s2 prod round): "some hooks need research and some dont. would be good to prirotize these hooks for leads with no quality research (no listing, no stories, no company news, no hiring roles, etc)." Direction: research-free hooks (e.g. H90 Direct) go first to leads whose research found nothing usable; research hooks (listing, hiring, news) go to leads where research found that signal. Today the pick is an even split filtered by fit. Phase 2, not a go.

- 2026-10-29 (phase 2 direction, after phase-1 go-live): "what we have to do now is decide on the actual hooks and magnets and go live. including writing the copy and reviewing all the copies before they go live". On the hook/magnet pick: "when we are all done, i want you to tell me so i can sit and properly think about all these hooks and magnets." Levels for phase 2: "All four levels". Raw material on the sheet: hooks H1 Slow listing, H2 Hiring, H3 Direct, H4 Who I am (TEST twins H91/H92/H90/H93); magnets 24 Leased quicker (M93), M92 Direct pitch + video (needs the real video), 11 After-hours check, 16 Speed benchmark. Every copy reviewed by Luka in the desk before go-live; the HOLD lifts only on his word.
- 2026-10-30: L2/L1 sales magnet campaigns stay off ("okay lets keep it that way"); phase-2 sales levels are L4 + L3 unless Luka reopens L2/L1.
