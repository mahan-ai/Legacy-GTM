# tools/health — dashboard tabs in the Outreach Planner sheet

Builds the card-style dashboard tabs in the planner sheet
(`1kQGmoW1n1RA4n_nzf9867MzVTI272-hhx_TMU48no90`). Today one tab:
**Prospecting**, six cards, every number a live formula over the hidden
**Daily** tab that `context/process/workflows/batch/batch_log.py sync`
writes after every batch step. Daily's New conversations come from Attio
since 2026-10-16 (below), not the reply sheet. Design, KPI choices and
Luka's rulings: `context/process/17-gtm-health-dashboard.md`. Money and
Deliverability come later. Until they exist, the nav links point at the mock
tabs 910002 and 910003.

## Commands

```bash
set -a && . ./.env && set +a; export PYTHONPATH=.
python3 -m tools.health.sheet_tabs prospecting                 # dry run: reads tab list + Daily headers, prints the summary
python3 -m tools.health.sheet_tabs prospecting --dump PATH     # also writes the request list as JSON (inspect formulas)
python3 -m tools.health.sheet_tabs prospecting --apply         # (re)creates the tab: ONE gsheets batch call
python3 -m tools.health.sheet_tabs prospecting --sheet ID      # any other spreadsheet (e.g. a scratch copy)
python3 -m tools.health.test_sheet_tabs                        # offline: request rules + every card evaluated over a fake Daily
```

Order on a fresh sheet: `batch_log.py sync --apply` (creates Daily), then
`sheet_tabs prospecting --apply`. A re-run is only needed when the layout or
a formula changes. The numbers update by themselves whenever Daily does.

## Module map

| Module | What it holds |
|---|---|
| `sheet_tabs.py` | layout engine (copied from the approved mock), `Helpers` (hidden M:N cells), `Daily` (column refs by header), `prospecting_cards`, `prospecting_requests`, `Gsheets` (tabs / sheet-id / batch), CLI |
| `test_sheet_tabs.py` | request-list rules + a small formula evaluator (SUMIFS, MAXIFS, OFFSET, FILTER, SCAN, MAP, LAMBDA, TEXT...) that runs every card over a Daily whose columns are shuffled |

## Hard rules

- **Built only from sheet data** (Luka, 2026-10-15): no cloud job, no
  vendor or Attio query behind this tab. A new number goes into Daily via
  batch_log first, then it gets a card. (batch_log's own Attio read for New
  conversations is upstream of Daily; the tab still reads only Daily.)
- **Daily columns are found by header name**: `MATCH("<header>",Daily!$1:$1,0)`
  in a hidden helper, then `OFFSET(Daily!$A$2,0,<match>-1,ROWS(Daily!$A:$A)-1,1)`.
  Never a column letter. The headers are Contract 2 (`DAILY_HEADERS`). If
  batch_log renames one, change it here too. `--apply` refuses while one is missing.
- **Writes only through `~/bin/gsheets batch`** (crm@ OAuth). Never Drive
  MCP, never a service account. Dry run by default.
- **Touches only its own tab.** The only exceptions are hiding Daily and the
  spreadsheet time zone. It deletes and recreates `Prospecting` (fixed
  sheetId 920001, so `#gid=920001` links survive) at index 0, all in one
  atomic call.
- **Colour means status only.** Stripe, pill and good/bad text are
  conditional-format rules over `status:` / `tone:` helper cells
  (`red`/`amber`/`green`; anything else = grey stripe, ink text). They are never static colours.
- Card borders are drawn after the card's cells (a later cell write wipes a border).

## Gotchas

- **Not available on the Cursor VM:** its `gsheets_oauth.py` has no `batch`.
  Run `--apply` on the laptop or the box.
- **Never delete the Daily tab by hand.** Every `Daily!` formula here turns into #REF! for good, and a
  recreated Daily is not hidden. After `batch_log.py sync --apply` recreates it, re-run
  `sheet_tabs prospecting --apply`.
- **New conversations = the north star's own definition, read from Attio** (2026-10-16, commit
  `6fa707ac`). `batch_log.attio_conversations` calls `tools/planner/daily_review.attio_conversations`
  (one definition, two readers) with a date floor: people with a positive enrollment (interest
  Interested / Meeting booked, or outcome Replied - positive / Meeting booked) or a positive
  `contact_status`, on an account not Out / Unreachable / Borderline (blank counts), counted on their
  first such day from the watchlist's `north_star.count_from` (09-01). It said 9 on 10-16 where the
  reply sheet said 7: the sheet starts 10-06 and the reply agent writes its own action over the Type
  column ("pointer ask"). Only daily counts reach the sheet, never names or emails.
- **Conversations dated 09-01..09-30 are counted on Daily's first day (10-01)**, so the all-days
  total equals the north star's to-date. Dates are Attio's (the UTC day the webhook landed).
- **A blank New conversations column means batch_log's Attio read failed** (the sync prints
  `Attio conversations not read (...)`); it writes 0 on days it read. Cards 1 and 6 then show a grey
  "—", never a red 0. The helper cell label in `sheet_tabs.py` reads `conversations known (Attio read)`
  (it said "reply sheet read" until 2026-10-16).
- **Daily rows must stay in date order.** The running-total charts
  (`SCAN`) and every sparkline read Daily top-down. Point-in-time numbers
  (`MAXIFS` newest value on or before a day) do not depend on order.
- **The time zone is spreadsheet-wide.** `--apply` sets Europe/London, so
  TODAY() matches the Batches/Daily dates. It affects TODAY()/NOW() on every tab.
- **Index 0 shifts every other tab right by one.** Checked 2026-10-15: no
  code reads planner tabs by position. Every range in planner, ingest,
  batch_log and the Cursor batch path names its tab. Keep it that way: a
  range without `Tab!` reads the FIRST tab, which is now Prospecting.
- **Function support** (checked against Google's docs 2026-10-15): SCAN,
  LAMBDA, MAP, SEQUENCE, SPARKLINE over arrays (FILTER/SCAN/MAP output),
  OFFSET (returns a range reference), MAXIFS, SWITCH. Conditional-format
  custom formulas may only reference the same sheet, so the helpers live on
  this tab and not on Daily.
- **The test evaluator is not Google.** It proves the formulas compute
  the spec's numbers, not that Sheets renders them. After a formula change,
  eyeball the live tab (or `--sheet` a scratch copy first).
- The date selector (C5 preset, D5/E5 custom From/To) resets to "Last 7
  days" on every `--apply`. Custom with From after To is swapped, not an error.
- Not a ledger station (it moves no rows, so `tools/CLAUDE.md`'s
  arrived = passed + stopped does not apply). Use `--dump` to persist a request list.
