# Sales hook x magnet relaunch: engineering spec (CONTEXT.md)

This file is the frozen contract for the loop. The coordinator (main Claude Code session) owns it, and only the coordinator changes it. Workers build against it. Where an earlier section design disagrees with this file, this file wins.

- Clock at writing: Mon 2026-10-26 08:01 UTC.
- Prod sends go out Mon-Fri inside each campaign's window. For the new campaigns that is 10:00-18:00 America/Detroit, which is 14:00-22:00 UTC until 2026-11-01.
- "Live today" means: built, stage 1 passed, and a real batch dispatched into the 4 new campaigns tonight. The first emails then go out in Tuesday's window. Stage 3 (Grok) runs Tuesday unless the day runs early.

Base for all line anchors: origin/main 826e0991. The local `main` checkout (d89255df) is 1 commit ahead and 689 behind, and it holds other sessions' uncommitted edits. Never build there. After BASE-0, find each anchor again by function name. Function names are authoritative; line numbers are hints.

---

## 1. System overview

### 1.1 What changes and what doesn't

| Area | Change |
|---|---|
| Sales email lane (L1-L4) | Fully new. Hook x magnet email 1, written per person by a subscription agent and verified by a second one. Luka approves each email 1 in Attio. Emails 2-3 come pre-written from the sheet. 4 new Smartlead campaigns (one per level) carry per-lead variables. |
| Planner | Still chooses the lane (Share %, Fallback). New: magnet rows ask for listing research, and picks carry `tried_magnets`. |
| pick.py | Any past firm can be picked again. Firms in an unsent round are held. Ranking uses the real day. Firms already searched are not searched again. A config freshness gate and a pairs preflight run before any spend. |
| Dispatch | New per-lead path: the exact approved text, 4 Smartlead variables, never the same magnet twice, ids written on the enrollment. Approved emails never expire. |
| Reply agent | Magnet-aware replies (3-minute "on it" plus a call offer), a Magnet needed list, and a chase magnet track (day-3 delivery draft). |
| Podcast, advice, content, LinkedIn, the 721 paused old-sales leads | **No change.** Same copy, same code paths, byte-identical payloads and prompts (the regression tests pin this). |
| 48h listing expiry on approved emails | Never holds an approved per-lead email. Luka asked not to dig further into late-approval cases. |
| Firm reply rule (19-firm-reply-rule.md) | Deferred, not in scope. |

### 1.2 Data flow

```
Luka edits Google Sheet "Outreach Copy" (1wXhVf7y…)          [2-3x/month, no agents running]
   tabs read: Hooks · Lead magnets · Hook x magnet · Follow-up assets   (SALES sections only)
        │  python3 -m tools.ingest.outreach_copy export --apply   (Luka, laptop, live worktree)
        ▼
context/strategy/outreach-copy.yaml  (committed to main)  ──►  s3://gtm-hub-ingest-<acct>/{dev,prod}/outreach-copy/latest.yaml
        │                                                              │
        │ outreach_copy.load()                                          │ magnet_context.load() (reply Lambda, 5-min cache)
        ▼                                                              ▼
BATCH (Claude Code v5  |  Cursor round.py/batch.py)                 gtm-reply-agent(-dev)
 1 check: outreach_copy check → FRESH        (batch.py check; pick.py refuses --apply otherwise)
 2 pick.py: open_ids hold, real-day rank, pairs preflight, find.txt = never-searched firms only
 3 find.sh (never-searched) → bank.py → [H2 hiring --cohort, once per round, only if a Live hook uses hiring]
 4 per batch: plan (magnet rows ask listing facts) → listings R1 → contact rounds → FROZEN final plan
 5 email1 prepare  (code: pairs.fit + pairs.assign → one (hook, magnet) per sales pick; prompts)
 6 WRITER agent  (writes only the hook line)            ∥ hooks pipeline (podcast/advice/LinkedIn) unchanged
 7 email1 ingest → verify-prepare (code) → VERIFIER agent (reads whole email 1 as recipient; pass/fix/hold)
   → verify-ingest (code re-check is the gate) → <run>-email1-verified.json
 8 review render --vars <verified> --apply → Attio person: send_vars (hidden ids), review_email, hook_status=draft
 9 report (hook x magnet table, check 7)
        ▼
Luka approves/edits email 1 in Attio "To approve" view → approve_drafts.py → DRY_ONLY gate → dispatch.sh
        ▼
dispatch per-lead path: parse review_email → {subject_1,email_1} + send_vars {email_2,email_3}
   → smartlead.lead_body (email_1..3 → HTML) → 1 of 4 campaigns sales/Leasing/L{4,3,2,1}/<persona>/11-250/magnet
   → Attio campaign_enrollments row + hook_id, magnet_id, config_version
        ▼
Smartlead: step1 {{subject_1}}/{{email_1}} day 0 · step2 {{email_2}} day 3 (in thread) · step3 {{email_3}} day 8
        ▼ reply webhook → gtm-ingest → gtm-reply-agent
reply agent: ref = enrollment ids → send_vars (raw) → thread cache; MAGNET block (reply_context + reply_notes)
   magnet yes → auto "on it" + call offer at +180 s · Attio list "Magnet needed" · Slack 🧲 line
   chase (weekdays 13:00 UTC): day-3 delivery draft with [MAGNET LINK] slot → Luka Edit+Send → delivered
   → list entry removed → 2/5/10/20 nudges counted from delivery
```

### 1.3 Batch stage order (same on both systems)

1. `outreach_copy check` prints FRESH. Cursor: inside `batch.py check`. Claude Code: runbook step 0. pick.py `--apply` also enforces it in code.
2. `pick.py --apply`: freshness gate, then pairs preflight, then open_ids hold, then real-day ranking, then pre-check, then cohorts, then find.txt (never-searched firms only).
3. `find.sh` and `bank.py --apply`, unchanged.
4. H2 hiring, once per round, only when a Live sales hook has signal `hiring`. Skipped otherwise, at $0.
5. Per batch: plan p2, then listings, presence and contact rounds, then the frozen final plan. Unchanged, except that magnet rows add listing names to facts-needed.
6. `email1 prepare`, then the writer job (parallel with identify), then `email1 ingest` and `email1 verify-prepare`, then the verifier job (parallel with the hook writer), then `email1 verify-ingest`.
7. Hook judge, hooks stamp, then `review render --vars <verified> --apply`, then batch_index, then the report.
8. After the batch: Luka approves, then approve_drafts, then the DRY_ONLY gate, then dispatch.sh, then writeback.

---

## 2. Canonical contracts (frozen)

### 2.1 Single-source names

| Name | Value | Owner module |
|---|---|---|
| Config module | `tools/ingest/outreach_copy.py` (stdlib only, relative imports only, never imports tools.planner/tools.research) | W1 |
| Config CLI | `python3 -m tools.ingest.outreach_copy export\|check\|show` (impl `outreach_copy_cli.py`) | W1 |
| `YAML_PATH` | `context/strategy/outreach-copy.yaml` (env `OUTREACH_COPY_PATH` overrides) | outreach_copy |
| `CONTRACT_DOC` | `context/strategy/outreach-copy-contract.md` | outreach_copy |
| `S3_LATEST` | `outreach-copy/latest.yaml` under prefix `dev/` or `prod/` (no versions/ keys) | outreach_copy |
| `EMAIL_1_FRAME` | `'Hi {{first_name}},\n\n{{hook}} {{magnet}}\n\nBest,\nLuka'` (in the version hash; Luka confirms in DEC-0) | outreach_copy |
| `MAGNET_PLACEHOLDERS` | `{'first_name','company','listing_name'}`; aliases firstName/firstname→first_name, companyName/company_name→company | outreach_copy |
| `SUBJECT_PLACEHOLDERS` | `{'first_name','company'}` | outreach_copy |
| `SIGNALS` | `('none','listing','hiring')` | outreach_copy |
| `LEVELS` | `('L4','L3','L2','L1')` | outreach_copy |
| `MAGNET_TOKEN` | `'magnet'`; `is_magnet_campaign(name)` = raw last `/` token, lowercased, == 'magnet' (never via use_case_token) | `tools/ingest/sales_send.py` (W4) |
| `models.MAGNET_USE_CASE` | `'magnet'`: a copied constant, with a test pinning it equal to `sales_send.MAGNET_TOKEN` | W2 |
| `PER_LEAD_VARS` | `('subject_1','email_1','email_2','email_3')`. `copy_doc.PER_LEAD_TOKENS` is pinned equal | sales_send |
| Hidden send_vars keys | `SV_HOOK='_hook_id'`, `SV_MAGNET='_magnet_id'`, `SV_CONFIG='_config_version'`, `SV_BATCH='_batch'`; existing `dispatch.SV_CAMPAIGN='_campaign'` | sales_send |
| Enrollment fields | `hook_id`, `magnet_id`, `config_version` (Attio text, create-only) | W5 schema |
| `E2E_ADDRESS_RE` | `^[a-z.]+\+e2e-[a-z0-9-]{1,48}@(naironapp\|naironteam\|naironworks\|getnairon)\.com$`, `is_e2e(email)` | sales_send |
| Prod campaigns | `sales/Leasing/L4/C-suite/11-250/magnet`, `sales/Leasing/L3/Head/11-250/magnet`, `sales/Leasing/L2/Manager/11-250/magnet`, `sales/Leasing/L1/Agent/11-250/magnet` | W5 |
| Dev campaigns | `dev-e2e/sales/magnet` (3 steps), `dev-e2e/sales/render-check` (1 step) | W5 |
| Writer/verifier CLI | `python3 -m tools.research email1 prepare\|ingest\|verify-prepare\|verify-ingest` | W3 |
| Prompt/response files | `tools/research/runs/<run_id>/prompts/email1-NN.md`, `responses/email1-NN.json`, `prompts/verify1-NN.md`, `responses/verify1-NN.json` | W3 |
| Verified file | `tools/research/runs/<run_id>-email1-verified.json` | W3 |
| Cursor job kinds → subagents | `email1`→`batch-email1-writer`, `verify1`→`batch-email1-verifier`, both `model: grok-4.7[fast=false]` | ORC-CUR |
| Attio list | slug `magnet_needed`, name `Magnet needed`, parent `people` | W7 |
| Dev overlay | `s3://<bucket>/dev/e2e/leads.json`, env `DEV_FIXTURES_OVERLAY_KEY` (dev Lambda only) | W6 |
| Kill switch | Lambda env `MAGNET_REPLY=on\|off` (default on) | W6/W7 |

### 2.2 Sheet contract (what the code reads)

**Tabs read:** `Hooks`, `Lead magnets`, `Hook x magnet`, `Follow-up assets`.
**Tabs not read:** `How it works`, `Interested replies`.

**Header row** is the first row whose column A is `#`. Headers are matched by name, never by position:
- lowercase the text;
- drop any `(...)`;
- collapse spaces, `_` and `-`;
- strip.

This is the same rule as `tools/planner/sheet.py`. A header that is read but missing is an error; a header that appears twice is an error.

