# Campaign copy · Oct 2026 · Smartlead build source

Built from the outline doc (1cQst9w0NA9_nZivfpUB8DO2o8rkjA6Wu88NOu8zivzE) after the persona committee
rewrite of 2026-10-06 (two rating loops; before/after text in `context/strategy/backups/`). Parsed by
`tools/ingest/copy_doc.py`; `campaign_reconcile --copy-doc` builds the Smartlead draft campaigns from it.

- `{{outreach_hook}}` is the one personalized line, written fresh per prospect from research and approved
  by Luka (Attio `outreach_hook`, `hook_status`). Sales: a plain fact naming the subject's listing.
  Podcast and mentorship: the researched hook. Content campaigns carry no hook.
- Step 1 variants test only the fixed body; every variant of a step shares its subject.
- Delays use our after-semantics: sales [3, 5, 0] = day 0 / 3 / 8; podcast, mentorship and content
  [3, 0] = day 0 / 3. An empty subject threads the step as a reply; a subject starts a new thread.
- Campaign 1 is one campaign in the outline; the tab still has two rows for it (slow-listing and its
  listing-named fallback), so both rows carry the same copy.

## Sales campaigns

### sales/Leasing/L4/C-suite/11-250/slow-listing

Tab row 2 · target_level `L4` · persona `C-suite` · use-case `slow-listing`

| field | value |
|---|---|
| status | Draft (0) |
| senders | 0 |
| bcc_list | luka+crm@riverwelldata.com |
| text_only | True |
| daily_limit | 10000 |
| email_gap | 12 |
| delays per step | [3, 5, 0] |
| schedule window / timezone | 09:00–18:00 / America/Detroit |
| required vars (tab) | firstName, listing_name, outreach_hook |

**Step 1** (delay 3d)

_Variant 1_
```
Subject: {{listing_name}}

Hi {{firstName}},

{{outreach_hook}}

Carroll, the Atlanta apartment operator, booked 40% of its tours with an ai assistant that answered every call.

For 30 days, on the house, we'll set up one like it on your listings. Every call and inquiry gets answered right away and followed up until a tour is booked. You'd see every conversation it has, and anything it can't answer goes straight to your team.

Want me to send a short video of it booking a tour?

Best,
Luka
```

_Variant 2_
```
Subject: {{listing_name}}

Hi {{firstName}},

{{outreach_hook}}

More than half of rental inquiries come in after the office closes.

We're building case studies, so for 30 days we'll make sure every call and inquiry on your listings gets answered and the tour gets booked, nights and weekends included. Anything tricky goes to your team. It's free and we do the setup.

Want to try it on that listing?

Best,
Luka
```

**Step 2** (delay 5d)

_Variant 1_
```
Subject: 

{{firstName}}, one more thing.

It covers up to 10 of your listings. Setup takes 48 hours. You swap the phone number on those listings and share your tour calendar, and we handle the rest.

Our bar is to book tours for at least 30% of the leads that come in. On day 31 it switches off on its own, so there's nothing to cancel.

Want to start with two or three listings?

Best,
Luka
```

**Step 3** (delay 0d)

_Variant 1_
```
Subject: your listings

Hi {{firstName}},

Last note from me.

For 30 days, every call and inquiry on up to 10 of your listings gets answered and the tours get booked. It's practically like having a leasing team on deck. Your team still runs every tour, and it's free and live 48 hours after you say yes.

Would you loop in whoever runs leasing, or is this one for you?

Best,
Luka
```

### sales/Leasing/L4/C-suite/11-250/listing-named

Tab row 3 · target_level `L4` · persona `C-suite` · use-case `listing-named`

| field | value |
|---|---|
| status | Draft (0) |
| senders | 0 |
| bcc_list | luka+crm@riverwelldata.com |
| text_only | True |
| daily_limit | 10000 |
| email_gap | 12 |
| delays per step | [3, 5, 0] |
| schedule window / timezone | 09:00–18:00 / America/Detroit |
| required vars (tab) | firstName, listing_name, outreach_hook |

**Step 1** (delay 3d)

