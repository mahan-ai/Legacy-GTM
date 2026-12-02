# Campaign copy review — 2026-09-15

Read-only review of every campaign on the Campaigns tab of the Outreach Planner, as configured in Instantly right now. One section per campaign, in tab order, grouped by approach. Nothing here was written to Instantly or the sheet. Copy is rendered verbatim (HTML `<div>`/`<br>` converted to line breaks only — no rewording).

Source: `tools/ingest/campaign_reconcile.read_tab`/`tab_rows` for the tab (35 non-blank rows), `tools/ingest/dispatch.Instantly.campaign` for each campaign's live Instantly config, `tools/ingest/preflight.judge_campaign` (called with `accounts=None`, so sender-name checks are unverified flags, never failures).

## Sales campaigns

### sales/Ops/L4/Owner/11-250/owner-reporting

Instantly id: `5e2a4bb7-d598-4623-b6c0-e67f6c65db74`  
Tab row 2 · target_level `L4` · persona `Owner` · use-case `owner-reporting` · live column `TRUE`

| field | value |
|---|---|
| status | Draft (0) |
| senders | 57 |
| bcc_list | luka+crm@riverwelldata.com |
| text_only | True |
| daily_limit | 10000 |
| email_gap | 12 |
| delays per step | [0] |
| schedule window / timezone | 09:00–18:00 / America/Detroit |
| required vars (tab) | firstName, location |
| variables copy actually uses | accountSignature, firstName, location |
| variables outside the known set | (none) |

judge_campaign flags: preflight:draft_needs_activation; sender names not checked: accounts could not be fetched

**Step 1** (delay 0d)

_Variant 1_
```
Subject: Results or it's on us, {{firstName}}

Hey {{firstName}},

I'll keep this real. This is a cold email.

Owner statements still get built by hand, about 3 hours per owner every month, pulling numbers into spreadsheets and templated PDFs. On a 3,000-unit portfolio with roughly 300 owners, that's 900 hours a month spent on paperwork instead of managing.

We build an AI system that auto-assembles the report from data you already have. That's enough time back to manage 300 more units without hiring anyone new.

If each of your PMs aren't managing 50 more units in the first 3 months, you don't owe us a cent.

Can I send a short video on how this works?

{{accountSignature}}
```

_Variant 2_
```
Subject: Your owner report took 3 hours, {{firstName}}

Hey {{firstName}},

We talked to 6 property management companies in {{location}}. Every one spent about 3 hours per owner building spreadsheets and templated PDFs by hand, adding up to 900 hours a month across a 3,000-unit portfolio.

We build an AI system that auto-assembles the report from data you already have. That's enough time back to manage 300 more units without hiring anyone new.

If each of your PMs aren't managing 50 more units in the first 3 months, you don't owe us a cent.

Can I send a short video on how this works?

{{accountSignature}}
```

### sales/Ops/L4/Owner/11-250/triage-escalation

Instantly id: `a49f2323-90f7-4ff1-bf80-1bd3b821fc03`  
Tab row 3 · target_level `L4` · persona `Owner` · use-case `triage-escalation` · live column `TRUE`

| field | value |
|---|---|
| status | Draft (0) |
| senders | 57 |
| bcc_list | luka+crm@riverwelldata.com |
| text_only | True |
| daily_limit | 10000 |
| email_gap | 12 |
| delays per step | [0] |
| schedule window / timezone | 09:00–18:00 / America/Detroit |
| required vars (tab) | firstName, location |
| variables copy actually uses | accountSignature, firstName, location |
| variables outside the known set | (none) |

judge_campaign flags: preflight:draft_needs_activation; sender names not checked: accounts could not be fetched

**Step 1** (delay 0d)

_Variant 1_
```
Subject: Results or it's on us, {{firstName}}

Hey {{firstName}},

I'll keep this real. This is a cold email.

Every email, ticket, and lease violation lands in one inbox, and your PM sorts urgent from routine on all of it, 10 hours a week before they've managed a single property.

We build an AI system that routes routine items automatically and only surfaces what crosses a real threshold. Freeing up that time is enough for one PM to carry 5 to 10 more units.

If each of your PMs aren't managing 100 more units in the first 3 months, you don't owe us a cent.

Can I send a short video on how this works?

{{accountSignature}}
```

_Variant 2_
```
Subject: Your PM is a human inbox filter, {{firstName}}

Hey {{firstName}},

We talked to 6 property management companies in {{location}}. Every one had a PM spending 10 hours a week sorting urgent from routine before actually managing a single property.

We build an AI system that routes routine items automatically and only surfaces what crosses a real threshold. Freeing up that time is enough for one PM to carry 5 to 10 more units.

If each of your PMs aren't managing 100 more units in the first 3 months, you don't owe us a cent.

Can I send a short video on how this works?

{{accountSignature}}
```

### sales/Leasing/L4/Owner/11-250/owner-report

Instantly id: `8cfb6e31-c848-44f8-a4e7-660d4c6cee86`  
Tab row 4 · target_level `L4` · persona `Owner` · use-case `owner-report` · live column `TRUE`

| field | value |
|---|---|
| status | Draft (0) |
| senders | 57 |
| bcc_list | luka+crm@riverwelldata.com |
| text_only | True |
| daily_limit | 10000 |
| email_gap | 12 |
| delays per step | [0] |
| schedule window / timezone | 09:00–18:00 / America/Detroit |
| required vars (tab) | firstName, location |
| variables copy actually uses | accountSignature, firstName, location |
| variables outside the known set | (none) |

judge_campaign flags: preflight:draft_needs_activation; sender names not checked: accounts could not be fetched

**Step 1** (delay 0d)

_Variant 1_
```
Subject: Results or it's on us, {{firstName}}

Hey {{firstName}},

I'll keep this real. This is a cold email.

We just helped a PM company in {{location}} cut their average days vacancy by 5 days/mo by simply keeping the owner in the loop more often.

However with each listing agent handling 60 vacant listings it was impossible to do market research and pull comps for the owners.

We built an AI system that flags stale listings, pulls comps, and rolls it into the owner's report automatically. On a 3,000-unit portfolio, cutting vacancy by 5 days a turn is worth $110,000 to $230,000 a year.

If we don't save you $8,000 or more in the first month, you don't owe us a cent.

Can I send a short video on how this works?

{{accountSignature}}
```

_Variant 2_
```
Subject: The owner asked first, {{firstName}}

Hey {{firstName}},

We talked to 6 property management companies in {{location}}. Every one had lost a client because a unit sat past the 41-day average and nobody said a word, until the owner finally asked why.

We build an AI system that flags stale listings, pulls comps, and rolls it into the owner's report automatically. On a 3,000-unit portfolio, cutting vacancy by 5 days a turn is worth $110,000 to $230,000 a year.

If we don't save you $25,000 or more in the three months, you don't owe us a cent.

Can I send a short video on how this works?

{{accountSignature}}
```

### sales/Leasing/L4/Owner/11-250/speed-to-lead

Instantly id: `4c196d5b-77aa-4e4f-b2ba-9ed5c3947b09`  
Tab row 5 · target_level `L4` · persona `Owner` · use-case `speed-to-lead` · live column `TRUE`

| field | value |
|---|---|
| status | Draft (0) |
| senders | 57 |
| bcc_list | luka+crm@riverwelldata.com |
| text_only | True |
| daily_limit | 10000 |
| email_gap | 12 |
| delays per step | [0] |
| schedule window / timezone | 09:00–18:00 / America/Detroit |
| required vars (tab) | (none listed) |
| variables copy actually uses | accountSignature, firstName, location |
| variables outside the known set | (none) |

judge_campaign flags: preflight:draft_needs_activation; sender names not checked: accounts could not be fetched

**Step 1** (delay 0d)

_Variant 1_
```
Subject: Results or it's on us, {{firstName}}

Hey {{firstName}},

I'll keep this real. This is a cold email.

51% of leasing calls go missed, and if you take more than 90 minutes to call back, that lead is already gone and the unit sits empty on your dime.

We build an AI system that answers every call, text, and chat instantly and books the tour. On your portfolio of 3,000-units, that's $110,000 to $230,000 a year in rent that stops sitting empty.

If we don't save you $30,000 or more in the three months, you don't owe us a cent.

Can I send a short video on how this works?

{{accountSignature}}
```

_Variant 2_
```
Subject: Nobody answered the phone, {{firstName}}

Hey {{firstName}},

We called 6 property management companies in {{location}} about a vacant unit. Every chat bot replied right away, but every phone call just rang out, and that lead is now renting somewhere else.

We build an AI system that answers every call, text, and chat instantly and books the tour. On a 3,000-unit portfolio, that's $110,000 to $230,000 a year in rent that stops sitting empty.

If we don't save you $30,000 or more in the three months, you don't owe us a cent.

Can I send a short video on how this works?

{{accountSignature}}
```

### sales/Leasing/L4/Owner/11-250/applicant-screening

Instantly id: `c290424d-f395-432c-96a9-581fe99afb36`  
Tab row 6 · target_level `L4` · persona `Owner` · use-case `applicant-screening` · live column `TRUE`

| field | value |
|---|---|
| status | Draft (0) |
| senders | 57 |
| bcc_list | luka+crm@riverwelldata.com |
| text_only | True |
| daily_limit | 10000 |
| email_gap | 12 |
| delays per step | [0] |
| schedule window / timezone | 09:00–18:00 / America/Detroit |
| required vars (tab) | (none listed) |
| variables copy actually uses | accountSignature, firstName, location |
| variables outside the known set | (none) |

judge_campaign flags: preflight:draft_needs_activation; sender names not checked: accounts could not be fetched

**Step 1** (delay 0d)

_Variant 1_
```
Subject: Results or it's on us, {{firstName}}

Hey {{firstName}},

I'll keep this real. This is a cold email.

70% of PM companies have seen more fake rental applications in the last 6 months, and fake pay stubs can fool anyone these days with AI.

One bad placement can cost up to $8,000 - $15,000 in evictions and cleanup.

We build an AI system that verifies income straight from the source, not the document.

Avoiding just 5 bad placements on a 3,000-unit portfolio can save $40,000 to $75,000 per year.

Can I send a short video on how this works?

{{accountSignature}}
```

_Variant 2_
```
Subject: That pay stub was fake, {{firstName}}

Hey {{firstName}},

We recently audited 6 property management companies in {{location}}.

Every one had been fooled by a fake AI generated pay stub recently, and the eviction that followed cost $8,000 to $15,000 to clean up.

We build an AI system that verifies income straight from the source, not the document - avoiding just 5 bad placements on a 3,000-unit portfolio can save $40,000 to $75,000 per year.

If we don't save you 76 bad placements or more in the three months, you don't owe us a cent.

Can I send a short video on how this works?

{{accountSignature}}
```

### sales/Maintenance/L4/Owner/11-250/omnichannel-triage

Instantly id: `28d5ec8d-3c63-48f1-b9e8-f2d395ddab4b`  
Tab row 7 · target_level `L4` · persona `Owner` · use-case `omnichannel-triage` · live column `TRUE`

| field | value |
|---|---|
| status | Draft (0) |
| senders | 57 |
| bcc_list | luka+crm@riverwelldata.com |
| text_only | True |
| daily_limit | 10000 |
| email_gap | 12 |
| delays per step | [0] |
| schedule window / timezone | 09:00–18:00 / America/Detroit |
| required vars (tab) | (none listed) |
| variables copy actually uses | accountSignature, firstName, location |
| variables outside the known set | (none) |

judge_campaign flags: preflight:draft_needs_activation; sender names not checked: accounts could not be fetched

**Step 1** (delay 0d)

_Variant 1_
```
Subject: Results or it's on us, {{firstName}}

Hey {{firstName}},

I'll keep this real. This is a cold email.

Every maintenance call still gets typed into the PMS by hand, and someone has to keep an eye on each one to figure out if it's an emergency or just routine.

That's hours burned every day before a vendor's even been called.

We build an AI system that logs every request straight into your PMS and flags emergencies on the spot.

That's enough time back to run maintenance on 300 more doors without hiring anyone.

If we don't put $5,000 or more back in coordinator time in the first month, you don't owe us a cent.

Can I send a short video on how this works?

{{accountSignature}}
```

