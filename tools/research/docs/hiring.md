# tools/research — the hiring signal (`hiring.py`, SIG-H2)

Spec for the H2-style hooks (signal `hiring`, today the TEST hook H92):
is this firm posting a leasing role right now? Code only, no model, no
agent. Built 2026-10-27 for the sales hook x magnet loop (PRD F10,
CONTEXT §3.5, §3.12). Research and its evidence:
`context/research/pm-job-sources-2026-10-25/` (recommendation.md,
verified-findings.md).

## Why

- A Live sales hook with signal `hiring` may only be offered to a person
  whose firm has a fresh leasing post (`tools/planner/pairs.py` `fit`).
  This step writes the facts `fit` reads.
- Luka's rulings (2026-10-25): "Hiring data: PAYG only, price shown before
  any spend." "H2 source: Indeed + LinkedIn via treg, pay-as-you-go,
  under $0.05 per batch."
- Coverage on our firms (41 hiring firms, three samples): Indeed 83%,
  LinkedIn 59%, both together 98%. Each finds firms the other misses, so
  both run on every firm.

## Command

```
python3 -m tools.research hiring --cohort F [--cohort F ...] --label <L>-hiring \
    [--cap-usd 0.05] [--today YYYY-MM-DD] [--config YAML] [--fixtures DIR] [--apply]
```

- Input: pick's cohort files (`tools/planner/runs/<PD>-<B>-cohort.txt`,
  `<record_id>\t<domain>\t<domain>` per line). Firm identity (name, stored
  LinkedIn page, domain) is read once with
  `Attio(dry_run=True).by_ids('companies', ids)`.
- Dry by default: prints the price and exits, with no network call at all.
  `--apply` spends.
- The round runs it once, after bank, with every batch's cohort and
  `--cap-usd 0.05 x batches` (`batch-cursor/round.py` `step_hiring`).
- The label always ends `-hiring` once (`fx-verify` becomes
  `fx-verify-hiring`; `<L>-hiring` stays).

## Output, in order

1. `hiring: N accounts, estimate $x, cap $y (treg PAYG)`: before any spend.
2. Alarms, each starting `!!!` and containing `VENDOR FAILED` (round.py
   lifts those lines into the round's red flags). They come first after
   the price line, not first overall: SIG-H2 puts the price before any
   spend, and the canary is spend. PRD F10.3 "the first line starts with
   !!!" reads as "the first line after the price line".
   - `!!! HIRING CANARY FAILED: <sources> ...`
   - `!!! treg refused (<status> <kind>) ...`
   - `!!! treg: TREG_TOKEN MISSING (a hiring hook is Live) ...`
3. `hiring: C checked -> hiring H, none M (indeed unknown U)[, stopped S (...)][, skipped K (canary failed)]; canary indeed ok|failed, linkedin ok|failed`
4. The window line, `spend $X over N calls (cap $Y)`, `facts <path>`, the
   ledger, `report <path>`.

With no Live sales hook of signal hiring in a live pair (or no readable
outreach copy config), the only lines are `hiring: off (<why>) ...` and the
ledger: no Attio or treg read, nothing written, $0, exit 0. The window is
checked before the cohort, so with the signal off an empty or unreadable
cohort (`--cohort /dev/null`, the F10.5 re-check) is 0 accounts, never an
error, and an earlier facts file with the same label does not matter
(HIR-26). Readable cohort lines still pass through the ledger as
`hiring:signal_off` (HIR-9).

Files (all under `tools/research/runs/`; `<T>` on the facts file is the
run day, `--today` when given; on the report and the call log it is the
real clock's date, `ingest/report.py`'s rule, so a `--today` replay can
write `2026-10-26-...-facts.json` next to `2026-10-27-...-hiring.json`):
- `<T>-<L>-hiring-facts.json`: the R1 facts (the planner's `--facts`, in
  every plan call of the round). It is also the round's lock: a second run
  with the same label exits 2.
- `<T>-<L>-hiring.json`: the run report (`cost`, `report.canary`,
  `report.accounts[]` with each firm's names, page, queries, cited post,
  flags).
- `<T>-<L>-hiring-calls.jsonl`: treg's per-call log (cost from
  `X-Treg-Cost-Micro`).