_Variant 1_
```
Subject: {{listing_name}}

Hi {{firstName}},

{{outreach_hook}}

Carroll, the Atlanta apartment operator, booked 40% of its tours with an ai assistant that answered every call.

For 30 days, on the house, we'll set up one like it on your listings. Every call and inquiry gets answered right away and followed up until a tour is booked. You'd see every conversation it has, and anything it can't answer goes straight to your team.

Want me to send a short video of it booking a tour?

Best,
Luka
```

_Variant 2_
```
Subject: {{listing_name}}

Hi {{firstName}},

{{outreach_hook}}

More than half of rental inquiries come in after the office closes.

We're building case studies, so for 30 days we'll make sure every call and inquiry on your listings gets answered and the tour gets booked, nights and weekends included. Anything tricky goes to your team. It's free and we do the setup.

Want to try it on that listing?

Best,
Luka
```

**Step 2** (delay 5d)

_Variant 1_
```
Subject: 

{{firstName}}, one more thing.

It covers up to 10 of your listings. Setup takes 48 hours. You swap the phone number on those listings and share your tour calendar, and we handle the rest.

Our bar is to book tours for at least 30% of the leads that come in. On day 31 it switches off on its own, so there's nothing to cancel.

Want to start with two or three listings?

Best,
Luka
```

**Step 3** (delay 0d)

_Variant 1_
```
Subject: your listings

Hi {{firstName}},

Last note from me.

For 30 days, every call and inquiry on up to 10 of your listings gets answered and the tours get booked. It's practically like having a leasing team on deck. Your team still runs every tour, and it's free and live 48 hours after you say yes.

Would you loop in whoever runs leasing, or is this one for you?

Best,
Luka
```

### sales/Leasing/L3/Head/11-250/slow-listing

Tab row 7 · target_level `L3` · persona `Head` · use-case `slow-listing`

| field | value |
|---|---|
| status | Draft (0) |
| senders | 0 |
| bcc_list | luka+crm@riverwelldata.com |
| text_only | True |
| daily_limit | 10000 |
| email_gap | 12 |
| delays per step | [3, 5, 0] |
| schedule window / timezone | 09:00–18:00 / America/Detroit |
| required vars (tab) | firstName, listing_name, outreach_hook |

**Step 1** (delay 3d)

_Variant 1_
```
Subject: {{listing_name}}

Hi {{firstName}},

{{outreach_hook}}

Carroll, the Atlanta apartment operator, booked 40% of its tours with an ai assistant that answered every call.

For 30 days, free, we'll set up one like it that takes the calls nobody can get to, nights and weekends, and books the tour on your calendar. Anything about screening or eligibility goes straight to your agents.

Want me to send a short video of it booking a tour?

Best,
Luka
```

_Variant 2_
```
Subject: {{listing_name}}

Hi {{firstName}},

{{outreach_hook}}

RentEngine found more than half of rental leads come in after hours.

For 30 days, free, we'll answer the calls on that listing that nobody can get to and put the tour on your calendar. Anything about screening or eligibility goes straight to your agents.

Who picks up the calls on it after 6pm right now?

Best,
Luka
```

**Step 2** (delay 5d)

_Variant 1_
```
Subject: 

{{firstName}}, one more thing.

We'd give you a new number for up to 10 of your listings, live 48 hours after you say yes. You put it on those listings and share your tour calendar, and we handle the rest.

Our bar is to book tours for at least 30% of the leads that come in. On day 31 you get a list of every call it answered and which ones turned into tours. Then it switches off on its own.

Want to start with two or three listings?

Best,
Luka
```

**Step 3** (delay 0d)

_Variant 1_
```
Subject: {{listing_name}}

Hi {{firstName}},

We can start with just {{listing_name}}, nights and weekends only, so it never touches your team's day. Every call on it gets answered and the tour gets booked on your calendar, free for 30 days.

Worth trying, or should I send a short video first?

Best,
Luka
```

### sales/Leasing/L2/Manager/11-250/slow-listing

Tab row 9 · target_level `L2` · persona `Manager` · use-case `slow-listing`

| field | value |
|---|---|
| status | Draft (0) |
| senders | 0 |
| bcc_list | luka+crm@riverwelldata.com |
| text_only | True |
| daily_limit | 10000 |
| email_gap | 12 |
| delays per step | [3, 5, 0] |
| schedule window / timezone | 09:00–18:00 / America/Detroit |
| required vars (tab) | firstName, listing_name, outreach_hook |

**Step 1** (delay 3d)