_Variant 2_
```
Subject: Still typing calls into tickets, {{firstName}}?

Hey {{firstName}},

We audited 6 property management companies in {{location}} last quarter.

Every one had a coordinator hand-typing calls and emails into the PMS, eyeballing each one to guess if it's urgent.

We build an AI system that logs every request straight into your PMS and flags emergencies on the spot.

That's enough time back to run maintenance on 300 more doors without hiring anyone.

If we don't put $5,000 or more back in coordinator time in the first month, you don't owe us a cent.

Can I send a short video on how this works?

{{accountSignature}}
```

### sales/Maintenance/L4/Owner/11-250/vendor-follow-up

Instantly id: `ef070fdd-96f6-4f8f-87ad-8594df7f0bd2`  
Tab row 8 · target_level `L4` · persona `Owner` · use-case `vendor-follow-up` · live column `TRUE`

| field | value |
|---|---|
| status | Draft (0) |
| senders | 57 |
| bcc_list | luka+crm@riverwelldata.com |
| text_only | True |
| daily_limit | 10000 |
| email_gap | 12 |
| delays per step | [0] |
| schedule window / timezone | 09:00–18:00 / America/Detroit |
| required vars (tab) | (none listed) |
| variables copy actually uses | accountSignature, firstName, location |
| variables outside the known set | (none) |

judge_campaign flags: preflight:draft_needs_activation; sender names not checked: accounts could not be fetched

**Step 1** (delay 0d)

_Variant 1_
```
Subject: Results or it's on us, {{firstName}}

Hey {{firstName}},

I'll keep this real. This is a cold email.

46% of residents don't renew because of slow maintenance, and your coordinator is stuck calling vendors, syncing schedules, and chasing status just to find out if a job got done, all manually by phone and text.

We build an AI system that dispatches the right vendor automatically and tracks the job through to done.

That's enough time back to run maintenance on 300 more doors without hiring anyone.

If we don't put $5,000 or more back in coordinator time in the first month, you don't owe us a cent.

Can I send a short video on how this works?

{{accountSignature}}
```

_Variant 2_
```
Subject: Did the vendor even show up, {{firstName}}?

Hey {{firstName}},

We audited 6 property management companies in {{location}} last quarter.

46% of residents that left didn't renew because of slow maintenance, and every coordinator we spoke to was still calling vendors and chasing status by hand.

We build an AI system that dispatches the right vendor automatically and tracks the job through to done.

That's enough time back to run maintenance on 300 more doors without hiring anyone.

If we don't put $5,000 or more back in coordinator time in the first month, you don't owe us a cent.

Can I send a short video on how this works?

{{accountSignature}}
```

### sales/Maintenance/L4/Owner/11-250/invoice-intake

Instantly id: `20923531-a7ab-4414-be72-09d1dece9ddf`  
Tab row 9 · target_level `L4` · persona `Owner` · use-case `invoice-intake` · live column `TRUE`

| field | value |
|---|---|
| status | Draft (0) |
| senders | 57 |
| bcc_list | luka+crm@riverwelldata.com |
| text_only | True |
| daily_limit | 10000 |
| email_gap | 12 |
| delays per step | [0] |
| schedule window / timezone | 09:00–18:00 / America/Detroit |
| required vars (tab) | (none listed) |
| variables copy actually uses | accountSignature, firstName, location |
| variables outside the known set | (none) |

judge_campaign flags: preflight:draft_needs_activation; sender names not checked: accounts could not be fetched

**Step 1** (delay 0d)

_Variant 1_
```
Subject: Results or it's on us, {{firstName}}

Hey {{firstName}},

I'll keep this real. This is a cold email.

Every vendor invoice still gets matched to its work order by hand and routed for approval by whoever remembers to check.

That's hours a week your PM spends on paperwork instead of properties, and mismatched invoices still slip through more than anyone wants to admit.

We build an AI system that matches invoices to work orders automatically and routes them to the one that needs to sign off. That's enough time back to run maintenance on 300 more doors without hiring anyone.

If we don't put $5,000 or more back in approval time in the first month, you don't owe us a cent.

Can I send a short video on how this works?

{{accountSignature}}
```

_Variant 2_
```
Subject: Who approved that invoice, {{firstName}}?

Hey {{firstName}},

We talked to 6 property management companies in {{location}}. Every one had a PM manually matching vendor invoices to work orders and chasing down who needed to sign off.

We build an AI system that matches invoices to work orders automatically and routes them for approval based on who's authorized to sign off. That's enough time back to run maintenance on 300 more doors without hiring anyone.

If we don't put $5,000 or more back in approval time in the first month, you don't owe us a cent.

Can I send a short video on how this works?

{{accountSignature}}
```

### sales/Ops/L3/Head/11-250/owner-reporting

Instantly id: `f82b0b6c-949b-41e0-ae1f-52d7dcf40da8`  
Tab row 10 · target_level `L3` · persona `Head` · use-case `owner-reporting` · live column `TRUE`

| field | value |
|---|---|
| status | Draft (0) |
| senders | 57 |
| bcc_list | luka+crm@riverwelldata.com |
| text_only | True |
| daily_limit | 10000 |
| email_gap | 12 |
| delays per step | [0] |
| schedule window / timezone | 09:00–18:00 / America/Detroit |
| required vars (tab) | firstName, location |
| variables copy actually uses | accountSignature, firstName, location |
| variables outside the known set | (none) |

judge_campaign flags: preflight:draft_needs_activation; sender names not checked: accounts could not be fetched

**Step 1** (delay 0d)

_Variant 1_
```
Subject: Results or it's on us, {{firstName}}

Hey {{firstName}},

I'll keep this real. This is a cold email.

Owner statements still get built by hand, about 3 hours per owner every month, pulling numbers into spreadsheets and templated PDFs. On a 3,000-unit portfolio with roughly 300 owners, that's 900 hours a month spent on paperwork instead of managing.

We build an AI system that auto-assembles the report from data you already have. That's enough time back to manage 300 more units without hiring anyone new.

If each of your PMs aren't managing 50 more units in the first 3 months, you don't owe us a cent.

Can I send a short video on how this works?

{{accountSignature}}
```

_Variant 2_
```
Subject: Your owner report took 3 hours, {{firstName}}

Hey {{firstName}},

We talked to 6 property management companies in {{location}}. Every one spent about 3 hours per owner building spreadsheets and templated PDFs by hand, adding up to 900 hours a month across a 3,000-unit portfolio.

We build an AI system that auto-assembles the report from data you already have. That's enough time back to manage 300 more units without hiring anyone new.

If each of your PMs aren't managing 50 more units in the first 3 months, you don't owe us a cent.

Can I send a short video on how this works?

{{accountSignature}}
```

### sales/Ops/L3/Head/11-250/triage-escalation

Instantly id: `e291b272-b702-4d7d-aea0-65c7402bd079`  
Tab row 11 · target_level `L3` · persona `Head` · use-case `triage-escalation` · live column `TRUE`

| field | value |
|---|---|
| status | Draft (0) |
| senders | 57 |
| bcc_list | luka+crm@riverwelldata.com |
| text_only | True |
| daily_limit | 10000 |
| email_gap | 12 |
| delays per step | [0] |
| schedule window / timezone | 09:00–18:00 / America/Detroit |
| required vars (tab) | firstName, location |
| variables copy actually uses | accountSignature, firstName, location |
| variables outside the known set | (none) |

judge_campaign flags: preflight:draft_needs_activation; sender names not checked: accounts could not be fetched

**Step 1** (delay 0d)

_Variant 1_
```
Subject: Results or it's on us, {{firstName}}

Hey {{firstName}},

I'll keep this real. This is a cold email.

Every email, ticket, and lease violation lands in one inbox, and your PM sorts urgent from routine on all of it, 10 hours a week before they've managed a single property.

We build an AI system that routes routine items automatically and only surfaces what crosses a real threshold. Freeing up that time is enough for one PM to carry 5 to 10 more units.

If each of your PMs aren't managing 100 more units in the first 3 months, you don't owe us a cent.

Can I send a short video on how this works?

{{accountSignature}}
```

_Variant 2_
```
Subject: Your PM is a human inbox filter, {{firstName}}

Hey {{firstName}},

We talked to 6 property management companies in {{location}}. Every one had a PM spending 10 hours a week sorting urgent from routine before actually managing a single property.

We build an AI system that routes routine items automatically and only surfaces what crosses a real threshold. Freeing up that time is enough for one PM to carry 5 to 10 more units.

If each of your PMs aren't managing 100 more units in the first 3 months, you don't owe us a cent.

Can I send a short video on how this works?

{{accountSignature}}
```

### sales/Leasing/L3/Head/11-250/owner-report

Instantly id: `46c7c60e-d157-49e6-a834-d91f6ca1f383`  
Tab row 12 · target_level `L3` · persona `Head` · use-case `owner-report` · live column `TRUE`

| field | value |
|---|---|
| status | Draft (0) |
| senders | 57 |
| bcc_list | luka+crm@riverwelldata.com |
| text_only | True |
| daily_limit | 10000 |
| email_gap | 12 |
| delays per step | [0] |
| schedule window / timezone | 09:00–18:00 / America/Detroit |
| required vars (tab) | firstName, location |
| variables copy actually uses | accountSignature, firstName, location |
| variables outside the known set | (none) |

judge_campaign flags: preflight:draft_needs_activation; sender names not checked: accounts could not be fetched

**Step 1** (delay 0d)

_Variant 1_
```
Subject: Results or it's on us, {{firstName}}

Hey {{firstName}},

I'll keep this real. This is a cold email.

We just helped a PM company in {{location}} cut their average days vacancy by 5 days/mo by simply keeping the owner in the loop more often.

However with each listing agent handling 60 vacant listings it was impossible to do market research and pull comps for the owners.

We built an AI system that flags stale listings, pulls comps, and rolls it into the owner's report automatically. On a 3,000-unit portfolio, cutting vacancy by 5 days a turn is worth $110,000 to $230,000 a year.

If we don't save you $8,000 or more in the first month, you don't owe us a cent.

Can I send a short video on how this works?

{{accountSignature}}
```

_Variant 2_
```
Subject: The owner asked first, {{firstName}}

Hey {{firstName}},

We talked to 6 property management companies in {{location}}. Every one had lost a client because a unit sat past the 41-day average and nobody said a word, until the owner finally asked why.

We build an AI system that flags stale listings, pulls comps, and rolls it into the owner's report automatically. On a 3,000-unit portfolio, cutting vacancy by 5 days a turn is worth $110,000 to $230,000 a year.

If we don't save you $25,000 or more in the three months, you don't owe us a cent.

Can I send a short video on how this works?

{{accountSignature}}
```

### sales/Leasing/L3/Head/11-250/speed-to-lead

Instantly id: `271a6666-b062-481a-9524-d3e241accf0b`  
Tab row 13 · target_level `L3` · persona `Head` · use-case `speed-to-lead` · live column `TRUE`

| field | value |
|---|---|
| status | Draft (0) |
| senders | 57 |
| bcc_list | luka+crm@riverwelldata.com |
| text_only | True |
| daily_limit | 10000 |
| email_gap | 12 |
| delays per step | [0] |
| schedule window / timezone | 09:00–18:00 / America/Detroit |
| required vars (tab) | firstName, location |
| variables copy actually uses | accountSignature, firstName, location |
| variables outside the known set | (none) |

judge_campaign flags: preflight:draft_needs_activation; sender names not checked: accounts could not be fetched

**Step 1** (delay 0d)

_Variant 1_
```
Subject: Results or it's on us, {{firstName}}

Hey {{firstName}},

I'll keep this real. This is a cold email.

51% of leasing calls go missed, and if you take more than 90 minutes to call back, that lead is already gone and the unit sits empty on your dime.

We build an AI system that answers every call, text, and chat instantly and books the tour. On your portfolio of 3,000-units, that's $110,000 to $230,000 a year in rent that stops sitting empty.

If we don't save you $30,000 or more in the three months, you don't owe us a cent.

Can I send a short video on how this works?

{{accountSignature}}
```

