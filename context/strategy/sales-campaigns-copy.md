# Sales campaigns — the 8 use-case drafts, full copy

Working doc for the copy rework · pulled live from Instantly 2026-09-05.
All 8: Draft status, 1 email step, 2 A/B variants, {{accountSignature}}
sign-off, BCC crm@naironai.com, dedicated sender pools, 7-day 9-18 Detroit.

**Known issues going into the rework** (from review 2026-09-04):
1. No follow-ups anywhere. One email per campaign, no bump, no breakup.
2. Shared opener "I'll keep this real. This is a cold email." across all 8
   and shared subject "Results or it's on us" on every variant A. A prospect
   receiving two of these sees the template instantly.
3. Every body assumes "a 3,000-unit portfolio". Wrong for half the ICP
   (11-50 employee firms run hundreds of doors, not thousands).
4. Copy predates the `human-copy` rules (em dashes are absent, good, but
   the register is pitch-deck, not coffee).
5. Guarantee numbers vary between variants of the same campaign ($8,000
   first month vs $25,000 in three months in dom-owner-report).

**Rules added 2026-09-05 (Luka):**
- Every capability claim is past tense + social proof: "for a PM firm out of
  philly we built an ai system that..." never "we build an ai system that".
  Lowercase "philly", lowercase "ai system".
- Savings-led copy is for L3/L4 buyers. L2s (leasing managers, maintenance
  supervisors) don't care about company savings; they want to manage their
  people better. Match the pitch to the level or re-target the campaign.

Edit copy inline under each campaign. Anything you strike or rewrite becomes
a `human-copy` rule like the podcast pass did.


---

## Leasing/l3/department-head/11-250/speed-to-lead