_Variant 1_
```
Subject: {{listing_name}}

Hi {{firstName}},

{{outreach_hook}}

We can put a separate number on listings like that one, so your main line stays as is. It answers every call and inquiry and books the tour onto your calendar. Anything about pricing or policy comes straight to you, so it never guesses.

When you're out on tours, who's catching the calls on it?

Best,
Luka
```

_Variant 2_
```
Subject: {{listing_name}}

Hi {{firstName}},

{{outreach_hook}}

We can put a separate number on listings like that one, so your main line stays as is. After you close, it answers every call and inquiry and books the tours onto your calendar, so the morning starts with tours already set.

What happens to the calls that come in after you close?

Best,
Luka
```

**Step 2** (delay 5d)

_Variant 1_
```
Subject: 

{{firstName}}, one more thing.

I can put together a one-page plan for {{listing_name}} you could take upstairs. Nothing goes live until it's approved, and you see every conversation it has with a renter. It's free for 30 days and switches off on its own.

Want me to send it over?

Best,
Luka
```

**Step 3** (delay 0d)

_Variant 1_
```
Subject: one listing

Hi {{firstName}},

Last note from me. We'd set it up free for 30 days on whichever listing gets the most calls while you're out showing. Every tour it books lands on your calendar, and you see every conversation.

Which listing would you put it on?

Best,
Luka
```

### sales/Leasing/L1/Agent/11-250/intro

Tab row 11 · target_level `L1` · persona `Agent` · use-case `intro`

| field | value |
|---|---|
| status | Draft (0) |
| senders | 0 |
| bcc_list | luka+crm@riverwelldata.com |
| text_only | True |
| daily_limit | 10000 |
| email_gap | 12 |
| delays per step | [3, 5, 0] |
| schedule window / timezone | 09:00–18:00 / America/Detroit |
| required vars (tab) | firstName, listing_name, outreach_hook |

**Step 1** (delay 3d)

_Variant 1_
```
Subject: {{listing_name}}

Hi {{firstName}},

{{outreach_hook}}

I'm building ai that picks up the calls you miss when you're out on a showing or stuck on another call. It puts the tour on your calendar, so the showing and the lease stay yours.

How often does the phone ring while you're not available?

Best,
Luka
```

_Variant 2_
```
Subject: {{listing_name}}

Hi {{firstName}},

{{outreach_hook}}

We can set up a number for listings like that one that picks up the late calls and puts the tours on your calendar, so you get your evenings back.

Do you end up answering those after hours?

Best,
Luka
```

**Step 2** (delay 5d)

_Variant 1_
```
Subject: 

{{firstName}}, one more thing. It's free for 30 days, and there's nothing for you to set up. Your manager would be the one to try it.

Who would that be at your company?

Best,
Luka
```

**Step 3** (delay 0d)

_Variant 1_
```
Subject: who runs leasing?

Hi {{firstName}},

Last note from me. I can write a short note you could forward to whoever runs leasing, so you're not the one pitching anything. If it helps your office, you're the one who found it.

Should I send it over, or leave you alone?

Best,
Luka
```

## Podcast, mentorship and content campaigns

### podcast/Leasing/L4/C-suite/11-250/guest-invite

Tab row 4 · target_level `L4` · persona `C-suite` · use-case `guest-invite`

| field | value |
|---|---|
| status | Draft (0) |
| senders | 0 |
| bcc_list | luka+crm@riverwelldata.com |
| text_only | True |
| daily_limit | 10000 |
| email_gap | 12 |
| delays per step | [3, 0] |
| schedule window / timezone | 09:00–18:00 / America/Detroit |
| required vars (tab) | firstName, outreach_hook |

**Step 1** (delay 3d)

_Variant 1_
```
Subject: guest on my podcast?

Hi {{firstName}}, {{outreach_hook}}

It's a new show where operators talk about what they've kept human as AI comes into the business. You'd be one of the first guests, and it's 25 minutes on zoom.

We can do a short intro call first. Open to it?

Best,
Luka
```

_Variant 2_
```
Subject: guest on my podcast?

Hi {{firstName}}, {{outreach_hook}}

I run a small property management company for my family's units and make content for property managers curious about AI. On the show, operators talk about what they've kept human and what they've handed to AI. It's 25 minutes on zoom, no prep.

Up for it?

Best,
Luka
```