Exit: 0 when it ran (off, a failed canary, the cap and a treg refusal
included); 2, with the signal on, on bad input (no cohort file, an empty
cohort) or an existing facts file, and on a bad `--today` or `--cap-usd`
either way; 1 when the ledger does not balance or a file could not be
written.

## The window

From the outreach copy config (`outreach_copy.load()`; `--fixtures DIR`
reads `DIR/outreach-copy.yaml` first): every Live sales hook with signal
`hiring` that sits in a live pair.
- `posted_within_days`: the smallest one (precision over recall).
- `title_has`: the union. `title_not`: the intersection.

## Per firm

1. **Company page.** `blitzapi.companies.domain-to-linkedin` on the domain
   ($0.000495 when found). Attio's stored page is the fallback. Both
   present and different: the domain's wins, flag `hiring:linkedin_differs`
   (1 in 20 stored pages was another company). Neither: `hiring:no_linkedin`.
2. **Names for Indeed.** The Attio name (split on ` | ` and ` / `), then
   the LinkedIn name; the LinkedIn rows' employer joins the match set.
   Dropped (`hiring:name_dropped`): under 4 characters ("AFI": 13 AFIs on
   Indeed) or only generic words ("Property Management").
3. **LinkedIn.** `blitzapi.jobs.company` scoped to the company page,
   `max_results 3`, title include = `title_has`, exclude = `title_not`,
   `date_posted.last_days` = the window ($0.000495 a row, $0 empty). A row
   from another company page is dropped. A failed read is
   `hiring:linkedin_unknown`, never "no posts". (This flag is registered
   in `reasons.py` but is not yet in CONTEXT §3.12's frozen list; the
   docs pass adds it there.)
4. **Indeed.** `crawl4ai.indeed.search.jobs` ($0.00015, a block page $0):
   `company:"<name>"` for the first 2 names, then `<name> leasing`. A row
   counts only when its employer equals one of the firm's names after
   `norm_employer` (casefold, accents and punctuation gone, `&` -> `and`,
   trailing inc/llc/lp/llp/ltd/co/corp/corporation/pllc dropped). Exact,
   never a prefix: "Atrium Health" never matches Atrium Management. An
   empty answer is retried once; still empty it is unknown, and the
   warnings are kept in the report. Every search unknown:
   `hiring:indeed_unknown`.
