# Outreach Copy: sheet contract, YAML, CLI, S3, IAM

The reference doc for `tools/ingest/outreach_copy.py` (CFG-2) and
`tools/ingest/outreach_copy_cli.py` (CFG-3). The one-page agent version is
`context/strategy/outreach-copy-contract.md` — read that first if you are
writing a hook line, verifying one, or answering a lead. This doc is the
column map, the grammar, the hashes, the CLI, the S3 keys, the IAM and the
gate locations, for anyone changing the sheet's shape or this code.

Source of truth for all of it: `loops/sales-hook-magnet/CONTEXT.md` §3
(revision-5 contracts). Where this doc and that file disagree, CONTEXT.md
wins and this doc is stale.

## 1. The sheet

Sheet id `1wXhVf7yY5whP6cWdYVqyMYGA09vVfwzip6xINK9RON8`
(`outreach_copy.SHEET_ID`), four tabs read through `outreach_copy.RANGES`:

| Tab | Range |
|---|---|
| Hooks | `'Hooks'!A1:Z300` |
| Lead magnets | `'Lead magnets'!A1:Z300` |
| Hook x magnet | `'Hook x magnet'!A1:AZ300` |
| Follow-up assets | `'Follow-up assets'!A1:Z100` |

Never read: `How it works`, `Interested replies`.

**Header row** is the first row whose column A is exactly `#`. Headers are
matched by name, never by position (`outreach_copy._norm_header`, mirrors
`tools/planner/sheet.py:_norm_header`): lowercase, drop any `(...)`,
collapse whitespace/`_`/`-` runs to one space, strip. A header that is
read but missing is `oc:header_missing`; one that appears twice is
`oc:header_repeated`. Both are always errors — the tab can't be read at
all without them, whatever any row's Status says.

**Section rows**: column A blank, column B one of `SALES`, `PODCAST`,
`CONTENT`, `ADVICE` (`outreach_copy.SECTION_LABELS`). Every row below a
section row takes that section, until the next one. Rows above the first
section row are guidance, never exported (today: Lead magnets row 15,
"HOW WE ASK"). **Only `SALES` rows export** (`EXPORTED = ('sales',)`;
every exported row carries `approach: "sales"`). A section row may appear
**twice** in a tab — Luka's block, then the loop's TEST block under a
second `SALES` row at the bottom — and each row simply takes the section
immediately above it; nothing in code treats the second occurrence
specially.

### Hooks

| Normalised header | Field | Rule |
|---|---|---|
| `#` | id | `^H\d+$` |
| `hook` | name | |
| `subject` | subject | Required on Live. Placeholders ⊆ `{first_name, company}`. Never names the listing. "ai" is allowed when the sheet's own subject says it — see `oc:says_ai` below. |
| `approach` | approach | Must equal the section |
| `status` | status | idea / live / dropped, case-insensitive |
| `signal research must find` | signal_text | prose, given to agents |
| `levels` | levels | tuple in `L4,L3,L2,L1` order |
| `criteria` | criteria_text → criteria | grammar below |
| `how to write it` | how_to_write | Required on Live |
| `example` | example | |
| `reply notes` | reply_notes | Blank on Live is a warning |
| `signal` (appended after `Luka call`) | signal | Required on Live: `none`/`listing`/`hiring` |

Ignored: Evidence, Luka call.

### Lead magnets

| Normalised header | Field | Rule (Live) |
|---|---|---|
| `#` | id | `^\d+$`, plus an optional leading `M`/`m` accepted and dropped (`M92` -> `92`) |
| `lead magnet` | name | |
| `status` | status | |
| `what they get` | what_they_get | |
| `copy` | copy | Required, one line, sent word for word; "ai" is allowed when the sheet's own copy says it — see `oc:says_ai` below |
| `email 2` | email_2 | Required, ≥40 chars, ends `.`/`?`/`!` |
| `email 3` | email_3 | same as email 2 |
| `reply context` | reply_context | Required |
| `levels` | levels | non-empty |
| `criteria` | criteria_text → criteria | only `listing_days` |

`placeholders` is derived from `copy + email_2 + email_3`, ⊆
`{first_name, company, listing_name}` after aliases. `assets` is derived
from the `[asset <id>]` references inside `reply_context` (next section).

