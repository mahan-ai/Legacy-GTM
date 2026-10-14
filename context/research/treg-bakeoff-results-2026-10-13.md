# treg bake-off — results (2026-10-13)

20 fresh in-ICP accounts (10 × 51–250, 10 × 11–50), both systems run side by side.
**System A** = our production finder + email step. **System B** = the same code
with treg vendors at every point where data is bought (8 people sources plus a
gap-fill step, 9 email finders, Kitt verifier). Plan:
`treg-bakeoff-plan-2026-10-13.md`. Code: `tools/finder/treg*.py`,
`tools/finder/bakeoff/`. Raw outputs: `tools/finder/runs/bakeoff/treg-bake/`.

**How "real" was checked.**
- Every person with a LinkedIn URL (331) had their profile read through
  Apify. Real = currently at the account in a target role.
- The company match trusts the person's LinkedIn company page when there is
  one. Otherwise it compares the distinctive words of the name.
- People with no LinkedIn URL were judged by a blind web audit.
- An earlier, looser match counted owners of other "… Hills Properties"
  firms as real. Those numbers are void (`referee-linkedin-loose-first-pass.json`).

## L3 and L4 (what we care about)

| | A (ours) | B (treg) |
|---|---|---|
| L3/L4 found | 91 | 146 |
| ...real (at the firm, target role) | **66 (80%)** | **78 (59%)** |
| ...wrong (left / other company / not a target title) | 17 | 55 |
| L3/L4 sequence-ready (real + referee-deliverable email) | **40** | **50** |
| ...L4 C-suite | 34 | 45 (+11, +32%) |
| ...L3 heads of leasing/ops | 6 | 5 (no gain) |
| Accounts with a real L3/L4 + deliverable email | 17/20 | 18/20 |
| Cost per L3/L4 sequence-ready lead | $0.10 | $0.10 |

- **L3: no gain.** Treg's 4 extra L3s were all wrong. Both systems find about
  8 real L3s across 20 accounts. Firms this size rarely list a head of leasing
  or ops.
- **L4: +11 sequence-ready owners/execs (+32%)**, at a heavy noise price.
  - B found 15 real L4s that A missed (12 with a deliverable email): Fortis's
    founder and president, Eaglerock's CEOs, Success Realty's broker-owners,
    Highgates' and Zakhem's principals, and others.
  - B also brought 42 wrong extra L3/L4s, about 3 wrong for every real one.
- **The extra real L4s come from non-LinkedIn sources**, not LinkedIn.
  - 11 of the 15 came from Icypeas, Hunter, QuickEnrich, LeadMagic and
    LeadsForge; 4 came from HarvestAPI's LinkedIn lead search.
  - The same non-LinkedIn sources produced 39 of the 42 wrong ones.

## Every axis

| Axis | A (ours) | B (treg) |
|---|---|---|
| **Volume:** people found (all levels) | 148 | 344 |
| **Volume:** real people | 107 | 202 |
| **Volume:** sequence-ready leads (all levels) | 68 (3.4/acct) | 108 (5.4/acct) |
| **Volume:** sequence-ready L1 leasing agents | 20 | 49 |
| **Quality:** precision, all levels | 78% | 64% |
| **Quality:** emails the referee calls deliverable | 95/96 (99%) | 176/180 (98%) |
| **Depth:** public LinkedIn URL | 0% (internal IDs) | 63% |
| **Depth:** found people with a deliverable email | 64% | 51% |
| **Cost:** find + email, 20 accounts | $4.13 ($0.21/acct) | ~$5.22 ($0.26/acct, clean run) |
| **Cost:** per sequence-ready lead | $0.061 | $0.048 |
| **Speed:** find | 10.1 min | 10.1 min |
| **Speed:** email step | 40 min | ~90 min (one-at-a-time lookups, 2.3× the people) |
| **Reliability** | no vendor failures | no treg-side failures in the run; two local DNS drops forced re-runs; two treg 503s in the hand tests |

Email finders on the same 151 people (lane xb):
- Ours found 95 referee-deliverable emails; treg's waterfall + Kitt found 80.
- Kitt held back 20 people at firms that "accept any address", which
  BounceBan called deliverable.

The leasing-agent gap is mostly our own 5-agent search limit (2026-10-12). It
hit the cap at 5 of 20 accounts. HarvestAPI lead search (via treg) supplied
most of B's real extra agents.

## Verdict

**Don't switch to treg.** It wins on volume: +32% L4 sequence-ready, 2.4×
agents. But its extras are noisy (59% precision at L3/L4 vs our 80%), and it
adds nothing at L3. **For more L4s, add a few treg sources to our finder,
gated by a current-job check.**

## Next steps (each needs Luka's go)

1. **L4 add-on source.** Run Icypeas + Hunter + QuickEnrich + LeadMagic
   C-suite title search (~$0.06/acct via treg) as an extra people source in
   our finder, then keep only people the strict LinkedIn current-job read
   confirms ($0.004 each on Apify). For people with no LinkedIn URL, require
   the firm's own team page.
   - Expected gain: about +0.5 real L4 sequence-ready per account.
2. **Agents (optional):** HarvestAPI lead search + a higher agent limit (5 → ~25).
3. **Keep our email waterfall.** It found more deliverable emails on the same people.
4. **Parallel email lookups:** 40 min → ~5–8 min, for both systems.
5. **Retry dropped connections in our vendor client.**
6. **Labeling:** 12 of our L4s are generic "Vice President" titles. They aren't
   C-suite under the persona rules, but the label model calls them C-suite.

## What this cost

| Item | Cost |
|---|---|
| treg total (pilots, B, xb, the referee's email checks, re-runs after two DNS drops) | ~$10.7 |
| Our vendors for A | $4.13 |
| Apify for the referee's LinkedIn reads (three passes) | $2.8 |
| Blind audit | Claude agents, $0 |