**Section rows:** column A blank and column B one of SALES, PODCAST, CONTENT, ADVICE. The section sets the approach for the rows below it. Rows above the first section are guidance and are never exported (today: magnet #15 "HOW WE ASK"). Only SALES rows are exported (`EXPORTED=('sales',)`). Every exported row carries `approach: "sales"`.

**Hooks**

| Normalised header | Field | Rule |
|---|---|---|
| `#` | id | `^H\d+$` |
| `hook` | name | |
| `subject` | subject | Required on Live rows. Placeholders ⊆ SUBJECT_PLACEHOLDERS. No "ai". |
| `approach` | must equal the section | |
| `status` | idea / live / dropped | case-insensitive |
| `signal research must find` | signal_text | prose, given to agents |
| `levels` | tuple in LEVELS order | Live: non-empty, tokens in L1-L4 |
| `criteria` | criteria_text, parsed into criteria | grammar below |
| `how to write it` | how_to_write | Required on Live rows |
| `example` | example | |
| `reply notes` | reply_notes | Blank on a Live row is a warning |
| `signal` (**NEW**, appended after `Luka call`) | signal ∈ SIGNALS | Required on Live rows. Dropdown: none, listing, hiring. |

Ignored: Evidence, Luka call.

**Lead magnets**

| Normalised header | Field | Rule (Live rows) |
|---|---|---|
| `#` | id | `^\d+$` |
| `lead magnet` | name | |
| `status` | | |
| `what they get` | what_they_get | |
| `copy` | copy | Required, single line, sent word for word, no "ai" |
| `email 2` | email_2 | Required, ≥40 chars, ends in `.`, `?` or `!` |
| `email 3` | email_3 | same as email 2 |
| `reply context` | reply_context | Required |
| `levels` | levels | non-empty |
| `criteria` | criteria | only the `listing_days` key |

`placeholders` is derived from copy + email_2 + email_3, and must be ⊆ MAGNET_PLACEHOLDERS after aliases.

**Hook x magnet**
- Row 1 holds the approach group labels, forward-filled.
- In the `#` row, columns C onward are headed `<id> · <name>`. The id is the leading digits. A name that doesn't match is a warning.
- Hook rows: column A is the hook id; each cell is TRUE, FALSE or blank (case-insensitive).
- A tick between a sales and a non-sales row is the error `oc:tick_cross_approach`.

**Follow-up assets** (SALES section)

| Header | Field |
|---|---|
| `#` | id |
| `follow-up asset` | name |
| `what it is` | what |
| `when we send it` | when |
| `who it's for` | who |
| `status` | status |
| `link` (**NEW**, optional, appended) | link |

Ignored: Evidence, Source, Luka call.

**Criteria grammar.** The cell is blank, or holds `key: value` lines (separated by newline or `;`):
- `listing_days: MIN-MAX`: integers, 1 ≤ MIN ≤ MAX ≤ 365. Required on Live hooks with signal listing. Allowed on magnets.
- `posted_within_days: N`: 1-90. Required on Live hiring hooks.
- `title_has: a, b`: required on Live hiring hooks.
- `title_not: a, b`: optional on hiring hooks.
- Hooks with signal `none` must have no keys.
- Any other key or format on a Live row is the error `oc:criteria_bad`. On an Idea or Dropped row it is a warning.

**Sheet edits (CFG-1, needs Luka's OK in DEC-0):**
- Append `Signal` after `Luka call` on Hooks. Use a ONE_OF_LIST dropdown, read the numeric sheetId with `gsheets sheet-id`, and fill H1=listing, H2=hiring, H3=none, H4=none, H5=listing.
- Append `Link` after `Luka call` on Follow-up assets.
- Append three rules to How it works:
  - 15: run the export after editing; batches refuse otherwise.
  - 16: what Signal means.
  - 17: the Criteria grammar above.
- Nothing is inserted between existing columns.

### 2.3 YAML file

**Grammar.** dumps writes only these shapes and loads accepts only these:
- `#` comment lines at column 0, and blank lines;
- `key: <json scalar>`;
- `key: |-` plus a block indented 2 more. Used only for multi-line text where no line starts with whitespace or holds a tab; otherwise the text is a JSON string.
- `key:` plus a nested map or list;
- `- key: value` list-of-map items, with siblings at +2;
- `- <json scalar>`.

Indentation is 2 spaces. Every scalar is `json.dumps(ensure_ascii=False)`, so the file is valid YAML 1.2. PyYAML is absent on the laptop, in the Lambda and on the Cursor VM, so the stdlib parser is mandatory.

**Key order:**
1. a GENERATED banner (never edit; edit the sheet and re-export; contract = CONTRACT_DOC);
2. `schema: 1`;
3. `version: "oc-<10 hex>"`;
4. `exported_at: "YYYY-MM-DDTHH:MM:SSZ"`;
5. `source: {sheet_id, fingerprint: "sha256:<hex>"}`;
6. `email_1_frame`;
7. `hooks: [{id, name, approach, status, subject, signal, signal_text, levels, criteria, criteria_text, how_to_write, example, reply_notes}]`;
8. `magnets: [{id, name, approach, status, what_they_get, copy, email_2, email_3, reply_context, levels, criteria, criteria_text, placeholders}]`;
9. `follow_up_assets: [{id, name, approach, status, what, when, who, link}]`;
10. `ticks: [["H1","24"], ...]`;
11. `live_pairs: [{key, hook, magnet, levels, always}]` (derived);
12. `coverage: {L4: {always: [...], with_facts: [...]}, ...}` (derived);
13. `warnings: [...]`.

**Hashes.** `canon = json.dumps(sort_keys=True, separators=(',',':'), ensure_ascii=False)`.
- `version` = `'oc-' + sha256(canon({schema, email_1_frame, hooks, magnets, follow_up_assets, ticks}))[:10]`. It is stored on every email.
- `source.fingerprint` = sha256 of the sheet cells the code reads only: the read columns of each row plus the whole matrix, right-stripped, with trailing blanks dropped. Edits to Evidence or Luka call don't change it.
- There is no integrity hash. `loads()` recomputes `version` from the content, and a mismatch raises `config:tampered`. That catches hand edits.

**Normalisation at export:**
- CRLF, CR, U+2028, U+2029 and U+0085 become `\n`.
- Lines are right-stripped; leading and trailing blank lines are dropped.
- Alias placeholders are rewritten to canonical names.
- Statuses and approaches are lowercased.
- Ids are strings; rows are sorted by id number.

### 2.4 outreach_copy Python API

```python
SCHEMA=1; SHEET_ID='1wXhVf7yY5whP6cWdYVqyMYGA09vVfwzip6xINK9RON8'
RANGES={'hooks':"'Hooks'!A1:Z300",'magnets':"'Lead magnets'!A1:Z300",
        'matrix':"'Hook x magnet'!A1:AZ300",'assets':"'Follow-up assets'!A1:Z100"}
class ConfigError(Exception): code, detail
  # codes: config:missing config:unparseable config:tampered config:schema config:invalid
  #        config:stale config:sheet_unreadable config:missing_value
@dataclass(frozen=True) Hook(id,name,approach,status,subject,signal,signal_text,levels,criteria:dict,
                             criteria_text,how_to_write,example,reply_notes)
@dataclass(frozen=True) Magnet(id,name,approach,status,what_they_get,copy,email_2,email_3,reply_context,
                               levels,criteria:dict,criteria_text,placeholders:tuple)
@dataclass(frozen=True) Asset(id,name,approach,status,what,when,who,link)
@dataclass(frozen=True) Pair(hook_id,magnet_id,levels:tuple,always:bool)   # .key -> 'H1x24'
@dataclass(frozen=True) Problem(severity,code,tab,row,column,message)
class OutreachCopy: version, exported_at, fingerprint, email_1_frame, hooks:dict, magnets:dict,
                    assets:dict, ticks:frozenset, warnings:tuple
  hook(id)->Hook|None; magnet(id)->Magnet|None          # any status
  live_pairs(level=None)->list[Pair]   # ticked, both live, level ∈ hook.levels ∩ magnet.levels; sort H#, then magnet #
  coverage()->{'L4':{'always':[keys],'with_facts':[keys]},...}
     # always = hook.signal=='none' and not hook.criteria and set(magnet.placeholders)<= {'first_name','company'}
     #          and not magnet.criteria
  live_signals()->set[str]               # signals of Live sales hooks that have >=1 live pair
  live_assets()->list[Asset]
read_sheet(client)->{'hooks','magnets','matrix','assets'}   # client has .get(a1)
fingerprint(raw)->str; build(raw, exported_at)->(OutreachCopy|None, list[Problem])
dumps(cfg)->str; loads(text)->OutreachCopy; load(path=None)->OutreachCopy
require_fresh(client, path=None)->OutreachCopy      # load, then read_sheet; fingerprint differs -> config:stale
placeholders(text)->list[str]; fill(text, values)->str   # strict: unknown/missing/blank -> config:missing_value
parse_criteria(text)->dict; validate_criteria(signal_or_None, c, *, magnet: bool)->list[str]
```

**Validation codes.**

Errors on Live rows. The same check on an Idea or Dropped row is only a warning:
- `oc:tab_unreadable`, `oc:range_full`, `oc:header_missing`, `oc:header_repeated`
- `oc:id_bad`, `oc:id_duplicate`, `oc:status_bad`, `oc:approach_bad`
- `oc:levels_bad`, `oc:criteria_bad`, `oc:signal_bad`
- `oc:subject_missing`, `oc:subject_placeholder`
- `oc:says_ai`: regex `(?i)\b(ai|a\.i\.)\b`, checked on the subject and the copy
- `oc:em_dash`: U+2014 or U+2013 in subject, copy, email_2 or email_3
- `oc:copy_missing`, `oc:copy_multiline`
- `oc:email_missing`, `oc:email_looks_like_note`
- `oc:reply_context_missing`
- `oc:placeholder_unknown`, `oc:placeholder_syntax`
- `oc:matrix_header_bad`, `oc:matrix_unknown_hook`, `oc:matrix_unknown_magnet`
- `oc:tick_bad`, `oc:tick_cross_approach`

Warnings:
- `oc:no_section`, `oc:row_no_id`
- `oc:live_hook_unpaired`, `oc:live_magnet_unpaired`, `oc:pair_no_level`
- `oc:coverage_gap`: a level with no `always` pair
- `oc:reply_notes_blank`, `oc:matrix_name_mismatch`

### 2.5 Facts (R1 account facts; scope account; `expires_at = found_at + 2 days`)

| Family | Names | Values | Producer |
|---|---|---|---|
| listing (existing) | `listing_category`, `listing_name`, `listing_days` | category ∈ with_days / no_days / none | `tools/research/listings.py` (unchanged) |
| hiring (new) | `hiring_category`, `hiring_title`, `hiring_board`, `hiring_city` (optional), `hiring_posted` | category ∈ hiring / none; board ∈ LinkedIn / Indeed; posted is YYYY-MM-DD | `tools/research/hiring.py` |

`tools/planner/models.py` gains `HIRING_CATEGORY`, `HIRING_FACT_NAMES` (the tuple above) and `MAGNET_USE_CASE`. Hook-line facts such as `listing_days` and `hiring_title` appear only in the model-written hook line, never in copy cells. `hiring_posted` never appears in any copy.

### 2.6 Fit and assignment (`tools/planner/pairs.py`, pure, stdlib, imports outreach_copy only)

```python
@dataclass(frozen=True) Fit(options: tuple[tuple[str,str],...], unknown: tuple[str,...], why: str)
@dataclass(frozen=True) PairItem(record_id, account_id, level, options)
@dataclass(frozen=True) Gap(persona, level, row, name, detail)
fit(cfg, level, facts: Mapping[str,str], tried_magnets: frozenset[str], today: date) -> Fit
assign(items: list[PairItem]) -> dict[record_id, (hook_id, magnet_id)]
preflight_gaps(cfg, rows) -> list[Gap]   # rows: planner CampaignRow (duck-typed)
pair_label(cfg, h, m) -> 'H1 Slow listing x 24 Get your listings leased quicker'
```

**Fit rules.** A pair (h, m) fits a person when every one of these holds:
1. The pair is in `cfg.live_pairs(level)`.
2. `m` is not in `tried_magnets`.
3. The hook signal is met:
   - `none`: always met.
   - `listing`: `listing_category == 'with_days'`, `listing_name` is non-blank, and MIN ≤ int(listing_days) ≤ MAX from the hook's `listing_days` criterion.
   - `hiring`: `hiring_category == 'hiring'`, `hiring_title` is non-blank, and `hiring_posted >= today - posted_within_days`.
4. The magnet's placeholders are available: `listing_name` needs listing_category ∈ {with_days, no_days} and a non-blank name. first_name and company are always available.
5. Any magnet `listing_days` criterion holds.

A family whose category fact is absent is "unknown". Pairs needing it are not offered, and the family is listed in `unknown` (the flag `email1:pair_partial`).

**assign.**
- Items are processed in the given order (the final plan's best-first order).
- Hook choice = the minimum, over the person's hooks, of the tuple:
  1. a colleague at the same account in this call already has this hook;
  2. the count already assigned in the group (level, sorted set of hooks);
  3. `sha256(f'{rid}|{h}')`.
- Magnet choice = the same tuple over that hook's fitting magnets: colleague has the magnet; group (level, h, sorted set of magnets); `sha256(f'{rid}|{h}x{m}')`.
- The result is deterministic, and shuffled input gives the same output.

**preflight_gaps.** For each row with `channel=='Email'`, `use_case==MAGNET_USE_CASE`, `status==Live` and `share>0`: each of its target levels must have a non-empty `cfg.coverage()[level]['always']`. Otherwise it returns `Gap(persona, level, row.row, row.name, 'no Live hook x magnet that needs no signal')`.

### 2.7 Final-plan pick additions (planner)

`PersonPick.tried_magnets: frozenset[str] = frozenset()` (trailing default). `to_dict` adds `'tried_magnets': sorted(...)` only when the set is non-empty, so other picks serialise byte for byte as today. `fill.tried_magnets(person_id, enrollments)`:
- reads `str(Attio.value(enr,'magnet_id')).strip()` from that person's own enrollment rows;
- skips outcome `Never sent`;
- returns empty until the DS-2 fields exist.

### 2.8 Writer and verifier I/O

**email1 state.json** (`tools/research/runs/<T>-<B>-email1/state.json`, kind `email1`). `people[rid]` holds:
- `{record_id, account_id, name, first_name, job_title, level, persona, domain, company_full, company_short, campaign_id, campaign_name, batch, hook_id, magnet_id, config_version, pair_label, hook:{name, signal, how_to_write, example, criteria}, magnet:{name, what_they_get}, facts:{name: row}, allowed_numbers:[...], listing_name, hiring_title, subject_1, magnet_line, frame, email_2_template, email_3_template, values:{listing_name?}, status, verdict, email_1, stop:{reason, detail}|null}`
- `status` ∈ prompted / written / verified / stopped.
- `frame` = EMAIL_1_FRAME with the magnet line filled, the company filled with the short name, and `{{first_name}}` and `{{hook}}` kept.

**Writer prompt** `prompts/email1-NN.md` (up to 10 people), in this order:
1. The skills line: read `.claude/skills/human-copy/SKILL.md` and CONTRACT_DOC in full. Repo copies only; never `~/.claude`.
2. The header `# Sales email 1 · hook lines · batch n of N · run <id> · config <v>`.
3. WRITER_TASK.
4. Per person:
   - recipient name, title, level, persona;
   - firm short name, plus "never write the full name <full>";
   - hook id, name, how_to_write, example (an illustration, never to copy) and criteria;
   - signal facts with evidence and source;
   - magnet id, name, what_they_get, marked "sent word for word";
   - a quote block of the email exactly as it will arrive: `Subject: <subject_1>` then the frame with `{{hook}}` in place.
5. The count assertion.
6. The schema.
7. `Write the JSON to: <run>/responses/email1-NN.json`, then `Write that JSON file and nothing else.`

**WRITER_TASK rules** (the only copy of these rules; agent files just say "follow the prompt"):
- Write one hook line per person.
- Never change or repeat the fixed text.
- Use only the listed facts; every number must come from a fact.
- It must read as one email with the magnet line, in Luka's voice.
- No `?` and no ask.
- 1-2 sentences, 25 words at most.
- Never "ai" in any form.
- No em or en dashes, no discovery verbs, no AI tells.
- Short firm name only.
- No greeting and no sign-off.
- Never read rent or a price cut back to them.
- L1 and L2: no day or week counts and no "since <month>".
- Vary sentence shapes across the batch.
- `hold` with a reason when: the person left or is deceased; the listing is gone, not theirs, or commercial; the role is not residential leasing; or the firm is out of ICP.

```json
{"batch": 1, "people": [{"record_id": "", "hook_line": "", "facts_used": ["listing_name"], "hold": ""}]}
```

**check_email1(hook_line, person) → (line_after_company_fix, findings[(code,detail)], flags[(code,detail)])**. It is pure and never short-circuits.

Findings:
- `em_dash`
- `says_ai`: whole-word ai, a.i. or "artificial intelligence" in subject plus assembled email. 'said', 'aim', 'email' and 'Thai' never match.
- `full_company_name`: checked after `reply_text.fix_company_names`, which also flags `email1:company_shortened`.
- `unfilled_variable`: any `{{x}}` other than first_name/firstName.
- `subject`: empty, or names the listing.
- `too_long`: more than 25 words or more than 2 sentences.
- `discovery_verb`: `openers._DISCOVERY_START`, `openers._CAUGHT_MY`.
- `banned_tell`: `judge.BANNED_TELLS`.
- `invented_number`: a digit not in the fact values or evidence. Allowed extras: listing_days//7 and round(listing_days/7).
- `missing_signal`:
  - listing: `openers.names_listing(line, listing_name)`;
  - hiring: every non-generic word of hiring_title.
- `bad_join`: a `?`; an ask phrase (would you, want me to, interested in, just say yes, let me know, can i); a leading greeting; a `best,` or `luka` sign-off; no ending `.` or `!`; or 5+ consecutive words shared with the magnet line.
- `level_detail`: L1/L2 with a listing signal and `openers._HOW_LONG`.

Flags only: `email1:same_shape`, `email1:long_email` (over 80 words).

**email1 ingest:**
- A response whose people list is shorter or longer than its batch stops every person in that batch with `email1:not_in_response`.
- Per row: `email1:no_response`, `email1:bad_shape`, `email1:held_by_writer`.
- Every other row passes, and its findings are recorded for the verifier as "required fixes" (the judge.py pattern).

**Verifier prompt** `prompts/verify1-NN.md`, in this order:
1. The skills line.
2. The header `# Sales email 1 · verifier · batch n of N · run <id>`.
3. VERIFIER_TASK. You are the last reader before Luka and did not write these. Read each email as that person, in their inbox, and judge:
   1. Who is writing and why me is clear by the end of the hook line.
   2. Renter or job-applicant confusion: 6 of 19 past sales repliers took us for a renter, and a hiring hook can read as an applicant.
   3. One email: grammar, tense, "I" throughout, no repeated idea, no second ask, and the subject fits.
   4. True and fair: every claim is in the facts, no dig at their team, never explaining their business to them.
   5. Would Luka send it from his own account?

   Every required fix must be fixed. Verdicts:
   - `pass`: never while a required fix is still open;
   - `fix`: rewrite ONLY `hook_line`; the subject, greeting, magnet line and sign-off never change;
   - `hold`: the person gets no email.

   Always give reasons, including on a pass.
4. Per person: recipient, hook, facts, magnet, the writer's facts_used, `required fixes:` (or `none`), and the email exactly as it will arrive.
5. The count assertion, the schema and the path.

```json
{"stage": "verify1", "batch": 1, "people": [{"record_id": "", "verdict": "pass", "reasons": [""], "hook_line": ""}]}
```

**verify-ingest:**
- A length mismatch stops the batch with `verify1:not_in_response`.
- Per row: `verify1:no_response`, `verify1:bad_shape`, `verify1:hold`.
- `final` = the verifier's hook_line on `fix`, else the writer's line. Then `check_email1(final)`; any finding stops the person with `verify1:fix_failed` (detail = codes).
- A `pass` while findings are open is also `verify1:fix_failed`.
- Flag `verify1:fixed` when the line changed.
- No requeue and no lane drop.

**Verified file** `tools/research/runs/<run_id>-email1-verified.json`. It is always written, with `people: {}` when nothing passed. The only per-lead input review render takes:

```json
{"run_id": "2026-10-26-loop-oct26-b1-email1", "batch": "loop-oct26-b1", "config_version": "oc-3f9a1c2e7d",
 "people": {"<rid>": {"campaign_id": "4123456", "campaign_name": "sales/Leasing/L4/C-suite/11-250/magnet",
   "subject_1": "leasing at Atrium", "email_1": "Hi {{first_name}},\n\n<hook line> <magnet line>\n\nBest,\nLuka",
   "email_2_template": "{{first_name}}, one more thing...", "email_3_template": "...",
   "values": {"listing_name": "234 Happy Day Rd"}, "hook_id": "H1", "magnet_id": "24",
   "config_version": "oc-3f9a1c2e7d", "pair_label": "H1 Slow listing x 24 Get your listings leased quicker",
   "verifier_note": "pass"}}}
```

### 2.9 review_email format and parser (`tools/ingest/sales_send.py`)

```
format_review_email(campaign, pair_label, verifier_note, subject, body) ->
"Campaign: <name>\nPair: <label>\nVerifier: <note>\n\nSubject: <subject>\n\n<body>"
parse_review_email(text) -> (subject, body) | None
```

- CRLF becomes LF and lines are right-stripped.
- Skip every leading line matching `^(campaign|pair|verifier|variant [a-z])\s*:` (case-insensitive), and blank lines.
- The next line must match `^subject:\s*(.+)$`.
- body = the remaining lines, leading blanks dropped, stripped. The words are never changed.
- Returns None when there is no Subject line, the subject is empty or the body is empty.
- A round-trip test covers: format, then a Luka-style edit, then parse.

### 2.10 Attio

**People** (no new fields): `send_vars`, `review_email`, `hook_status`. For a per-lead campaign, `send_vars` is:

```json
{"_campaign": "sales/Leasing/L4/C-suite/11-250/magnet", "_hook_id": "H1", "_magnet_id": "24",
 "_config_version": "oc-3f9a1c2e7d", "_batch": "loop-oct26-b1",
 "subject_1": "leasing at Atrium", "email_1": "Hi Bob,\n\n...\n\nBest,\nLuka",
 "email_2": "Bob, one more thing...", "email_3": "..."}
```

There is no `_expires_at`. `subject_1` and `email_1` in send_vars are the render-time text and are used only for change detection. Dispatch sends from `review_email`.

**campaign_enrollments** (new, create-only, text):

| api_slug | title | description |
|---|---|---|
| `hook_id` | Hook id | Outreach Copy hook id of the per-lead sales email this enrollment sent |
| `magnet_id` | Magnet id | Lead magnet id this enrollment offered; never sent twice to a person |
| `config_version` | Config version | Outreach Copy YAML version the email was written from |

**List `magnet_needed`** ("Magnet needed", parent people). Attributes:
- `magnet` (text, e.g. `24 · Get your listings leased quicker`)
- `hook` (text)
- `said_yes_at` (timestamp)
- `draft_due` (date)
- `deliver_by` (date)
- `stage` (select: Needed, Draft in Slack)
- `campaign` (text)
- `slack_thread` (text)

`magnet_list.remove` is the only list-entry delete in the codebase. It resolves the list by slug, asserts the slug is `magnet_needed` and the entry's parent is the expected person, and takes no default slug.

### 2.11 Smartlead

**4 prod campaigns**, built from a new copy-doc section by `campaign_reconcile --only`:

| Step | Subject | Body | Delay after (our after-semantics) |
|---|---|---|---|
| 1 | `{{subject_1}}` | `{{email_1}}` | 3 |
| 2 | (empty: threads as a reply) | `{{email_2}}` | 5 |
| 3 | (empty) | `{{email_3}}` | 0 |

Day 0, 3 and 8. Other settings:
- one variant per step;
- plain text, tracking off, bcc crm@naironai.com;
- daily_limit 10000, email_gap 12;
- window 10:00-18:00 America/Detroit (EN dash in the copy doc);
- start offsets L4 10:00, L3 10:05, L2 10:10, L1 10:15;
- tab required vars `subject_1, email_1, email_2, email_3`;
- senders = `referrals.prod_senders(provider)` at create (138 today);
- created DRAFTED. Luka activates in the UI, never code.

**Per-lead payload** (built only by `dispatch.lead_payload(..., per_lead=True)`):

```json
{"email": "bob@acme.com", "first_name": "Bob", "last_name": "Smith", "company_name": "Acme Property Management",
 "custom_variables": {"subject_1": "...", "email_1": "<plain text>", "email_2": "<plain>", "email_3": "<plain>"}}
```

- Exactly 4 custom keys, plain text, no flatten() set, no `_` keys.
- `smartlead.lead_body` converts `email_1`, `email_2` and `email_3` with `html_field` (the 2026-10-08 Gmail-proven referrals rule). `subject_1` stays raw.
- HTML conversion happens in that one place only.

**Dev:**
- `dev-e2e/sales/magnet`: the same 3 steps; delays from PROBE-0, either [0,0,0] or the fallback [1,1,0].
- `dev-e2e/sales/render-check`: 1 step, subject `{{subject_1}}`, body `{{email_1}}\n\n--- email 2 ---\n\n{{email_2}}\n\n--- email 3 ---\n\n{{email_3}}`.
- Schedule 24/7 Etc/GMT, gap 3, 50/day.
- Sender: `referrals.DEV_SENDER` (getnairon.com, outside the pool) or `--sender`.
- Names start `dev-`, so prod events keeps unmatched replies quiet. Names keep `sales` as a `/` segment for `lane_of`.

### 2.12 New reason codes

| Registry | Codes |
|---|---|
| tools/research/reasons.py `email1` | stops: `email1:bad_input`, `email1:duplicate`, `email1:not_email`, `email1:no_email`, `email1:no_pair_fits`, `email1:config_copy`, `email1:not_in_response`, `email1:no_response`, `email1:bad_shape`, `email1:held_by_writer`. Flags: `email1:says_ai`, `email1:em_dash`, `email1:full_company_name`, `email1:company_shortened`, `email1:unfilled_variable`, `email1:subject`, `email1:too_long`, `email1:discovery_verb`, `email1:banned_tell`, `email1:invented_number`, `email1:missing_signal`, `email1:bad_join`, `email1:level_detail`, `email1:same_shape`, `email1:long_email`, `email1:pair_partial` |
| `verify1` | stops: `verify1:not_in_response`, `verify1:no_response`, `verify1:bad_shape`, `verify1:hold`, `verify1:fix_failed`. Flags: `verify1:fixed`, `email1:long_email` |
| `hiring` | stops: `hiring:bad_input`, `hiring:duplicate`, `hiring:signal_off`, `hiring:no_identity`, `hiring:cap_reached`, `hiring:treg_refused`. Flags: `hiring:linkedin_differs`, `hiring:no_linkedin`, `hiring:indeed_unknown`, `hiring:name_dropped`, `hiring:stale_only`, `hiring:title_rejected`, `hiring:canary_failed` |
| tools/ingest/reasons.py | review: `review:no_email1`, `review:campaign_mismatch`. push: `push:per_lead_invalid`, `push:magnet_already_sent`. outreach_copy (local vocab in outreach_copy_cli, registered at merge if a vocabulary test requires it): `outreach_copy:not_sales`, `outreach_copy:no_section` |

### 2.13 Reply thread state additions (S3 `<prefix>reply-threads/<urlquoted email>.json`)

```json
"magnet_ref": {"hook_id":"H1","magnet_id":"24","config_version":"oc-…","source":"enrollment|send_vars|thread",
               "campaign_id":"4123456","at":"…"},
"magnet": {"id":"24","name":"…","hook_id":"H1","hook_name":"…","config_version":"oc-…","source":"enrollment",
           "yes_at":"…","yes_message_id":"…","draft_due":"2026-10-29","deliver_by":"2026-10-31",
           "status":"needed|drafted|delivered|cancelled","draft_id":null,"drafted_at":null,
           "delivered_at":null,"delivered_via":"send|manual","delivered_by":null,"cancelled_at":null,"cancel_reason":null},
"magnets_done": []
```

`chase.magnet_dates(yes_day)` returns:
- `draft_due = prev_workday(yes+3)`, but never earlier than `next_workday(yes)`;
- `deliver_by = yes + 5` calendar days. This is Luka's 5-day promise; the cron runs weekdays only for drafting.

---

## 3. Per-module implementation notes

**Patterns to mirror (read before writing):**
- Model tail: `tools/research/openers.py` (prepare, then ingest, state via `state.open_run`, `report.write_report`, `reasons.ledger`) plus `tools/research/judge.py` (findings become required fixes).
- Per-lead Smartlead variables: `tools/ingest/referrals.py` (`sequence`, `campaign_config`, `to_field`).
- Paid read with cap: `tools/finder/presence.py` plus `tools/finder/treg.py TregClient`.
- Attio list: `tools/ingest/bookings.py`.
- Tests: the `check()/FAILURES` + `main()` module pattern (`test_review.py`, `test_pick.py`), run with `python3 -m` or as scripts.

| Module | Where | Notes |
|---|---|---|
| `tools/ingest/outreach_copy.py` | new | Pure. `__main__` hands off to `outreach_copy_cli.main`. `default_client()` lives in the CLI module (lazy import of `tools.planner.sheet.GsheetsCLI(sheet_id=SHEET_ID, dry_run=True)`). |
| `tools/ingest/outreach_copy_cli.py` | new | export / check / show (§2.4, CFG-3). Commits with `batch-cursor/batch.py commit_and_push` loaded by path as `pick.py git_mod()` does. Refuses `--apply` unless on branch main, HEAD == origin/main, and the 2 target paths are clean. |
| `tools/planner/pairs.py` | new | §2.6. |
| `tools/planner/models.py` | after `WALK_FACT_NAMES` (origin :177) | MAGNET_USE_CASE, HIRING_CATEGORY, HIRING_FACT_NAMES; `PersonPick.tried_magnets` field and to_dict (origin :396-482). |
| `tools/planner/allocate.py` `allocate()` (origin :384) | the walk loop (:419-447) | New kwarg `magnet_fact_names: Sequence[str] = ()`. For an allotment whose head row has `use_case == MAGNET_USE_CASE`, status Live and channel Email, add `magnet_fact_names` to `needed[account]`. facts_needed order stays ACCOUNT_FACT_NAMES. Nothing else changes (magnet rows carry no ACCOUNT_FACT_NAMES in required vars, so they walk and land as normal). |
| `tools/planner/fill.py` | `tried_use_cases` (:308), `_candidate` (:424), `_pick` (:609), `fill` (:659) | Add `tried_magnets(person_id, enrollments)`. Carry it to Candidate (default) and PersonPick. Pass `magnet_fact_names` through to allocate. |
| `tools/planner/run.py` `plan()` (:115) | after read_campaigns | `magnet_fact_names = ACCOUNT_FACT_NAMES if 'listing' in cfg.live_signals() or any(magnet placeholder listing_name in live pairs) else ()`. If the config is missing or invalid, use ACCOUNT_FACT_NAMES and print `WARNING outreach copy: <code>; listing research requested for magnet rows`. The plan never refuses on config. |
| `context/process/workflows/batch/pick.py` | main() (:236) | See PLN-3. |
| `tools/research/email1.py`, `email1_verify.py` | new | §2.8. Reuse from `openers`: `_person`, `listing_rows`, `allowed_numbers`, `_DASHES`, `_DISCOVERY_START`, `_CAUGHT_MY`, `sentences`, `names_listing`, `LIGHT_LEVELS`, `_HOW_LONG`, `shape_key`, `_collect`. Reuse `judge.BANNED_TELLS`, `reply_text.short_company_name`/`fix_company_names`/`has_full_company_name`. Assignment via `..planner.pairs`. Facts via `facts.facts_for_files` (alive at --today). The research CLI's `__main__.py` gains an `email1` subparser beside `openers` (:528). |
| `tools/research/hiring.py` | new (wave 2) | Same pattern as `presence.py`. `TregClient.from_env(cap_usd=...)`. Dry by default (prints the estimate); `--apply` spends. Input is `--cohort F` files (record ids), with identity read once through `Attio(dry_run=True).by_ids('companies', ids)`. Sources: `blitzapi.companies.domain-to-linkedin`, `blitzapi.jobs.company` (company-page scoped, `title.include=title_has`, `exclude=title_not`, `date_posted.last_days`), `crawl4ai.indeed.search.jobs` (`company:"<name>"`, exact normalised employer match, one retry on empty, so an empty result is unknown, never "not hiring"). One canary per run with a `!!!` line on failure. R1 facts per §2.5. Writes `tools/research/runs/<T>-<L>-hiring-facts.json` and a report. No run when no Live hook has signal hiring (prints `hiring: off`, exit 0). |
| `tools/ingest/sales_send.py` | new | Constants §2.1; `uses_per_lead_copy`, `parse_review_email`, `format_review_email`, `build_send_vars`, `per_lead_vars`, `followup_problems`, `per_lead_hold`, `enrollment_values`, `enrollment_magnet`, `is_magnet_campaign`, `is_e2e`. Imports only `.attio` and `.reply_text` (Lambda-safe, no cycle). |
| `tools/ingest/review.py` | `push_hold` (:129), `render` (:159; the new branch before `researched` at ~:245), `run` (:335), `main` (:373) | RV-1 / DS-6. |
| `tools/ingest/dispatch.py` | `use_case_token` (:814), `_history` (:1223), `lead_payload` (:604), lead-build loop and push loop (~:1960-2420), `_enroll_and_push` (:2603), report skeleton | DS-5. |
| `tools/ingest/preflight.py` | `_blank` (:256), `judge_campaign` (:287) | `per_lead_copy` flag. |
| `tools/ingest/smartlead.py` `lead_body` (:486); `referrals.to_field` (:374) | | `html_field` moves to smartlead; referrals delegates byte for byte. |
| `tools/ingest/copy_doc.py` KNOWN_TOKENS (:80) | | Add PER_LEAD_TOKENS and `uses_per_lead_copy(spec)`. |
| `tools/ingest/campaign_reconcile.py` | `reconcile` (:2200), `apply_actions` (:1603), `main` (:4403) | `--only NAME` (repeatable); per-lead create gets the sender pool. |
| `tools/ingest/sales_campaigns.py` | new | Operator CLI (DS-8). |
| `tools/ingest/reply_agent.py` | `OUTPUT_SCHEMA` (:205), `Config` (:332/:383), `complete_json` (:2068), `parse_output` (:2236), `attio_crm` (:2406), `fixture_crm` (:2424), `parent_blocks` (:963), `_handle_reply` (:2716), `_objection_model` (:3270), `_pointer_ask` (:5308), `_answer` (:5397), `_deliver` (:5788), `_chase_thread` (:4152), `_chase_turn` (:4332), `_chase_on_reply` (:4476), `_handle_action` (:7206), `cmd_chase` (:14896) | These are working-tree lines, i.e. the BASE-0 WIP base. New code goes in a section `# lead magnets (Luka, 2026-10-25)`, and the new modules are imported lazily inside the magnet path, wrapped so any failure gives a draft-only turn. |
| `tools/ingest/magnet_context.py` | new | `load(store, key)` with a 5-min cache; `ref_from_records(person_raw, enrollment_raw, campaign_name)`; `ref_from_fixture`; `block(...)`; `MAGNET_EXTRA`; `links(...)`; `promote(ev)` (built only if needed, RA-2). Parses with `outreach_copy.loads`. |
| `tools/ingest/chase.py` | `plan` (:331), `next_workday` (:240), `next_step` (:558), `finish_text` (:648) | MAGNET status, `magnet_dates`, `MAGNET_SLOT='[MAGNET LINK]'`, `MAGNET_DELIVERY_INSTRUCTIONS`, `finish_delivery`. |
| `tools/ingest/bookings.py` | `list_id` (:123), `ensure_list` (:130), `sync_booking` (:176) | slug/name/attributes keyword params whose defaults reproduce today's calls exactly. |
| `tools/ingest/deploy/deploy.sh` | reply policy (:229-251), env (:260-287) | GetObject plus ListBucket on `${REPLY_STATE_PREFIX}outreach-copy/*`; `MAGNET_REPLY`, `GTM_COMMIT` env. |
| `tools/ingest/deploy/deploy-clean.sh` | new | See RA-6. |

---

## 4. Work breakdown

Workers (W1-W7) each own disjoint files (see §5.3). **W0 = coordinator**: the main session does every live write, deploy, sheet edit and Luka interaction. Estimates are agent-hours.

### Wave 0: coordinator (08:00-09:45 UTC)

**BASE-0. Base commit, rollback artifacts, HOLD visible on GitHub** (0.75h)
1. Download both prod zips as rollback artifacts into `loops/sales-hook-magnet/evidence/BASE-0/`: `aws lambda get-function --function-name gtm-ingest --query Code.Location`, the same for gtm-reply-agent, then curl. Never print the env.
2. With Luka's yes (DEC-0 Q1), make a clean worktree `../gtm-hub-base` of origin/main and commit, by explicit paths only, the 10-24 WIP that prod runs:
   - `tools/ingest/call_prep.py`, `phone_find.py`, `linkedin_find.py` and their tests;
   - the hunks in attio.py, schema.py, events.py, reply_agent.py, deploy/deploy.sh, deploy/lambda_handler.py, deploy/reply_handler.py;
   - `tools/web-uploader/api/phone-find.ts`, `linkedin-find.ts`.
3. Unzip the downloaded prod zip and diff its `ingest/` against the commit's `tools/ingest/`. Expect only pyc and packaging differences.
4. Separate commit: the HOLD banner on AGENTS.md, batch-runbook.md, box-batch-prompt.md, status.md, batch-cursor AGENT.md, AGENT-round.md, README.md and prompt-for-grok-round.md, plus the decisions.md 10-24/10-25 entries. Rename `context/process/19-firm-reply-rule.md` to `21-firm-reply-rule.md`, because origin already has a 19.
5. Push, then create the integration branch `sales-magnet` and one worktree per worker (`../gtm-hub-W<n>`, branch `sm/W<n>`), each with `.env` symlinked.

Banner line 1:
`> **HOLD (Luka, 2026-10-25): no batch rounds on either system until the sales relaunch. The only exception is a test round Luka launches himself with the exact line "Luka launches round <label>".**`

- Verify:
  - `git fetch -q origin && for f in AGENTS.md context/process/batch-runbook.md context/process/box-batch-prompt.md context/history/status.md context/process/workflows/batch-cursor/AGENT-round.md context/process/workflows/batch-cursor/prompt-for-grok-round.md; do printf '%s ' $f; git show "origin/main:$f" | grep -c 'HOLD (Luka, 2026-10-25)'; done` → every line ends in `1`.
  - `git show origin/main --stat | grep -c call_prep.py` → ≥1.
  - `ls loops/sales-hook-magnet/evidence/BASE-0/*.zip` → 2 files.
- Depends: DEC-0 Q1.

**PROBE-0. Hand-test three unproven contracts before anyone builds on them** (0.75h, own inboxes only, ≤$0.01)
1. Smartlead 3-step per-lead with delay 0:
   - create `dev-e2e/sales/probe` by a short scripted call to `SmartleadProvider` with steps `{{subject_1}}/{{email_1}}`, `''/{{email_2}}`, `''/{{email_3}}`, delays [0,0,0], sender DEV_SENDER;
   - add one lead `lukaeric+e2e-probe1@naironapp.com` with the 4 custom fields as `referrals.to_field(...,'html')`;
   - activate it;
   - read the inbox with InboxKit `list_email_threads` / `get_email_thread`.
   - Pass: 3 messages, steps 2-3 in step 1's thread, paragraphs intact, no `<p>` visible. Fail: record the [1,1,0] fallback for the dev campaign.
2. InboxKit reply threading: `mcp__inboxkit__send_email` with action reply to the probe's step-1 message. Pass: a REPLY row appears in Smartlead message-history for that lead, and `python3 -m tools.ingest.dev_relay --once --lookback-minutes 20 --campaigns <probe id>` prints one line with HTTP 200 (dev Lambda).
3. treg: the SIG-0 three calls (domain-to-linkedin greystar.com; blitzapi.jobs.company; crawl4ai.indeed.search.jobs `company:"Greystar"`) with `TregClient.from_env(cap_usd=0.01)`. Save raw bodies to `tools/research/fixtures/hiring/live-2026-10-26/`. Pass: 3× status 200, LinkedIn rows ≥1, Indeed leasing rows ≥1, spent ≤ $0.005.

Results are written to `loops/sales-hook-magnet/evidence/PROBE-0.md` and frozen into this file's §2.11 (dev delays) before W5 and W7 build on them.

- Verify: `cat loops/sales-hook-magnet/evidence/PROBE-0.md` → three PASS or FAIL lines with evidence ids.

**DEC-0. One message to Luka with every question at once** (defaults shown; work starts on the defaults while he answers). See §9.

**COPY-0. Phase-1 test pairs** (Claude drafts, 1.5h, then Luka approves and flips)
- Draft in the sheet, as crm@ via `~/bin/gsheets`, only after Luka's OK of the edit list:
  - at least 1 **always-fit** pair (signal none, placeholders ⊆ {first_name, company}, no criteria) for every level that will launch;
  - plus the `H1 x 24` pair for L4/L3.
- Fill:
  - H1, H3 and H4 subjects;
  - magnet 24's shifted row: move the copy into `Copy`, the note into `How to write`/Evidence, and Levels `L4, L3`;
  - Criteria `listing_days: 30-69` on H1;
  - email 2 and email 3 and Reply context for every test magnet;
  - Reply notes for every test hook;
  - remove "ai" from H4's example and from magnet 10.
- L2/L1 need a magnet with no `{{listing_name}}` (proposal: a no-listing variant of magnet 22). Otherwise those rows stay Planning (option B).
- Luka flips the test hooks, magnets and ticks to Live.
- Verify: `python3 -m tools.ingest.outreach_copy export` (dry) → 0 errors, live pairs ≥2, `coverage: L4 ok · L3 ok · L2 ok|GAP · L1 ok|GAP`, with GAP only on levels whose row stays Planning.
- Depends: CFG-3 (export command), CFG-1.

**CFG-1. Sheet column additions** (coordinator, 0.25h, after Luka's OK): §2.2 "Sheet edits".
- Verify:
  - `~/bin/gsheets get 1wXhVf7yY5whP6cWdYVqyMYGA09vVfwzip6xINK9RON8 "'Hooks'!A1:N1"` → the last header is `Signal`.
  - `"'Hooks'!N3:N7"` → listing, hiring, none, none, listing.
  - `"'Follow-up assets'!A1:J1"` → the last header is `Link`.
- Then record the fixture `tools/ingest/fixtures/outreach_copy/live-2026-10-26.json` (FixtureSheet format, `tools/planner/sheet.py:104-151`).

### Wave 1 (09:45-13:45, parallel)

**CFG-2 (W1). `tools/ingest/outreach_copy.py`** (3h). Contract §2.2-2.4.
- Files: `tools/ingest/outreach_copy.py`, `tools/ingest/test_outreach_copy.py`, `tools/ingest/fixtures/outreach_copy/{live-2026-10-26.json, builder.py}`. `builder.py` builds synthetic sheets; every other section's fixture YAML is produced by `outreach_copy.dumps()` from it, never hand-written.
- Tests (`python3 -m tools.ingest.test_outreach_copy`):
  1. The live fixture builds with 0 errors. Counts are printed. Magnet 24 gives a warning while Idea and an error once Live.
  2. dumps → loads round trip on the live fixture and on tricky text: quotes, backslash, `·`, `’`, blank lines in a block, a line starting with `#`, a line starting with spaces, a tab, U+2028.
  3. dumps is deterministic.
  4. Errors: one changed character gives `config:tampered`; a missing file gives `config:missing`; garbage gives `config:unparseable`; schema 2 gives `config:schema`.
  5. The version ignores exported_at, and changes on a copy cell, a tick, or EMAIL_1_FRAME.
  6. The fingerprint ignores Evidence and Luka call, and changes on Copy or a tick.
  7. Every error code fires once on a Live mutation, and as a warning on Idea.
  8. A tick across approaches.
  9. says_ai hits `our ai` and `AI-powered`, never `said` or `maintain`.
  10. Alias rewrite; `{{metro}}` gives `placeholder_unknown`; fill is strict.
  11. live_pairs order and coverage (always vs with_facts); a gap at L2.
  12. require_fresh: equal fixture is fresh; a changed cell is stale; a raising client gives sheet_unreadable.
  13. A PyYAML cross-check if importable, else skip and print.
  14. Importing the module in a clean subprocess loads no tools.planner or tools.research module.
  15. Criteria parse and validate per §2.2.
- Verify:
  - `python3 -m tools.ingest.test_outreach_copy` → last line `all outreach_copy tests passed`.
  - `python3 -c "from tools.ingest import outreach_copy as oc; print(oc.SCHEMA, oc.SIGNALS, sorted(oc.MAGNET_PLACEHOLDERS), oc.YAML_PATH)"` → `1 ('none', 'listing', 'hiring') ['company', 'first_name', 'listing_name'] context/strategy/outreach-copy.yaml`.
- Depends: CFG-1 is soft; until it lands, build the fixture from `scratchpad/spec/sheet-*.txt` plus a synthetic Signal column.

**CFG-3 (W1). export / check / show CLI** (2h). File: `tools/ingest/outreach_copy_cli.py`, `tools/ingest/test_outreach_copy_cli.py`.

**export** `[--apply] [--label L] [--fixtures DIR --out PATH]`:
1. Read the 4 ranges.
2. build(). On any error: print a table (tab, row, column, code, message, fix), write the run report, exit 1, touch nothing else.
3. Print the summary:
   - `outreach copy <v> · sales hooks N (live a · idea b · dropped c) · sales magnets M (...) · ticks T · live pairs P`
   - one line per pair
   - `coverage: L4 ok|GAP ...`
   - warnings
   - a diff against the committed file, by id and field
4. Dry run ends with `DRY RUN: would write context/strategy/outreach-copy.yaml (new|changed|unchanged) and upload s3://<bucket>/{dev,prod}/outreach-copy/latest.yaml`.
5. `--apply`, guarded (branch main, HEAD == origin/main, the target paths clean):
   - S3 first: for dev/ and prod/, `aws s3api put-object --content-type application/yaml`, then get-object, then a sha256 compare. Failure exits 4 with the repo file untouched.
   - Then an atomic write and a re-load.
   - Then `commit_and_push([yaml, report])` with message `outreach copy export <v>`. A push failure prints `!!! OUTREACH COPY NOT ON GITHUB` and exits 3.
   - When the version and fingerprint are unchanged: re-check S3, print `up to date (<v>): nothing written`.
   - Bucket = `$INGEST_BUCKET`, else `gtm-hub-ingest-` + `aws sts get-caller-identity` account (the deploy.sh rule).
   - The run report is `tools/ingest/runs/<date>-outreach-copy-<label>.json`.

**check** `[--path P] [--s3] [--json P]`. Output per §2.4 / critic fix:
- first line `outreach copy: FRESH oc-… (exported …)` exit 0, `STALE …` exit 2, or `ERROR <code>: <detail>` exit 1;
- then `live sales pairs: N (keys)` and the coverage line. It never refuses on coverage.
- `--json` writes `{status, version, exported_at, fingerprint, error_code, live_pairs, coverage, live_hooks:[{id, signal}]}`.
- `--s3` adds `s3 dev: match|differs|missing` and `s3 prod: ...`; differs or missing exits 2.

**show** `[--path P] [--level L] [--version-only]`: offline.

Tests: a fake `_run` seam; dry writes nothing; apply order; idempotent second run; readback mismatch exits 4; a Live error exits 1 with no writes; fixtures refuse S3; check exit codes; the run report balances. Also a grep test that `deploy.sh` names `${REPLY_STATE_PREFIX}outreach-copy/*` in the GetObject and ListBucket statements (it passes after RA-6 merges).

- Verify:
  - `python3 -m tools.ingest.test_outreach_copy_cli` → `all outreach_copy_cli tests passed`.
  - `set -a && . ./.env && set +a && python3 -m tools.ingest.outreach_copy export` → the summary on today's sheet ending `DRY RUN: would write ... (new)`, exit 0.
- Depends: CFG-2.

**CFG-4 (W1). Docs** (0.75h).
- `context/strategy/outreach-copy-contract.md` (for agents, about 1 page):
  - never edit the YAML, never read the sheet;
  - use Live rows only; code hands you hook_id and magnet_id;
  - writer rules: hook line only, the magnet sent word for word, the subject from the hook, never "ai";
  - verifier rules;
  - reply agent fields;
  - the placeholder table and sources;
  - out of scope: podcast, advice, content, LinkedIn.
- `tools/ingest/docs/outreach-copy.md`: the column map, the validation table, the grammar, the hashes, CLI exit codes, S3 keys, IAM, gate locations.
- Verify: `test -s context/strategy/outreach-copy-contract.md && test -s tools/ingest/docs/outreach-copy.md && echo docs-ok` → `docs-ok`.

**PLN-1 (W2). `tools/planner/pairs.py`** (2h). Contract §2.6.
- Files: `tools/planner/pairs.py`, `tools/planner/test_pairs.py`; fixtures via `tools/ingest/fixtures/outreach_copy/builder.py`.
- Tests (`python3 -m tools.planner.test_pairs`):
  1. H1 listing_days 45 fits 30-69; 29, 70 and no_days don't; a missing listing_category gives unknown=('listing',).
  2. A magnet with listing_name fits no_days, not none.
  3. H2: posted within the window fits; 31 days old against a 30-day window doesn't; missing gives unknown.
  4. A tried magnet is excluded.
  5. The level filter.
  6. assign 12 people over {H3x20, H4x20} gives 6/6; 7 people differ by ≤1.
  7. Shuffled input gives identical output.
  8. Colleagues get different hooks when their options allow.
  9. preflight_gaps: OK config gives []; the gap config gives a Gap for 'Leasing agent' L1; Planning, Archived or share-0 rows are skipped.
  10. `models.MAGNET_USE_CASE == sales_send.MAGNET_TOKEN == 'magnet'` (skipped until W4 merges).
- Verify: `python3 -m tools.planner.test_pairs; echo exit=$?` → the checks print, then `exit=0`.
- Depends: the CFG-2 API (code against the contract; tests use builder output).

**PLN-2 (W2). Planner spine: magnet rows ask listing facts; picks carry tried_magnets** (1.5h).
- Files: `tools/planner/models.py`, `allocate.py`, `fill.py`, `run.py`, `test_allocate.py`, `test_accounts_fill.py`, `test_sheet_writeback.py`. Contracts §2.7 and §3.
- Tests:
  - A Live magnet Email row → facts_needed lists the 3 listing names for its accounts, and its pick is not facts_pending.
  - A content row → the account is absent from facts_needed.
  - Existing fixtures are byte-identical (lane counts and picks).
  - `tried_magnets` reads magnet_id off the person's own enrollments and ignores `Never sent`.
  - A non-magnet pick's to_dict has no `tried_magnets` key.
- Verify: `python3 -m tools.planner.test_planner; echo exit=$?` → its OK line, `exit=0`.

**PLN-3 (W2). pick.py** (2h). Origin anchors: main :236, used_ids :163, rank :174, fresh_bands :185, pool :206.
- `OPEN_SINCE='2026-10-26'`.
- `open_ids()`: for each `tools/planner/runs/*-candidates.json` with `started >= OPEN_SINCE`, for each B in `doc['batches']`:
  - skip B when it is a key of `context/process/workflows/batch/archived-batches.json`;
  - skip B when `tools/ingest/runs/*-{B}-dispatch.json` or `*-{B}-dispatch-retry*.json` exists (never `-dispatch-dry*`);
  - else add the UUIDs of `tools/planner/runs/*-{B}-cohort.txt`, or `doc['refill_accounts']` while no cohort exists yet.
- main() (:262) `bands = fresh_bands(ranked_all, open_ids())`. used_ids() and pool() are unchanged; pool keeps its keys.
- New `--today` (default `date.today()`). `rank(..., today)` uses it instead of `date.fromisoformat(plan_date)`, a real bug: every firm touched after 10-06 reads In sequence forever.
- fresh_bands rows gain `'searched': bool(p.people_found_at)`. The find_lines loop writes only rows with `searched` False; the cohort keeps all.
- Gate, right after the `--batches` check and before `Attio(...)`, skipped for --pool-only:
  - `cfg = outreach_copy.require_fresh(outreach_copy_cli.default_client())`;
  - `rows = sheet_mod.read_campaigns(...)`;
  - `gaps = pairs.preflight_gaps(cfg, rows)`;
  - with `--apply`: on ConfigError print `REFUSED: outreach copy <code>: <detail>. Luka runs: python3 -m tools.ingest.outreach_copy export --apply` and return 2; on gaps print `pairs preflight: REFUSED` plus one line per gap, then `Fix: tick a Live pair that needs no signal for that level, or set that magnet row to Planning`, and return 2;
  - a dry run prints the same lines prefixed `WARNING (dry run continues): `.
- On success: print `outreach copy: FRESH <v>` and set `cdoc['outreach_copy_version']`.
- Prints: `re-pick: any past firm (Luka 2026-10-25); held back as in an unsent round: <n>` and per batch `bN: 25 accounts (12 at 51-250; <k> re-picked: bank reused, not searched again)`.
- Docstring rule text updated.
- Tests (test_pick.py, `sys.argv` + `pk.main()` pattern):
  - test_open_ids_window_archive_dispatch;
  - test_used_accounts_are_candidates_again;
  - test_rank_uses_today;
  - test_find_list_skips_searched;
  - test_stale_config_refuses_apply: exit 2, no candidates file, Attio never built;
  - test_preflight_gap_refuses_before_precheck: the identity subprocess is never called;
  - test_pool_only_skips_gate.
- Verify:
  - `PYTHONPATH=. python3 context/process/workflows/batch/test_pick.py` → `all pick tests passed`.
  - Read-only: `set -a && . ./.env && set +a && python3 context/process/workflows/batch/pick.py --label pool-repick-check --pool-only --today 2026-10-26` → `pool: In-ICP …, never_picked …` (dry).
- Hands off to ORC-CUR: round.py step_pick adds `'--today', rs['today']`.

**WV-1 (W3). email1 writer stage** (3h). Contract §2.8.
- Files: `tools/research/email1.py`, `tools/research/__main__.py` (email1 subparser), `tools/research/reasons.py`, `tools/research/test_email1.py`, `tools/research/fixtures/email1/{plan.json, facts.json, hiring.json, responses/email1-01.json}` (config via builder → dumps → tmp file).
- prepare `--plan P [--facts F]... [--config YAML] [--label L] [--today D] [--batch-size 10]`:
  - arrivals = final-plan picks with `use_case=='magnet'` and channel Email;
  - stops in order: bad_input, duplicate, not_email, no_email, no_pair_fits, config_copy;
  - for the rest: `pairs.fit`, then `pairs.assign`, then state, then prompts;
  - prints `run <id>` then ONLY prompt `.md` paths;
  - 0 prompts prints `0 prompts written` and exits 1 (the openers convention, which batch.py sh_prepare accepts).
- ingest `RESPONSES... --run RUN`.
- Tests:
  - each stop once;
  - the prompt contains the repo skill path and CONTRACT_DOC, never `~/.claude`;
  - the magnet line appears exactly once, verbatim;
  - `Atrium` appears, and `Atrium Management Company` only in the never-write note;
  - one case per check_email1 code;
  - a batch one person short gives `email1:not_in_response`;
  - the ledger balances;
  - a vocabulary test.
- Verify:
  - `python3 -m tools.research.test_email1` → `all email1 tests passed`.
  - The demo: `RUN=$(python3 -m tools.research email1 prepare --plan tools/research/fixtures/email1/plan.json --config <tmp yaml> --facts tools/research/fixtures/email1/facts.json --label email1-demo --today 2026-10-26 | awk '/^run /{print $2; exit}') && sed -n '1,60p' tools/research/runs/$RUN/prompts/email1-01.md` → prompt blocks showing `Subject:` and `Hi {{first_name}},` with the `{{hook}}` slot.
- Depends: CFG-2 and PLN-1 (code against their contracts).

**WV-2 (W3). Verifier stage** (1.5h). Files: `tools/research/email1_verify.py`, `test_email1_verify.py`, `fixtures/email1/responses/verify1-01.json`.
- Tests:
  - pass;
  - a clean fix replaces the line with flag `verify1:fixed`;
  - a fix saying "AI" gives `verify1:fix_failed email1:says_ai`;
  - a pass with an open finding gives fix_failed;
  - hold;
  - a short batch gives not_in_response;
  - the verified file has exactly the §2.8 keys, the magnet line verbatim, and `{{first_name}}` kept;
  - an empty run writes `people {}`.
- Verify:
  - `python3 -m tools.research.test_email1_verify` → `all email1 verify tests passed`.
  - `python3 -m tools.research email1 verify-prepare --run $RUN && python3 -m tools.research email1 verify-ingest tools/research/fixtures/email1/responses/verify1-01.json --run $RUN && python3 -c "import json,sys;d=json.load(open(sys.argv[1]));[print('---',k,v['hook_id'],'x',v['magnet_id'],v['verifier_note'],'\nSubject:',v['subject_1'],'\n'+v['email_1']) for k,v in d['people'].items()]" tools/research/runs/$RUN-email1-verified.json` → whole emails with no "ai" and no dashes.

**DS-1 (W4). `tools/ingest/sales_send.py`** (1.5h). Contracts §2.1, §2.9, §2.10, §2.11.
- `build_send_vars(*, campaign_name, hook_id, magnet_id, config_version, batch, subject_1, email_1, email_2_template, email_3_template, values) -> (send_vars, unfilled)`. It fills `{{first_name}}`, `{{company}}` (short name) and `{{listing_name}}`; anything else stays visible and is listed in unfilled.
- `per_lead_hold(person, send_vars, campaign_name, *, sent_magnets=frozenset())`. First true wins:
  1. no send_vars for this campaign → `push:review_pending`
  2. rejected → `push:review_rejected`
  3. not approved → `push:review_pending`
  4. a blank `_hook_id`, `_magnet_id` or `_config_version` → `push:per_lead_invalid`
  5. parse returns None → `push:per_lead_invalid`
  6. the body has a line matching `^(campaign|pair|verifier|subject):` or holds `{{`/`}}` → `push:per_lead_invalid`
  7. `followup_problems` on email_2 or email_3 (empty, leftover braces, em dash) → `push:per_lead_invalid`
  8. `_magnet_id` in sent_magnets → `push:magnet_already_sent`

  It never reads `_expires_at` and never compares against a render.
- Tests (`python3 -m tools.ingest.test_sales_send`):
  - parse with and without header lines; CRLF; no Subject; empty body; a Luka edit byte-identical; a format→parse round trip;
  - fill, including short company names;
  - each hold branch, with the order pinned;
  - an approved email with a past `_expires_at` returns None;
  - `is_magnet_campaign` on prod and dev names;
  - constants pinned equal to the dispatch constants;
  - E2E_ADDRESS_RE positive and negative cases.
- Verify: `python3 -m tools.ingest.test_sales_send` → `all sales_send tests passed`.

**DS-6 (W4). Approved means no expiry on the legacy gate** (0.5h).
- `review.push_hold` order: no sv → pending; rejected → rejected; not approved → `fact_expired` if past, else pending; approved → render-equality check only.
- Tests: test_person_vars splits the expired test into "approved + past → pushed" and "draft + past → fact_expired".
- Verify: `python3 -m tools.ingest.test_person_vars && python3 -m tools.ingest.test_review` → both pass lines.

**RV-1 (W4). review render v2 with `--vars`** (2h). File: `tools/ingest/review.py` (after DS-6), `test_review.py`.
- CLI: `render ROUTING [--vars FILE]... [--apply] [--label L]`. `run()` and `render()` gain `email_vars`.
- The branch runs when `sales_send.uses_per_lead_copy(copy_vars)`, placed BEFORE the `researched` branch. Steps:
  1. More than one step-1 variant → `review:no_campaign_copy`.
  2. `row = email_vars.get(rid)`. Missing → `review:no_email1`. `row.campaign_id != cid` → `review:campaign_mismatch`.
  3. `stored = send_vars_for(person, name)`. If hook_status is approved and `stored[_hook_id]` and `stored[_batch] == row.batch` → `approval_kept`, with no write.
  4. `subject, u1 = fill(row.subject_1, lead_payload(person, company))`; `body, u2 = fill(row.email_1, ...)`.
  5. `sv, u3 = sales_send.build_send_vars(...)`. Any unfilled → `review:missing_variable`.
  6. `text = format_review_email(name, row.pair_label, row.verifier_note, subject, body)`.
  7. If `stored == sv` and the status is draft or rejected → `unchanged` (Luka's unapproved edits survive).
  8. Else write `{send_vars, review_email: text, hook_status: draft}`, flagging `review:reset_to_draft` when it was decided before.
- Never writes `_expires_at`.
- Tests:
  - v2 writes send_vars with exactly the §2.10 keys;
  - `C David Barton` gives `Hi David,`;
  - the company stays short;
  - approved with the same `_batch` → approval_kept;
  - approved with a different batch → re-drafted;
  - a draft whose review_email Luka edited, with the same row → unchanged;
  - no row → no_email1;
  - 2 variants → no_campaign_copy;
  - a podcast pick in the same routing is byte-identical to today.
- Verify: `python3 -m tools.ingest.test_review` → `all review (R7) tests passed`.

**DS-5 (W4). Dispatch per-lead path plus RT-1** (3h). Files: `tools/ingest/dispatch.py`, `preflight.py`, `reasons.py`, `test_sales_dispatch.py` (new), `test_ingest.py`.
- `use_case_token`: return None when the resolved token == `sales_send.MAGNET_TOKEN`.
- `_history`: `out[pid]['magnets']` = the set of `enrollment_magnet(row)`.
- `lead_payload(..., per_lead: bool=False)`: Email plus per_lead → custom_variables = `sales_send.per_lead_vars(review_email, send_vars)` exactly.
- `preflight.judge_campaign`: `out['per_lead_copy'] = not is_linkedin and sales_send.uses_per_lead_copy(copy_required_vars)`.
- Lead-build loop: for a per-lead pick, `blocked = per_lead_hold(...)` in place of `cannot_go`, so an unapproved person never takes a company slot from an approved colleague.
- Push loop, for per-lead:
  - no sv → held_review;
  - per_lead_hold → its code;
  - `payload = lead_payload(..., per_lead=True)`;
  - missing_required;
  - already_enrolled;
  - magnet repeat;
  - `_enroll_and_push(..., extra_values=sales_send.enrollment_values(sv))`;
  - `push_hold` and `fact_expired` are never called.
- Report: `held_per_lead_invalid`, `held_magnet_repeat`, `per_lead: {sends:[{record_id, campaign_id, campaign, hook_id, magnet_id, config_version, subject_1}], held:{code: n}}`. main() prints `PER-LEAD  <n> pushed|would push · held review <a> · invalid <b> · magnet repeat <c>`.
- Tests (15 cases per the DS-5 design, plus RT-1):
  - approved pushes exactly 4 keys;
  - Luka's edited text goes out as written;
  - a draft is held while an approved colleague pushes;
  - rejected; past expiry pushes; wrong `_campaign`; no Subject; missing `_magnet_id`; leftover braces in email 2;
  - magnet repeat vs `Never sent`;
  - already enrolled;
  - enrollment carries the ids;
  - use_case_token cases: `…/magnet` → None, `…/slow-listing` → slow-listing, `li/podcast/L4/luka/note` → podcast;
  - `assign([{'magnet'}], [('c1', None)]) == ['c1']`;
  - the ledger balances.
- Verify:
  - `python3 -m tools.ingest.test_sales_dispatch` → `all sales dispatch tests passed`.
  - `for m in test_person_vars test_dispatch_cap test_dispatch_scope test_enroll_unconfirmed test_preflight test_review test_ingest; do echo "$m: $(python3 -m tools.ingest.$m 2>&1 | tail -1)"; done` → every line a pass line.

**DS-2 (W5). Enrollment fields in schema** (0.5h). `tools/ingest/schema.py DESIRED['campaign_enrollments']` gets the §2.10 fields.
- Verify: `python3 -m tools.ingest.test_schema` → pass.
- Live apply is coordinator-only (wave 3). The dry `python3 -m tools.ingest.schema apply` must list exactly the 3 slugs as would-create, after BASE-0 has committed the 10-24 hunks. If phone_source or linkedin_source also appear, check the 2026-10-22 schema report; do not apply unknown creates.

**DS-3 (W5). Copy doc plus copy_doc tokens** (0.75h). Append `## Sales campaigns, per-lead copy (from 2026-10-26)` with 4 `###` sections to `context/strategy/campaign-copy-2026-10.md`. Add `PER_LEAD_TOKENS` to KNOWN_TOKENS and `uses_per_lead_copy(spec)`.
- Verify: `python3 -m tools.ingest.copy_doc --validate context/strategy/campaign-copy-2026-10.md` → 4 lines `sales/Leasing/L4/C-suite/11-250/magnet · steps=3 · variants=1/1/1 · copy_pending=n · unmapped=- · unfillable=-` …, ending `clean`. `python3 -m tools.ingest.test_copy_doc` → the new checks pass (the 4 pre-existing LinkedIn-count failures may remain).

**DS-4 (W5). HTML at the Smartlead boundary** (0.75h). `smartlead.html_field` (byte-identical to referrals' html branch), `HTML_CUSTOM_FIELDS={'email_1','email_2','email_3'}`, applied in `lead_body`; `referrals.to_field(...,'html')` delegates.
- Verify: `python3 -m tools.ingest.test_smartlead && python3 -m tools.ingest.referrals --selftest` → both pass lines.

**DS-7 (W5). `campaign_reconcile --only`** (1.5h).
- A dry run plans everything.
- `--apply` writes only rows named by `--only`; the rest are listed in `extra['not_selected']`, with the line `apply scope: N rows (--only); M planned writes skipped`.
- An unknown name exits 2 before any write.
- A per-lead create gets `config['senders'] = sender_pool()` (default `referrals.prod_senders`). An empty pool gives `apply:api_error` with nothing created.
- Never activates.
- Verify: `python3 -m tools.ingest.campaign_reconcile --selftest` → `SELFTEST PASSED`.

**DS-8 (W5). `tools/ingest/sales_campaigns.py`** (2h). Subcommands:
- `rows [--apply]`: appends the 4 rows by header name, copying persona, Department, Share %, Employee_range and sub-niche from the old same-level row. Sets Status Planning, Approach sales, copy-angle magnet, Offer magnet, required vars `subject_1, email_1, email_2, email_3`, channel Email. Fallbacks:
  - L4 → `content/Leasing/L4/C-suite/11-250/advice`
  - L3 → `podcast/Leasing/L3/Head/11-250/guest-invite`
  - L2 → `content/Leasing/L2/Manager/11-250/advice`
  - L1 → `content/Leasing/L1/Agent/11-250/advice`

  Refuses existing names and reads back after writing.
- `status --to Live|Planning [--archive-legacy] [--apply]`: flips the 4 rows; `--archive-legacy` sets the 5 old email sales rows (L4 slow-listing, L4 listing-named, L3, L2, L1) to Archived. Never runs sort_tab.
- `inspect [--env prod|dev] [--legacy]`: read-only, one line per campaign: status, delays, step subjects and bodies, sender count and diff vs 4086413, bcc, plain text, tracking, window.
- `campaigns --env dev [--apply] [--sender E]`: creates the 2 dev campaigns (§2.11) and prints `SALES_DEV_CAMPAIGNS_JSON={...}`.
- `render-test (--person RID | --fixture F) --to ADDR [--campaign magnet|render-check] [--allow-draft] [--apply]`:
  - payload = `dispatch.lead_payload(person, company, send_vars=..., per_lead=True)`, with only the email, first and last name swapped;
  - refuses unless `per_lead_hold` is None (or review_pending with `--allow-draft`);
  - refuses any ADDR failing `E2E_ADDRESS_RE`, checked on the final payload email right before add_lead;
  - on `--apply` it also writes the dev overlay entry (§2.1, shape below) to `dev/e2e/leads.json`, then activates the dev campaign.
- `activate --campaign-id ID --apply`: refuses names not starting `dev-e2e/`.
- `readback (--email ADDR | --batch LABEL) [--env prod|dev]`: read-only. `--batch` reads the batch's dispatch report, then for each lead compares Smartlead `custom_fields` to `parse_review_email(Attio review_email)` and send_vars email_2/3. Prints `<email> · <campaign> · keys 4 · subject equal · email_1 equal · email_2 equal · email_3 equal · _keys none`.
- `--selftest`.

Overlay entry shape: `{email, first_name, last_name, title, level, company, send_vars, enrollment:{campaign_name, smartlead_campaign_id, lane:'sales', outcome:'Active', hook_id, magnet_id, config_version}}`, merged by email.

- Verify: `python3 -m tools.ingest.sales_campaigns --selftest` → `sales_campaigns selftest: all checks passed`. `set -a && . ./.env && set +a && python3 -m tools.ingest.sales_campaigns rows` → 4 rows, `would append 4 rows to Campaigns`.
- Depends: DS-1, DS-3, DS-4, DS-5 (lead_payload contract), DS-7.

**TEST-0 (W5). `tools/test_all.py`** (1h).
- Runs every suite in its correct mode, at most 6 at a time, with the env cleared (`env -i PATH HOME`). A `sitecustomize` in a temp dir blocks sockets.
- Script mode for batch-cursor tests (never pytest: PLAN_LOCK_PATH/DISPATCH_LOCK_PATH are set only in their main()).
- Module mains for ingest, planner and research.
- `--selftest` for ingest modules (reply_agent, events, chase, referrals, cal, lead_lists, dev_relay, pointer, inbox_check, campaign_reconcile, sweep_completed, bookings, jev, cutover, enrollment_repair, sort_tab, magnet_list, magnet_context, sales_campaigns).
- `copy_doc --validate`.
- vitest unless `--fast`.
- Report: `tools/ingest/runs/<date>-test-all.json`.
- Verify: `python3 -m tools.test_all --fast` → a table, then `ALL GREEN: <N> passed, 0 failed across <S> suites (report …)`.

**RA-1 (W7). `tools/ingest/magnet_context.py`** (1.5h).
- `DEFAULT_KEY='outreach-copy/latest.yaml'`, `CACHE_TTL_S=300`.
- `load(store, key)` returns `(cfg|None, error)`; on a failed refresh it returns the stale copy with error `stale: <why>`.
- `ref_from_records(person_raw, enrollment_raw, campaign_name)`: the enrollment's hook_id/magnet_id/config_version first; else person `send_vars` `_hook_id`/`_magnet_id`/`_config_version` only when `_campaign == campaign_name`. Uses RAW records, because flatten caps values at 1500 chars.
- `ref_from_fixture(lead, campaign_name)`.
- `block(ref, magnet, hook, *, level, deliver_by, status_line, assets)` returns this text:
  ```
  LEAD MAGNET CAMPAIGN (Outreach Copy, config <v>).
  Hook <id> · <name>: why we wrote to them. Reply notes: <text|(none)>
  Lead magnet <id> · <name>: what email 1 offered for a yes. What they get: <…>
  Reply context: <text|(empty: draft only)>
  Follow-up assets you may offer when their reply matches: <id · name · when · link>
  Their level: <L>. Magnet status: <…>. Deliver by, if they say yes now: <date>.
  ```
- `MAGNET_EXTRA`:
  - the magnet replaces the playbook's "What we asked";
  - the pilot and tour video only where the Reply context says;
  - `magnet_yes` = they accept the magnet, even with a question;
  - `magnet_promised_by` ≤ Deliver by;
  - a clean yes: intent yes, auto_send_ok true, 1-2 lines (thanks, on it, when), then offer a short call, offer_times true, no link, never "attached";
  - a yes plus a question: intent question, auto_send_ok false.
- `links(m, h, assets)`.
- CLI: `--check --env dev|prod` (read-only through `chase.AwsCliStore`) and `--selftest`.
- Tests: cache and TTL; stale fallback; NoSuchKey; ref source order; a 2,400-char send_vars resolves from the raw record; block text; links.
- Verify:
  - `python3 -m tools.ingest.magnet_context --selftest | tail -1` → `all magnet_context checks passed`.
  - Live (after export): `python3 -m tools.ingest.magnet_context --check --env prod` → `config oc-… · hooks N · magnets M` and per magnet `reply context <n> chars`; exit 1 if a Live sales magnet has an empty reply_context.

**RA-3 (W7). Magnet needed list** (1.5h).
- `bookings.py` params with defaults (the booked list is unchanged).
- `tools/ingest/magnet_list.py`: `entry_values`, `sync`, guarded `remove`, CLI `schema [--apply]`, `show`, `--selftest`.
- Tests: dry creates nothing; apply creates the list, 8 attributes and 2 options; idempotent; sync creates then updates; remove deletes then reports absent; a remove with another slug raises; the booked list id is never targeted.
- Verify: `python3 -m tools.ingest.magnet_list --selftest | tail -1 && python3 -m tools.ingest.bookings --selftest | tail -1` → both pass lines.

**RA-4a (W7). chase.py and lead_lists pure magnet track** (1.5h).
- chase.py:
  - constants `MAGNET='Waiting on the magnet'`, `MAGNET_SLOT='[MAGNET LINK]'`;
  - `prev_workday`, `magnet_dates` (§2.13), `magnet_open`, `magnet_stage`, `magnet_due`, `magnet_cancel_reason`;
  - `mark_magnet_delivered(state, at, *, via, by)`, which sets `chase_answer_at = at`;
  - `plan()`: after WAITING_ANSWER and before NO_ANSWER, an open magnet returns MAGNET with no touch (Stopped, Booked and Closed keep precedence; a booking does not cancel the magnet);
  - `next_step`;
  - `MAGNET_DELIVERY_INSTRUCTIONS` and `MAGNET_DELIVERY_SCHEMA={reply_text, offer_times, why}`;
  - `finish_delivery` (exactly one slot line).
- lead_lists: `CHASE_TO_ATTIO[MAGNET]='Waiting on Luka'`.
- Verify: `python3 -m tools.ingest.chase --selftest | tail -1 && python3 -m tools.ingest.lead_lists --selftest | tail -1` → pass lines.
- New selftest cases: the date table Mon-Fri plus Thanksgiving; a magnet holds touches; after delivery, touch 1 is due delivery+2 on a workday.

**RA-6 (W7). Deploy plumbing** (1h).
- deploy.sh: a reply-role GetObject on `arn:aws:s3:::$BUCKET/${REPLY_STATE_PREFIX}outreach-copy/*`; that prefix added to the ListBucket list; `MAGNET_REPLY="${MAGNET_REPLY:-on}"` and `GTM_COMMIT` added to the env and keys lists of both Lambdas.
- deploy-dev.sh: `MAGNET_REPLY`, `GTM_COMMIT`, and `DEV_FIXTURES_OVERLAY_KEY=dev/e2e/leads.json` on the dev reply Lambda only.
- New `deploy/deploy-clean.sh <sha> prod|dev [--dry]`:
  1. refuses a sha not in `git branch -r --contains`;
  2. refuses when `tools/ingest/call_prep.py` is absent or deploy.sh lacks `CALL_PREP`;
  3. prints `NOT SHIPPING:` with the main checkout's dirty paths under tools/ and context/reply-agent;
  4. `git worktree add --detach $TMPDIR/deploy-<sha> <sha>`, then symlinks `.env`;
  5. builds the zip, then runs the import smoke from the zip root: `python3 -c 'import ingest.reply_agent, ingest.events, lambda_handler, reply_handler'`;
  6. for prod: downloads the current zips to `$TMPDIR/rollback-<ts>/`;
  7. runs deploy.sh, or deploy-dev.sh `--no-vercel`, with `GTM_COMMIT=<sha>`;
  8. prints CodeSha256, LastModified, MAGNET_REPLY and GTM_COMMIT for both Lambdas;
  9. a trap removes the worktree.
- Verify: `bash -n tools/ingest/deploy/deploy.sh && bash -n tools/ingest/deploy/deploy-dev.sh && bash -n tools/ingest/deploy/deploy-clean.sh && echo syntax-ok && grep -c 'outreach-copy' tools/ingest/deploy/deploy.sh` → `syntax-ok` then ≥2. `./tools/ingest/deploy/deploy-clean.sh <pushed sha> dev --dry` prints the NOT SHIPPING list and the planned steps, with no AWS call.

**RA-2 (W6). Reply turn, drop 1** (4h). This is the critical path. Files: `tools/ingest/reply_agent.py`, `deploy/reply_handler.py`, `dev_fixtures.py`, `fixtures/dev_reply_leads.json`, `test_magnet_reply.py`.
- Config: `magnet_reply` (env `MAGNET_REPLY`, default on), `outreach_copy_key`.
- `MAGNET_OUTPUT_SCHEMA` = OUTPUT_SCHEMA plus required `magnet_yes: boolean` and `magnet_promised_by: string|null`. `complete_json` already takes a schema. `parse_output` defaults magnet_yes to False.
- `attio_crm` and `fixture_crm` set `lead['magnet_ref']` from raw records or fixtures.
- `Agent._magnet_ref(ev, state, lead)`: only for `lane_of(campaign)=='sales'` with magnet_reply on. Order: lead.magnet_ref, then state.magnet_ref for the same campaign. Cached and logged as `kind=magnet_ref`.
- `_answer` with a ref:
  - drop the tour video;
  - `extra += block + MAGNET_EXTRA`;
  - schema = MAGNET_OUTPUT_SCHEMA;
  - add `allowed_links` from `links()`;
  - draft-only notes when: the config is unreadable (log `magnet_config_failed`); the magnet id is unknown; reply_context is empty; promised_by > deliver_by.
- `_pointer_ask` returns '' for magnet leads, except 'wrong_person'.
- `sales_send.is_magnet_campaign(name)` with no ref → note `magnet campaign: no hook/magnet id found` and log `magnet_ref_failed`, draft only.
- On `magnet_yes` with a ref, before `_deliver`:
  - register `state['magnet']` (§2.13), never the same magnet twice;
  - after deliver: the thread line `🧲 Magnet needed: <id> · <name>. Delivery draft lands here <date>; deliver by <date>.`;
  - `_magnet_list_sync` (never raises; logs `magnet_list` or `magnet_list_failed`; in dev `skipped: no Attio`);
  - the sheet Notes prefix;
  - log `kind=magnet_yes`.
- `_objection_model` gets the block in extra. `parent_blocks` gets the line `🧲 <hook> → magnet <id>`.
- reply_handler gains kind `outreach_copy` (read-only probe through `magnet_context.load`) returning `{ok, key, version, live_pairs, live_magnets_missing_reply_context}`.
- dev_fixtures.load merges the S3 overlay when `DEV_FIXTURES_OVERLAY_KEY` is set (60 s cache; failure means file only, plus a log line).
- Fixture leads `lukaeric+e2e-ra-l4@naironapp.com` (enrollment source) and `lukaeric+e2e-ra-l2@naironapp.com` (send_vars source).
- Canary guards (only used if CANARY-1 is approved): `sales_send.is_e2e(email)` → the reply sheet row goes to the `Dev tests` tab and `_call_prep` returns early with log `call_prep skipped:e2e`.
- `promote()` is NOT built unless the stage-1 dev run shows a yes going to the objection path. If it is built, the truth table is per magnet_context.
- No change to `context/reply-agent/playbooks/sales.md`.
- Tests (`python3 -m tools.ingest.test_magnet_reply`):
  1. A magnet yes auto-sends with the times block at +180 s, registers the magnet, posts the 🧲 line; the prompt holds the block and the schema has magnet_yes.
  2. A yes plus a question becomes a draft and is still registered.
  3. A late promise becomes a draft.
  4. An unreadable config becomes a draft and logs magnet_config_failed.
  5. A magnet campaign with no ref becomes a draft.
  6. **Old-sales with no ref, and MAGNET_REPLY=off: messages and schema byte-identical to origin/main, tour video still offered.**
  7. Podcast: no ref lookup.
  8. An L2 magnet lead gets no POINTER block.
  9. A Reply-context link passes the guards.
  10. A second yes to the same magnet is a no-op.
  11. Canary rows go to Dev tests and skip call-prep; a real lead is unchanged.
- Verify: `python3 -m tools.ingest.test_magnet_reply` → `all N magnet reply tests passed`. `python3 -m tools.ingest.reply_agent --selftest | tail -1` → `all reply_agent checks passed`.
- Depends: RA-1, RA-3 and RA-4a contracts (stub until merged); DS-1 (`is_magnet_campaign`, `is_e2e`).

### Wave 2 (13:45-17:15, parallel)

**RA-4b (W6). Chase magnet track, Agent side** (3.5h). Files: `reply_agent.py`, `deploy/reply_handler.py`, `test_magnet_reply.py`.
- `_magnet_step(state, apply)`, called in `_chase_thread` after the opt-out branch. Actions in order:
  1. cancel (`magnet_cancel_reason`): status cancelled, list remove, thread line;
  2. re-open: the delivery draft was superseded, so status goes back to needed;
  3. draft: when `magnet_due` and no other open draft (else `skip: a draft is waiting for Send`), inside RUN_BUDGET_S.
  
  It syncs the list stage. Nothing is written without apply.
- `_magnet_turn(state, *, force=False)`:
  - `build_messages` with sales pack, no video, MAGNET_DELIVERY_INSTRUCTIONS, block plus brief;
  - `complete_json(..., 'magnet_delivery')`;
  - `compose(finish_delivery(...))` plus the availability block when offer_times;
  - gate reason `magnet delivery: put the link in with Edit, or send it from Smartlead with the attachment`;
  - `_deliver` as a draft marked `{magnet_delivery: True, magnet_id}`; status becomes drafted.
- `_handle_action`, after `send_refusal`: a magnet_delivery draft still holding MAGNET_SLOT posts `⚠️ Add the magnet link first: tap Edit and replace [MAGNET LINK], or send it from Smartlead with the attachment.` and returns `{ok: True, action: 'noop', status: 'magnet_link_missing'}`. After a sent delivery: `_magnet_delivered(via='send')` posts `🧲 Magnet delivered by <user>. Follow-ups now count from today.`, removes the list entry and logs `magnet_delivered`.
- `_chase_turn`: magnet threads get the block, with no video.
- `_chase_on_reply`: a new Stopped or Closed status with an open magnet cancels it.
- CLIs:
  - `reply_agent magnet-draft --env dev|prod --lead E [--apply]`
  - `reply_agent magnet-delivered --env dev|prod --lead E --apply` (manual mark when Luka sent from Smartlead)
  - `reply_agent magnet-check --env dev|prod (--lead E… | --campaign CID…)`, read-only, summary `N leads · N resolved (enrollment a / send_vars b) · m missing · u unknown magnet`
  - `reply_agent chase --env dev --apply --as-of D`, dev only (prod refused, exit 2)
- reply_handler kind `chase` honours `as_of` only when `DEV_FIXTURES=='1'`; kind `magnet_draft`.
- Not built: Smartlead-SENT auto-detection, overdue alerts, digest labels.
- Tests:
  - the run drafts on draft_due with the slot;
  - Send is refused while the slot is in;
  - the minimal `view_submission` Edit, then Send, marks delivered, removes the list entry and moves chase_answer_at;
  - a draft superseded by their reply goes back to needed and is redrafted;
  - an opt-out after the yes cancels and removes;
  - a booking after the yes keeps the magnet step;
  - a dry run writes nothing;
  - existing threads' plans are unchanged;
  - `--as-of` is refused for prod.
- Verify: `python3 -m tools.ingest.test_magnet_reply | tail -1` → pass. `set -a && . ./.env && set +a && python3 -m tools.ingest.reply_agent chase --env prod > $EVID/after-chase-prod.txt && diff $EVID/baseline-chase-prod.txt $EVID/after-chase-prod.txt && echo no-change` (same day as the BASE-0 baseline) → `no-change`.

**RA-5 (W7). Docs** (0.5h): `tools/ingest/docs/fast-reply.md` gains `## Lead magnets (2026-10-26)` (flow, state, list, dates, CLIs, MAGNET_REPLY=off rollback, dev testing by invoke).
- Verify: `grep -c '^## Lead magnets' tools/ingest/docs/fast-reply.md` → 1. `git diff origin/main -- context/reply-agent/ | wc -l` → 0.

**SIG-H2 (W3). `tools/research/hiring.py`** (3h, off the critical path).
- CLI: `python3 -m tools.research hiring --cohort F [--cohort F...] --label <L>-hiring --cap-usd X [--today D] [--fixtures DIR] [--apply]`.
- The first line, before any spend: `hiring: N accounts, estimate $x, cap $y (treg PAYG)`.
- Window: `posted_within_days`, `title_has`, `title_not` from the union of Live hiring hooks' criteria (min days, union of has, intersection of not).
- Exit 0 when it ran, including signal off, a failed canary and cap reached. Exit 2 on bad input or an existing facts file. Exit 1 on a crash or an unbalanced ledger.
- Files: `hiring.py`, `__main__.py` subparser, `reasons.py`, `test_hiring.py`, `fixtures/hiring/*` from PROBE-0, `docs/hiring.md`.
- Tests:
  - exact-name match; 'Atrium Health' never matches Atrium Management;
  - generic variants dropped;
  - other-company LinkedIn rows dropped;
  - title rules;
  - a 35-day-old post gives none plus `stale_only`;
  - Indeed empty gives 2 calls then `indeed_unknown`;
  - a failed canary prints the `!!!` line first;
  - the cap stops later accounts;
  - signal off;
  - the facts file loads via `tools.research.facts.load_facts`;
  - an existing file exits 2;
  - a 402 gives `treg_refused` plus the alarm.
- Verify: `python3 -m tools.research.test_hiring` → `all N hiring tests passed`. `python3 -m tools.research hiring --cohort tools/research/fixtures/hiring/cohort.txt --label fx-verify --fixtures tools/research/fixtures/hiring --today 2026-10-26 --apply` → the estimate line, `hiring: N checked -> hiring H, none M …; canary indeed ok, linkedin ok`, `spend $0.0000`, exit 0.
- H2 stays Idea until one real batch has run it (go-live gate).

**ORC-CC (W2). Claude Code workflow v5 + batch_log + email1_tables** (2.5h).
- Files: `context/process/workflows/batch/batch-to-review-v5.js`, `test_batch_hooks.py`, `batch_log.py`, `test_batch_log.py`, `email1_tables.py` (new), `test_email1_tables.py` (new).
- v5 (origin lines):
  - `S_PREP` (:54) required: `['email1_run_id','email1_prompts','hooks_run_id','identify_prompts','notes']`.
  - Prep step 2 (:146): `${ENV} && python3 -m tools.research email1 prepare --plan ${FINAL.plan} ${factsArgs} --label ${B}-email1`, where factsArgs = `--facts` for each listing facts file plus `args.hiring_facts` when set. With no facts it runs with none. `0 prompts written` means an empty list, not a failure.
  - Remove `OPENER_RULES` (:152) and `openers()` (:154-160).
  - `email1()` = agent `email1-write` (write each response, then `email1 ingest …/responses/email1-*.json --run RUN`, then `email1 verify-prepare --run RUN`, return judge_prompts ABSOLUTE, then LOGSYNC), then, if any, a separate fresh agent `email1-verify` (write each verify1 response, then `email1 verify-ingest …/responses/verify1-*.json --run RUN`, ok = exit 0 plus balanced, then LOGSYNC). No model param, so the session default runs (launch v5 from an Opus session).
  - `const [e1, hk] = await parallel([email1, hooks])` (:180).
  - Review step 1 becomes `No opener stamp.`. Step 3 render appends `--vars tools/research/runs/${prep.email1_run_id}-email1-verified.json` when that file exists.
  - Report 5c: the plan table from `${FINAL.plan}` allocation.groups in tab order (replaces the hardcoded list).
  - New 5g: paste `python3 context/process/workflows/batch/email1_tables.py --batch ${B}` verbatim, placed before the two required tables so they still end the report.
  - 5f includes e1 notes.
- `email1_tables.py`:
  - `load_rows(root, B)` reads the newest `*-<B>-email1/state.json`;
  - `pair_table` (Hook | Magnet | L4 | L3 | L2 | L1 | Total over verified people, plus `Held before review: n (reasons)` and `Config: outreach copy oc-…`, with `!!!` when versions differ);
  - `person_table`;
  - `rule_hits`: magnet line not verbatim in email_1, subject ≠ the hook subject filled, plus `email1.check_email1` findings; no copied regexes;
  - CLI exit 1 with `no email1 run for <B>`.
- batch_log: hooks progress counts `*-<B>-email1` state (done = verified or stopped). Finding people counts accounts absent from find.txt as done.
- Tests: the v5 harness labels contain prep-writes, email1-write, email1-verify and no `openers`; the fin prompt has `--vars`; empty email1_prompts gives no email1 agent; tables counts; batch_log progress.
- Verify: `PYTHONPATH=. python3 context/process/workflows/batch/test_batch_hooks.py && PYTHONPATH=. python3 context/process/workflows/batch/test_email1_tables.py && PYTHONPATH=. python3 context/process/workflows/batch/test_batch_log.py && grep -c 'openers prepare' context/process/workflows/batch/batch-to-review-v5.js` → three pass lines, then `0`.

**ORC-CUR (W1). Cursor round: batch.py, round.py, round_report, agents** (4h).
- Files: `context/process/workflows/batch-cursor/{batch.py, round.py, round_report.py, cursor_cost.py, AGENT-round.md, AGENT.md, README.md, prompt-for-grok-round.md, test_batch.py, test_round.py, test_round_report.py, test_cursor_cost.py, test_agents_docs.py}`, `.cursor/agents/{batch-email1-writer.md, batch-email1-verifier.md, batch-openers.md}`.
- batch.py (origin):
  - `prep_writes` (:708) replaces the openers block. It always runs `email1 prepare --plan f['plan'] [--facts allf] [--facts <newest *-{L}-hiring-facts.json>] --label {B}-email1` through `sh_prepare`, setting `w['email1']={run_id, prompts, verify:[], ingested:False, verified:False, skipped:None}`. It is idempotent on restart. tasks = `email1` (if prompts) plus `identify` (if prompts). `next = 'hooks-write' if identify or email1 else 'finish'`.
  - `stage_hooks_write` (:875) = `_hooks_write(s)` (the old body, returning tasks, never setting next; [] when no identify prompts) + `_email1_to_verify(s)`. The latter runs `email1 ingest responses/email1-*.json`, then `verify-prepare`, giving a task `verify1`. With no responses: StageError, unless all are given up, in which case it writes the note `email1: every prompt given up, no sales email 1 this batch (podcast, advice, content and LinkedIn still go)`. Then `next = 'hooks-judge' if tasks else 'finish'`.
  - `stage_hooks_judge` (:899) = `_hooks_judge(s)` + `_email1_verified(s)` (`verify-ingest responses/verify1-*.json`, or the give-up note). `next='finish'`.
  - `stage_finish` (:917) deletes the openers block (:930-938), and the review render appends `--vars tools/research/runs/{rid}-email1-verified.json` when the file exists. `summary['email1']`.
  - `round_outputs_missing` (:744) requires finder reports only when find.txt has a line for B.
  - `cmd_check` (:1474) runs `outreach_copy check --json` and prints its first line, failing closed (bad 'outreach copy'). When any `live_hooks` entry has signal hiring and TREG_TOKEN is unset: `treg: TREG_TOKEN MISSING (H2 is Live)` and bad; else `treg: not needed (H2 not Live)`. REQUIRED_ENV is unchanged. SheetReader gets an optional `sheet_id`.
- round.py:
  - `SUBAGENTS` = listings, identify, `email1: batch-email1-writer`, `verify1: batch-email1-verifier`, write, judge (openers removed).
  - `PRIORITY = ('listings','identify','email1','write','verify1','judge')`. SPLITTABLE is unchanged.
  - `step_check` calls `git_pull()` first.
  - `step_pick` passes `--today`.
  - New `step_hiring` after `bank` in `PREP_STEPS`: it skips when no Live hiring hook (from the check's json) or when the facts file already exists. Otherwise it runs `hiring --cohort … --label {L}-hiring --cap-usd {0.05×batches} --apply`; a `VENDOR FAILED` line becomes a red flag, never a failure.
  - `cmd_prepare_bg` commits after the `hiring` step.
- cursor_cost: phases email1 and verify1, weights marked ESTIMATE.
- round_report: hook x magnet round table placed before `### Listing groups (round)`; per-batch person table; email1 and verify1 holds feed the holds and hard-rule blocks; check 7 `Email 1 rules` via `email1_tables.rule_hits`; Config line; H2 round row; `LISTING_GROUPS` label 3 becomes `3 · No listing of their own`.
- Agents: the writer and verifier files point only at the prompt files (§2.8 rules live there) with `model: grok-4.7[fast=false]`. The batch-openers description starts `RETIRED 2026-10-26: never launch.`.
- AGENT-round.md rule 6 lists the six subagents. NEXT stop lines for `outreach copy: STALE|ERROR` and `treg: TREG_TOKEN MISSING`, both handled with `round.py retry prepare` after Luka acts. 'checks 1-6' becomes 1-7.
- prompt-for-grok-round.md: rounds on demand with Luka's exact launch line; the stale-copy sentence; the table in the approval package; Luka may edit; late approval is fine.
- Tests:
  - test_batch: email1 with hooks gives task kinds {email1, identify}, then {write, verify1}, then {judge}, and finish order judge, then stamp, then render --vars;
  - email1 only; identify only (old path unchanged); email1 given up; verify given up;
  - check stale; TREG conditional;
  - round_outputs_missing when every firm is a re-pick;
  - test_round: hiring after bank, once; the new JOB subagent names; never split; the check pulls first; step_pick `--today`;
  - test_round_report: the table sits before the listing groups; verify1 holds; check 7;
  - test_agents_docs: drift guard between SUBAGENTS, agent files and AGENT-round.md, plus the model pin.
- Verify: `for t in test_batch test_round test_round_report test_cursor_cost test_agents_docs; do python3 context/process/workflows/batch-cursor/$t.py | tail -1; done && grep -c "'openers', 'prepare'" context/process/workflows/batch-cursor/batch.py` → five pass lines, then `0`.

**TEST-1 (W5). Offline chain test** (2.5h). File: `tools/ingest/test_sales_chain.py`, plus `tools/ingest/fixtures/e2e/{chain-people.json, responses/*}`. Config via builder plus dumps. Chain:
1. The YAML validates and every launched level has an always-fit pair.
2. `email1 prepare` on a synthetic final plan (8 picks, 4 firms, L1-L4, one person with tried magnet 24) gives an even split and never 24 for that person.
3. Canned writer responses (good, the verifier fixes, magnet altered, "ai", em dash), then ingest, verify-prepare, verify-ingest: the bad ones stop with WV codes.
4. `review.render(..., email_vars=...)` on FakeAttio gives the §2.10 send_vars and the §2.9 review_email.
5. A Luka edit, then approved.
6. Dispatch dry run on fakes: the payload custom_variables are exactly 4 keys equal to the edited text; no `_` key; the enrollment carries the ids.
7. `magnet_context.ref_from_records` on those records, then the block contains magnet 24's reply_context and H1's reply_notes.
8. `require_fresh` with a changed cell gives stale.
9. A podcast pick in the same routing is byte-identical.

- Verify: `python3 -m tools.ingest.test_sales_chain` → `sales chain: 9 checks passed`. It stays red until all wave-1 work is merged; this is the integration goal.

**DOCS (W5). Operator docs, one pass at the end** (1.25h).
- batch-runbook.md:
  - the Rules bullet replaced: any past firm can be picked again, never one in an unsent round, never searched again, and the 90-day rule protects each person;
  - approval notes: Luka may edit, his text goes as written, approved emails dispatch even days later, rounds run on demand;
  - step 0: `python3 -m tools.ingest.outreach_copy check` → FRESH;
  - round row 3b: hiring only when H2 is Live;
  - workflow arg `hiring_facts`;
  - output check 7;
  - the gate checklist line: every sales email pick routes to one of the 4 magnet campaigns, and the old 5 get 0.
- box-batch-prompt.md: the same.
- AGENTS.md: one rule line (sales email 1 copy comes only from the YAML plus the contract doc).
- `tools/ingest/CLAUDE.md`, `tools/planner/CLAUDE.md`, `tools/research/CLAUDE.md`: module rows and gotchas collected from each worker's `evidence/<W>/claude-md-lines.md`.
- Verify: `grep -c 'Never re-pick or re-search' context/process/batch-runbook.md` → 0. `for t in 'outreach_copy check' 'email1' 'Email 1 rules'; do grep -c "$t" context/process/batch-runbook.md; done` → each ≥1.

### Wave 3: integration and live setup (17:15-18:15, coordinator plus W4)

**INT-1 (W4 offline, then coordinator live).**
1. Merge order into `sales-magnet`: W1 CFG → W4 (sales_send, DS-6, RV-1, DS-5) → W5 (DS-2, 3, 4, 7, 8) → W2 (PLN-1, 2, 3) → W3 (WV-1, 2) → W7 (RA-1, 3, 4a, 6) → W6 (RA-2) → wave 2 (ORC-CC, ORC-CUR, RA-4b, RA-5, SIG-H2, TEST-1, DOCS).
2. Run `python3 -m tools.test_all --fast` after each merge, and `python3 -m tools.ingest.test_sales_chain` at the end.
3. Gate PASS, then merge `sales-magnet` to main. This is safe while on HOLD: every new path is per-lead-campaign-only or behind the freshness gate, and no Lambda changes until a deploy.
4. Coordinator live steps, one at a time, in the live worktree `../gtm-hub-live` (always `git pull --ff-only` origin/main first), each with Luka's go where §7 says so:
   1. `python3 -m tools.ingest.schema apply` (dry, read it), then `--apply`, then a re-run showing `no_changes`;
   2. Luka runs `python3 -m tools.ingest.outreach_copy export --apply`, then `check --s3` → FRESH, s3 match;
   3. `python3 -m tools.ingest.sales_campaigns rows --apply`;
   4. `campaign_reconcile --provider smartlead --copy-doc context/strategy/campaign-copy-2026-10.md --only <4 names> --label sales-magnet-dry`, then the same with `--apply --label sales-magnet-create`, then `--routing-only --label sales-magnet-verify`, which must exit 0. Run it in the background, because it can exceed 60 s;
   5. `sales_campaigns inspect --env prod --legacy` diffed against the before snapshot: the legacy lines are identical;
   6. `deploy-clean.sh <sha> dev`;
   7. `sales_campaigns campaigns --env dev --apply`.

- Verify (offline gate): `python3 -m tools.test_all && python3 -m tools.ingest.test_sales_chain` → `ALL GREEN …` and `sales chain: 9 checks passed`.

---

## 5. Dependency DAG, waves, critical path

### 5.1 Waves

| Wave | Window (UTC) | Parallel items (disjoint files) |
|---|---|---|
| 0 | 08:00-09:45 | BASE-0 → PROBE-0, DEC-0, COPY-0 drafting, CFG-1 (coordinator) |
| 1 | 09:45-13:45 | W1 CFG-2 → CFG-3 → CFG-4 · W2 PLN-1 → PLN-2 → PLN-3 · W3 WV-1 → WV-2 · W4 DS-1 → DS-6 → RV-1 → DS-5 · W5 DS-2, DS-3, DS-4 → DS-7 → DS-8, TEST-0 · W6 RA-2 · W7 RA-1 → RA-3 → RA-4a → RA-6 |
| 2 | 13:45-17:15 | W1 ORC-CUR · W2 ORC-CC · W3 SIG-H2 · W5 TEST-1 → DOCS · W6 RA-4b · W7 RA-5 · W4 starts merging wave 1 |
| 3 | 17:15-18:15 | INT-1, then live setup (§4 INT-1 step 4) |
| Stage 1 | 18:15-19:45 | E2E-1 |
| Stage 2 | 19:45-21:45 | E2E-2 (dispatch tonight; first sends Tue 14:00 UTC) |
| Stage 3 | Tue | E2E-3, then GOLIVE |

### 5.2 Critical path
BASE-0 (0.75h) → RA-2 (4h) → RA-4b (3.5h) → INT-1 (1h) → E2E-1 (1.5h) → Luka approval plus E2E-2 (2h). That is about 12.75h of wall time.

If RA-4b slips, E2E-1 proves drop 1 (the reply turn) first, and the chase track is proven in dev with `--as-of` before Wed. The first possible day-3 draft for a real yes is Thu 10-29.

**Total build:** about 58 agent-hours (W0 3.5, W1 9.75, W2 8, W3 7.5, W4 7.5, W5 9.25, W6 7.5, W7 6), plus stages of about 7h and Luka's reviews.

### 5.3 File ownership (no worker edits a file it doesn't own; changes go to the owner as a spec)

| Owner | Files |
|---|---|
| W1 | `tools/ingest/outreach_copy*.py`, their tests and fixtures, the contract doc, `tools/ingest/docs/outreach-copy.md`; wave 2: everything under `context/process/workflows/batch-cursor/` and `.cursor/agents/` |
| W2 | `tools/planner/*`, `context/process/workflows/batch/pick.py`, `test_pick.py`; wave 2: `batch-to-review-v5.js`, `test_batch_hooks.py`, `batch_log.py`, `test_batch_log.py`, `email1_tables.py`, `test_email1_tables.py` |
| W3 | `tools/research/email1*.py`, `hiring.py`, `__main__.py`, `reasons.py`, research tests and fixtures, `tools/research/docs/hiring.md` |
| W4 | `tools/ingest/sales_send.py`, `dispatch.py`, `preflight.py`, `review.py`, `reasons.py`, `test_sales_send.py`, `test_sales_dispatch.py`, `test_review.py`, `test_person_vars.py`, `test_ingest.py`, `test_preflight.py` |
| W5 | `tools/ingest/schema.py`, `smartlead.py`, `referrals.py`, `copy_doc.py`, `campaign_reconcile.py`, `sales_campaigns.py`, the copy doc, `tools/test_all.py`, `tools/ingest/test_sales_chain.py`, e2e fixtures, wave-2 DOCS (runbook, box prompt, AGENTS.md, the 3 tool CLAUDE.md files) |
| W6 | `tools/ingest/reply_agent.py`, `deploy/reply_handler.py`, `dev_fixtures.py`, `fixtures/dev_reply_leads.json`, `test_magnet_reply.py` |
| W7 | `tools/ingest/magnet_context.py`, `magnet_list.py`, `bookings.py`, `chase.py`, `lead_lists.py`, `deploy/deploy.sh`, `deploy/deploy-dev.sh`, `deploy/deploy-clean.sh`, `docs/fast-reply.md` |
| W0 | sheets, Attio, S3, Smartlead, Lambda, git main, decisions.md, status.md, HOLD banners, archived-batches.json |

### 5.4 Loop operating model
- The coordinator runs each wave as one Workflow script. Load the `workflow-authoring` skill before writing one.
- Each worker agent gets:
  - its W-id;
  - its worktree path (`../gtm-hub-W<n>`, branch `sm/W<n>`);
  - its owned files (§5.3);
  - its deliverable ids;
  - the instruction "build against CONTEXT.md §2 contracts; stub other workers' modules by contract; run each deliverable's verify command and paste the output into `loops/sales-hook-magnet/evidence/<ID>.txt`; commit only owned paths; never --apply, never touch live systems, never `git add -A`".
- Model choice: W4 and W6 (send-path risk) on Opus; the others may be Sonnet. Writer and verifier subagents inside batches run on the session default (launch v5 from Opus).
- A deliverable is done only when its verify command output is in the evidence folder. Missing evidence counts as not done.

---

## 6. Test plan

### 6.1 Unit and suite commands (module mains; `python3 -m pytest` is not installed for python3 3.14)

| Area | Command | Pass line |
|---|---|---|
| everything | `python3 -m tools.test_all` (`--fast` skips vitest and finder) | `ALL GREEN: … 0 failed` |
| config | `python3 -m tools.ingest.test_outreach_copy`; `python3 -m tools.ingest.test_outreach_copy_cli` | `all outreach_copy tests passed`; `all outreach_copy_cli tests passed` |
| pairs/planner | `python3 -m tools.planner.test_pairs`; `python3 -m tools.planner.test_planner` | `exit=0`; the OK line |
| pick | `PYTHONPATH=. python3 context/process/workflows/batch/test_pick.py` | `all pick tests passed` |
| writer/verifier | `python3 -m tools.research.test_email1`; `python3 -m tools.research.test_email1_verify` | pass lines |
| hiring | `python3 -m tools.research.test_hiring` | `all N hiring tests passed` |
| send path | `python3 -m tools.ingest.test_sales_send`; `…test_sales_dispatch`; `…test_review`; `…test_person_vars`; `…test_preflight`; `…test_ingest`; `…test_dispatch_cap`; `…test_dispatch_scope`; `…test_enroll_unconfirmed` | pass lines |
| smartlead | `python3 -m tools.ingest.test_smartlead`; `…referrals --selftest`; `…campaign_reconcile --selftest`; `…sales_campaigns --selftest`; `…copy_doc --validate context/strategy/campaign-copy-2026-10.md`; `…test_schema` | pass lines |
| reply | `python3 -m tools.ingest.test_magnet_reply`; `…reply_agent --selftest`; `…magnet_context --selftest`; `…magnet_list --selftest`; `…bookings --selftest`; `…chase --selftest`; `…lead_lists --selftest`; `…events --selftest`; `…dev_relay --selftest` | pass lines |
| orchestration | `PYTHONPATH=. python3 context/process/workflows/batch/test_batch_hooks.py`; `…test_email1_tables.py`; `…test_batch_log.py`; batch-cursor `test_batch.py`, `test_round.py`, `test_round_report.py`, `test_cursor_cost.py`, `test_agents_docs.py` (scripts) | pass lines |
| chain | `python3 -m tools.ingest.test_sales_chain` | `sales chain: 9 checks passed` |
| regressions | `cd tools/linkedin && npx vitest run` | 0 failed |

### 6.2 Stage 1: dev, Claude Code (real batch; outreach only to our own inboxes)

**Preconditions:**
- the INT-1 offline gate PASS on main at sha C;
- `outreach_copy check --s3` FRESH;
- the 4 prod campaigns exist as Drafts with ids on the tab;
- dev Lambdas deployed from C (`GTM_COMMIT=C`);
- the dev campaigns exist;
- `batch_log.py sync` (dry) shows no open round, and cursor-oct23a has been handled per DEC-0;
- Luka's line `Luka launches round loop-oct26t`.

Steps (live worktree, `set -a && . ./.env && set +a`):
1. **Rows Live:** `python3 -m tools.ingest.sales_campaigns status --to Live --archive-legacy --apply` (Luka's go). Rollback: `--to Planning`.
2. **Smoke** (about 20 min, no batch spend):
   - `python3 -m tools.ingest.sales_campaigns render-test --fixture tools/ingest/fixtures/sales_render.json --to lukaeric+e2e-d1-smoke@naironapp.com --campaign render-check --apply` → `4 custom fields landed: subject_1, email_1, email_2, email_3`;
   - read the inbox through InboxKit `list_email_threads` / `get_email_thread`: one email whose 3 sections equal the fixture text, with no `<p>`, `{{` or em dash.
3. **Batch**, following batch-runbook Before-the-round and steps 1-3: check; sweep; `pick.py --label loop-oct26t --batches b1 --today 2026-10-26 --apply`, which prints `outreach copy: FRESH oc-…` and `re-pick: …`; `find.sh`; `bank.py --apply`; hiring only if H2 is Live.
4. **Workflow:** `batch-to-review-v5.js` with the usual args (plus `hiring_facts` if any), from an Opus session. It ends at the Attio review render, which writes drafts only (hook_status=draft, so it cannot send).
5. **Checks:**
   - `PYTHONPATH=. python3 context/process/workflows/batch/email1_tables.py --batch loop-oct26t-b1` → a pair table with ≥1 row per Live pair present, and the person table;
   - report check 7 = 0 hits;
   - the review report's `rendered` equals the verified count.
6. **Dev sends:** for one person per (level, Live pair) present, `python3 -m tools.ingest.sales_campaigns render-test --person <RID> --campaign magnet --to lukaeric+e2e-d1-<lvl>-<pair>@naironapp.com --allow-draft --apply`. Then the InboxKit read: 3 steps in one thread (or step 1 today plus 2-3 per the PROBE-0 fallback), with text equal to the review render's send_vars text.
7. **Replies** (InboxKit `send_email` action reply, from the base seed inbox):
   - `Yes please` on each Live magnet persona;
   - `How much does this cost?` ×1;
   - `Who are you?` on an H3 or H4 persona;
   - `That's not our listing.` on an H1 persona.
   
   Then `python3 -m tools.ingest.dev_relay --once --lookback-minutes 20 --campaigns <dev magnet id>`.
8. **Reply evidence:**
   - `aws s3 cp "s3://<bucket>/dev/reply-threads/<urlquoted e2e email>.json" - | python3 -c "import json,sys;s=json.load(sys.stdin);m=s['magnet'];print(m['id'],m['status'],m['draft_due'],m['deliver_by'],s['magnet_ref']['source'],s.get('auto_sends'))"` → `<id> needed <date> <date> fixture 1` for a yes;
   - `aws logs filter-log-events --log-group-name /aws/lambda/gtm-reply-agent-dev --start-time <ms> --filter-pattern '"magnet_yes"' --query 'events[].message'` → one line per yes;
   - Slack DM D0C49NXN9UL: the 🧲 line, and `Scheduled · goes out ~<t> (3 min after their reply)`; the inbox gets the on-it reply 180-330 s after the reply, with a call offer;
   - the questions become drafts; not-my-listing becomes a draft with no magnet registered.
9. **Chase track:**
   - `python3 -m tools.ingest.reply_agent chase --env dev --apply --as-of <draft_due>` → `magnet: drafted <draft_id>`;
   - `aws lambda invoke --function-name gtm-reply-agent-dev --cli-binary-format raw-in-base64-out --payload '{"kind":"slack_action","payload":{"action":"send","draft_id":"<id>","user_name":"dev-e2e"}}' /dev/stdout` → `"status": "magnet_link_missing"`;
   - the view_submission invoke with the slot replaced by `https://naironai.com/demo` → `edited`;
   - send again → `sent`, and the test inbox gets it in thread;
   - the thread state shows `delivered send True` (chase_answer_at == delivered_at);
   - `reply_agent chase --env dev --as-of <delivery+2 workdays>` → `touch 1 due …`.

**Pass evidence:** `loops/sales-hook-magnet/evidence/E2E-1/` holds the tables, inbox reads, thread JSON, log lines, Slack permalinks and the chase outputs. Any FAIL: fix, then re-run from the Write phase (`resume_from 'contact'`) under the same batch label.

### 6.3 Stage 2: prod, Claude Code (the same batch goes live)
1. **Luka's go, then the prod deploy:**
   - `./tools/ingest/deploy/deploy-clean.sh <sha> prod`: NOT SHIPPING is empty for tools/ingest; both Lambdas show LastModified today, MAGNET_REPLY on, GTM_COMMIT=<sha>.
   - `aws lambda get-function-configuration --function-name gtm-reply-agent --query '{mod:LastModified,magnet:Environment.Variables.MAGNET_REPLY,call_prep:Environment.Variables.CALL_PREP,prefix:Environment.Variables.REPLY_STATE_PREFIX}'` → today, on, on, prod/.
   - `aws lambda invoke --function-name gtm-reply-agent --cli-binary-format raw-in-base64-out --payload '{"kind":"outreach_copy"}' /dev/stdout` → `"ok": true`, version == `outreach_copy show --version-only`.
   - `python3 -m tools.ingest.reply_agent health --env prod` → no new `*_failed` kinds.
   - The same-day chase dry diff against the BASE-0 baseline is empty.
2. `python3 -m tools.ingest.magnet_list schema --apply`, then `schema` → `{'list': 'present', 'created': [] …}`.
3. **Approval:** Luka approves every email 1 in the Attio "To approve" view and edits at least one. Then `python3 context/process/workflows/batch/approve_drafts.py <PD> loop-oct26t-b1 --apply` (read-back printed).
4. **Gate:** `DRY_ONLY=1 context/process/workflows/batch/dispatch.sh <PD> loop-oct26t-b1` → `PER-LEAD n would push · held review 0 · invalid 0 · magnet repeat 0`, every sales pick routed to one of the 4 magnet campaigns, the old 5 get 0, and the 4 Drafts are named as needing activation.
5. **Dispatch** (main session): `context/process/workflows/batch/dispatch.sh <PD> loop-oct26t-b1`, then `python3 context/process/workflows/batch/writeback.py <T> --apply`, then `PYTHONPATH=. python3 context/process/workflows/batch/batch_log.py verify --day <T>` → `0 mismatch(es)`.
6. **Proof:** `python3 -m tools.ingest.sales_campaigns readback --batch loop-oct26t-b1 --env prod` → every lead `keys 4 · subject equal · email_1 equal · email_2 equal · email_3 equal · _keys none`, including Luka's edited one.
7. **Luka activates** the 4 campaigns in the Smartlead UI. In the next window, step-1 SENT > 0 per campaign used, read from Smartlead message-history.
8. **Reply readiness:** `python3 -m tools.ingest.reply_agent magnet-check --env prod --campaign <4 ids>` → `N leads · N resolved (enrollment N / send_vars 0) · 0 missing · 0 unknown magnet`.
9. **Reply leg:** CANARY-1, only if Luka said yes. Otherwise watch the first real reply.

**CANARY-1 (optional, gated on Luka):**
- Create the company `Nairon E2E Canary` (domain `e2e-canary.naironai.com`), create-only.
- Per Live magnet, one canary person at `<getnairon local>+e2e-s2-<lvl>-m<id>@getnairon.com`, plus one at `luka+e2e-s2-…@naironworks.com`. Each gets the donor's send_vars, review_email and `hook_status=approved`.
- A 1-person routing file each, then `python3 -m tools.ingest.dispatch execute <canary-routing.json> --label e2e-s2-canary --apply`, so the enrollment ids are written by the real path. Then `writeback.py --adjust Email:sales=-<N> --note 'e2e canaries' --apply`.
- Reply yes from each. Pass:
  - #alerts thread with the 🧲 line, auto-send 180-330 s;
  - `python3 -m tools.ingest.magnet_list show` lists them;
  - a dry `reply_agent chase --env prod` (local `--as-of` refused in prod) is run on the draft date;
  - cleanup removes the list entries and closes the canary chases (keep one to see its real day-3 draft on Thu).

### 6.4 Stage 3: prod, Grok Bot (Cursor)
1. Luka's line `Luka launches round cursor-oct27a`. Grok launches ONE Cursor agent per `prompt-for-grok-round.md` with TREG secrets only if H2 is Live.
2. `round.py next` reaches WAITING FOR APPROVAL. The reply includes the hook x magnet round table and checks 1-7.
3. The coordinator reads `email1_tables.py --batch cursor-oct27a-b<k>` for each batch and posts any rule hits.
4. Luka's approval goes through Grok as the strict line. The agent runs `round.py dispatch --approval … --apply` and writeback.
5. Pass:
   - `sales_campaigns readback --batch cursor-oct27a-b<k> --env prod` all equal for every batch;
   - `reply_agent magnet-check --env prod --campaign <4 ids>` → 0 missing;
   - `batch_log.py verify --day <T>` → 0 mismatches;
   - the round report shows `System: Cursor round v3` and the Config line.

**GOLIVE:** after Luka's final approval:
- delete the HOLD banner from the 8 files;
- status.md top line `Sales relaunched <date>: hook x magnet email 1`;
- a decisions.md entry quoting him;
- commit only those files and push;
- tell Grok rounds are back, on demand.

---

## 7. Safety rails, one-way doors, rollback

**Rails every worker follows:**
- Dry run by default. `--apply` only by the coordinator, after reading the dry output.
- No live writes from workers: Attio, Smartlead, sheets, S3, Lambda, Slack and git main are all coordinator-only.
- Prod commands only from `../gtm-hub-live`, fast-forwarded to origin/main. Export, pick and dispatch refuse when HEAD is behind origin/main or the target paths are dirty.
- `campaign_reconcile --apply` only with `--only`. Never `instantly_setup --provider smartlead --apply`. No `sort_tab` during the build window.
- Deploys only through `deploy-clean.sh`. Never deploy from a batch session or from the shared checkout. Keep the downloaded prior zip. The import smoke must pass before upload.
- Never `git add -A`. Never print `.env`, Lambda env values or Unipile links.
- One owner per hot file (§5.3).
- Dev addresses must match `E2E_ADDRESS_RE`, checked on the final payload right before add_lead. Dev and prod test addresses never overlap with real Attio people.
- Regression pins: old-sales replies (no ref) byte-identical to origin/main; podcast, content and LinkedIn payloads byte-identical; `context/reply-agent/` unchanged.

**One-way doors (each needs Luka's line in chat naming the step, recorded in `evidence/approvals.md` before running):**
1. Committing the 10-24 WIP to origin/main.
2. Any prod `deploy-clean.sh … prod`.
3. Attio schema creates: the 3 enrollment fields; the Magnet needed list and its attributes; the canary company and people.
4. Creating the 4 prod Smartlead campaigns. Activating them is Luka in the UI. Any add_lead into a prod campaign (dispatch, canary).
5. Planner sheet writes: append the 4 rows, flip Live, archive the 5 legacy rows.
6. Outreach Copy sheet writes: the Signal and Link columns, copy cells, Live flips. Then the first `export --apply` (S3 prod plus a push to main).
7. `review render --apply` into his view, `approve_drafts --apply`, any non-DRY_ONLY `dispatch.sh`.
8. Paid spend: `pick --apply` pre-check, `find.sh`, `bank --apply`, `hiring --apply`, any InboxKit paid placement test.
9. Archiving cursor-oct23a and rejecting its drafts.
10. Prod Attio list-entry deletes and canary cleanup.
11. Lifting the HOLD, and running two rounds on one day.

**Kill switches and rollback:**
- Reply: `MAGNET_REPLY=off ./tools/ingest/deploy/deploy-clean.sh <sha> prod` (old behaviour, threads kept). Hard rollback: `aws lambda update-function-code --zip-file fileb://<downloaded zip>` for each Lambda.
- Sales sends: pause the 4 campaigns in Smartlead, and `sales_campaigns status --to Planning --apply`.
- Batches: the HOLD banner.
- Config: re-export (the old YAML version stays in git).

---

## 8. Known traps from the code

- **Stale checkout.** Local main is 689 behind origin/main and lacks the 11-250 size rule and the dispatch silent-failure alarms. pick.py run from there would pick out-of-ICP firms.
- **Prod runs uncommitted code** (call_prep, phone_find, the TREG env, events.py +315). A clean deploy without BASE-0 removes it. A tree with the reply_agent hunks but no `call_prep.py` crashes every sales yes at the lazy import.
- **deploy.sh replaces each Lambda's whole env and ships both Lambdas from one zip.** Every merged tools/ingest change reaches gtm-ingest at once.
- **The zip root package is `ingest`, not `tools.ingest`.** New modules use relative imports only, and never import tools.planner or tools.research at top level.
- **PyYAML is missing** on the laptop, the Lambda and the Cursor VM. Only `outreach_copy.loads` reads the YAML.
- **`flatten_record` caps Attio values at 1500 chars.** Read send_vars from the raw record in the reply agent.
- **use_case_token re-touch.** It reads the last name token (`li/` names: the second token). It must return None for `magnet`, or the walk and dispatch treat every magnet as one offer. `is_magnet_campaign` must not be built on use_case_token.
- **review.render branch order.** The new per-lead branch must come before `researched = uses_pick_vars(...)`, or per-lead picks stop `review:not_personalized`.
- **review_email edge cases.** `review._norm` handles Attio's `\r\n`. A Luka-deleted Subject line holds the email as `push:per_lead_invalid` (a structural check, not a content check).
- **Duplicate leads.** Smartlead `lead_body` sets `ignore_duplicate_leads_in_other_campaign: False`, so a person already in any campaign is refused. Use fresh `+tags` per dev run.
- **Same-level re-touch** after 90 days hits `push:already_enrolled` (one lead per campaign). Earliest about late January 2027; the fix is then a cycle-suffixed campaign.
- **campaign_reconcile treats Planning rows as build targets.** Hence `--only`. `sort_tab` renumbers rows.
- **Smartlead delay semantics.** `delay` is the wait AFTER a step. [3,5,0] means day 0/3/8. Seed-test every new sequence (both Sep 2026 campaigns double-sent).
- **batch-cursor tests must run as scripts.** Under pytest, PLAN_LOCK_PATH and DISPATCH_LOCK_PATH KeyError.
- **batch.py `prompt_paths()` treats every printed `.md` as a prompt.** prepare and verify-prepare print only prompt paths. 0 prompts means exit 1 plus `0 prompts written`, the shape `sh_prepare` accepts.
- **Cursor early exits.** prep_writes with no identify prompts, and the given-up paths, jump to finish. Every email1 branch needs its own test so the verifier is never skipped.
- **Cursor subagents** must pin `model: grok-4.7[fast=false]`. `model: inherit` is wrong.
- **Dev Slack buttons are dead** (interactivity points at prod). Dev Send and Edit go through `aws lambda invoke` with minimal `slack_action` payloads.
- **Chase cron runs weekdays only.** Outlook senders surface replies late, so use the Google sender for dev.
- **getnairon.com** was pulled from prod sending for spam. It is fine for our own inboxes; dev placement may be spam and is reported, never failed.
- **Shell commands.** `timeout` is not on macOS. In zsh, `"$VAR:tools/..."` is parsed as a `:t` modifier, so write `"${VAR}:tools/..."` or `"origin/main:path"`.
- **The never-truncating-append idiom.** `open(p,'w').write(open(p).read()+row)` wipes the file.
- **Campaign mailboxes are shared.** The 4 new campaigns share the 138 senders with the live podcast, advice and content campaigns. Watch daily caps for 2 send days after activation; the start stagger is 10:00-10:15.
- **Instantly PATCH pauses campaigns.** Irrelevant here (Smartlead), but never touch Instantly.

---

## 9. Open questions for Luka (DEC-0, one message; defaults apply until answered)

1. **Commit the 10-24 call-prep/phone-find work** (live in prod since 10-24 16:23 UTC, in no commit) as its own commit, so deploys keep it? Default: **yes**.
2. **The sheet edits:**
   - append a `Signal` column to Hooks (none/listing/hiring);
   - append a `Link` column to Follow-up assets;
   - add rules 15-17 to How it works;
   - Claude drafts the test-pair copy cells and fixes magnet 24's shifted row.

   Default: **yes**, nothing inserted between existing columns.
3. **L2/L1 always-fit pair.** The current L2/L1 magnets need a listing name, so the preflight would refuse L2/L1 sales. Options:
   - (A) Claude drafts one no-listing magnet for L2/L1 with H3 or H4;
   - (B) keep the L2/L1 magnet rows on Planning at launch.

   Default: **A**, and B if you don't approve the copy.
4. **Email 1 frame** `Hi {{first_name}},` / blank line / `<hook line> <magnet line>` / blank line / `Best,` / `Luka`? Default: **yes**.
5. **cursor-oct23a** (123 old-format drafts since 10-24): retire it (archive and reject its sales drafts) before the first test? Default: **retire**.
6. **Test rounds.** Stage 1/2 = 1 Claude Code batch tonight, stage 3 = 1 Cursor round Tuesday. Which plan_today date and size? Default: 1 batch of 25, and a 1-4 batch Grok round.
7. **Prod canaries** (permanent test people in Attio under "Nairon E2E Canary", our inboxes, real #alerts threads, cleaned off the lists after)? Default: **no**. The prod reply proof is then the dev stage plus magnet-check plus the first real reply.
8. **TREG secrets on Cursor.** Only needed when H2 goes Live. Add `TREG_TOKEN` and `TREG_ORG` to Cursor Secrets? Default: later, when H2 is ready.
9. **Exhausted persons.** Someone who already got every always-fit magnet gets no email 1 that round, instead of the Fallback chain, until phase 2 moves the choice into the planner walk. This can't happen before about late January 2027 (90-day rule plus new campaigns). Default: **OK for phase 1**.

---

## 10. DONE-STATEMENTS DRAFT (phase 1 only)

1. **The committed Outreach Copy export matches the sheet and both S3 copies.** *Independent.*
   `set -a && . ./.env && set +a && python3 -m tools.ingest.outreach_copy check --s3; echo exit=$?` → the first line `outreach copy: FRESH oc-…`, then `s3 dev: match`, `s3 prod: match`, `exit=0`.

2. **Every test suite is green, including the offline sales chain.** *Independent.*
   `python3 -m tools.test_all && python3 -m tools.ingest.test_sales_chain` → `ALL GREEN: … 0 failed …` and `sales chain: 9 checks passed`.

3. **The 4 per-level magnet campaigns exist with per-lead steps and the pool senders, and the 5 old sales campaigns are untouched.** *Independent.*
   `set -a && . ./.env && set +a && python3 -m tools.ingest.sales_campaigns inspect --env prod --legacy` → 4 lines `… · delays [3, 5, 0] · subjects [{{subject_1}}, '', ''] · bodies [{{email_1}}, {{email_2}}, {{email_3}}] · senders 138 (diff vs 4086413: 0) · plain_text True …`, the legacy lines byte-equal to `evidence/INT-1/inspect-before.txt` (`diff` empty), and the 4 status ACTIVE after Luka's activation.

4. **A Claude Code prod batch was dispatched into the magnet campaigns carrying exactly the text Luka approved, edits included, with no hidden keys.** *Depends on 3.*
   `python3 -m tools.ingest.sales_campaigns readback --batch loop-oct26t-b1 --env prod` → every line `keys 4 · subject equal · email_1 equal · email_2 equal · email_3 equal · _keys none`, and `PYTHONPATH=. python3 context/process/workflows/batch/batch_log.py verify --day <T>` → `0 mismatch(es)`.

5. **The prod reply agent runs the deployed commit and can resolve every dispatched lead's magnet and reply context.** *Depends on 4.*
   `aws lambda get-function-configuration --function-name gtm-reply-agent --query 'Environment.Variables.{m:MAGNET_REPLY,c:GTM_COMMIT,p:CALL_PREP}'` → `on`, the merged sha, `on`. `python3 -m tools.ingest.reply_agent magnet-check --env prod --campaign <L4> <L3> <L2> <L1>` → `… 0 missing · 0 unknown magnet`.

6. **The magnet yes and delivery loop works end to end in dev:** auto on-it, the Magnet needed record, the day-3 draft, the slot refusal, Edit+Send, and delivery re-anchoring the chase. *Independent* (dev).
   `aws s3 cp "s3://<bucket>/dev/reply-threads/<urlquoted e2e email>.json" - | python3 -c "import json,sys;s=json.load(sys.stdin);m=s['magnet'];print(m['status'],m['delivered_via'],s['chase_answer_at']==m['delivered_at'],s.get('auto_sends'))"` → `delivered send True 1`.

7. **A Grok/Cursor prod round ran the same chain and dispatched approved emails exactly as approved.** *Depends on 3 and 5.*
   `python3 -m tools.ingest.sales_campaigns readback --batch cursor-oct27a-b1 --env prod` → all lines equal, `_keys none`. `grep -c 'System: Cursor round v3' $(ls -t tools/planner/runs/*-cursor-oct27a-round-report*.md | head -1)` → ≥1.

8. **The HOLD is lifted on GitHub after Luka's final approval.** *Depends on 4, 6 and 7.*
   `git fetch -q origin && for f in AGENTS.md context/process/batch-runbook.md context/process/box-batch-prompt.md context/history/status.md context/process/workflows/batch-cursor/AGENT-round.md context/process/workflows/batch-cursor/prompt-for-grok-round.md; do printf '%s ' $f; git show "origin/main:$f" | grep -c 'HOLD (Luka, 2026-10-25)'; done` → every line ends in `0`, and `grep -c 'Sales relaunched' context/history/status.md` → ≥1.