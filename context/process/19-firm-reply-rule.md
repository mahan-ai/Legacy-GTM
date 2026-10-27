# 19 · Firm-level reply rule (design, not built)

Status: **designed 2026-10-25, deferred by Luka** ("we'll build this later. it doesnt seem highest priority right now"). Nothing is built yet. Today's cases are left running as they are (Luka, 2026-10-25: "for now have it run as it is").

Sources: the research workflow of 2026-10-25, which used 3 lenses, each checked by a skeptic. Full evidence:
- `context/research/firm-stop-2026-10-25/verified-findings.md`
- `context/research/firm-stop-2026-10-25/recommendation.md`

Evidence labels used below:
- **Strong:** our own data, or vendor docs read word for word.
- **Medium:** practitioners agree, but nobody publishes outcome data.
- **Judgment:** a design call.

---

## 1. The problem

We email several people per firm, at different levels and in different lanes (sales, podcast, mentorship/advice, content). Each Smartlead campaign stops **only the person who replied** (`stop_lead_settings = REPLY_TO_AN_EMAIL` in `tools/ingest/smartlead.py`, `referrals.py`). Their colleagues keep getting emails, in every other lane too.

What that looked like up to 10-23 (Strong):
- **18 colleagues got 27 more emails** after someone at their firm had replied by hand. The median gap was 4.5 days, the range 0 to 12.
- **6 of those 18 were in a different lane** from the person who replied:
  - Worcester: Joel said yes to the podcast ("Yeah, sounds good"). His leasing specialist then got sales email 2 on 10-19.
  - Raystone: the L3 said "stop" on sales. The COO then got podcast email 2.
  - Structure: a mentorship "Stop". Then sales L3 got email 2 on 10-20.
  - IPS: a content "Not a fit". Then sales L2 got email 2 on 10-20.
  - Portico: a mentorship "try back next week". Then sales emails 1 and 2.
  - Pure: a sales L1 reply. Then podcast email 2.
- **2 people were enrolled after a colleague had already said no:**
  - HiFi: the Managing Broker was added 6.5 hours after the owner's "No thanks, not interested right now". He got all 3 emails.
  - Keener: the President was added 3 days after the Principal's "Stop". The stop came from a different email domain (keenermanagement.com vs keenermanage.com).
- **Prandi:** the President said "stop". Her head of leasing got email 2 four days later, and an L1 got one the day before that.
- **11 people at 10 firms were still mid-sequence** at the 10-24 pull although a colleague had replied (list in section 8).

What it cost, as far as the data shows (Strong, tiny numbers):
- Those 27 extra emails produced **0 replies of any kind**: 0 stops, 0 unsubscribes, 0 interested.
- At our base rate we'd expect only about 0.3 replies from 18 people, so this says nothing either way.
- With 0 stops from 12 people, the true colleague stop rate could still be as high as 26.5%. Spam complaints are not visible to us at all.

---

## 2. What best practice says

1. **Stopping only the replier is the out-of-the-box default.** Smartlead, lemlist, ListKit, GMass, Reply.io and HubSpot all stop just the replier unless you switch on a firm-wide option (Strong). Instantly's default is undocumented. Outreach and Salesloft have no switch; admins build it as a rule.
2. **Every major tool offers a firm-wide stop.** Smartlead's is "Company Level Auto-Pause" (API field `auto_pause_domain_leads_on_reply`). The others are Instantly "Stop Campaign for Company on Reply", lemlist "pause contacts from the same company", Apollo "another reply within the same account: do nothing / not sent / delay N days" (`same_account_reply_delay_days`), Reply.io and HubSpot (Strong).
3. **Practitioners split on whether any reply should stop the firm.** For it: lemlist's tutorial, ListKit, MailFleet. Against: Ink Persuasion ("One Reply Should Not Stop Outreach to the Rest of the Company"), GMass, Protagnst. Nobody publishes outcome data (Medium).
4. **Both camps agree on 3 things** (Medium):
   - A yes or an interested reply stops cold emails to colleagues. The replier becomes the way in, and you reach others through them or name them openly.
   - A no that speaks for the company ("we're not evaluating this", or from the owner at a small firm) stops the firm, with a cool-down. SalesDock suggests 6 months.
   - Out-of-office and auto-replies never count. Instantly and Outreach both say so explicitly.