Ignored: Who it's for, Evidence, Source, Luka call.

### Hook x magnet

Row 1 (the row above the header) holds approach group labels
(`SALES`/`PODCAST`/…), forward-filled across columns. In the header row,
columns C onward are `<magnet id> · <name>`; the id is the leading
digits, with an optional leading `M`/`m` accepted and dropped the same
way as the `#` column (`M92 · TEST` -> magnet id `92`); a name that
doesn't match the magnet's own name is
`oc:matrix_name_mismatch` (warning). Each data row's column A is a hook
id; each cell under a magnet column is `TRUE`/`FALSE`/blank
(`oc:tick_bad` if anything else). A tick between a sales row and a
non-sales column (or the reverse) is `oc:tick_cross_approach` — always an
error, because two different approaches ticked together is never valid.
The TEST hook rows sit at the bottom under a second `SALES` section row;
the TEST magnet columns sit at the right under a second `SALES` label in
row 1.

### Follow-up assets

| Header | Field |
|---|---|
| `#` | id |
| `follow-up asset` | name |
| `what it is` | what |
| `when we send it` | when |
| `who it's for` | who |
| `status` | status |
| `link` (appended after `Luka call`) | link |

An asset's status may be anything (not only idea/live/dropped): a value
outside that set is `oc:asset_status_unknown`, always a warning, and the
asset is still usable. Ignored: Evidence, Source, Luka call.

### Criteria grammar

The cell is blank, or `key: value` lines (newline- or `;`-separated):

- `listing_days: MIN-MAX` — integers, `1 <= MIN <= MAX <= 365`. Required
  on a Live listing-signal hook; allowed on a magnet (its only allowed
  key).
- `posted_within_days: N` — `1-90`. Required on a Live hiring-signal hook.
- `title_has: a, b` — required on a Live hiring-signal hook.
- `title_not: a, b` — optional on a hiring-signal hook.
- A `none`-signal hook must have no criteria keys at all.
- `parse_criteria()` returns exactly `{'listing_days': [min, max],
  'posted_within_days': n, 'title_has': [...], 'title_not': [...]}` — a
  key that isn't set is simply absent, never `null`. Values are written
  into the YAML as JSON scalars/lists.
- Anything else, on a Live row, is `oc:criteria_bad`.

### Asset references (`[asset <id>]`)

A magnet's `reply_context` names a follow-up asset with the token
`[asset <id>]`: case-insensitive, `\[asset\s+(\d+)\]`, any number of
times, placed in the prose where it says when to use it. A bare number
("5 days", "18 units") is never read as an id. Each Live magnet's derived
`assets` tuple lists every id it names. Errors on a Live magnet:
`oc:asset_unknown` (no such id), `oc:asset_not_sales` (the asset isn't a
SALES row), `oc:asset_dropped`. `oc:asset_no_link` fires when the named
asset has no Link cell.

## 2. Validation severity and the `oc:*` codes

**The rule:** most codes are an error on a Live row and only a warning on
the same row when it is Idea or Dropped — draft garbage can sit in the
sheet forever, it just can't go Live with it. A short list are always one
severity, because they are about the tab or the cross-reference, never
about one row's own content:

- **Always an error:** `oc:tab_unreadable`, `oc:range_full`,
  `oc:header_missing`, `oc:header_repeated`, `oc:matrix_header_bad`,
  `oc:matrix_unknown_hook`, `oc:matrix_unknown_magnet`, `oc:tick_bad`,
  `oc:tick_cross_approach`, `oc:row_removed` (compared against the
  previously committed YAML, at the CLI level, never inside `build()`
  itself — see §4).