_Variant 2_
```
Subject: Nobody answered the phone, {{firstName}}

Hey {{firstName}},

We called 6 property management companies in {{location}} about a vacant unit. Every chat bot replied right away, but every phone call just rang out, and that lead is now renting somewhere else.

We build an AI system that answers every call, text, and chat instantly and books the tour. On a 3,000-unit portfolio, that's $110,000 to $230,000 a year in rent that stops sitting empty.

If we don't save you $30,000 or more in the three months, you don't owe us a cent.

Can I send a short video on how this works?

{{accountSignature}}
```

### sales/Leasing/L3/Head/11-250/applicant-screening

Instantly id: `432d5ef7-f9ec-45d6-acab-c68a82bc2bbd`  
Tab row 14 · target_level `L3` · persona `Head` · use-case `applicant-screening` · live column `TRUE`

| field | value |
|---|---|
| status | Draft (0) |
| senders | 57 |
| bcc_list | luka+crm@riverwelldata.com |
| text_only | True |
| daily_limit | 10000 |
| email_gap | 12 |
| delays per step | [0] |
| schedule window / timezone | 09:00–18:00 / America/Detroit |
| required vars (tab) | firstName, location |
| variables copy actually uses | accountSignature, firstName, location |
| variables outside the known set | (none) |

judge_campaign flags: preflight:draft_needs_activation; sender names not checked: accounts could not be fetched

**Step 1** (delay 0d)

_Variant 1_
```
Subject: Results or it's on us, {{firstName}}

Hey {{firstName}},

I'll keep this real. This is a cold email.

70% of PM companies have seen more fake rental applications in the last 6 months, and fake pay stubs can fool anyone these days with AI.

One bad placement can cost up to $8,000 - $15,000 in evictions and cleanup.

We build an AI system that verifies income straight from the source, not the document.

Avoiding just 5 bad placements on a 3,000-unit portfolio can save $40,000 to $75,000 per year.

Can I send a short video on how this works?

{{accountSignature}}
```

_Variant 2_
```
Subject: That pay stub was fake, {{firstName}}

Hey {{firstName}},

We recently audited 6 property management companies in {{location}}.

Every one had been fooled by a fake AI generated pay stub recently, and the eviction that followed cost $8,000 to $15,000 to clean up.

We build an AI system that verifies income straight from the source, not the document - avoiding just 5 bad placements on a 3,000-unit portfolio can save $40,000 to $75,000 per year.

If we don't save you 76 bad placements or more in the three months, you don't owe us a cent.

Can I send a short video on how this works?

{{accountSignature}}
```

### sales/Maintenance/L3/Head/11-250/omnichannel-triage

Instantly id: `c7680451-eb9c-4c10-9313-3b5c967cabd8`  
Tab row 15 · target_level `L3` · persona `Head` · use-case `omnichannel-triage` · live column `TRUE`

| field | value |
|---|---|
| status | Draft (0) |
| senders | 57 |
| bcc_list | luka+crm@riverwelldata.com |
| text_only | True |
| daily_limit | 10000 |
| email_gap | 12 |
| delays per step | [0] |
| schedule window / timezone | 09:00–18:00 / America/Detroit |
| required vars (tab) | firstName, location |
| variables copy actually uses | accountSignature, firstName, location |
| variables outside the known set | (none) |

judge_campaign flags: preflight:draft_needs_activation; sender names not checked: accounts could not be fetched

**Step 1** (delay 0d)

_Variant 1_
```
Subject: Results or it's on us, {{firstName}}

Hey {{firstName}},

I'll keep this real. This is a cold email.

Every maintenance call still gets typed into the PMS by hand, and someone has to keep an eye on each one to figure out if it's an emergency or just routine.

That's hours burned every day before a vendor's even been called.

We build an AI system that logs every request straight into your PMS and flags emergencies on the spot.

That's enough time back to run maintenance on 300 more doors without hiring anyone.

If we don't put $5,000 or more back in coordinator time in the first month, you don't owe us a cent.

Can I send a short video on how this works?

{{accountSignature}}
```

_Variant 2_
```
Subject: Still typing calls into tickets, {{firstName}}?

Hey {{firstName}},

We audited 6 property management companies in {{location}} last quarter.

Every one had a coordinator hand-typing calls and emails into the PMS, eyeballing each one to guess if it's urgent.

We build an AI system that logs every request straight into your PMS and flags emergencies on the spot.

That's enough time back to run maintenance on 300 more doors without hiring anyone.

If we don't put $5,000 or more back in coordinator time in the first month, you don't owe us a cent.

Can I send a short video on how this works?

{{accountSignature}}
```

### sales/Maintenance/L3/Head/11-250/vendor-follow-up

Instantly id: `8d2e2e4f-c17a-45e4-a362-41f89207ddb1`  
Tab row 16 · target_level `L3` · persona `Head` · use-case `vendor-follow-up` · live column `TRUE`

| field | value |
|---|---|
| status | Draft (0) |
| senders | 57 |
| bcc_list | luka+crm@riverwelldata.com |
| text_only | True |
| daily_limit | 10000 |
| email_gap | 12 |
| delays per step | [0] |
| schedule window / timezone | 09:00–18:00 / America/Detroit |
| required vars (tab) | firstName, location |
| variables copy actually uses | accountSignature, firstName, location |
| variables outside the known set | (none) |

judge_campaign flags: preflight:draft_needs_activation; sender names not checked: accounts could not be fetched

**Step 1** (delay 0d)

_Variant 1_
```
Subject: Results or it's on us, {{firstName}}

Hey {{firstName}},

I'll keep this real. This is a cold email.

46% of residents don't renew because of slow maintenance, and your coordinator is stuck calling vendors, syncing schedules, and chasing status just to find out if a job got done, all manually by phone and text.

We build an AI system that dispatches the right vendor automatically and tracks the job through to done.

That's enough time back to run maintenance on 300 more doors without hiring anyone.

If we don't put $5,000 or more back in coordinator time in the first month, you don't owe us a cent.

Can I send a short video on how this works?

{{accountSignature}}
```

_Variant 2_
```
Subject: Did the vendor even show up, {{firstName}}?

Hey {{firstName}},

We audited 6 property management companies in {{location}} last quarter.

46% of residents that left didn't renew because of slow maintenance, and every coordinator we spoke to was still calling vendors and chasing status by hand.

We build an AI system that dispatches the right vendor automatically and tracks the job through to done.

That's enough time back to run maintenance on 300 more doors without hiring anyone.

If we don't put $5,000 or more back in coordinator time in the first month, you don't owe us a cent.

Can I send a short video on how this works?

{{accountSignature}}
```

### sales/Maintenance/L3/Head/11-250/invoice-intake

Instantly id: `d6a65a8e-531b-4f27-8f40-f8c1aff16dbd`  
Tab row 17 · target_level `L3` · persona `Head` · use-case `invoice-intake` · live column `TRUE`

| field | value |
|---|---|
| status | Draft (0) |
| senders | 57 |
| bcc_list | luka+crm@riverwelldata.com |
| text_only | True |
| daily_limit | 10000 |
| email_gap | 12 |
| delays per step | [0] |
| schedule window / timezone | 09:00–18:00 / America/Detroit |
| required vars (tab) | firstName, location |
| variables copy actually uses | accountSignature, firstName, location |
| variables outside the known set | (none) |

judge_campaign flags: preflight:draft_needs_activation; sender names not checked: accounts could not be fetched

**Step 1** (delay 0d)

_Variant 1_
```
Subject: Results or it's on us, {{firstName}}

Hey {{firstName}},

I'll keep this real. This is a cold email.

Every vendor invoice still gets matched to its work order by hand and routed for approval by whoever remembers to check.

That's hours a week your PM spends on paperwork instead of properties, and mismatched invoices still slip through more than anyone wants to admit.

We build an AI system that matches invoices to work orders automatically and routes them to the one that needs to sign off. That's enough time back to run maintenance on 300 more doors without hiring anyone.

If we don't put $5,000 or more back in approval time in the first month, you don't owe us a cent.

Can I send a short video on how this works?

{{accountSignature}}
```

_Variant 2_
```
Subject: Who approved that invoice, {{firstName}}?

Hey {{firstName}},

We talked to 6 property management companies in {{location}}. Every one had a PM manually matching vendor invoices to work orders and chasing down who needed to sign off.

We build an AI system that matches invoices to work orders automatically and routes them for approval based on who's authorized to sign off. That's enough time back to run maintenance on 300 more doors without hiring anyone.

If we don't put $5,000 or more back in approval time in the first month, you don't owe us a cent.

Can I send a short video on how this works?

{{accountSignature}}
```

### sales/Ops/L2/Manager/11-250/owner-reporting

Instantly id: `de1410eb-72f9-4cc8-a6e8-5cb3f9e6a7fd`  
Tab row 18 · target_level `L2` · persona `Manager` · use-case `owner-reporting` · live column `TRUE`

| field | value |
|---|---|
| status | Draft (0) |
| senders | 57 |
| bcc_list | luka+crm@riverwelldata.com |
| text_only | True |
| daily_limit | 10000 |
| email_gap | 12 |
| delays per step | [0] |
| schedule window / timezone | 09:00–18:00 / America/Detroit |
| required vars (tab) | (none listed) |
| variables copy actually uses | accountSignature, firstName, location |
| variables outside the known set | (none) |

judge_campaign flags: preflight:draft_needs_activation; sender names not checked: accounts could not be fetched

**Step 1** (delay 0d)

_Variant 1_
```
Subject: Results or it's on us, {{firstName}}

Hey {{firstName}},

I'll keep this real. This is a cold email.

Owner statements still get built by hand, about 3 hours per owner every month, pulling numbers into spreadsheets and templated PDFs. On a 3,000-unit portfolio with roughly 300 owners, that's 900 hours a month spent on paperwork instead of managing.

We build an AI system that auto-assembles the report from data you already have. That's enough time back to manage 300 more units without hiring anyone new.

If each of your PMs aren't managing 50 more units in the first 3 months, you don't owe us a cent.

Can I send a short video on how this works?

{{accountSignature}}
```

_Variant 2_
```
Subject: Your owner report took 3 hours, {{firstName}}

Hey {{firstName}},

We talked to 6 property management companies in {{location}}. Every one spent about 3 hours per owner building spreadsheets and templated PDFs by hand, adding up to 900 hours a month across a 3,000-unit portfolio.

We build an AI system that auto-assembles the report from data you already have. That's enough time back to manage 300 more units without hiring anyone new.

If each of your PMs aren't managing 50 more units in the first 3 months, you don't owe us a cent.

Can I send a short video on how this works?

{{accountSignature}}
```

### sales/Ops/L2/Manager/11-250/triage-escalation

Instantly id: `4b82a01f-04b7-4a3b-85db-b2b318d9c8f3`  
Tab row 19 · target_level `L2` · persona `Manager` · use-case `triage-escalation` · live column `TRUE`

| field | value |
|---|---|
| status | Draft (0) |
| senders | 57 |
| bcc_list | luka+crm@riverwelldata.com |
| text_only | True |
| daily_limit | 10000 |
| email_gap | 12 |
| delays per step | [0] |
| schedule window / timezone | 09:00–18:00 / America/Detroit |
| required vars (tab) | (none listed) |
| variables copy actually uses | accountSignature, firstName, location |
| variables outside the known set | (none) |

judge_campaign flags: preflight:draft_needs_activation; sender names not checked: accounts could not be fetched

**Step 1** (delay 0d)

_Variant 1_
```
Subject: Results or it's on us, {{firstName}}

Hey {{firstName}},

I'll keep this real. This is a cold email.

Every email, ticket, and lease violation lands in one inbox, and your PM sorts urgent from routine on all of it, 10 hours a week before they've managed a single property.

We build an AI system that routes routine items automatically and only surfaces what crosses a real threshold. Freeing up that time is enough for one PM to carry 5 to 10 more units.

If each of your PMs aren't managing 100 more units in the first 3 months, you don't owe us a cent.

Can I send a short video on how this works?

{{accountSignature}}
```