5. **Who replied matters as much as what they said.** At an 11-250 firm, an owner's or President's no speaks for the firm (Medium). Smirnov: "At a 20-person company, three emails from the same stranger in one week can land on three desks in the same room."
6. **Multi-threading still matters, but after a yes it runs through the replier.** The big multi-threading numbers (Gong: 8 contacts in won deals vs 3 in lost ones) describe open deals, not cold lists (Medium).

---

## 3. Why Smartlead's own switch is not enough

- **It works inside one campaign.** Of 35 replies where the replier had a colleague still mid-sequence, **0** had that colleague in the same campaign. Only 9 of 1,285 colleague pairs (0.7%) share a campaign, and all 589 multi-person firms span 2 or more campaigns (Strong). The switch would have caught **none** of our real cases.
- **It matches on email domain.** 32 of 392 multi-person firms use 2 or more domains, and replies sometimes come from a domain we didn't email (Worcester, Pure, Keener) (Strong).
- **Its pause works one campaign and one lead per call.** The cross-campaign stops Smartlead does have are global unsubscribe ("cannot be undone via API", and it blocks re-adding) and the domain block list. Both are permanent, so neither fits a pause (Strong).
- **Today an out-of-office counts as a reply** in our campaigns (`ignoreOOOasReply: False`, `autoReactivateOOO: True`). A firm rule must never fire on an auto-reply. At Pure, a rule like that would have blocked the President's podcast invite, sent 38 minutes after her leasing agent's out-of-office. She later replied "tell me more about your podcast" (Strong).

So the rule has to be **ours**. It is matched on the **Attio company**, across **every lane and channel**.

---

## 4. The proposed rule (option A, recommended; not yet chosen)

**Decision-maker** means an L3 (head of leasing or operations) or an L4 (owner or C-suite). At an 11-250 firm the L3 is the buyer for a leasing tool (Judgment).

| Reply (from intent, else Jev) | The person who replied | Their colleagues, every lane | Evidence |
|---|---|---|---|
| Yes / interested / booked | Live thread (fast reply) | Pause cold emails until the deal is won or lost. Reach them only through the replier, or by naming the replier. | Medium; the length is Judgment |
| Question ("live or AI agent?") | Same as yes | Same as yes | Judgment |
| Later ("try back next week") | Pause until their date | Pause until the same date; with no date, 90 days | Judgment |
| No / not a fit, from an L3/L4 | Stop | Pause the firm for 6 months | Judgment (SalesDock: "6 months") |
| No from an L1/L2, clearly personal | Stop | Keep going | Medium (Greenway: stop the firm only "when the reply speaks for the company") |
| Stop / unsubscribe | Never email again | From an L3/L4, or worded for the firm ("stop contacting our team"): firm off for 6 months. A bare "stop" from an L1/L2: keep going. | Replier part Strong; firm part Judgment |
| Wrong person / referral | Stop, thank them | One email to the named person that names who sent us (the existing referral path) | Medium |
| Out-of-office, auto-reply, left company, bounce | Smartlead resumes them later, as today | No effect | Strong for out-of-office |
| Renter mix-up (thought we were a renter) | Normal reply handling | No effect | Judgment |

**Lanes:** a podcast or mentorship yes makes that the only lane at the firm. Sales comes later, through the guest (Judgment: no source covers colleagues; Sweet Fish starts the sales conversation days after the episode airs).

### The other options Luka was shown

- **B. Any human reply pauses the firm in every lane for 90 days.** Colleagues are un-paused by hand. It's the simplest and safest, but it loses the colleagues of juniors who said no.
- **C. Only a yes, question or later pauses the firm.** A no or a stop stops only that person, as today. This keeps the most emails going, but it leaves the Prandi case (the President said stop) emailing her team.

### Does this hamstring us? (Luka's concern)

- **A blanket "any reply stops the firm" would.** 70 multi-person firms sent some reply, but only 16 sent a real human one, so counting auto-replies pauses about 4x the firms needed (Strong).
- **Option A barely costs anything.** It only touches firms where someone actually answered: 23 of 1,477 people (1.6%) through 10-23. People at multi-person firms send an interested reply 0.5% of the time (5 of 940). Pausing 23 colleagues costs about 0.1 interested replies (Strong, small sample).
- **What it protects is the pipeline:** 9 interested replies across 6 campaigns. Smirnov: "Otherwise a colleague of the person who just said yes gets your step 3 that afternoon" (Medium).

---

## 5. How to build it (about a day; Judgment)

### Data

- **Firm identity is the Attio company record, never the email domain.** It must catch firms on 2 or more domains and replies from a domain we didn't email.
- **New fields on the Attio company:**
  - `outreach_hold_until` (date; blank means no hold)
  - `outreach_hold_reason` (select: positive, later, decision_maker_no, firm_stop)
  - `outreach_hold_source` (who replied, which lane, and the reply date)