- **Always a warning:** `oc:no_section`, `oc:row_no_id`,
  `oc:reply_notes_blank`, `oc:matrix_name_mismatch`,
  `oc:asset_status_unknown`, `oc:live_hook_unpaired`,
  `oc:live_magnet_unpaired`, `oc:coverage_gap`, `oc:pair_no_level`,
  `oc:promise_over_5_days`, `oc:listing_window_outside_default`,
  `oc:says_ai` (Luka, 2026-10-28: the sheet's own words win — the writer
  never adds "ai" itself, so this never blocks a Live row's export).
- **Everything else** (`oc:id_bad`, `oc:id_duplicate`, `oc:status_bad`,
  `oc:approach_bad`, `oc:levels_bad`, `oc:criteria_bad`, `oc:signal_bad`,
  `oc:subject_missing`, `oc:subject_placeholder`,
  `oc:em_dash`, `oc:copy_missing`, `oc:copy_multiline`,
  `oc:email_missing`, `oc:email_looks_like_note`,
  `oc:reply_context_missing`, `oc:placeholder_unknown`,
  `oc:placeholder_syntax`, `oc:asset_unknown`, `oc:asset_not_sales`,
  `oc:asset_dropped`, `oc:asset_no_link`) follows the row's own
  live/idea/dropped status.

`oc:says_ai` is `(?i)\b(ai|a\.i\.)\b`: matches "our ai", "AI-powered";
never "said", "maintain", "email", "Thai". It is always a warning, never
an error, even on a Live row (Luka, 2026-10-28, M92: the sheet owner's
own words win — the email 1 writer only ever echoes the sheet's text and
never adds "ai" on its own, so this check can only ever flag text Luka
already chose to put there). `oc:promise_over_5_days` is
`\b([6-9]|[1-9]\d)[- ]?days?\b|\bweeks?\b` on a Live magnet's `copy` or
`reply_context` — note it matches `weeks?` **anywhere**, so "next week" or
"this week" in otherwise-fine copy trips it; it is only a warning, never
blocks an export. `oc:listing_window_outside_default` fires when a Live
listing hook's `listing_days` goes outside `30-69` (today's default) —
also only a warning; the sheet's range always wins and the research
follows it.

## 3. The YAML file

`context/strategy/outreach-copy.yaml` (`outreach_copy.YAML_PATH`, env
`OUTREACH_COPY_PATH` overrides). Hand-rolled subset, never PyYAML
(absent on the laptop, in the Lambda, and on the Cursor VM):

- `#` comment lines at column 0, and blank lines;
- `key: <json scalar>`;
- `key: |-` then a block indented 2 more (only for multi-line text with
  no line starting in whitespace or holding a tab; everything else is a
  JSON string, so the file stays valid YAML 1.2 even though it's written
  and read by hand);
- `key:` then a nested map or list, or `- key: value` list-of-map items
  (siblings at `+2` past the dash);
- `- <json scalar>` for a plain list.

**Key order:** a GENERATED banner (pointing at the contract doc) →
`schema: 1` → `version` → `exported_at` → `source` (`sheet_id`,
`fingerprint`) → `email_1_frame` → `hooks` → `magnets` (with the derived
`placeholders` and `assets`) → `follow_up_assets` → `ticks` →
`live_pairs` (derived) → `coverage` (derived) → `warnings`.

**The two hashes** — there is no separate "integrity" hash:

- **`version`** (`'oc-' + sha256(...)[:10]`): hashes `schema`,
  `email_1_frame`, every hook/magnet/asset field, and `ticks`. It ignores
  `exported_at` (re-exporting unchanged content never bumps it) and
  changes on any copy cell, any tick, or the frame itself. It is stamped
  on every email (`config_version`) so a reader can always say which
  config wrote it.
- **`source.fingerprint`** (`'sha256:' + sha256(...)`): hashes only the
  sheet cells the code actually reads — the `*_FIELDS` columns of Hooks/
  Lead magnets/Follow-up assets, plus the whole Hook x magnet matrix
  (every cell there is structural). Evidence, Source and Luka call never
  move it. `require_fresh()` recomputes it against a live sheet read and
  raises `config:stale` on any mismatch.
- `loads()` recomputes `version` from the file's own content (its own
  `email_1_frame` included, never the module's current constant) and
  raises `config:tampered` on any mismatch — that is what catches a hand
  edit; there is nothing else guarding the file.

**Normalisation at export:** CRLF/CR/U+2028/U+2029/U+0085 → `\n`; lines
right-stripped, leading/trailing blank lines dropped; alias placeholders
rewritten to canonical names; statuses/approaches lowercased; ids are
strings, rows sorted by id number.

## 4. Python API (`tools.ingest.outreach_copy`)