**Step 2** (delay 0d)

_Variant 1_
```
Subject: 

{{firstName}}, last note from me.

I've spent five years in AI, and this past year I've also run a small property management company for my family's units. I'd ask you what you'd never hand to AI, and what you'd do differently if you started today.

Would a quick intro call work, or is there someone you'd point me to who'd be a great guest?

Best,
Luka
```

### mentorship/Leasing/L4/C-suite/11-250/advice

Tab row 5 · target_level `L4` · persona `C-suite` · use-case `advice`

| field | value |
|---|---|
| status | Draft (0) |
| senders | 0 |
| bcc_list | luka+crm@riverwelldata.com |
| text_only | True |
| daily_limit | 10000 |
| email_gap | 12 |
| delays per step | [3, 0] |
| schedule window / timezone | 09:00–18:00 / America/Detroit |
| required vars (tab) | firstName, outreach_hook |

**Step 1** (delay 3d)

_Variant 1_
```
Subject: request for advice

Hi {{firstName}}, {{outreach_hook}}

Every AI company in property management is selling AI that will get rid of the human. I believe AI works best with humans in the loop, and I want to build it that way.

I'm stuck on where a renter or an owner should always get a person. With your experience, I'd love your help shaping it so people don't lose their jobs. Would you give me 20 minutes to pick your brain on AI?

Best,
Luka
```

_Variant 2_
```
Subject: request for advice

Hi {{firstName}}, {{outreach_hook}}

A bit on me. Five years in AI, and this past year running a small property management company for my family's units. I'm building AI for property management, and I know I'll get parts of it wrong.

Can I get 20 minutes to hear what I'm missing?

Best,
Luka
```

**Step 2** (delay 0d)

_Variant 1_
```
Subject: 

{{firstName}}, last note from me. I'd ask how you think about AI and your people, and you'd tell me where I'm wrong.

Would you give me 20 minutes, or just tell me in one line what you'd never let AI handle at your company?

Best,
Luka
```

### content/Leasing/L4/C-suite/11-250/advice

Tab row 6 · target_level `L4` · persona `C-suite` · use-case `advice`

| field | value |
|---|---|
| status | Draft (0) |
| senders | 0 |
| bcc_list | luka+crm@riverwelldata.com |
| text_only | True |
| daily_limit | 10000 |
| email_gap | 12 |
| delays per step | [3, 0] |
| schedule window / timezone | 09:00–18:00 / America/Detroit |
| required vars (tab) | firstName |

**Step 1** (delay 3d)

_Variant 1_
```
Subject: AI content for operators

Hi {{firstName}},

To be honest, you don't know me and I have nothing to sell you. I'm just looking for some advice.

I love property management because it's a people's business, and I've spent five years in AI. This past year I've also run a small property management company for my family's units.

I make free AI content for property managers, over 10 hours of it online, and I want it to be useful to operators like you.

What's one thing you've tried with AI that you wish someone had shown you first?

Best,
Luka
```

**Step 2** (delay 0d)

_Variant 1_
```
Subject: 

{{firstName}}, last note from me. A one-line answer is plenty.

Would it help more to see one real workflow done start to finish, or how to get your team using AI without feeling replaced?

Best,
Luka
```

### podcast/Leasing/L3/Head/11-250/guest-invite

Tab row 8 · target_level `L3` · persona `Head` · use-case `guest-invite`

| field | value |
|---|---|
| status | Draft (0) |
| senders | 0 |
| bcc_list | luka+crm@riverwelldata.com |
| text_only | True |
| daily_limit | 10000 |
| email_gap | 12 |
| delays per step | [3, 0] |
| schedule window / timezone | 09:00–18:00 / America/Detroit |
| required vars (tab) | firstName, outreach_hook |

**Step 1** (delay 3d)

_Variant 1_
```
Subject: one of my first podcast guests?

Hi {{firstName}}, {{outreach_hook}}

I make free AI content for property managers, over 10 hours of it online. On my new show, I ask people running leasing what they'd never hand to AI. It's 25 minutes on zoom.

We can do a short intro call first. Open to it?

Best,
Luka
```

**Step 2** (delay 0d)

