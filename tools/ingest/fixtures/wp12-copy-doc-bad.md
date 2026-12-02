# wp12 copy-doc bad fixture — two malformed sections, one failure each

Each `###` section here is malformed in exactly one way `test_copy_doc.py`
checks `CopyDocError` against. Parse each section in isolation (slice it
out and re-prepend `### `) — parsing the whole file stops at whichever
comes first, which is expected and not itself under test.

### sales/Ops/L4/Owner/11-250/fx-bad-no-config-table

Instantly id: `88888888-8888-8888-8888-888888888888`  
Tab row 2 · target_level `L4` · persona `Owner` · use-case `fx-bad-no-config-table` · live column `TRUE`

judge_campaign flags: preflight:draft_needs_activation; sender names not checked: accounts could not be fetched

**Step 1** (delay 0d)

_Variant 1_
```
Subject: no config table above this section

Hey {{firstName}},

This section has no `| field | value |` table at all.

{{accountSignature}}
```

### sales/Ops/L4/Owner/11-250/fx-bad-delay-mismatch

Instantly id: `99999999-9999-9999-9999-999999999999`  
Tab row 3 · target_level `L4` · persona `Owner` · use-case `fx-bad-delay-mismatch` · live column `TRUE`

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
| required vars (tab) | firstName |
| variables copy actually uses | firstName |
| variables outside the known set | (none) |

judge_campaign flags: preflight:draft_needs_activation; sender names not checked: accounts could not be fetched

**Step 1** (delay 3d)

_Variant 1_
```
Subject: only two step blocks here

Hey {{firstName}},

Three delays were declared but only two **Step** blocks exist below.

- Luka
```

**Step 2** (delay 0d)

_Variant 1_
```
Subject: 

Second and last step block, delays per step still says three.

- Luka
```