```python
read_sheet(client) -> {'hooks','magnets','matrix','assets'}   # client.get(a1) -> rows
build(raw, exported_at) -> (OutreachCopy | None, list[Problem])  # None iff >=1 error
dumps(cfg) -> str
loads(text) -> OutreachCopy                      # raises ConfigError
load(path=None) -> OutreachCopy                  # raises ConfigError
require_fresh(client, path=None) -> OutreachCopy  # raises ConfigError
fingerprint(raw) -> str
placeholders(text) -> list[str]; fill(text, values) -> str   # fill is strict
parse_criteria(text) -> dict; validate_criteria(signal_or_None, c, *, magnet: bool) -> list[str]
```

`OutreachCopy.hook(id)` / `.magnet(id)` / `.asset(id)` return a row of
**any** status, never only Live — in-flight leads from a now-retired pair
still need to resolve it. `.live_pairs(level=None)`, `.coverage()`
(`{level: {'always': [...], 'with_facts': [...]}}`), `.live_signals()`
and `.live_assets()` are the derived views everything else should use
instead of filtering by status by hand.

`oc:row_removed` is **not** a code `build()` raises — it needs the
previously committed YAML to know what "removed" means, so it is computed
by the CLI (`outreach_copy_cli._row_removed_problems`), comparing the
sheet's current hook/magnet/asset ids against whatever the file at
`YAML_PATH` already holds. It is always an error.

`ConfigError.code` is one of: `config:missing`, `config:unparseable`,
`config:tampered`, `config:schema`, `config:invalid`, `config:stale`,
`config:sheet_unreadable`, `config:missing_value`.

## 5. CLI (`python3 -m tools.ingest.outreach_copy …`, impl in `outreach_copy_cli.py`)

The canonical YAML path everywhere in this CLI — `check`/`show` with an
explicit `--path`, and `export`'s own previous-version / `oc:row_removed`
lookup with no `--path` at all (`export` has no `--path` flag) — resolves
with exactly the precedence `outreach_copy.load()` itself uses: an
explicit `--path` wins (`check`/`show` only), else `OUTREACH_COPY_PATH`,
else `outreach_copy.YAML_PATH`. The CLI never hardcodes `YAML_PATH` and
skips the env var. `export`'s own `--out` is unrelated to this precedence
entirely: it only redirects where a `--fixtures` build's output lands
(never the canonical path, and never read by anything else).

### `export [--apply] [--label L] [--fixtures DIR --out PATH]`

1. Reads the 4 ranges (or a fixture directory/file in FixtureSheet shape
   when `--fixtures` is given). `--fixtures --apply` needs `--out`: a
   fixture export never reaches S3 or git — it writes its build only to
   `--out`. `--fixtures --apply` with no `--out` is refused, **exit 2**.
2. `build()`s it, plus the row_removed check against the committed file.
   Any error: prints a table (tab, row, column, code, message, fix),
   writes the run report, **exit 1**, touches nothing else (not even
   `--out`).
3. Prints the summary line, one line per live pair, each Live magnet's
   resolved assets, the coverage line, warnings, and a diff against the
   committed file by id and field (hook/magnet/asset additions and
   removals as `+`/`-`; a changed row as `~ <kind> <id>: <field>
   <old>-><new>`, or just `<field> changed` for long prose fields).
4. No `--apply`: prints `DRY RUN: would write … and upload s3://…`
   (`--fixtures`: `DRY RUN: would write …; fixtures never reach S3 or
   git` instead — a fixture dry run must never promise an S3 upload that
   `--apply` would then skip), **exit 0**, writes nothing but the run
   report (not even `--out`).
5. `--apply` with `--fixtures`: writes the built YAML straight to `--out`
   (atomic write + reload-and-verify), prints `FIXTURE APPLY: wrote
   <out> …`, **exit 0**. S3 and git are never touched — no guard, no
   commit.
6. `--apply` without `--fixtures`, guarded (see §7): same
   version+fingerprint as committed -> re-checks S3, prints `up to date
   (<v>): nothing written`, **exit 0**, no commit. Otherwise: S3 first
   (dev then prod, put-object from a real temp file then an immediate
   get-object-to-temp-file byte compare — the AWS CLI itself refuses
   `--body -`/stdin and a get-object `-` outfile would just create a file
   literally named `-`, so both ends always go through a real temp file,
   never stdin/stdout; any failure **exit 4**, repo file untouched), then
   an atomic write + reload, then `commit_and_push([yaml, report],
   'outreach copy export <v>')`; a push or commit failure prints `!!!
   OUTREACH COPY NOT ON GITHUB` and **exit 3**.