_Variant 2_
```
Subject: Your PM is a human inbox filter, {{firstName}}

Hey {{firstName}},

We talked to 6 property management companies in {{location}}. Every one had a PM spending 10 hours a week sorting urgent from routine before actually managing a single property.

We build an AI system that routes routine items automatically and only surfaces what crosses a real threshold. Freeing up that time is enough for one PM to carry 5 to 10 more units.

If each of your PMs aren't managing 100 more units in the first 3 months, you don't owe us a cent.

Can I send a short video on how this works?

{{accountSignature}}
```

### sales/Leasing/L2/Manager/11-250/owner-report

Instantly id: `63578018-9440-4990-8a2b-2dc9c0257c34`  
Tab row 20 · target_level `L2` · persona `Manager` · use-case `owner-report` · live column `TRUE`

| field | value |
|---|---|
| status | Draft (0) |
| senders | 57 |
| bcc_list | luka+crm@riverwelldata.com |
| text_only | True |
| daily_limit | 10000 |
| email_gap | 12 |
| delays per step | [0] |
| schedule window / timezone | 09:00–18:00 / America/Detroit |
| required vars (tab) | firstName, location |
| variables copy actually uses | accountSignature, firstName, location |
| variables outside the known set | (none) |

judge_campaign flags: preflight:draft_needs_activation; sender names not checked: accounts could not be fetched

**Step 1** (delay 0d)

_Variant 1_
```
Subject: Results or it's on us, {{firstName}}

Hey {{firstName}},

I'll keep this real. This is a cold email.

We just helped a PM company in {{location}} cut their average days vacancy by 5 days/mo by simply keeping the owner in the loop more often.

However with each listing agent handling 60 vacant listings it was impossible to do market research and pull comps for the owners.

We built an AI system that flags stale listings, pulls comps, and rolls it into the owner's report automatically. On a 3,000-unit portfolio, cutting vacancy by 5 days a turn is worth $110,000 to $230,000 a year.

If we don't save you $8,000 or more in the first month, you don't owe us a cent.

Can I send a short video on how this works?

{{accountSignature}}
```

_Variant 2_
```
Subject: The owner asked first, {{firstName}}

Hey {{firstName}},

We talked to 6 property management companies in {{location}}. Every one had lost a client because a unit sat past the 41-day average and nobody said a word, until the owner finally asked why.

We build an AI system that flags stale listings, pulls comps, and rolls it into the owner's report automatically. On a 3,000-unit portfolio, cutting vacancy by 5 days a turn is worth $110,000 to $230,000 a year.

If we don't save you $25,000 or more in the three months, you don't owe us a cent.

Can I send a short video on how this works?

{{accountSignature}}
```

### sales/Leasing/L2/Manager/11-250/speed-to-lead

Instantly id: `605e5bfd-260c-4c71-89c2-f1be08fb03a7`  
Tab row 21 · target_level `L2` · persona `Manager` · use-case `speed-to-lead` · live column `TRUE`

| field | value |
|---|---|
| status | Draft (0) |
| senders | 57 |
| bcc_list | luka+crm@riverwelldata.com |
| text_only | True |
| daily_limit | 10000 |
| email_gap | 12 |
| delays per step | [0] |
| schedule window / timezone | 09:00–18:00 / America/Detroit |
| required vars (tab) | firstName, location |
| variables copy actually uses | accountSignature, firstName, location |
| variables outside the known set | (none) |

judge_campaign flags: preflight:draft_needs_activation; sender names not checked: accounts could not be fetched

**Step 1** (delay 0d)

_Variant 1_
```
Subject: Results or it's on us, {{firstName}}

Hey {{firstName}},

I'll keep this real. This is a cold email.

51% of leasing calls go missed, and if you take more than 90 minutes to call back, that lead is already gone and the unit sits empty on your dime.

We build an AI system that answers every call, text, and chat instantly and books the tour. On your portfolio of 3,000-units, that's $110,000 to $230,000 a year in rent that stops sitting empty.

If we don't save you $30,000 or more in the three months, you don't owe us a cent.

Can I send a short video on how this works?

{{accountSignature}}
```

_Variant 2_
```
Subject: Nobody answered the phone, {{firstName}}

Hey {{firstName}},

We called 6 property management companies in {{location}} about a vacant unit. Every chat bot replied right away, but every phone call just rang out, and that lead is now renting somewhere else.

We build an AI system that answers every call, text, and chat instantly and books the tour. On a 3,000-unit portfolio, that's $110,000 to $230,000 a year in rent that stops sitting empty.

If we don't save you $30,000 or more in the three months, you don't owe us a cent.

Can I send a short video on how this works?

{{accountSignature}}
```

### sales/Leasing/L2/Manager/11-250/applicant-screening

Instantly id: `214f94eb-f26a-4e87-a3a1-e99ab68e5af2`  
Tab row 22 · target_level `L2` · persona `Manager` · use-case `applicant-screening` · live column `TRUE`

| field | value |
|---|---|
| status | Draft (0) |
| senders | 57 |
| bcc_list | luka+crm@riverwelldata.com |
| text_only | True |
| daily_limit | 10000 |
| email_gap | 12 |
| delays per step | [0] |
| schedule window / timezone | 09:00–18:00 / America/Detroit |
| required vars (tab) | firstName, location |
| variables copy actually uses | accountSignature, firstName, location |
| variables outside the known set | (none) |

judge_campaign flags: preflight:draft_needs_activation; sender names not checked: accounts could not be fetched

**Step 1** (delay 0d)

_Variant 1_
```
Subject: Results or it's on us, {{firstName}}

Hey {{firstName}},

I'll keep this real. This is a cold email.

70% of PM companies have seen more fake rental applications in the last 6 months, and fake pay stubs can fool anyone these days with AI.

One bad placement can cost up to $8,000 - $15,000 in evictions and cleanup.

We build an AI system that verifies income straight from the source, not the document.

Avoiding just 5 bad placements on a 3,000-unit portfolio can save $40,000 to $75,000 per year.

Can I send a short video on how this works?

{{accountSignature}}
```

_Variant 2_
```
Subject: That pay stub was fake, {{firstName}}

Hey {{firstName}},

We recently audited 6 property management companies in {{location}}.

Every one had been fooled by a fake AI generated pay stub recently, and the eviction that followed cost $8,000 to $15,000 to clean up.

We build an AI system that verifies income straight from the source, not the document - avoiding just 5 bad placements on a 3,000-unit portfolio can save $40,000 to $75,000 per year.

If we don't save you 76 bad placements or more in the three months, you don't owe us a cent.

Can I send a short video on how this works?

{{accountSignature}}
```

### sales/Maintenance/L2/Coordinator/11-250/omnichannel-triage

Instantly id: `c40f9808-dc8e-4353-9221-34dc782d2908`  
Tab row 23 · target_level `L2` · persona `Coordinator` · use-case `omnichannel-triage` · live column `TRUE`

| field | value |
|---|---|
| status | Draft (0) |
| senders | 57 |
| bcc_list | luka+crm@riverwelldata.com |
| text_only | True |
| daily_limit | 10000 |
| email_gap | 12 |
| delays per step | [0] |
| schedule window / timezone | 09:00–18:00 / America/Detroit |
| required vars (tab) | firstName, location |
| variables copy actually uses | accountSignature, firstName, location |
| variables outside the known set | (none) |

judge_campaign flags: preflight:draft_needs_activation; sender names not checked: accounts could not be fetched

**Step 1** (delay 0d)

_Variant 1_
```
Subject: Results or it's on us, {{firstName}}

Hey {{firstName}},

I'll keep this real. This is a cold email.

Every maintenance call still gets typed into the PMS by hand, and someone has to keep an eye on each one to figure out if it's an emergency or just routine.

That's hours burned every day before a vendor's even been called.

We build an AI system that logs every request straight into your PMS and flags emergencies on the spot.

That's enough time back to run maintenance on 300 more doors without hiring anyone.

If we don't put $5,000 or more back in coordinator time in the first month, you don't owe us a cent.

Can I send a short video on how this works?

{{accountSignature}}
```

_Variant 2_
```
Subject: Still typing calls into tickets, {{firstName}}?

Hey {{firstName}},

We audited 6 property management companies in {{location}} last quarter.

Every one had a coordinator hand-typing calls and emails into the PMS, eyeballing each one to guess if it's urgent.

We build an AI system that logs every request straight into your PMS and flags emergencies on the spot.

That's enough time back to run maintenance on 300 more doors without hiring anyone.

If we don't put $5,000 or more back in coordinator time in the first month, you don't owe us a cent.

Can I send a short video on how this works?

{{accountSignature}}
```

### sales/Maintenance/L2/Coordinator/11-250/vendor-follow-up

Instantly id: `430b8fd6-a128-448b-b911-d4b03cb2dfb4`  
Tab row 24 · target_level `L2` · persona `Coordinator` · use-case `vendor-follow-up` · live column `TRUE`

| field | value |
|---|---|
| status | Draft (0) |
| senders | 57 |
| bcc_list | luka+crm@riverwelldata.com |
| text_only | True |
| daily_limit | 10000 |
| email_gap | 12 |
| delays per step | [0] |
| schedule window / timezone | 09:00–18:00 / America/Detroit |
| required vars (tab) | firstName, location |
| variables copy actually uses | accountSignature, firstName, location |
| variables outside the known set | (none) |

judge_campaign flags: preflight:draft_needs_activation; sender names not checked: accounts could not be fetched

**Step 1** (delay 0d)

_Variant 1_
```
Subject: Results or it's on us, {{firstName}}

Hey {{firstName}},

I'll keep this real. This is a cold email.

46% of residents don't renew because of slow maintenance, and your coordinator is stuck calling vendors, syncing schedules, and chasing status just to find out if a job got done, all manually by phone and text.

We build an AI system that dispatches the right vendor automatically and tracks the job through to done.

That's enough time back to run maintenance on 300 more doors without hiring anyone.

If we don't put $5,000 or more back in coordinator time in the first month, you don't owe us a cent.

Can I send a short video on how this works?

{{accountSignature}}
```

_Variant 2_
```
Subject: Did the vendor even show up, {{firstName}}?

Hey {{firstName}},

We audited 6 property management companies in {{location}} last quarter.

46% of residents that left didn't renew because of slow maintenance, and every coordinator we spoke to was still calling vendors and chasing status by hand.

We build an AI system that dispatches the right vendor automatically and tracks the job through to done.

That's enough time back to run maintenance on 300 more doors without hiring anyone.

If we don't put $5,000 or more back in coordinator time in the first month, you don't owe us a cent.

Can I send a short video on how this works?

{{accountSignature}}
```

### sales/Maintenance/L2/Coordinator/11-250/invoice-intake

Instantly id: `1eb321b2-6b74-4762-93ff-4e6ee4331b74`  
Tab row 25 · target_level `L2` · persona `Coordinator` · use-case `invoice-intake` · live column `TRUE`

| field | value |
|---|---|
| status | Draft (0) |
| senders | 57 |
| bcc_list | luka+crm@riverwelldata.com |
| text_only | True |
| daily_limit | 10000 |
| email_gap | 12 |
| delays per step | [0] |
| schedule window / timezone | 09:00–18:00 / America/Detroit |
| required vars (tab) | firstName, location |
| variables copy actually uses | accountSignature, firstName, location |
| variables outside the known set | (none) |

judge_campaign flags: preflight:draft_needs_activation; sender names not checked: accounts could not be fetched

**Step 1** (delay 0d)

_Variant 1_
```
Subject: Results or it's on us, {{firstName}}

Hey {{firstName}},

I'll keep this real. This is a cold email.

Every vendor invoice still gets matched to its work order by hand and routed for approval by whoever remembers to check.

That's hours a week your PM spends on paperwork instead of properties, and mismatched invoices still slip through more than anyone wants to admit.

We build an AI system that matches invoices to work orders automatically and routes them to the one that needs to sign off. That's enough time back to run maintenance on 300 more doors without hiring anyone.

If we don't put $5,000 or more back in approval time in the first month, you don't owe us a cent.

Can I send a short video on how this works?

{{accountSignature}}
```

