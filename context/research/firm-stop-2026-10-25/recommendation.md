**Answer:** best practice is not "stop the whole firm on any reply." The type of reply, and who sent it, decides what happens to their colleagues. That rule covers every lane.

**Your one action:** pick A, B or C at the bottom. It takes 2 minutes. I recommend A, which pauses 10 of the 11 people today.

Labels used below. **Strong** means our own data or vendor docs we checked. **Medium** means practitioners agree but publish no results. **Judgment** means it is my call.

**What the industry does**
- Stopping only the person who replied is the default in Smartlead, lemlist, ListKit and GMass. We run the default, so we are not an outlier. Most tools offer a firm-wide stop as a switch that starts off. (Strong)
- Practitioners split on whether any reply should stop the firm. lemlist, ListKit and MailFleet say pause the firm. Ink Persuasion, GMass and Protagnst say keep going. Ink's post title: "One Reply Should Not Stop Outreach to the Rest of the Company" (blog.inkpersuasion.com/one-reply-should-not-stop-account-outreach.html). None of them publish results. (Medium)
- Both camps agree on 3 things:
  - A yes stops cold emails to colleagues.
  - A no that speaks for the company stops the firm.
  - An out-of-office never counts. (Medium)

**The rule by reply type.** It applies to colleagues in every lane. "Decision-maker" means L3 head of leasing or ops, or L4 owner or C-suite. At an 11-250 firm the L3 is the buyer for a leasing tool. (Judgment)

| Reply | Person who replied | Colleagues | Evidence |
|---|---|---|---|
| Yes / interested / booked | Live thread | Stop cold emails now. Reach them through the replier, or name the replier openly. Paused until the deal is won or lost. | Medium. The length is judgment. |
| Question ("live or AI agent?") | Same as yes | Same as yes | Judgment |
| Later ("try back next week") | Pause to their date | Pause to the same date. With no date, 90 days. | Judgment. 60-90 days is a rule of thumb. |
| No or "not a fit for us" from a decision-maker | Stop | Stop the firm for 6 months | Judgment, one source (SalesDock: retry in "6 months") |
| No from an L1 or L2, personal | Stop | Keep going | Medium. Greenway: stop the firm only "when the reply speaks for the company" (greenway.ai/post/multi-threading-enterprise-accounts-cold/) |
| Stop / unsubscribe | Never email again | From a decision-maker, or worded for the firm: firm off for 6 months. Bare "stop" from an L1 or L2: keep going. | Replier: Strong. Firm part: Judgment. |
| Wrong person / referral | Stop, thank them | Send the named person one email that names who sent us | Medium |
| Out-of-office, auto-reply, left company, renter mix-up | Resumes later (Smartlead already does this) | No effect | Strong for out-of-office (Pure case below). Judgment for renter mix-ups. |

**Other lanes: always affected**
- 6 of the 18 colleagues who got emails after a reply were in a different lane from the replier. Example: Joel said "Yeah, sounds good" to the podcast invite, then his leasing agent got sales email 2. (Strong)
- A podcast or mentorship yes makes that lane the only lane at the firm. Sales comes later, through the guest. Sweet Fish starts the sales talk "days later," after the episode airs. No source talks about colleagues, so this part is my inference. (Judgment)
- Smartlead's own firm-wide switch can't do this, because it only sees one campaign. It would have caught 0 of our 35 real cases. We need our own check, matched on the Attio company rather than the email domain. 32 of 392 multi-person firms use 2 or more domains. (Strong)
- The check runs twice: before anyone is added to a sequence, and when a reply arrives. (Strong) Two people were added after a colleague had already said no:
  - HiFi's Managing Broker, 6.5 hours after the owner's "No thanks."
  - Keener's President, 3 days after a "Stop" that came from a different domain.
- My build estimate is about a day. Our code already has 2 of the 4 pieces it needs.

**The 11 people mid-sequence today.** Pause them in Smartlead, never unsubscribe: unsubscribe is permanent and applies to every campaign. Pausing takes about 15 minutes.
- **Top person said no or stop. Pause, firm rests 6 months:**
  - christine@prandiprop.com and matt@prandiprop.com (the President said "stop")
  - corinne@hifipm.com (the L4 said "No thanks")
  - ahull@structureproperties.com (the L4 said "Stop")
  - ewalters@incomepropertyspecialists.com (the L4 said "Not a fit for us right now")
- **Head of leasing said stop. Pause, 6 months:**
  - peter@doorby.com
  - acotten@raystoneinc.com
- **Someone said yes. Pause and go through them:**
  - jasmine@vizapropertymanagement.com. Tyler is our hot lead, and she hasn't been emailed since he replied.
  - mhicks@wc-kc.com (Joel's podcast yes)
- **Someone asked for time. Pause:**
  - hrichardson@porticopm.com. Clint said "try back next week" on 10-06. Please check that someone actually went back to him.
- **Keep going:**
  - mnewell@resihome.com. The "STOP" came from an L1, and no email has gone out since.

**Does this hamstring us? Mostly no.**
- It only touches firms where someone actually answered. That was 23 of the 1,477 people (1.6%) in our sales and podcast campaigns through 10-23. (Strong)
- What we give up is small. People at multi-person firms send an interested reply 0.5% of the time (5 of 940). Pausing 23 colleagues costs about 0.1 interested replies, and probably less. (Strong, small sample)
- Continuing showed no gain. After a colleague replied, 18 people got 27 more emails. We can credit 0 replies to those emails, and there were 0 stops and 0 unsubscribes. That doesn't prove it was harmless: with 0 stops from 12 people, the real stop rate could still be as high as 26.5%. (Strong, but too small to decide on)
- What the rule protects is the whole pipeline: 9 interested replies across 6 campaigns. Smirnov's reason to stop on the first reply: "Otherwise a colleague of the person who just said yes gets your step 3 that afternoon" (smirnovartem.com/blog/contacts-per-company-outbound). (Medium)
- **Where you're right:** "any reply stops the firm" would hurt.
  - 70 multi-person firms sent some reply, counting auto-replies, but only 16 sent a real human one. Stopping on any reply would pause about 4x the firms needed.
  - At Pure Real Estate, the President's podcast invite went out 38 minutes after her leasing agent's out-of-office. A rule counting auto-replies would have blocked it, and she later replied "tell me more about your podcast." (Strong)

**Decision: how far does a "no" or "stop" reach?**
- **A (recommended):** these pause the whole firm in every lane:
  - any yes, question or "later," from anyone
  - any no or stop from an L3 or L4

  A junior's personal no only stops that person. Auto-replies never count. Today: pause 10 of 11.
- **B:** any human reply pauses the firm in every lane for 90 days, and we un-pause colleagues by hand. It is the simplest and safest, but we lose the colleagues of juniors who said no. Today: pause all 11.
- **C:** only a yes, question or "later" pauses the firm. A no or stop stops just that person, like today. This keeps the most emails going, but leaves the President-"stop" case as it is. Today: pause 3 (Viza, Worcester, Portico).

Next: reply A, B or C.