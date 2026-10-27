# Account pool audit, 2026-10-21

> **Correction (same day, after Luka: "WE ADDED THEM INTO ATTIO AND ASSIGNED THEM AS IN ICP
> BECAUSE THEY WERE IN SIZE"):** Luka is right, and findings 1, 4 and 5 below were wrong.
>
> - **The mapping did judge size.** Every mapping CSV has `undersize` and `oversize`
>   verdicts (APM 52/14, Maps pilot 17/17, wave 1 66/48, tranche 1 28/47). An `icp` or
>   `owner_operator` verdict means the account passed the mapping's multi-signal size check.
> - **Attio's `employee_range` contradicts that check.** It is vendor headcount.
>   `account-mapping.md` Rule 10 says: "Headcount data is ~3x wrong for PM firms ... Never
>   size-gate on a single headcount source."
> - **The picker breaks Rule 10.** `pick.py` gates on that one field. So it excludes:
>   - the 1,515 mapping accounts with no headcount;
>   - about 800 mapping accounts that vendor enrichment labelled 1-10.
> - **The LinkedIn member-count test repeats the same mistake** and doesn't measure real
>   size.
> - **Real cause:** the picker uses a size source the mapping had already ruled out. The
>   mapping's size verdict was never carried into Attio as a field the picker could read.
>   About 2,300 mapping-verified, in-size, never-picked accounts are sitting outside the
>   pool.

Luka, 2026-10-20/21: the batch pool showed 3 fresh accounts while Attio has more than
3.8k In ICP. "We ran really extensive account mapping about a month ago... THAT IS WHO
SHOULD HAVE done this... check extensively."

Method:
- Pulled every Attio company with icp_status = In ICP: **3,493**.
- Traced each one, by domain, to the September mapping datasets in
  `context/research/data/tam-*.csv`.
- Ran a 50-account LinkedIn headcount test on the blank-size accounts. Results are in the
  scratch `size-test/`, method below.

## Where the 3,493 In-ICP accounts came from, and their Attio size

| Source (Sept 2026) | In ICP | Blank size | 1-10 | 11-50 | 51-250 | 251+ |
|---|---|---|---|---|---|---|
| Lead pulls with a size filter (`tam-icp-accounts-09-02`, `tam-pull-09-01/04*`) | 777 | 3 | 5 | 404 | 365 | 0 |
| Pre-mapping / other | 168 | 0 | 0 | 127 | 41 | 0 |
| APM directory (`tam-apm-directory-09-05`) | 836 | **561** | 216 | 48 | 8 | 3 |
| Google Maps pilot, wave 1, tranche 1 (`tam-maps-*`) | 1,712 | **951** | 582 | 114 | 29 | 39 |
| **Total** | **3,493** | **1,515** | 803 | 693 | 443 | 42 |

## Findings

1. **Every blank-size In-ICP account (1,515 of 1,515) came from the September account
   mapping:** the APM directory (561) and the Maps runs (951).
   - Their verdicts were `icp` (1,211) or `owner_operator` (304).
   - The mapping classified the business model only. Neither the directory CSV nor the
     Maps CSVs has a size column; only 3 rows carry a `size_signal`.
2. **The size gap was written down and never closed.** `tam-mass-pull-2026-09.md`,
   "Not yet done" #1 says: "`employee_range` still blank on the new accounts — size pass
   pending".
   - No later session ran that size pass.
   - Nobody tied it to the batch picker, which only takes accounts sized 11-50 or 51-250
     (`pick.py` BANDS; Luka's 2026-10-08 rule).
   - So these 1,515 accounts were never eligible for a batch.
3. **The "~5,350 / 3.8k In ICP" headline overstated what batches could use.** It counted
   accounts at any size. The batch-eligible pool, 11-250 with a known size, was about
   1,100-1,600:
   - 1,136 sized 11-250 in Attio today
   - 1,616 counted by pick, which includes blank icp_status
   - The 10-15 "fresh 529" was what remained of it.
   - Daily 4-batch rounds from 10-15 used it up by 10-20, and no alert fired as the pool
     shrank.
4. **The mapping sources are mostly tiny firms.** Where Attio did fill in a size for a
   directory or Maps account (1,034 accounts), 77% are 1-10 and 20% are 11-250. The
   size-filtered lead pulls are 99% 11-250.
5. **The 50-account test of the blanks agrees.**
   - 13 of 50 had a confirmable LinkedIn page: 8 at 1-10, 5 at 11-50, 0 at 51-250.
   - The 37 misses looked from their websites like owner-run local shops or single
     apartment buildings.
   - Projection: about 150 of 1,515 (range 50-330) become batch-eligible, nearly all 11-50.
   - Cost: $0.85 for the test, about $13-26 for all 1,515.

## What it means

- **The September mapping did its business-model work, but it left out size, the gate the
  batches use.** About 2,300 of the 3,493 In-ICP accounts are 1-10 firms or unsized,
  directory- and Maps-sourced shops.
- **The source that produces 11-250 firms is the size-filtered lead pull**
  (`tam-mass-pull-2026-09.md`: the server-side size filter works since September). That is
  where new batch-eligible accounts come from.
- **Options (Luka's call):**
  - (a) Run the size pass on the 1,515 blanks: about $13-26 for about 150 accounts.
  - (b) More size-filtered lead pulls: new titles and states.
  - (c) Second pass on the bench: uncontacted people at accounts already picked.
  - (d) A small test of the 1-10 band, which is an ICP change.
- **Guard to add with Luka's go:** the Prospecting dashboard flags when fresh never-picked
  accounts drop below about 2 rounds' worth.

Other alarms found during this audit:
- Findymail's payment fails (HTTP 402).
- Apify has $10.39 of its monthly cap left, so the batch spend guard refuses below $10.