- **On the person:** keep the existing per-person states. Never unsubscribe colleagues: unsubscribe is permanent and global.

### Check 1: before anyone is enrolled

- **Where:** in the planner's pick step (`tools/planner`) and again in `tools/ingest/dispatch.py`, right before a person is added to any campaign, email or LinkedIn.
- **What:** if the person's company has `outreach_hold_until` in the future, hold the pick with a new reason code (e.g. `dispatch:firm_hold`). It goes back to the bank, never to another lane.
- **Why both places:** HiFi and Keener were enrolled after the no. The plan can be hours old by dispatch time.

### Check 2: when a reply arrives

- **Where:** the fast reply path already classifies every reply (model intent, else Jev). See `tools/ingest/reply_agent.py`, `events.py`, and `tools/ingest/docs/fast-reply.md`.
- **What:**
  1. Map the reply type and the replier's level to the table in section 4.
  2. Set the company hold fields.
  3. Pause every colleague who is mid-sequence, in every campaign. Smartlead has `campaigns_holding(emails)` (`smartlead.py:1550`) and `pause_lead(cid, email)` (`:1569`). Also pause their LinkedIn engine enrollments.
  4. Log each pause.
- **Missing pieces:**
  - A company-to-colleagues lookup (Attio, or a pull of each campaign's leads).
  - A lead-level `resume_lead` for when a hold ends.
- **Never fire on:** out-of-office, auto-replies, bounces, or "left company".

### When a hold ends

- **A daily job** resumes paused colleagues whose company hold has expired, or holds them for the next batch if their sequence is stale. Prefer re-picking over resuming a 6-month-old sequence.
- **A positive hold ends** when the deal is closed in Attio (won or lost), not on a timer.

### Visibility

- **Slack:** each firm hold posts one line in the lead's thread, e.g. "Paused 3 colleagues at Prandi (President said stop), 6 months".
- **Reports:** the daily review lists the firms on hold and the people paused.

### Tests

- **One unit test per row of the section 4 table.**
- **Replays of the real cases:** Prandi, HiFi (enrolled after the no), Keener (different domain), Worcester (cross-lane yes), Pure (the out-of-office must not fire), Viza (positive).
- **A dry-run report first:** the people it would pause today, before any `--apply`.

---

## 6. Rollout

1. Luka picks A, B or C.
2. Build behind a switch (env flag, off by default). Run dry for one week and compare its would-pause list against what really happened.
3. Turn on Check 1 first, since it only affects new picks. Turn on Check 2 after that.
4. Later: decide whether replies to podcast, mentorship and content should feed the same rule. Under option A they do.

---

## 7. Open questions for Luka

1. Which option: A, B or C?
2. Hold lengths: 6 months after a decision-maker's no, and 90 days after a "later" with no date?
3. After a podcast yes, does sales wait until the episode airs, or until Luka says so?
4. Should a renter mix-up from an L1 count as a "human reply" for option B?

---

## 8. Snapshot of the 11 people mid-sequence (10-24 pull; left running per Luka, 10-25)

| Firm | Mid-sequence | Colleague's reply | What option A would do |
|---|---|---|---|
| Prandi | christine@, matt@prandiprop.com | President: "stop" | Pause, firm rests 6 months |
| HiFi | corinne@hifipm.com | L4: "No thanks" | Pause, 6 months |
| Structure | ahull@structureproperties.com | L4: "Stop" (mentorship) | Pause, 6 months |
| IPS | ewalters@incomepropertyspecialists.com | L4: "Not a fit for us right now" (content) | Pause, 6 months |
| Doorby | peter@doorby.com | L3: stop | Pause, 6 months |
| Raystone | acotten@raystoneinc.com | L3: stop | Pause, 6 months |
| Viza | jasmine@vizapropertymanagement.com | Tyler (L3): interested, then "live or AI agent?" | Pause; reach her through Tyler |
| Worcester | mhicks@wc-kc.com | Joel (L4): podcast yes | Pause; sales through Joel later |
| Portico | hrichardson@porticopm.com | Clint (L4): "try back next week" (10-06) | Pause; check someone went back to Clint |
| Resihome | mnewell@resihome.com | L1: "STOP" | Keep going (junior, personal) |

INPROGRESS was the status at the 10-24 pull. Viza's and Resihome's colleagues had received 0 emails since the reply.