_Variant 1_
```
Subject: 

{{firstName}}, last note from me.

For the last year I've run a small property management company for my family's rentals, and I've spent five years in AI. I'd ask you how your team handles after-hours leads and what you've kept human.

Would a quick intro call work, or is there someone else in leasing you think I should talk to?

Best,
Luka
```

### content/Leasing/L2/Manager/11-250/advice

Tab row 10 · target_level `L2` · persona `Manager` · use-case `advice`

| field | value |
|---|---|
| status | Draft (0) |
| senders | 0 |
| bcc_list | luka+crm@riverwelldata.com |
| text_only | True |
| daily_limit | 10000 |
| email_gap | 12 |
| delays per step | [3, 0] |
| schedule window / timezone | 09:00–18:00 / America/Detroit |
| required vars (tab) | firstName |

**Step 1** (delay 3d)

_Variant 1_
```
Subject: AI content for leasing teams

Hi {{firstName}},

To be honest, you don't know me and I have nothing to sell you. I'm just looking for some advice.

I love property management because it's a people's business. I've spent five years in AI, and this past year I've run a small property management company for my family's units.

I make free AI content for property managers, over 10 hours of it so far. I want the next videos to be short ones your agents can watch and use that same week.

What's the one thing you wish you didn't have to teach every new agent yourself?

Best,
Luka
```

_Variant 2_
```
Subject: AI content for leasing teams

Hi {{firstName}},

To be honest, you don't know me and I have nothing to sell you. I'm just looking for some advice.

I've been in AI for five years, and this past year I've run a small property management company for my family's units. I make free AI content for property managers, over 10 hours of it so far.

I want the next videos to be ones you could hand your agents. Would you rather see follow-up texts that don't sound like a bot, or how to get a new agent up to speed faster?

Best,
Luka
```

**Step 2** (delay 0d)

_Variant 1_
```
Subject: 

{{firstName}}, last note from me. A one-line answer is plenty, and I'll send you what I make from it.

What would you never let AI say to a renter?

Best,
Luka
```

### content/Leasing/L1/Agent/11-250/advice

Tab row 12 · target_level `L1` · persona `Agent` · use-case `advice`

| field | value |
|---|---|
| status | Draft (0) |
| senders | 0 |
| bcc_list | luka+crm@riverwelldata.com |
| text_only | True |
| daily_limit | 10000 |
| email_gap | 12 |
| delays per step | [3, 0] |
| schedule window / timezone | 09:00–18:00 / America/Detroit |
| required vars (tab) | firstName |

**Step 1** (delay 3d)

_Variant 1_
```
Subject: AI content for leasing agents

Hi {{firstName}},

To be honest, you don't know me and I have nothing to sell you. I'm just looking for some advice.

I've been in AI for five years, and this past year I've run a small property management company for my family's units. I've made over 10 hours of free AI content for property managers, and now I want to make videos for the people answering the phones.

Would a video on texting leads who ghost you be useful?

Best,
Luka
```

_Variant 2_
```
Subject: AI content for leasing agents

Hi {{firstName}},

To be honest, you don't know me and I have nothing to sell you. I'm just looking for some advice.

I've been in AI for five years, and this past year I've run a small property management company for my family's units. I've put over 10 hours of free AI videos online for property managers, and I want the next ones to be for leasing agents.

What's the most annoying thing leads do?

Best,
Luka
```

**Step 2** (delay 0d)

_Variant 1_
```
Subject: 

{{firstName}}, last note from me. I'm making the leasing agent videos next, and I'd send you the first one.

Would texts for ghosted leads, or an honest take on whether AI takes leasing jobs, be more useful to you?

Best,
Luka
```

## Sales campaigns, per-lead copy (from 2026-10-26)

