# wp12 copy-doc fixture — miniature, real format, one behaviour per section

Mirrors `context/strategy/campaign-copy-review-2026-09-15.md`'s exact shape
(headings, config table, step/variant blocks) at a size a human can read in
one sitting. Every section below isolates one behaviour `test_copy_doc.py`
checks against.

## Sales campaigns

### sales/Ops/L4/Owner/11-250/fx-basic-rename

Instantly id: `11111111-1111-1111-1111-111111111111`  
Tab row 2 · target_level `L4` · persona `Owner` · use-case `fx-basic-rename` · live column `TRUE`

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
| variables copy actually uses | accountSignature, firstName, companyName, location |
| variables outside the known set | (none) |

judge_campaign flags: preflight:draft_needs_activation; sender names not checked: accounts could not be fetched

**Step 1** (delay 0d)

_Variant 1_
```
Subject: Hi {{firstName}}, quick one

Hey {{firstName}},

We talked to a few teams at {{companyName}} in {{location}} about this exact problem.

Can I send a short video on how this works?

{{accountSignature}}
```

_Variant 2_
```
Subject: {{companyName}}'s owner report

Hey {{firstName}},

Same idea, a different angle for {{companyName}}.

{{accountSignature}}
```

### podcast/Ops/L3/Head/11-250/fx-uneven-variants

Instantly id: `22222222-2222-2222-2222-222222222222`  
Tab row 28 · target_level `L3` · persona `Head` · use-case `fx-uneven-variants` · live column `TRUE`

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

Quick call to get to know each other, and if it clicks we record.

- Luka
```

_Variant 2_
```
Subject: one of our first podcast guests?

{{firstName}}, {{outreach_hook}}

Different opener, same ask.

- Luka
```

_Variant 3_
```
Subject: one of our first podcast guests?

{{firstName}}, {{outreach_hook}}

Third opener, same ask.

- Luka
```

**Step 2** (delay 5d)

_Variant 1_
```
Subject: 

Figured I'd add some context in case the first note was thin.

- Luka
```

**Step 3** (delay 0d)

_Variant 1_
```
Subject: 

Last note from me, I won't keep filling your inbox.

- Luka
```

## Mentorship campaigns

### mentorship/L4/Owner/11-250/fx-paused-status

Instantly id: `33333333-3333-3333-3333-333333333333`  
Tab row 31 · target_level `L4` · persona `Owner` · use-case `fx-paused-status` · live column `TRUE`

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
Subject: a quick ask

{{firstName}}, {{outreach_hook}}

Would love ten minutes of your time.

Thanks,
{{accountSignature}}
```

**Step 2** (delay 5d)

_Variant 1_
```
Subject: 

Following up on the note above.

- Luka
```

**Step 3** (delay 0d)

_Variant 1_
```
Subject: 

Last note, no hard feelings either way.

- Luka
```

## Content campaigns

### content/Ops/L2/Manager/11-250/fx-copy-pending

Instantly id: `44444444-4444-4444-4444-444444444444`  
Tab row 37 · target_level `L2` · persona `Manager` · use-case `fx-copy-pending` · live column `TRUE`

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
| required vars (tab) | firstName, companyName |
| variables copy actually uses | companyName, firstName |
| variables outside the known set | (none) |

judge_campaign flags: preflight:draft_needs_activation; sender names not checked: accounts could not be fetched

**Step 1** (delay 0d)

_Variant 1_
```
Subject: COPY PENDING

{{firstName}}, COPY PENDING for {{companyName}}.

- Luka
```

### sales/Leasing/L4/Owner/11-250/fx-personalization-carry

Instantly id: `55555555-5555-5555-5555-555555555555`  
Tab row 4 · target_level `L4` · persona `Owner` · use-case `fx-personalization-carry` · live column `TRUE`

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
| variables copy actually uses | accountSignature, firstName, personalization |
| variables outside the known set | (none) |

judge_campaign flags: preflight:draft_needs_activation; sender names not checked: accounts could not be fetched

**Step 1** (delay 0d)

_Variant 1_
```
Subject: a PM company in {{personalization}}

Hey {{firstName}},

We just helped a PM company in {{personalization}} cut vacancy days.

{{accountSignature}}
```

### sales/Ops/L2/Manager/11-250/fx-unknown-status-and-unmapped

Instantly id: `66666666-6666-6666-6666-666666666666`  
Tab row 18 · target_level `L2` · persona `Manager` · use-case `fx-unknown-status-and-unmapped` · live column `TRUE`

| field | value |
|---|---|
| status | Bounced (9) |
| senders | 57 |
| bcc_list | luka+crm@riverwelldata.com, ops@naironai.com |
| text_only | True |
| daily_limit | 10000 |
| email_gap | 12 |
| delays per step | [0] |
| schedule window / timezone | 09:00–18:00 / America/Detroit |
| required vars (tab) | (none listed) |
| variables copy actually uses | firstName, weirdToken |
| variables outside the known set | weirdToken |

judge_campaign flags: preflight:draft_needs_activation; sender names not checked: accounts could not be fetched

**Step 1** (delay 0d)

_Variant 1_
```
Subject: Results or it's on us, {{firstName}}

Hey {{firstName}},

Testing an unmapped token: {{weirdToken}}.

- Luka
```

### sales/Maintenance/L3/Head/11-250/fx-whitespace-tolerant

Instantly id: `77777777-7777-7777-7777-777777777777`  
Tab row 15 · target_level `L3` · persona `Head` · use-case `fx-whitespace-tolerant` · live column `TRUE`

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
| required vars (tab) | firstName, lastName, email |
| variables copy actually uses | firstName, lastName, email, accountSignature |
| variables outside the known set | (none) |

judge_campaign flags: preflight:draft_needs_activation; sender names not checked: accounts could not be fetched

**Step 1** (delay 0d)

_Variant 1_
```
Subject: quick one for {{ firstName }}

Hey {{ firstName }} {{lastName}},

Reachable at {{email}} if that's easier.

Thanks,
{{ accountSignature }}
```