_Variant 2_
```
Subject: Who approved that invoice, {{firstName}}?

Hey {{firstName}},

We talked to 6 property management companies in {{location}}. Every one had a PM manually matching vendor invoices to work orders and chasing down who needed to sign off.

We build an AI system that matches invoices to work orders automatically and routes them for approval based on who's authorized to sign off. That's enough time back to run maintenance on 300 more doors without hiring anyone.

If we don't put $5,000 or more back in approval time in the first month, you don't owe us a cent.

Can I send a short video on how this works?

{{accountSignature}}
```

## Podcast campaigns

### podcast/L4/Owner/11-250/podcast

Instantly id: `67ddb0cb-0c08-4829-a05d-6a653f47fe83`  
Tab row 27 · target_level `L4` · persona `Owner` · use-case `podcast` · live column `TRUE`

| field | value |
|---|---|
| status | Active (1) |
| senders | 57 |
| bcc_list | luka+crm@riverwelldata.com |
| text_only | True |
| daily_limit | 10000 |
| email_gap | 12 |
| delays per step | [3, 5, 0] |
| schedule window / timezone | 09:00–18:00 / America/Detroit |
| required vars (tab) | firstName, outreach_hook |
| variables copy actually uses | firstName, outreach_hook |
| variables outside the known set | (none) |

judge_campaign flags: sender names not checked: accounts could not be fetched

**Step 1** (delay 3d)

_Variant 1_
```
Subject: one of our first podcast guests?

{{firstName}}, {{outreach_hook}}

It's a new show about AI in property management, but the best episodes start with how operators actually built what they run. Mostly people on the ground, no vendor fluff. You'd be one of the very first guests. No commitment either, we'd hop on a quick call to get to know each other, and if it clicks we record.

- Luka
```

_Variant 2_
```
Subject: one of our first podcast guests?

{{firstName}}, {{outreach_hook}}

Quick context: I make content for property managers curious about AI. The podcast is where operators say what they actually think, about their business and about AI, not what vendors want to hear. Easiest first step is a short call so we get to know each other, and if it's a fit we book the recording.

- Luka
```

_Variant 3_
```
Subject: one of our first podcast guests?

{{firstName}}, {{outreach_hook}}

The show's brand new, about AI in property management and the operators behind it. Real operators only, no gurus. First episodes record this month and I'd love you in that batch. Step one is just a quick call to get to know each other, if it clicks we take it from there.

- Luka
```

**Step 2** (delay 5d)

_Variant 1_
```
Subject: 

Figured I'd add some context in case the first note was thin. The episodes are 25 minutes on zoom, me and one operator talking through how they built what they run and what's actually useful about AI in property management versus what's hype.

More on me, I've been in AI for about five years, and the last year or so I've been running a small property management company for our family's properties. That's actually where the passion came from, and why I started building AI for property management. If a quick intro call sounds fine, I'm easy on timing.

- Luka
```

_Variant 2_
```
Subject: 

Figured I'd add some context in case the first note was thin. The episodes are 25 minutes on zoom, me and one operator talking through how they built what they run and what's actually useful about AI in property management versus what's hype.

More on me, I've been in AI for about five years, and the last year or so I've been running a small property management company for our family's properties. Made me care about this industry a lot more than I expected. If a quick intro call sounds fine, I'm easy on timing.

- Luka
```

**Step 3** (delay 0d)

_Variant 1_
```
Subject: 

Last note from me, I won't keep filling your inbox. If the timing is off or podcasts just aren't your thing, all good. Just one parting question, who do you know that would make a perfect guest for this?

- Luka
```

_Variant 2_
```
Subject: 

I'll stop here, three emails is enough from a stranger. No hard feelings if this isn't for you. Before I go though, is there someone you'd point me to who'd be a perfect guest? I'll take a name over a no any day.

- Luka
```

### podcast/Ops/L3/Head/11-250/podcast

Instantly id: `58162844-f7ae-4246-8c18-20d3bfa84af9`  
Tab row 28 · target_level `L3` · persona `Head` · use-case `podcast` · live column `TRUE`

| field | value |
|---|---|
| status | Draft (0) |
| senders | 57 |
| bcc_list | luka+crm@riverwelldata.com |
| text_only | True |
| daily_limit | 10000 |
| email_gap | 12 |
| delays per step | [3, 5, 0] |
| schedule window / timezone | 09:00–18:00 / America/Detroit |
| required vars (tab) | firstName, outreach_hook |
| variables copy actually uses | firstName, outreach_hook |
| variables outside the known set | (none) |

judge_campaign flags: preflight:draft_needs_activation; sender names not checked: accounts could not be fetched

**Step 1** (delay 3d)

_Variant 1_
```
Subject: one of our first podcast guests?

{{firstName}}, {{outreach_hook}}

It's a new show about AI in property management, but the best episodes start with how operators actually built what they run. Mostly people on the ground, no vendor fluff. You'd be one of the very first guests. No commitment either, we'd hop on a quick call to get to know each other, and if it clicks we record.

- Luka
```

_Variant 2_
```
Subject: one of our first podcast guests?

{{firstName}}, {{outreach_hook}}

Quick context: I make content for property managers curious about AI. The podcast is where operators say what they actually think, about their business and about AI, not what vendors want to hear. Easiest first step is a short call so we get to know each other, and if it's a fit we book the recording.

- Luka
```

_Variant 3_
```
Subject: one of our first podcast guests?

{{firstName}}, {{outreach_hook}}

The show's brand new, about AI in property management and the operators behind it. Real operators only, no gurus. First episodes record this month and I'd love you in that batch. Step one is just a quick call to get to know each other, if it clicks we take it from there.

- Luka
```

**Step 2** (delay 5d)

_Variant 1_
```
Subject: 

Figured I'd add some context in case the first note was thin. The episodes are 25 minutes on zoom, me and one operator talking through how they built what they run and what's actually useful about AI in property management versus what's hype.

More on me, I've been in AI for about five years, and the last year or so I've been running a small property management company for our family's properties. That's actually where the passion came from, and why I started building AI for property management. If a quick intro call sounds fine, I'm easy on timing.

- Luka
```

_Variant 2_
```
Subject: 

Figured I'd add some context in case the first note was thin. The episodes are 25 minutes on zoom, me and one operator talking through how they built what they run and what's actually useful about AI in property management versus what's hype.

More on me, I've been in AI for about five years, and the last year or so I've been running a small property management company for our family's properties. Made me care about this industry a lot more than I expected. If a quick intro call sounds fine, I'm easy on timing.

- Luka
```

**Step 3** (delay 0d)

_Variant 1_
```
Subject: 

Last note from me, I won't keep filling your inbox. If the timing is off or podcasts just aren't your thing, all good. Just one parting question, who do you know that would make a perfect guest for this?

- Luka
```

_Variant 2_
```
Subject: 

I'll stop here, three emails is enough from a stranger. No hard feelings if this isn't for you. Before I go though, is there someone you'd point me to who'd be a perfect guest? I'll take a name over a no any day.

- Luka
```

### podcast/Leasing/L3/Head/11-250/podcast

Instantly id: `32693888-60f2-4b9e-8a73-1c184c7fcb73`  
Tab row 29 · target_level `L3` · persona `Head` · use-case `podcast` · live column `TRUE`

| field | value |
|---|---|
| status | Draft (0) |
| senders | 57 |
| bcc_list | luka+crm@riverwelldata.com |
| text_only | True |
| daily_limit | 10000 |
| email_gap | 12 |
| delays per step | [3, 5, 0] |
| schedule window / timezone | 09:00–18:00 / America/Detroit |
| required vars (tab) | firstName, outreach_hook |
| variables copy actually uses | firstName, outreach_hook |
| variables outside the known set | (none) |

judge_campaign flags: preflight:draft_needs_activation; sender names not checked: accounts could not be fetched

**Step 1** (delay 3d)

_Variant 1_
```
Subject: one of our first podcast guests?

{{firstName}}, {{outreach_hook}}

It's a new show about AI in property management, but the best episodes start with how operators actually built what they run. Mostly people on the ground, no vendor fluff. You'd be one of the very first guests. No commitment either, we'd hop on a quick call to get to know each other, and if it clicks we record.

- Luka
```

_Variant 2_
```
Subject: one of our first podcast guests?

{{firstName}}, {{outreach_hook}}

Quick context: I make content for property managers curious about AI. The podcast is where operators say what they actually think, about their business and about AI, not what vendors want to hear. Easiest first step is a short call so we get to know each other, and if it's a fit we book the recording.

- Luka
```

_Variant 3_
```
Subject: one of our first podcast guests?

{{firstName}}, {{outreach_hook}}

The show's brand new, about AI in property management and the operators behind it. Real operators only, no gurus. First episodes record this month and I'd love you in that batch. Step one is just a quick call to get to know each other, if it clicks we take it from there.

- Luka
```

**Step 2** (delay 5d)

_Variant 1_
```
Subject: 

Figured I'd add some context in case the first note was thin. The episodes are 25 minutes on zoom, me and one operator talking through how they built what they run and what's actually useful about AI in property management versus what's hype.

More on me, I've been in AI for about five years, and the last year or so I've been running a small property management company for our family's properties. That's actually where the passion came from, and why I started building AI for property management. If a quick intro call sounds fine, I'm easy on timing.

- Luka
```

_Variant 2_
```
Subject: 

Figured I'd add some context in case the first note was thin. The episodes are 25 minutes on zoom, me and one operator talking through how they built what they run and what's actually useful about AI in property management versus what's hype.

More on me, I've been in AI for about five years, and the last year or so I've been running a small property management company for our family's properties. Made me care about this industry a lot more than I expected. If a quick intro call sounds fine, I'm easy on timing.

- Luka
```

**Step 3** (delay 0d)

_Variant 1_
```
Subject: 

Last note from me, I won't keep filling your inbox. If the timing is off or podcasts just aren't your thing, all good. Just one parting question, who do you know that would make a perfect guest for this?

- Luka
```

_Variant 2_
```
Subject: 

I'll stop here, three emails is enough from a stranger. No hard feelings if this isn't for you. Before I go though, is there someone you'd point me to who'd be a perfect guest? I'll take a name over a no any day.

- Luka
```

### podcast/Maintenance/L3/Head/11-250/podcast

Instantly id: `24a9bb3d-546d-4e7e-815b-84751ddfd752`  
Tab row 30 · target_level `L3` · persona `Head` · use-case `podcast` · live column `TRUE`

| field | value |
|---|---|
| status | Draft (0) |
| senders | 57 |
| bcc_list | luka+crm@riverwelldata.com |
| text_only | True |
| daily_limit | 10000 |
| email_gap | 12 |
| delays per step | [3, 5, 0] |
| schedule window / timezone | 09:00–18:00 / America/Detroit |
| required vars (tab) | firstName, outreach_hook |
| variables copy actually uses | firstName, outreach_hook |
| variables outside the known set | (none) |

judge_campaign flags: preflight:draft_needs_activation; sender names not checked: accounts could not be fetched

**Step 1** (delay 3d)

_Variant 1_
```
Subject: one of our first podcast guests?

{{firstName}}, {{outreach_hook}}

It's a new show about AI in property management, but the best episodes start with how operators actually built what they run. Mostly people on the ground, no vendor fluff. You'd be one of the very first guests. No commitment either, we'd hop on a quick call to get to know each other, and if it clicks we record.

- Luka
```

_Variant 2_
```
Subject: one of our first podcast guests?

{{firstName}}, {{outreach_hook}}

Quick context: I make content for property managers curious about AI. The podcast is where operators say what they actually think, about their business and about AI, not what vendors want to hear. Easiest first step is a short call so we get to know each other, and if it's a fit we book the recording.

- Luka
```

_Variant 3_
```
Subject: one of our first podcast guests?

{{firstName}}, {{outreach_hook}}

The show's brand new, about AI in property management and the operators behind it. Real operators only, no gurus. First episodes record this month and I'd love you in that batch. Step one is just a quick call to get to know each other, if it clicks we take it from there.

- Luka
```