*(was `Leasing/l2/manager/...` — re-targeted 2026-09-05: L2 leasing managers don't buy on company savings, they want to run their agents better; savings-led copy belongs with the department head. Rename in Instantly on push.)*

**Persona:** Leasing Department Head (L3: Director of Leasing, Head of Leasing, VP Leasing) · **Companies:** 11-250 PM firms, both sub-niches · id `605e5bfd-260c-4c71-89c2-f1be08fb03a7`


**Variant A · subject:** Results or it's on us, {{firstName}}


> Hey {{firstName}},
>
> I'll keep this real. This is a cold email.
>
> 51% of leasing calls go missed, and if you take more than 90 minutes to call back, that lead is already gone and the unit sits empty on your dime.
>
> For a PM firm out of philly we built an ai system that answers every call, text, and chat instantly and books the tour. On your portfolio of 3,000-units, that's $110,000 to $230,000 a year in rent that stops sitting empty.
>
> If we don't save you $30,000 or more in the three months, you don't owe us a cent.
>
> Can I send a short video on how this works?
>
> {{accountSignature}}


---

**Variant B · subject:** Nobody answered the phone, {{firstName}}


> Hey {{firstName}},
>
> We called 6 property management companies in {{location}} about a vacant unit. Every chat bot replied right away, but every phone call just rang out, and that lead is now renting somewhere else.
>
> We built an ai system for a philly PM firm that answers every call, text, and chat instantly and books the tour. On a 3,000-unit portfolio, that's $110,000 to $230,000 a year in rent that stops sitting empty.
>
> If we don't save you $30,000 or more in the three months, you don't owe us a cent.
>
> Can I send a short video on how this works?
>
> {{accountSignature}}


---

## Leasing/l2/manager/11-250/dom-owner-report

**Persona:** Leasing Manager (L2) · **Companies:** 11-250 PM firms, THIRD-PARTY ONLY (owner-facing) · id `63578018-9440-4990-8a2b-2dc9c0257c34`


**Variant A · subject:** Results or it's on us, {{firstName}}


> Hey {{firstName}},
>
> I'll keep this real. This is a cold email.
>
> We just helped a PM company in {{personalization}} cut their average days vacancy by 5 days/mo by simply keeping the owner in the loop more often.
>
> However with each listing agent handling 60 vacant listings it was impossible to do market research and pull comps for the owners.
>
> That's when we built an ai system that flags stale listings, pulls comps, and rolls it into the owner's report automatically. On a 3,000-unit portfolio, cutting vacancy by 5 days a turn is worth $110,000 to $230,000 a year.
>
> If we don't save you $8,000 or more in the first month, you don't owe us a cent.
>
> Can I send a short video on how this works?
>
> {{accountSignature}}


---

**Variant B · subject:** The owner asked first, {{firstName}}


> Hey {{firstName}},
>
> We talked to 6 property management companies in {{location}}. Every one had lost a client because a unit sat past the 41-day average and nobody said a word, until the owner finally asked why.
>
> For a property management company in philly we built an ai system that flags stale listings, pulls comps, and rolls it into the owner's report automatically. On a 3,000-unit portfolio, cutting vacancy by 5 days a turn is worth $110,000 to $230,000 a year.
>
> If we don't save you $25,000 or more in the three months, you don't owe us a cent.
>
> Can I send a short video on how this works?
>
> {{accountSignature}}


---

## Leasing/l2/manager/11-250/applicant-screening

**Persona:** Leasing Manager (L2) · **Companies:** 11-250 PM firms, both sub-niches · id `214f94eb-f26a-4e87-a3a1-e99ab68e5af2`


**Variant A · subject:** Results or it's on us, {{firstName}}


> Hey {{firstName}},
>
> I'll keep this real. This is a cold email.
>
> 70% of PM companies have seen more fake rental applications in the last 6 months, and fake pay stubs can fool anyone these days with AI.
>
> One bad placement can cost up to $8,000 - $15,000 in evictions and cleanup.
>
> A PM firm out of philly had us build an ai system that verifies income straight from the source, not the document.
>
> Avoiding just 5 bad placements on a 3,000-unit portfolio can save $40,000 to $75,000 per year.
>
> Can I send a short video on how this works?
>
> {{accountSignature}}


---

**Variant B · subject:** That pay stub was fake, {{firstName}}


> Hey {{firstName}},
>
> We recently audited 6 property management companies in {{location}}.
>
> Every one had been fooled by a fake AI generated pay stub recently, and the eviction that followed cost $8,000 to $15,000 to clean up.
>
> For a PM firm out of philly we built an ai system that verifies income straight from the source, not the document - avoiding just 5 bad placements on a 3,000-unit portfolio can save $40,000 to $75,000 per year.
>
> If we don't save you 76 bad placements or more in the three months, you don't owe us a cent.
>
> Can I send a short video on how this works?
>
> {{accountSignature}}


---

## Ops/l3/ops-leader/11-250/owner-reporting

**Persona:** Ops leader (L3: Dir of PM, Dir/VP Ops, GM) · **Companies:** 11-250 PM firms, THIRD-PARTY ONLY (owner-facing) · id `f82b0b6c-949b-41e0-ae1f-52d7dcf40da8`


**Variant A · subject:** Results or it's on us, {{firstName}}


> Hey {{firstName}},
>
> I'll keep this real. This is a cold email.
>
> Owner statements still get built by hand, about 3 hours per owner every month, pulling numbers into spreadsheets and templated PDFs. On a 3,000-unit portfolio with roughly 300 owners, that's 900 hours a month spent on paperwork instead of managing.
>
> We built an ai system for a philly PM firm that auto-assembles the report from data you already have. That's enough time back to manage 300 more units without hiring anyone new.
>
> If each of your PMs aren't managing 50 more units in the first 3 months, you don't owe us a cent.
>
> Can I send a short video on how this works?
>
> {{accountSignature}}


---

**Variant B · subject:** Your owner report took 3 hours, {{firstName}}


> Hey {{firstName}},
>
> We talked to 6 property management companies in {{location}}. Every one spent about 3 hours per owner building spreadsheets and templated PDFs by hand, adding up to 900 hours a month across a 3,000-unit portfolio.
>
> For a property management company in philly we built an ai system that auto-assembles the report from data you already have. That's enough time back to manage 300 more units without hiring anyone new.
>
> If each of your PMs aren't managing 50 more units in the first 3 months, you don't owe us a cent.
>
> Can I send a short video on how this works?
>
> {{accountSignature}}


---

## Ops/l3/ops-leader/11-250/triage-escalation

**Persona:** Ops leader (L3) · **Companies:** 11-250 PM firms, both sub-niches · id `e291b272-b702-4d7d-aea0-65c7402bd079`


**Variant A · subject:** Results or it's on us, {{firstName}}


> Hey {{firstName}},
>
> I'll keep this real. This is a cold email.
>
> Every email, ticket, and lease violation lands in one inbox, and your PM sorts urgent from routine on all of it, 10 hours a week before they've managed a single property.
>
> A PM firm out of philly had us build an ai system that routes routine items automatically and only surfaces what crosses a real threshold. Freeing up that time is enough for one PM to carry 5 to 10 more units.
>
> If each of your PMs aren't managing 100 more units in the first 3 months, you don't owe us a cent.
>
> Can I send a short video on how this works?
>
> {{accountSignature}}


---

**Variant B · subject:** Your PM is a human inbox filter, {{firstName}}


> Hey {{firstName}},
>
> We talked to 6 property management companies in {{location}}. Every one had a PM spending 10 hours a week sorting urgent from routine before actually managing a single property.
>
> For a PM firm out of philly we built an ai system that routes routine items automatically and only surfaces what crosses a real threshold. Freeing up that time is enough for one PM to carry 5 to 10 more units.
>
> If each of your PMs aren't managing 100 more units in the first 3 months, you don't owe us a cent.
>
> Can I send a short video on how this works?
>
> {{accountSignature}}


---

## Maintenance/l2/supervisor/11-250/omnichannel-triage

**Persona:** Maintenance Supervisor (L2) · **Companies:** 11-250 PM firms, both sub-niches · id `c40f9808-dc8e-4353-9221-34dc782d2908`


**Variant A · subject:** Results or it's on us, {{firstName}}


> Hey {{firstName}},
>
> I'll keep this real. This is a cold email.
>
> Every maintenance call still gets typed into the PMS by hand, and someone has to keep an eye on each one to figure out if it's an emergency or just routine.
>
> That's hours burned every day before a vendor's even been called.
>
> We built an ai system for a philly PM firm that logs every request straight into your PMS and flags emergencies on the spot.
>
> That's enough time back to run maintenance on 300 more doors without hiring anyone.
>
> If we don't put $5,000 or more back in coordinator time in the first month, you don't owe us a cent.
>
> Can I send a short video on how this works?
>
> {{accountSignature}}


---

**Variant B · subject:** Still typing calls into tickets, {{firstName}}?


> Hey {{firstName}},
>
> We audited 6 property management companies in {{location}} last quarter.
>
> Every one had a coordinator hand-typing calls and emails into the PMS, eyeballing each one to guess if it's urgent.
>
> For a property management company in philly we built an ai system that logs every request straight into your PMS and flags emergencies on the spot.
>
> That's enough time back to run maintenance on 300 more doors without hiring anyone.
>
> If we don't put $5,000 or more back in coordinator time in the first month, you don't owe us a cent.
>
> Can I send a short video on how this works?
>
> {{accountSignature}}


---

## Maintenance/l2/supervisor/11-250/vendor-follow-up

**Persona:** Maintenance Supervisor (L2) · **Companies:** 11-250 PM firms, both sub-niches · id `430b8fd6-a128-448b-b911-d4b03cb2dfb4`


**Variant A · subject:** Results or it's on us, {{firstName}}


> Hey {{firstName}},
>
> I'll keep this real. This is a cold email.
>
> 46% of residents don't renew because of slow maintenance, and your coordinator is stuck calling vendors, syncing schedules, and chasing status just to find out if a job got done, all manually by phone and text.
>
> A PM firm out of philly had us build an ai system that dispatches the right vendor automatically and tracks the job through to done.
>
> That's enough time back to run maintenance on 300 more doors without hiring anyone.
>
> If we don't put $5,000 or more back in coordinator time in the first month, you don't owe us a cent.
>
> Can I send a short video on how this works?
>
> {{accountSignature}}


---

**Variant B · subject:** Did the vendor even show up, {{firstName}}?


> Hey {{firstName}},
>
> We audited 6 property management companies in {{location}} last quarter.
>
> 46% of residents that left didn't renew because of slow maintenance, and every coordinator we spoke to was still calling vendors and chasing status by hand.
>
> For a PM firm out of philly we built an ai system that dispatches the right vendor automatically and tracks the job through to done.
>
> That's enough time back to run maintenance on 300 more doors without hiring anyone.
>
> If we don't put $5,000 or more back in coordinator time in the first month, you don't owe us a cent.
>
> Can I send a short video on how this works?
>
> {{accountSignature}}


---

## Maintenance/l2/supervisor/11-250/invoice-intake

**Persona:** Maintenance Supervisor (L2) · **Companies:** 11-250 PM firms, both sub-niches · id `1eb321b2-6b74-4762-93ff-4e6ee4331b74`


**Variant A · subject:** Results or it's on us, {{firstName}}


> Hey {{firstName}},
>
> I'll keep this real. This is a cold email.
>
> Every vendor invoice still gets matched to its work order by hand and routed for approval by whoever remembers to check.
>
> That's hours a week your PM spends on paperwork instead of properties, and mismatched invoices still slip through more than anyone wants to admit.
>
> We built an ai system for a philly PM firm that matches invoices to work orders automatically and routes them to the one that needs to sign off. That's enough time back to run maintenance on 300 more doors without hiring anyone.
>
> If we don't put $5,000 or more back in approval time in the first month, you don't owe us a cent.
>
> Can I send a short video on how this works?
>
> {{accountSignature}}


---

**Variant B · subject:** Who approved that invoice, {{firstName}}?


> Hey {{firstName}},
>
> We talked to 6 property management companies in {{location}}. Every one had a PM manually matching vendor invoices to work orders and chasing down who needed to sign off.
>
> For a property management company in philly we built an ai system that matches invoices to work orders automatically and routes them for approval based on who's authorized to sign off. That's enough time back to run maintenance on 300 more doors without hiring anyone.
>
> If we don't put $5,000 or more back in approval time in the first month, you don't owe us a cent.
>
> Can I send a short video on how this works?
>
> {{accountSignature}}
