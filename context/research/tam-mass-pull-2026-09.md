# TAM mass pull — SuperSearch → website classification · 2026-09-01/02

The first execution of the strategy verdict from `account-mapping.md` §Round 11:
mass-pull SuperSearch → verify on the firm's own website. Everything below was
**measured**, not estimated.

## The pull (2026-09-01)

Filter: title "Property Manager" · US · employeeCount 10–250 (server-side —
**the size filter works now**; it was silently ignored in August) ·
keyword "property management" · `show_one_lead_per_company` ·
`skip_owned_leads`. Two batches, 500 + 2,000 credits.

| Measured | Value |
|---|---|
| Credits spent | 2,500 (balance 15,086 → 12,586) |
| Leads imported | 2,500 — every row carried a domain |
| Distinct companies | 2,177 |
| Net-new vs Attio (21,227 companies indexed) | **1,534 — 70.5%** |
| Cross-batch company dupes | 323 — `skip_owned_leads` dedupes *people*, not *companies*; rate climbs per batch |
| Export payload | identity only — **no employee count, no state field** (state parsed from free-text location) |

Instantly list: "TAM mass-pull 2026-09-01 · batch 1" (`5f915dd2-9152-4689-a0d0-9764059b943b`).
Full dataset: `data/tam-pull-2026-09-01.csv` (2,177 rows, verdicts merged).

## The classification (2026-09-02)

62 Sonnet subagents × 25 companies (Workflow swarm), each fetching the firm's
live website and applying Rule 0 / Rule 3 / residential-vs-commercial from
`account-mapping.md` §4. All 1,534 classified, zero agent failures, ~10 min
wall-clock, ~980K subagent tokens.

| Verdict | n | % |
|---|---|---|
| **ICP — third-party residential, size plausible** | **424** | **27.6%** |
| Borderline | 57 | 3.7% |
| Owner-operator (Rule 3 kill) | 609 | 39.7% |
| Commercial-only (Rule 0 kill) | 238 | 15.5% |
| Unreachable / parked site | 91 | 5.9% |
| HOA-only 45 · not-PM 39 · oversize 15 · STR 14 · undersize 2 | 115 | 7.5% |

ICP + borderline: `data/tam-icp-accounts-2026-09-02.csv` (1,090 rows, with
per-firm size evidence and one-line verdict rationale).

**ICP redefinition (Luka, 2026-09-02):** owner-operators are IN the ICP as a
distinct sub-niche, not a kill. They lease units and run maintenance like any
PM firm — the Leasing and Maintenance use cases apply; only the owner-facing
use cases and copy don't (they have no owner clients to acquire). Rule 3
therefore *segments* rather than excludes: `sub_niche = third_party_pm`
(424) vs `owner_operator` (609), plus 57 borderline for review → **1,033
verified ICP accounts, 2.4 credits each**. Commercial-only, HOA-only, and STR
remain out.

## What the numbers mean

- **5.9 credits per verified ICP account** (2,500 / 424) — better than Round
  13's projected 6.3–7.1 floor. Borderline resolution pushes toward ~5.2.
- The in-ICP rate improved 17.8% → 27.6% vs Round 13, attributable to the
  now-working server-side size filter plus the keyword include.
- **Rule 3 remains the biggest kill** (39.7% owner-operators) — invisible to
  every list vendor, only the website shows it.
- 424 verified accounts ≈ **+70% on the 603 in-ICP accounts held**, for
  2,500 credits and ~$3 of classification.
- Remaining room this month: 12,586 credits, but only ~3,300 workspace lead
  slots (25K cap, ~21.7K used). Dupe rate rises each batch; expect the next
  2,000 credits to yield somewhat under the 424/2,500 rate.

## Imported (2026-09-02)

All 1,033 went through ingest `--apply` and a niche/sub-niche tagging pass:

- **Companies: 1,033 created**, tagged `niche: Property Management` +
  `sub_niche: Third-party PM` (424) / `Owner-operator` (609). Zero dupes,
  zero tag errors. (`sub_niche` is a **multi-select**, not free text as the
  ingest docs said — and its options are a property-type taxonomy; the two
  business-model options were added to it. Options must be created via the
  attribute API before writing; Attio does not auto-create them.)
- **People: 1,019 created** (14 held for review), **1,023 queued** on the
  Campaign queue, 10 suppressed on cooldown.
- Pipeline fix shipped en route: the LinkedIn variant probe now walks the
  preloaded index instead of live-querying Attio (4–6 calls/row → 0 on
  all-new files; `tools/ingest/resolve.py`).
- Held in-ICP accounts: **603 → ~1,636** under the widened ICP definition.

## Not yet done

1. `employee_range` still blank on the new accounts — size pass pending
   (size_signal evidence is in the CSV — doors/units/team counts).
2. Borderline 57 need a human or second-pass ruling; 14 review people too.
3. Registry denominator sweep (the honesty meter) still unexecuted.
4. Campaign routing for the 1,023 queued people — dispatch, when Luka says go.