**Step 2** (delay 5d)

_Variant 1_
```
Subject: 

Figured I'd add some context in case the first note was thin. The episodes are 25 minutes on zoom, me and one operator talking through how they built what they run and what's actually useful about AI in property management versus what's hype.

More on me, I've been in AI for about five years, and the last year or so I've been running a small property management company for our family's properties. That's actually where the passion came from, and why I started building AI for property management. If a quick intro call sounds fine, I'm easy on timing.

- Luka
```

_Variant 2_
```
Subject: 

Figured I'd add some context in case the first note was thin. The episodes are 25 minutes on zoom, me and one operator talking through how they built what they run and what's actually useful about AI in property management versus what's hype.

More on me, I've been in AI for about five years, and the last year or so I've been running a small property management company for our family's properties. Made me care about this industry a lot more than I expected. If a quick intro call sounds fine, I'm easy on timing.

- Luka
```

**Step 3** (delay 0d)

_Variant 1_
```
Subject: 

Last note from me, I won't keep filling your inbox. If the timing is off or podcasts just aren't your thing, all good. Just one parting question, who do you know that would make a perfect guest for this?

- Luka
```

_Variant 2_
```
Subject: 

I'll stop here, three emails is enough from a stranger. No hard feelings if this isn't for you. Before I go though, is there someone you'd point me to who'd be a perfect guest? I'll take a name over a no any day.

- Luka
```

## Mentorship campaigns

### mentorship/L4/Owner/11-250/mentorship

Instantly id: `98fdb0d1-7236-499d-9efd-561041d30ee0`  
Tab row 32 · target_level `L4` · persona `Owner` · use-case `mentorship` · live column `TRUE`

| field | value |
|---|---|
| status | Paused (2) |
| senders | 57 |
| bcc_list | luka+crm@riverwelldata.com |
| text_only | True |
| daily_limit | 10000 |
| email_gap | 12 |
| delays per step | [3, 5, 0] |
| schedule window / timezone | 09:00–18:00 / America/Detroit |
| required vars (tab) | firstName, outreach_hook |
| variables copy actually uses | firstName, outreach_hook |
| variables outside the known set | (none) |

judge_campaign flags: sender names not checked: accounts could not be fetched

**Step 1** (delay 3d)

_Variant 1_
```
Subject: request for advice

{{firstName}}, {{outreach_hook}}

Every AI company in property management is selling AI that will get rid of the human. I believe AI works best with humans in the loop, and I want to build it that way.

With your experience I'd like to shape AI for property management without people losing their jobs. Don't want to sell you anything. Just would appreciate the advice/mentorship. Would you be up for a 20 minute call?

- Luka
```

_Variant 2_
```
Subject: would you keep me honest?

{{firstName}}, {{outreach_hook}}

Quick bit on me. Five years in AI, and the last year running a small property management company for our family's units. That's where this started. This is my second company, the first was VC backed and I ran it for three years. Now I'm building AI for property management teams and I know I could get parts of it wrong.

If I don't earn a second call, you'll never hear from me again. Can I get 20 minutes?

- Luka
```

_Variant 3_
```
Subject: advice on AI in property management

{{firstName}}, {{outreach_hook}}

You've been running buildings long enough to know things no software knows. Every AI tool coming into this industry was trained on the internet, not on people like you. So I want to make AI that's designed by industry experts like you.

I'm going after this whole industry and I want the best operators in my corner while I do it. Decide for yourself if I'm one to bet on. Can you give me 20 minutes?

- Luka
```

**Step 2** (delay 5d)

_Variant 1_
```
Subject: 

To be clear, I'm not trying to sell you anything. The 20 minutes is me telling you what I'm trying to build and you telling me how you think about AI and your people. If it's not for you, say so and I'm gone.

I make content for property managers curious about AI, and I'm launching a podcast where operators say what they actually think about it. That's the crowd I'm building for, and I'd rather get it right with people like you than guess. Do you have 20 minutes this week or next?

- Luka
```

_Variant 2_
```
Subject: 

Straight up, I'm emailing the best operators I can find and most won't answer. The few who do are going to decide what AI looks like in property management. I mean that literally, what you tell me is what gets built.

If I'm not worth a second call you'll know fast, and I won't take it personally. Can I grab 20 minutes?

- Luka
```

**Step 3** (delay 0d)

_Variant 1_
```
Subject: 

Last note from me. If advising isn't your thing, or the timing's wrong, no hard feelings at all.

One thing before I go though. Someone with strong opinions about AI and their people is exactly who I should be talking to next. Which owner would you point me to?

- Luka
```

_Variant 2_
```
Subject: 

I'll stop here, three emails is plenty from a stranger. If this isn't for you I get it.

But if there's someone in your world who'd have sharp opinions on where AI belongs in property management, a name would mean a lot. I'll take a name over a no any day. Who comes to mind?

- Luka
```

### mentorship/Ops/L3/Head/11-250/mentorship

Instantly id: `864a1548-4ca1-4aab-ad33-07c66a9fd9cc`  
Tab row 33 · target_level `L3` · persona `Head` · use-case `mentorship` · live column `TRUE`

| field | value |
|---|---|
| status | Draft (0) |
| senders | 57 |
| bcc_list | luka+crm@riverwelldata.com |
| text_only | True |
| daily_limit | 10000 |
| email_gap | 12 |
| delays per step | [3, 5, 0] |
| schedule window / timezone | 09:00–18:00 / America/Detroit |
| required vars (tab) | firstName, outreach_hook |
| variables copy actually uses | firstName, outreach_hook |
| variables outside the known set | (none) |

judge_campaign flags: preflight:draft_needs_activation; sender names not checked: accounts could not be fetched

**Step 1** (delay 3d)

_Variant 1_
```
Subject: request for advice

{{firstName}}, {{outreach_hook}}

Every AI company in property management is selling AI that will get rid of the human. I believe AI works best with humans in the loop, and I want to build it that way.

With your experience I'd like to shape AI for property management without people losing their jobs. Don't want to sell you anything. Just would appreciate the advice/mentorship. Would you be up for a 20 minute call?

- Luka
```

_Variant 2_
```
Subject: would you keep me honest?

{{firstName}}, {{outreach_hook}}

Quick bit on me. Five years in AI, and the last year running a small property management company for our family's units. That's where this started. This is my second company, the first was VC backed and I ran it for three years. Now I'm building AI for property management teams and I know I could get parts of it wrong.

If I don't earn a second call, you'll never hear from me again. Can I get 20 minutes?

- Luka
```

_Variant 3_
```
Subject: advice on AI in property management

{{firstName}}, {{outreach_hook}}

You've been running buildings long enough to know things no software knows. Every AI tool coming into this industry was trained on the internet, not on people like you. So I want to make AI that's designed by industry experts like you.

I'm going after this whole industry and I want the best operators in my corner while I do it. Decide for yourself if I'm one to bet on. Can you give me 20 minutes?

- Luka
```

**Step 2** (delay 5d)

_Variant 1_
```
Subject: 

To be clear, I'm not trying to sell you anything. The 20 minutes is me telling you what I'm trying to build and you telling me how you think about AI and your people. If it's not for you, say so and I'm gone.

I make content for property managers curious about AI, and I'm launching a podcast where operators say what they actually think about it. That's the crowd I'm building for, and I'd rather get it right with people like you than guess. Do you have 20 minutes this week or next?

- Luka
```

_Variant 2_
```
Subject: 

Straight up, I'm emailing the best operators I can find and most won't answer. The few who do are going to decide what AI looks like in property management. I mean that literally, what you tell me is what gets built.

If I'm not worth a second call you'll know fast, and I won't take it personally. Can I grab 20 minutes?

- Luka
```

**Step 3** (delay 0d)

_Variant 1_
```
Subject: 

Last note from me. If advising isn't your thing, or the timing's wrong, no hard feelings at all.

One thing before I go though. Someone with strong opinions about AI and their people is exactly who I should be talking to next. Which owner would you point me to?

- Luka
```

_Variant 2_
```
Subject: 

I'll stop here, three emails is plenty from a stranger. If this isn't for you I get it.

But if there's someone in your world who'd have sharp opinions on where AI belongs in property management, a name would mean a lot. I'll take a name over a no any day. Who comes to mind?

- Luka
```

### mentorship/Leasing/L3/Head/11-250/mentorship

Instantly id: `685fc04a-67be-4575-9474-d76a0549ef23`  
Tab row 34 · target_level `L3` · persona `Head` · use-case `mentorship` · live column `TRUE`

| field | value |
|---|---|
| status | Draft (0) |
| senders | 57 |
| bcc_list | luka+crm@riverwelldata.com |
| text_only | True |
| daily_limit | 10000 |
| email_gap | 12 |
| delays per step | [3, 5, 0] |
| schedule window / timezone | 09:00–18:00 / America/Detroit |
| required vars (tab) | firstName, outreach_hook |
| variables copy actually uses | firstName, outreach_hook |
| variables outside the known set | (none) |

judge_campaign flags: preflight:draft_needs_activation; sender names not checked: accounts could not be fetched

**Step 1** (delay 3d)

_Variant 1_
```
Subject: request for advice

{{firstName}}, {{outreach_hook}}

Every AI company in property management is selling AI that will get rid of the human. I believe AI works best with humans in the loop, and I want to build it that way.

With your experience I'd like to shape AI for property management without people losing their jobs. Don't want to sell you anything. Just would appreciate the advice/mentorship. Would you be up for a 20 minute call?

- Luka
```

_Variant 2_
```
Subject: would you keep me honest?

{{firstName}}, {{outreach_hook}}

Quick bit on me. Five years in AI, and the last year running a small property management company for our family's units. That's where this started. This is my second company, the first was VC backed and I ran it for three years. Now I'm building AI for property management teams and I know I could get parts of it wrong.

If I don't earn a second call, you'll never hear from me again. Can I get 20 minutes?

- Luka
```

_Variant 3_
```
Subject: advice on AI in property management

{{firstName}}, {{outreach_hook}}

You've been running buildings long enough to know things no software knows. Every AI tool coming into this industry was trained on the internet, not on people like you. So I want to make AI that's designed by industry experts like you.

I'm going after this whole industry and I want the best operators in my corner while I do it. Decide for yourself if I'm one to bet on. Can you give me 20 minutes?

- Luka
```

**Step 2** (delay 5d)

_Variant 1_
```
Subject: 

To be clear, I'm not trying to sell you anything. The 20 minutes is me telling you what I'm trying to build and you telling me how you think about AI and your people. If it's not for you, say so and I'm gone.

I make content for property managers curious about AI, and I'm launching a podcast where operators say what they actually think about it. That's the crowd I'm building for, and I'd rather get it right with people like you than guess. Do you have 20 minutes this week or next?

- Luka
```

_Variant 2_
```
Subject: 

Straight up, I'm emailing the best operators I can find and most won't answer. The few who do are going to decide what AI looks like in property management. I mean that literally, what you tell me is what gets built.

If I'm not worth a second call you'll know fast, and I won't take it personally. Can I grab 20 minutes?

- Luka
```

**Step 3** (delay 0d)

_Variant 1_
```
Subject: 

Last note from me. If advising isn't your thing, or the timing's wrong, no hard feelings at all.

One thing before I go though. Someone with strong opinions about AI and their people is exactly who I should be talking to next. Which owner would you point me to?

- Luka
```

_Variant 2_
```
Subject: 

I'll stop here, three emails is plenty from a stranger. If this isn't for you I get it.

But if there's someone in your world who'd have sharp opinions on where AI belongs in property management, a name would mean a lot. I'll take a name over a no any day. Who comes to mind?

- Luka
```

### mentorship/Maintenance/L3/Head/11-250/mentorship

Instantly id: `5ba688c3-8168-4145-88e1-984cf8b85b92`  
Tab row 35 · target_level `L3` · persona `Head` · use-case `mentorship` · live column `TRUE`

