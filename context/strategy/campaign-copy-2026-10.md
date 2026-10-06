# Campaign copy · Oct 2026 · Smartlead build source

Built from the outline doc (1cQst9w0NA9_nZivfpUB8DO2o8rkjA6Wu88NOu8zivzE), campaign 1 · C-suite · Sales,
approved by Luka 2026-10-05. Parsed by `tools/ingest/copy_doc.py`; `campaign_reconcile --copy-doc` builds
the Smartlead draft campaigns from it. Step 1 variants per row: A, A with ai, B, B with ai (Luka's AI vs
no-AI test: the ai versions differ by one phrase). Delays use our after-semantics: [3, 5, 0] = day 0 / 3 / 8.
Step 2 has an empty subject so it threads as a reply; step 3 starts a new thread ("your listings").

## Sales campaigns

### sales/Leasing/L4/C-suite/11-250/slow-listing

Tab row 2 · target_level `L4` · persona `C-suite` · use-case `slow-listing`

| field | value |
|---|---|
| status | Draft (0) |
| senders | 0 |
| bcc_list | crm@naironai.com |
| text_only | True |
| daily_limit | 10000 |
| email_gap | 12 |
| delays per step | [3, 5, 0] |
| schedule window / timezone | 09:00–18:00 / America/Detroit |
| required vars (tab) | firstName, listing_name, listing_days, l3_first_name |

**Step 1** (delay 3d)

_Variant 1_
```
Subject: {{listing_name}} days on market

Hi {{first_name}},

{{listing_name}} has been on the market {{listing_days}} days. Do your owners start getting nervous after 30 days?

Carroll, the Atlanta apartment operator, booked 40% of its tours by answering every call the moment it rang.

For 30 days, on the house, we'll set up the same thing on your listings. Every call and inquiry gets answered right away and followed up as many as 12 times until a tour is booked.

Want me to send a short video of it booking a tour?

Best,
Luka
```

_Variant 2_
```
Subject: {{listing_name}} days on market

Hi {{first_name}},

{{listing_name}} has been on the market {{listing_days}} days. Do your owners start getting nervous after 30 days?

Carroll, the Atlanta apartment operator, booked 40% of its tours by answering every call the moment it rang.

For 30 days, on the house, we'll set up an ai voice agent on your listings. Every call and inquiry gets answered right away and followed up as many as 12 times until a tour is booked.

Want me to send a short video of it booking a tour?

Best,
Luka
```

_Variant 3_
```
Subject: {{listing_name}} days on market

Hi {{first_name}},

{{listing_name}} has been on the market {{listing_days}} days.

Close to half of rental inquiries come in after the office closes. By Monday, the renter has moved on.

How many of the calls on that listing came in after 6pm?

We're building case studies, so for 30 days we'll make sure every call and inquiry on your listings gets answered and the tour gets booked. It's free and we do the setup.

Want to try it on {{listing_name}}?

Best,
Luka
```

_Variant 4_
```
Subject: {{listing_name}} days on market

Hi {{first_name}},

{{listing_name}} has been on the market {{listing_days}} days.

Close to half of rental inquiries come in after the office closes. By Monday, the renter has moved on.

How many of the calls on that listing came in after 6pm?

We're building case studies, so for 30 days our ai voice agent will answer every call and inquiry on your listings and book the tour. It's free and we do the setup.

Want to try it on {{listing_name}}?

Best,
Luka
```

**Step 2** (delay 5d)

_Variant 1_
```
Subject: 

{{first_name}}, one more thing.

It covers up to 10 of your listings, {{listing_name}} included. Setup takes 48 hours. You swap the phone number on your Zillow listings and share your tour calendar, and we handle the rest.

Our bar is a booked tour for at least 30% of the leads that come in. On day 31 it switches off on its own, so there's nothing to cancel.

Want it live on your listings this week?

Best,
Luka
```

**Step 3** (delay 0d)

_Variant 1_
```
Subject: your listings

Hi {{first_name}},

Last note from me.

For 30 days, every call and inquiry on up to 10 of your listings gets answered and the tours get booked. It's free and live 48 hours after you say yes.

Would you loop in {{l3_first_name}}, or is this one for you?

Best,
Luka
```

### sales/Leasing/L4/C-suite/11-250/listing-named

Tab row 3 · target_level `L4` · persona `C-suite` · use-case `listing-named`

| field | value |
|---|---|
| status | Draft (0) |
| senders | 0 |
| bcc_list | crm@naironai.com |
| text_only | True |
| daily_limit | 10000 |
| email_gap | 12 |
| delays per step | [3, 5, 0] |
| schedule window / timezone | 09:00–18:00 / America/Detroit |
| required vars (tab) | firstName, listing_name, l3_first_name |

**Step 1** (delay 3d)

_Variant 1_
```
Subject: {{listing_name}}

Hi {{first_name}},

{{listing_name}} is still on the market.

Carroll, the Atlanta apartment operator, booked 40% of its tours by answering every call the moment it rang.

For 30 days, on the house, we'll set up the same thing on your listings. Every call and inquiry gets answered right away and followed up as many as 12 times until a tour is booked.

Want me to send a short video of it booking a tour?

Best,
Luka
```

_Variant 2_
```
Subject: {{listing_name}}

Hi {{first_name}},

{{listing_name}} is still on the market.

Carroll, the Atlanta apartment operator, booked 40% of its tours by answering every call the moment it rang.

For 30 days, on the house, we'll set up an ai voice agent on your listings. Every call and inquiry gets answered right away and followed up as many as 12 times until a tour is booked.

Want me to send a short video of it booking a tour?

Best,
Luka
```

_Variant 3_
```
Subject: {{listing_name}}

Hi {{first_name}},

{{listing_name}} is still on the market.

Close to half of rental inquiries come in after the office closes. By Monday, the renter has moved on.

How many of the calls on that listing came in after 6pm?

We're building case studies, so for 30 days we'll make sure every call and inquiry on your listings gets answered and the tour gets booked. It's free and we do the setup.

Want to try it on {{listing_name}}?

Best,
Luka
```

_Variant 4_
```
Subject: {{listing_name}}

Hi {{first_name}},

{{listing_name}} is still on the market.

Close to half of rental inquiries come in after the office closes. By Monday, the renter has moved on.

How many of the calls on that listing came in after 6pm?

We're building case studies, so for 30 days our ai voice agent will answer every call and inquiry on your listings and book the tour. It's free and we do the setup.

Want to try it on {{listing_name}}?

Best,
Luka
```

**Step 2** (delay 5d)

_Variant 1_
```
Subject: 

{{first_name}}, one more thing.

It covers up to 10 of your listings, {{listing_name}} included. Setup takes 48 hours. You swap the phone number on your Zillow listings and share your tour calendar, and we handle the rest.

Our bar is a booked tour for at least 30% of the leads that come in. On day 31 it switches off on its own, so there's nothing to cancel.

Want it live on your listings this week?

Best,
Luka
```

**Step 3** (delay 0d)

_Variant 1_
```
Subject: your listings

Hi {{first_name}},

Last note from me.

For 30 days, every call and inquiry on up to 10 of your listings gets answered and the tours get booked. It's free and live 48 hours after you say yes.

Would you loop in {{l3_first_name}}, or is this one for you?

Best,
Luka
```