5. **Titles and dates, checked here** whatever the vendor filtered: one of
   `title_has` at a word start ("leasing agent" matches "Leasing Agents",
   never "Subleasing Agent"), none of `title_not`, never commercial,
   talent pool, talent community, evergreen, general application, retail,
   office or industrial leasing. The date is the post's own published date
   (Indeed's "posted X days ago" resets on a repost), inside the window
   (the window's first day counts). A post with no date or no URL is never
   cited.
6. **Category.** The cited post is the newest kept LinkedIn post (matched
   by page, the surer firm match), else the newest kept Indeed post:
   `hiring`. Nothing kept: `none`, plus `hiring:stale_only` (matching
   posts, all too old) and/or `hiring:title_rejected`. `none` means no
   fresh post was found, never "not hiring"; the copy never says either.
   It is written even when Indeed was unknown (`hiring:indeed_unknown`):
   `pairs.fit` offers no hiring pair on `none` or on a missing fact, so the
   outcome is the same, and the flag keeps the doubt visible.

## The canary

One per run, first, through the same endpoints: Greystar
(`greystar.com`, `linkedin.com/company/greystar`, Indeed query
`Greystar leasing consultant`), recorded in PROBE-0 line 3. A source passes
when it shows at least one Greystar leasing post inside the window (the
canary tests the source, not the hook's titles: Greystar posts "Leasing
Professional" on Indeed). Each source gets two tries.

A failed canary: the `!!!` line comes right after the price line, every
firm passes with `hiring:canary_failed` and no facts, so `pairs.fit` sees
the hiring family as unknown and offers no hiring pair this run. The round
goes on. Greystar is replaceable config (`hiring.CANARY`): if it goes
quiet, swap in Asset Living or RPM Living and record the bodies.

## Facts (R1, CONTEXT §3.5)

Scope account, `found_at` = the run day, `expires_at` = found_at + 2 days.

| Name | Value | source_url |
|---|---|---|
| `hiring_category` | `hiring` / `none` | the cited post, or blank (derived, `DERIVED_NAMES`) |
| `hiring_title` | the role, cut at the first spaced dash, bar or `(`: "Leasing Consultant" | the post |
| `hiring_board` | `LinkedIn` / `Indeed` | the post |
| `hiring_city` | the city only, when known | the post |
| `hiring_posted` | YYYY-MM-DD; never in any copy (F10.7) | the post |

Evidence: every row names the board, the raw post title, the city and the
page or employer; only `hiring_posted`'s evidence adds `posted
<YYYY-MM-DD>`. email1 hides the `hiring_posted` row from the writer but
prints every other row's evidence and allows its digits in the number
check, so the date on any other row would reach the writer and pass the
check (HIR-24).

`facts.facts_for` / `facts_for_files` take these as ONE set: the winning
`hiring_category` (latest found_at) decides, and the other four come only
from that same pass. Yes/no plus the newest post, never job counts.

## Money

- Estimate (printed first): canary $0.0021 + per firm $0.0014 (page
  lookup, 3 Indeed searches, 1 LinkedIn row on average). 25 firms: about
  $0.038.
- Cap: a firm starts only while the cap still covers its worst case
  ($0.0029: the lookup, 3 LinkedIn rows, every Indeed search twice) on top
  of the spend so far and the firms in flight; otherwise
  `hiring:cap_reached`. The canary needs $0.0043 of room. treg's own
  per-run cap backs this up.
- treg refusal (402 balance, 401/403 token): `hiring:treg_refused` for
  that firm and every later one, no further call, the `!!!` line.
- Threads: 4 (`RESEARCH_HIRING_THREADS`), output in input order.

## Testing

`python3 -m tools.research.test_hiring`: 26 cases, fixtures only, sockets
patched to raise. `fixtures/hiring/`:
- `live-2026-10-26/`: the three real bodies PROBE-0 recorded (the canary's).
- `calls.json`: the replay index (`endpoint` + `key` = the request's domain,
  company_linkedin_url or query); every other body is synthetic, in the
  vendor's shape, for fictional `.example` firms. A request with no entry
  gets the endpoint's empty answer (Indeed: its block page).
- `attio.json`, `cohort.txt`, and `outreach-copy.yaml` (builder stage 3,
  never hand-written: HIR-18 rebuilds and compares it).

The replay command (writes into `tools/research/runs/`; delete the two
files after, or the next run of the same label exits 2):

```
python3 -m tools.research hiring --cohort tools/research/fixtures/hiring/cohort.txt \
    --label fx-verify --fixtures tools/research/fixtures/hiring --today 2026-10-26 --apply
```

## Gotchas

- Indeed's block page and a quiet firm look the same (0 rows, $0). That is
  why empty is unknown, the retry, and the canary.
- Exact names miss firms that post under a legal or property name
  (Polinger posts as "Congressional Properties LP"). LinkedIn covers some;
  the rest fall to a hook that needs no signal.
- A numeric stored LinkedIn URL (`/company/12345`) is only the fallback; if
  Blitz answers with slug URLs, those rows read as another company.
- Franchise brands can exact-match a different office on Indeed; the
  evidence names the employer and city for Luka's review.
- Re-check coverage each quarter (the rules of both boards changed in 2024,
  2025 and twice in 2026): rerun the 7-firm ground truth in the research
  folder, about 15 minutes and under $0.05.
- Never pull job data through our own LinkedIn seats.