| field | value |
|---|---|
| status | Draft (0) |
| senders | 57 |
| bcc_list | luka+crm@riverwelldata.com |
| text_only | True |
| daily_limit | 10000 |
| email_gap | 12 |
| delays per step | [3, 5, 0] |
| schedule window / timezone | 09:00–18:00 / America/Detroit |
| required vars (tab) | firstName, outreach_hook |
| variables copy actually uses | firstName, outreach_hook |
| variables outside the known set | (none) |

judge_campaign flags: preflight:draft_needs_activation; sender names not checked: accounts could not be fetched

**Step 1** (delay 3d)

_Variant 1_
```
Subject: request for advice

{{firstName}}, {{outreach_hook}}

Every AI company in property management is selling AI that will get rid of the human. I believe AI works best with humans in the loop, and I want to build it that way.

With your experience I'd like to shape AI for property management without people losing their jobs. Don't want to sell you anything. Just would appreciate the advice/mentorship. Would you be up for a 20 minute call?

- Luka
```

_Variant 2_
```
Subject: would you keep me honest?

{{firstName}}, {{outreach_hook}}

Quick bit on me. Five years in AI, and the last year running a small property management company for our family's units. That's where this started. This is my second company, the first was VC backed and I ran it for three years. Now I'm building AI for property management teams and I know I could get parts of it wrong.

If I don't earn a second call, you'll never hear from me again. Can I get 20 minutes?

- Luka
```

_Variant 3_
```
Subject: advice on AI in property management

{{firstName}}, {{outreach_hook}}

You've been running buildings long enough to know things no software knows. Every AI tool coming into this industry was trained on the internet, not on people like you. So I want to make AI that's designed by industry experts like you.

I'm going after this whole industry and I want the best operators in my corner while I do it. Decide for yourself if I'm one to bet on. Can you give me 20 minutes?

- Luka
```

**Step 2** (delay 5d)

_Variant 1_
```
Subject: 

To be clear, I'm not trying to sell you anything. The 20 minutes is me telling you what I'm trying to build and you telling me how you think about AI and your people. If it's not for you, say so and I'm gone.

I make content for property managers curious about AI, and I'm launching a podcast where operators say what they actually think about it. That's the crowd I'm building for, and I'd rather get it right with people like you than guess. Do you have 20 minutes this week or next?

- Luka
```

_Variant 2_
```
Subject: 

Straight up, I'm emailing the best operators I can find and most won't answer. The few who do are going to decide what AI looks like in property management. I mean that literally, what you tell me is what gets built.

If I'm not worth a second call you'll know fast, and I won't take it personally. Can I grab 20 minutes?

- Luka
```

**Step 3** (delay 0d)

_Variant 1_
```
Subject: 

Last note from me. If advising isn't your thing, or the timing's wrong, no hard feelings at all.

One thing before I go though. Someone with strong opinions about AI and their people is exactly who I should be talking to next. Which owner would you point me to?

- Luka
```

_Variant 2_
```
Subject: 

I'll stop here, three emails is plenty from a stranger. If this isn't for you I get it.

But if there's someone in your world who'd have sharp opinions on where AI belongs in property management, a name would mean a lot. I'll take a name over a no any day. Who comes to mind?

- Luka
```

## Content campaigns

### content/Ops/L2/Manager/11-250/content

Instantly id: `f512bfe2-8838-404f-9029-a79deeb25bd8`  
Tab row 37 · target_level `L2` · persona `Manager` · use-case `content` · live column `TRUE`

| field | value |
|---|---|
| status | Draft (0) |
| senders | 57 |
| bcc_list | luka+crm@riverwelldata.com |
| text_only | True |
| daily_limit | 10000 |
| email_gap | 12 |
| delays per step | [3, 5, 0] |
| schedule window / timezone | 09:00–18:00 / America/Detroit |
| required vars (tab) | firstName, companyName |
| variables copy actually uses | companyName, firstName |
| variables outside the known set | (none) |

judge_campaign flags: preflight:draft_needs_activation; sender names not checked: accounts could not be fetched

**Step 1** (delay 3d)

_Variant 1_
```
Subject: am i getting this wrong?

{{firstName}}, I'm writing a piece on where property management teams lose the most hours, somewhere between owner approvals and maintenance triage most days. For context, i make content for property managers curious about AI, so I'd rather print what the people running the day actually deal with than what a vendor deck says.

What eats the most of your day?

- Luka
```

_Variant 2_
```
Subject: am i getting this wrong?

{{firstName}}, quick question from someone who's been wrong before. I've been telling people the biggest time sink in property management is maintenance coordination. For context, i make content for property managers curious about AI, and I'd rather print what operators say than what vendors claim.

Someone running the day at {{companyName}} would know better than me, what's actually eating your time?

- Luka
```

_Variant 3_
```
Subject: am i getting this wrong?

{{firstName}}, I'm asking people who actually run property management teams a plain question. For context, i make content for property managers curious about AI, so I'd rather hear it straight from you than guess.

What's the first fire you put out most mornings, before you've even had coffee?

- Luka
```

**Step 2** (delay 5d)

_Variant 1_
```
Subject: 

{{firstName}}, I'll keep this short. If the property side of your day isn't something you want to get into over email, no worries at all.

If it is, who on your team would have the sharpest answer, you or someone closer to the ground?

- Luka
```

**Step 3** (delay 0d)

_Variant 1_
```
Subject: 

{{firstName}}, last note from me on this one. If you'd rather I ask someone else on the {{companyName}} team, just point me their way and I'll take it from there.

Who should I talk to?

- Luka
```

### content/Leasing/L2/Manager/11-250/content

Instantly id: `f824be26-62f7-40c0-ae37-021ac407e91f`  
Tab row 38 · target_level `L2` · persona `Manager` · use-case `content` · live column `TRUE`

| field | value |
|---|---|
| status | Draft (0) |
| senders | 57 |
| bcc_list | luka+crm@riverwelldata.com |
| text_only | True |
| daily_limit | 10000 |
| email_gap | 12 |
| delays per step | [3, 5, 0] |
| schedule window / timezone | 09:00–18:00 / America/Detroit |
| required vars (tab) | firstName, companyName |
| variables copy actually uses | companyName, firstName |
| variables outside the known set | (none) |

judge_campaign flags: preflight:draft_needs_activation; sender names not checked: accounts could not be fetched

**Step 1** (delay 3d)

_Variant 1_
```
Subject: am i getting this wrong?

{{firstName}}, I'm writing a piece on where property management teams lose the most hours, somewhere between owner approvals and maintenance triage most days. For context, i make content for property managers curious about AI, so I'd rather print what the people running the day actually deal with than what a vendor deck says.

What eats the most of your day?

- Luka
```

_Variant 2_
```
Subject: am i getting this wrong?

{{firstName}}, quick question from someone who's been wrong before. I've been telling people the biggest time sink in property management is maintenance coordination. For context, i make content for property managers curious about AI, and I'd rather print what operators say than what vendors claim.

Someone running the day at {{companyName}} would know better than me, what's actually eating your time?

- Luka
```

_Variant 3_
```
Subject: am i getting this wrong?

{{firstName}}, I'm asking people who actually run property management teams a plain question. For context, i make content for property managers curious about AI, so I'd rather hear it straight from you than guess.

What's the first fire you put out most mornings, before you've even had coffee?

- Luka
```

**Step 2** (delay 5d)

_Variant 1_
```
Subject: 

{{firstName}}, I'll keep this short. If the property side of your day isn't something you want to get into over email, no worries at all.

If it is, who on your team would have the sharpest answer, you or someone closer to the ground?

- Luka
```

**Step 3** (delay 0d)

_Variant 1_
```
Subject: 

{{firstName}}, last note from me on this one. If you'd rather I ask someone else on the {{companyName}} team, just point me their way and I'll take it from there.

Who should I talk to?

- Luka
```

### content/Maintenance/L2/Coordinator/11-250/content

Instantly id: `80460663-d84d-40a9-8275-62ccf1b60a6c`  
Tab row 39 · target_level `L2` · persona `Coordinator` · use-case `content` · live column `TRUE`

| field | value |
|---|---|
| status | Draft (0) |
| senders | 57 |
| bcc_list | luka+crm@riverwelldata.com |
| text_only | True |
| daily_limit | 10000 |
| email_gap | 12 |
| delays per step | [3, 5, 0] |
| schedule window / timezone | 09:00–18:00 / America/Detroit |
| required vars (tab) | firstName, companyName |
| variables copy actually uses | companyName, firstName |
| variables outside the known set | (none) |

judge_campaign flags: preflight:draft_needs_activation; sender names not checked: accounts could not be fetched

**Step 1** (delay 3d)

_Variant 1_
```
Subject: am i getting this wrong?

{{firstName}}, I'm writing a piece on where property management teams lose the most hours, somewhere between owner approvals and maintenance triage most days. For context, i make content for property managers curious about AI, so I'd rather print what the people running the day actually deal with than what a vendor deck says.

What eats the most of your day?

- Luka
```

_Variant 2_
```
Subject: am i getting this wrong?

{{firstName}}, quick question from someone who's been wrong before. I've been telling people the biggest time sink in property management is maintenance coordination. For context, i make content for property managers curious about AI, and I'd rather print what operators say than what vendors claim.

Someone running the day at {{companyName}} would know better than me, what's actually eating your time?

- Luka
```

_Variant 3_
```
Subject: am i getting this wrong?

{{firstName}}, I'm asking people who actually run property management teams a plain question. For context, i make content for property managers curious about AI, so I'd rather hear it straight from you than guess.

What's the first fire you put out most mornings, before you've even had coffee?

- Luka
```

**Step 2** (delay 5d)

_Variant 1_
```
Subject: 

{{firstName}}, I'll keep this short. If the property side of your day isn't something you want to get into over email, no worries at all.

If it is, who on your team would have the sharpest answer, you or someone closer to the ground?

- Luka
```

**Step 3** (delay 0d)

_Variant 1_
```
Subject: 

{{firstName}}, last note from me on this one. If you'd rather I ask someone else on the {{companyName}} team, just point me their way and I'll take it from there.

Who should I talk to?

- Luka
```

## Summary