### `check [--path P] [--s3] [--json P]`

First line `outreach copy: FRESH oc-… (exported …)` (**exit 0**), `STALE
…` (**exit 2**), or `ERROR <code>: <detail>` (**exit 1**); then the live
pairs and coverage lines (coverage never blocks). Before STALE: a behind-
origin check (§7) — if origin/main already has a newer export matching
the live sheet, prints `your checkout is behind origin/main: git pull
--ff-only` instead, **exit 2**. `--s3` adds `s3 dev: match|differs|
missing` / `s3 prod: …`; differs or missing is also **exit 2**. `--json`
writes `{status, version, exported_at, fingerprint, error_code,
live_pairs, coverage, live_hooks:[{id, signal}]}`.

### `show [--path P] [--level L] [--version-only]`

Offline — no `Deps`, no git, no S3, no sheet.

### Exit codes, all three subcommands

| Code | Meaning |
|---|---|
| 0 | OK (dry export; up to date; FRESH; show) |
| 1 | A Live-row validation error, or `check`'s file-level `ConfigError` |
| 2 | `check`: STALE, behind-origin, or an `--s3` mismatch. `export`: `--fixtures` + `--apply` with no `--out`, or the apply guard refused |
| 3 | `export --apply`: the commit succeeded locally but the push failed |
| 4 | `export --apply`: an S3 put or the immediate readback compare failed |

## 6. S3 and IAM

Bucket: `$INGEST_BUCKET` if set, else `gtm-hub-ingest-<account>` (`aws sts
get-caller-identity`) — the same rule `deploy.sh` uses. Keys:
`{dev,prod}/outreach-copy/latest.yaml` (`outreach_copy.S3_LATEST =
'outreach-copy/latest.yaml'`), never a `versions/` key. `export --apply`
uploads to **both** environments unconditionally.

The reply Lambda reads the `prod/` copy through `S3Store.get_text` / the
`AwsCliStore.get_text` CLI fallback — **never** the plain `get()` every
other kind in that store uses, because this file is YAML, not JSON; a
plain `get()` raises and every magnet reply would fall to
`magnet_config_failed`. `deploy.sh`'s reply-role IAM policy needs
`s3:GetObject`/`s3:PutObject` on `${REPLY_STATE_PREFIX}outreach-copy/*`
and the matching `s3:ListBucket` condition prefix (W7's RA-6; until that
lands, `test_outreach_copy_cli`'s grep for it prints a skip note instead
of failing).

## 7. Gate locations (the staleness gate, F5)

Before any spend, a round compares the live sheet's fingerprint against
the committed export and refuses if they differ:

- **Claude Code:** `python3 -m tools.ingest.outreach_copy check` at
  runbook step 0, then `pick.py --apply` enforces it again in code
  (`require_fresh`) before Attio is touched or any money is spent. A dry
  pick only warns (`WARNING (dry run continues): …`).
- **Cursor:** inside `batch.py check`, then again inside `pick.py`.

The **apply guard** (`export --apply`, non-fixtures only,
`outreach_copy_cli._apply_guard`): after a `git fetch`, HEAD must equal
`origin/main`, and exactly 2 target paths must be clean
(`git status --porcelain -- <path> <path>`): the canonical YAML, and
*this export's own* predicted run-report path. Never the whole
`tools/ingest/runs/` directory — every other export (dry runs included)
leaves its own untracked report file there, and none of those may ever
block this one. No branch-name check — the live worktree runs on branch
`live`, which tracks `origin/main`; `commit_and_push` always pushes
`HEAD:main`. Any failure here refuses with the cause and
`git pull --ff-only`, **before** any S3 call, so a broken guard can only
ever fail closed.

The **behind-origin hint** (`check`, before printing STALE): if
`origin/main`'s committed file already has a different version than the
local checkout's but the same fingerprint as the live sheet right now,
someone else already ran the export and this checkout simply hasn't
pulled it — printing STALE there would invite a needless re-export (and a
second, different `version` for the same content). It prints the pull
hint instead and exits 2, with no STALE line. A missing or broken local
canonical file counts as "behind" too, rather than crashing this check.