The hook x magnet redesign (phase 1, `loops/sales-hook-magnet/`): email 1 carries one hook line written
per person by a subscription agent, plus one lead-magnet line sent word for word from the Outreach Copy
sheet, inside the fixed frame `EMAIL_1_FRAME` (`tools/ingest/outreach_copy.py`). Luka approves every
email 1 in Attio before it sends. Emails 2 and 3 are pre-written per magnet in that same sheet and filled
by code with no model in the loop. All four texts below arrive as per-lead Smartlead custom variables
(`subject_1`, `email_1`, `email_2`, `email_3`; `copy_doc.PER_LEAD_TOKENS`), never as a shared campaign
variant, so, unlike every section above, there is only ever **one** variant per step here, and that one
variant's "copy" is nothing but the per-lead token itself. `copy_doc.uses_per_lead_copy(spec)` is how
`campaign_reconcile` tells these four rows apart from the research-driven ones above (which fill
`firstName`/`listing_name`/`outreach_hook` per pick, not per-lead free text): the row's required vars are
exactly this set, so nothing in `copy_stage`'s token scan ever flags `subject_1`/`email_1`/`email_2`/
`email_3` as unmapped. Senders are the live pool (`referrals.prod_senders(provider)`, 138 today) assigned
at create. These four rows have no later WP13 sender pass the way a fresh content/podcast create does,
since the loop activates them through `sales_campaigns activate`, never Luka by hand, only after READBACK
is all equal and only after Luka's own first approved magnet dispatch (D7). Created DRAFTED; no opt-out
line in any step, matching every other section in this doc since 2026-10-21.

### sales/Leasing/L4/C-suite/11-250/magnet

target_level `L4` · persona `C-suite` · use-case `magnet`

| field | value |
|---|---|
| status | Draft (0) |
| senders | 138 |
| bcc_list | luka+crm@riverwelldata.com |
| text_only | True |
| daily_limit | 10000 |
| email_gap | 12 |
| delays per step | [3, 5, 0] |
| schedule window / timezone | 10:00–18:00 / America/Detroit |
| required vars (tab) | subject_1, email_1, email_2, email_3 |

**Step 1** (delay 3d)

_Variant 1_
```
Subject: {{subject_1}}

{{email_1}}
```

**Step 2** (delay 5d)

_Variant 1_
```
Subject: 

{{email_2}}
```

**Step 3** (delay 0d)

_Variant 1_
```
Subject: 

{{email_3}}
```

### sales/Leasing/L3/Head/11-250/magnet

target_level `L3` · persona `Head` · use-case `magnet`

| field | value |
|---|---|
| status | Draft (0) |
| senders | 138 |
| bcc_list | luka+crm@riverwelldata.com |
| text_only | True |
| daily_limit | 10000 |
| email_gap | 12 |
| delays per step | [3, 5, 0] |
| schedule window / timezone | 10:05–18:00 / America/Detroit |
| required vars (tab) | subject_1, email_1, email_2, email_3 |

**Step 1** (delay 3d)

_Variant 1_
```
Subject: {{subject_1}}

{{email_1}}
```

**Step 2** (delay 5d)

_Variant 1_
```
Subject: 

{{email_2}}
```

**Step 3** (delay 0d)

_Variant 1_
```
Subject: 

{{email_3}}
```

### sales/Leasing/L2/Manager/11-250/magnet

target_level `L2` · persona `Manager` · use-case `magnet`

| field | value |
|---|---|
| status | Draft (0) |
| senders | 138 |
| bcc_list | luka+crm@riverwelldata.com |
| text_only | True |
| daily_limit | 10000 |
| email_gap | 12 |
| delays per step | [3, 5, 0] |
| schedule window / timezone | 10:10–18:00 / America/Detroit |
| required vars (tab) | subject_1, email_1, email_2, email_3 |

**Step 1** (delay 3d)

_Variant 1_
```
Subject: {{subject_1}}

{{email_1}}
```

**Step 2** (delay 5d)

_Variant 1_
```
Subject: 

{{email_2}}
```

**Step 3** (delay 0d)

_Variant 1_
```
Subject: 

{{email_3}}
```

### sales/Leasing/L1/Agent/11-250/magnet

target_level `L1` · persona `Agent` · use-case `magnet`

| field | value |
|---|---|
| status | Draft (0) |
| senders | 138 |
| bcc_list | luka+crm@riverwelldata.com |
| text_only | True |
| daily_limit | 10000 |
| email_gap | 12 |
| delays per step | [3, 5, 0] |
| schedule window / timezone | 10:15–18:00 / America/Detroit |
| required vars (tab) | subject_1, email_1, email_2, email_3 |

**Step 1** (delay 3d)

_Variant 1_
```
Subject: {{subject_1}}

{{email_1}}
```

**Step 2** (delay 5d)

_Variant 1_
```
Subject: 

{{email_2}}
```

**Step 3** (delay 0d)

_Variant 1_
```
Subject: 

{{email_3}}
```