| campaign | status | steps | step1 variants | uses hook? | uses location? | judge_campaign | notes |
|---|---|---|---|---|---|---|---|
| sales/Ops/L4/Owner/11-250/owner-reporting | Draft (0) | 1 | 2 | no | yes | OK (flags: preflight:draft_needs_activation; sender names not checked: accounts could not be fetched) | duplicate copy shared with: sales/Ops/L3/Head/11-250/owner-reporting, sales/Ops/L2/Manager/11-250/owner-reporting |
| sales/Ops/L4/Owner/11-250/triage-escalation | Draft (0) | 1 | 2 | no | yes | OK (flags: preflight:draft_needs_activation; sender names not checked: accounts could not be fetched) | duplicate copy shared with: sales/Ops/L3/Head/11-250/triage-escalation, sales/Ops/L2/Manager/11-250/triage-escalation |
| sales/Leasing/L4/Owner/11-250/owner-report | Draft (0) | 1 | 2 | no | yes | OK (flags: preflight:draft_needs_activation; sender names not checked: accounts could not be fetched) | duplicate copy shared with: sales/Leasing/L3/Head/11-250/owner-report, sales/Leasing/L2/Manager/11-250/owner-report |
| sales/Leasing/L4/Owner/11-250/speed-to-lead | Draft (0) | 1 | 2 | no | yes | OK (flags: preflight:draft_needs_activation; sender names not checked: accounts could not be fetched) | duplicate copy shared with: sales/Leasing/L3/Head/11-250/speed-to-lead, sales/Leasing/L2/Manager/11-250/speed-to-lead; copy uses variable(s) not in tab's required list: firstName, location |
| sales/Leasing/L4/Owner/11-250/applicant-screening | Draft (0) | 1 | 2 | no | yes | OK (flags: preflight:draft_needs_activation; sender names not checked: accounts could not be fetched) | duplicate copy shared with: sales/Leasing/L3/Head/11-250/applicant-screening, sales/Leasing/L2/Manager/11-250/applicant-screening; copy uses variable(s) not in tab's required list: firstName, location |
| sales/Maintenance/L4/Owner/11-250/omnichannel-triage | Draft (0) | 1 | 2 | no | yes | OK (flags: preflight:draft_needs_activation; sender names not checked: accounts could not be fetched) | duplicate copy shared with: sales/Maintenance/L3/Head/11-250/omnichannel-triage, sales/Maintenance/L2/Coordinator/11-250/omnichannel-triage; copy uses variable(s) not in tab's required list: firstName, location |
| sales/Maintenance/L4/Owner/11-250/vendor-follow-up | Draft (0) | 1 | 2 | no | yes | OK (flags: preflight:draft_needs_activation; sender names not checked: accounts could not be fetched) | duplicate copy shared with: sales/Maintenance/L3/Head/11-250/vendor-follow-up, sales/Maintenance/L2/Coordinator/11-250/vendor-follow-up; copy uses variable(s) not in tab's required list: firstName, location |
| sales/Maintenance/L4/Owner/11-250/invoice-intake | Draft (0) | 1 | 2 | no | yes | OK (flags: preflight:draft_needs_activation; sender names not checked: accounts could not be fetched) | duplicate copy shared with: sales/Maintenance/L3/Head/11-250/invoice-intake, sales/Maintenance/L2/Coordinator/11-250/invoice-intake; copy uses variable(s) not in tab's required list: firstName, location |
| sales/Ops/L3/Head/11-250/owner-reporting | Draft (0) | 1 | 2 | no | yes | OK (flags: preflight:draft_needs_activation; sender names not checked: accounts could not be fetched) | duplicate copy shared with: sales/Ops/L4/Owner/11-250/owner-reporting, sales/Ops/L2/Manager/11-250/owner-reporting |
| sales/Ops/L3/Head/11-250/triage-escalation | Draft (0) | 1 | 2 | no | yes | OK (flags: preflight:draft_needs_activation; sender names not checked: accounts could not be fetched) | duplicate copy shared with: sales/Ops/L4/Owner/11-250/triage-escalation, sales/Ops/L2/Manager/11-250/triage-escalation |
| sales/Leasing/L3/Head/11-250/owner-report | Draft (0) | 1 | 2 | no | yes | OK (flags: preflight:draft_needs_activation; sender names not checked: accounts could not be fetched) | duplicate copy shared with: sales/Leasing/L4/Owner/11-250/owner-report, sales/Leasing/L2/Manager/11-250/owner-report |
| sales/Leasing/L3/Head/11-250/speed-to-lead | Draft (0) | 1 | 2 | no | yes | OK (flags: preflight:draft_needs_activation; sender names not checked: accounts could not be fetched) | duplicate copy shared with: sales/Leasing/L4/Owner/11-250/speed-to-lead, sales/Leasing/L2/Manager/11-250/speed-to-lead |
| sales/Leasing/L3/Head/11-250/applicant-screening | Draft (0) | 1 | 2 | no | yes | OK (flags: preflight:draft_needs_activation; sender names not checked: accounts could not be fetched) | duplicate copy shared with: sales/Leasing/L4/Owner/11-250/applicant-screening, sales/Leasing/L2/Manager/11-250/applicant-screening |
| sales/Maintenance/L3/Head/11-250/omnichannel-triage | Draft (0) | 1 | 2 | no | yes | OK (flags: preflight:draft_needs_activation; sender names not checked: accounts could not be fetched) | duplicate copy shared with: sales/Maintenance/L4/Owner/11-250/omnichannel-triage, sales/Maintenance/L2/Coordinator/11-250/omnichannel-triage |
| sales/Maintenance/L3/Head/11-250/vendor-follow-up | Draft (0) | 1 | 2 | no | yes | OK (flags: preflight:draft_needs_activation; sender names not checked: accounts could not be fetched) | duplicate copy shared with: sales/Maintenance/L4/Owner/11-250/vendor-follow-up, sales/Maintenance/L2/Coordinator/11-250/vendor-follow-up |
| sales/Maintenance/L3/Head/11-250/invoice-intake | Draft (0) | 1 | 2 | no | yes | OK (flags: preflight:draft_needs_activation; sender names not checked: accounts could not be fetched) | duplicate copy shared with: sales/Maintenance/L4/Owner/11-250/invoice-intake, sales/Maintenance/L2/Coordinator/11-250/invoice-intake |
| sales/Ops/L2/Manager/11-250/owner-reporting | Draft (0) | 1 | 2 | no | yes | OK (flags: preflight:draft_needs_activation; sender names not checked: accounts could not be fetched) | duplicate copy shared with: sales/Ops/L4/Owner/11-250/owner-reporting, sales/Ops/L3/Head/11-250/owner-reporting; copy uses variable(s) not in tab's required list: firstName, location |
| sales/Ops/L2/Manager/11-250/triage-escalation | Draft (0) | 1 | 2 | no | yes | OK (flags: preflight:draft_needs_activation; sender names not checked: accounts could not be fetched) | duplicate copy shared with: sales/Ops/L4/Owner/11-250/triage-escalation, sales/Ops/L3/Head/11-250/triage-escalation; copy uses variable(s) not in tab's required list: firstName, location |
| sales/Leasing/L2/Manager/11-250/owner-report | Draft (0) | 1 | 2 | no | yes | OK (flags: preflight:draft_needs_activation; sender names not checked: accounts could not be fetched) | duplicate copy shared with: sales/Leasing/L4/Owner/11-250/owner-report, sales/Leasing/L3/Head/11-250/owner-report |
| sales/Leasing/L2/Manager/11-250/speed-to-lead | Draft (0) | 1 | 2 | no | yes | OK (flags: preflight:draft_needs_activation; sender names not checked: accounts could not be fetched) | duplicate copy shared with: sales/Leasing/L4/Owner/11-250/speed-to-lead, sales/Leasing/L3/Head/11-250/speed-to-lead |
| sales/Leasing/L2/Manager/11-250/applicant-screening | Draft (0) | 1 | 2 | no | yes | OK (flags: preflight:draft_needs_activation; sender names not checked: accounts could not be fetched) | duplicate copy shared with: sales/Leasing/L4/Owner/11-250/applicant-screening, sales/Leasing/L3/Head/11-250/applicant-screening |
| sales/Maintenance/L2/Coordinator/11-250/omnichannel-triage | Draft (0) | 1 | 2 | no | yes | OK (flags: preflight:draft_needs_activation; sender names not checked: accounts could not be fetched) | duplicate copy shared with: sales/Maintenance/L4/Owner/11-250/omnichannel-triage, sales/Maintenance/L3/Head/11-250/omnichannel-triage |
| sales/Maintenance/L2/Coordinator/11-250/vendor-follow-up | Draft (0) | 1 | 2 | no | yes | OK (flags: preflight:draft_needs_activation; sender names not checked: accounts could not be fetched) | duplicate copy shared with: sales/Maintenance/L4/Owner/11-250/vendor-follow-up, sales/Maintenance/L3/Head/11-250/vendor-follow-up |
| sales/Maintenance/L2/Coordinator/11-250/invoice-intake | Draft (0) | 1 | 2 | no | yes | OK (flags: preflight:draft_needs_activation; sender names not checked: accounts could not be fetched) | duplicate copy shared with: sales/Maintenance/L4/Owner/11-250/invoice-intake, sales/Maintenance/L3/Head/11-250/invoice-intake |
| podcast/L4/Owner/11-250/podcast | Active (1) | 3 | 3 | yes | no | OK (flags: sender names not checked: accounts could not be fetched) | duplicate copy shared with: podcast/Ops/L3/Head/11-250/podcast, podcast/Leasing/L3/Head/11-250/podcast, podcast/Maintenance/L3/Head/11-250/podcast |
| podcast/Ops/L3/Head/11-250/podcast | Draft (0) | 3 | 3 | yes | no | OK (flags: preflight:draft_needs_activation; sender names not checked: accounts could not be fetched) | duplicate copy shared with: podcast/L4/Owner/11-250/podcast, podcast/Leasing/L3/Head/11-250/podcast, podcast/Maintenance/L3/Head/11-250/podcast |
| podcast/Leasing/L3/Head/11-250/podcast | Draft (0) | 3 | 3 | yes | no | OK (flags: preflight:draft_needs_activation; sender names not checked: accounts could not be fetched) | duplicate copy shared with: podcast/L4/Owner/11-250/podcast, podcast/Ops/L3/Head/11-250/podcast, podcast/Maintenance/L3/Head/11-250/podcast |
| podcast/Maintenance/L3/Head/11-250/podcast | Draft (0) | 3 | 3 | yes | no | OK (flags: preflight:draft_needs_activation; sender names not checked: accounts could not be fetched) | duplicate copy shared with: podcast/L4/Owner/11-250/podcast, podcast/Ops/L3/Head/11-250/podcast, podcast/Leasing/L3/Head/11-250/podcast |
| mentorship/L4/Owner/11-250/mentorship | Paused (2) | 3 | 3 | yes | no | OK (flags: sender names not checked: accounts could not be fetched) | duplicate copy shared with: mentorship/Ops/L3/Head/11-250/mentorship, mentorship/Leasing/L3/Head/11-250/mentorship, mentorship/Maintenance/L3/Head/11-250/mentorship |
| mentorship/Ops/L3/Head/11-250/mentorship | Draft (0) | 3 | 3 | yes | no | OK (flags: preflight:draft_needs_activation; sender names not checked: accounts could not be fetched) | duplicate copy shared with: mentorship/L4/Owner/11-250/mentorship, mentorship/Leasing/L3/Head/11-250/mentorship, mentorship/Maintenance/L3/Head/11-250/mentorship |
| mentorship/Leasing/L3/Head/11-250/mentorship | Draft (0) | 3 | 3 | yes | no | OK (flags: preflight:draft_needs_activation; sender names not checked: accounts could not be fetched) | duplicate copy shared with: mentorship/L4/Owner/11-250/mentorship, mentorship/Ops/L3/Head/11-250/mentorship, mentorship/Maintenance/L3/Head/11-250/mentorship |
| mentorship/Maintenance/L3/Head/11-250/mentorship | Draft (0) | 3 | 3 | yes | no | OK (flags: preflight:draft_needs_activation; sender names not checked: accounts could not be fetched) | duplicate copy shared with: mentorship/L4/Owner/11-250/mentorship, mentorship/Ops/L3/Head/11-250/mentorship, mentorship/Leasing/L3/Head/11-250/mentorship |
| content/Ops/L2/Manager/11-250/content | Draft (0) | 3 | 3 | no | no | OK (flags: preflight:draft_needs_activation; sender names not checked: accounts could not be fetched) | duplicate copy shared with: content/Leasing/L2/Manager/11-250/content, content/Maintenance/L2/Coordinator/11-250/content; copy names the recipient's company ({{companyName}}) |
| content/Leasing/L2/Manager/11-250/content | Draft (0) | 3 | 3 | no | no | OK (flags: preflight:draft_needs_activation; sender names not checked: accounts could not be fetched) | duplicate copy shared with: content/Ops/L2/Manager/11-250/content, content/Maintenance/L2/Coordinator/11-250/content; copy names the recipient's company ({{companyName}}) |
| content/Maintenance/L2/Coordinator/11-250/content | Draft (0) | 3 | 3 | no | no | OK (flags: preflight:draft_needs_activation; sender names not checked: accounts could not be fetched) | duplicate copy shared with: content/Ops/L2/Manager/11-250/content, content/Leasing/L2/Manager/11-250/content; copy names the recipient's company ({{companyName}}) |

## Non-lane campaigns (not on the Campaigns tab)

14 campaigns in the Instantly workspace are not rows on the Campaigns tab and were out of scope for this review:

3PL List (Paused); DONE/ Commercial PM list (Completed); DONE/ Medical Staffing agency (Paused); DONE/ PM company list (Paused); Dental list (Paused); Franchise owner list (Paused); Funeral Homes (Paused); HVAC services (Paused); PM list all in one (Paused); RE Brokerage list (Paused); Self-storage (Paused); Solar Company list (Paused); Vet clinic list (Paused); ZZ TEST - crm@ BCC verification (Paused)
