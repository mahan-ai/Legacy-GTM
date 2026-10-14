# treg.to for people search — honest rundown (2026-10-13)

Desk research via Exa. Nothing hands-on yet: no account, no calls made.

## What it is

- A metered proxy, not a data vendor. One token reaches ~3,950 endpoints across 111 providers.
  Treg holds the provider accounts, injects the key server-side, relays the answer verbatim.
- Billing: prepaid balance, "provider's own rate + $0.000 markup", $1 free, no card, no subscription.
  Your own key for a provider always wins and is never metered.
- Built by Jason Zhou (Superdesign; ex-Relevance AI; "AI Jason" YouTube). Repo created 2026-07-15,
  Product Hunt launch 2026-08-17, ~4.5k GitHub stars. Hosted on Render. One founder, three projects.

## People-search providers it fronts (rates from treg's own pages)

| Job | Providers via treg (per unit) |
|---|---|
| People at a domain, by title | Icypeas $0.00038/row · LeadMagic $0.00125/row · Hunter $0.00245/row · Crustdata $0.009/row · Ocean $0.0162/row · Findymail $0.0198/row · Prospeo $0.0245/success · HarvestAPI lead search $0.10/page |
| Email from name + domain | Kitt $0.005/find (misses free) · Tomba $0.0089 · Hunter $0.0245 (misses free) |
| Catch-all verify | Kitt $0.0015/check, BounceBan |
| Enrich a LinkedIn URL | AI Ark $0.00263 · HarvestAPI $0.0064 · LeadMagic $0.025 |

Several of these were blocked for us on 2026-09-11 by subscription-only API access
(LeadMagic, Icypeas, Findymail; Enrow is not in the catalog). Through treg they are pay-per-use.

## What is oversold

- **"100% success" is HTTP success, not hit rate.** Kitt shows "100% ok" on its treg page while
  treg's own receipt has Kitt missing 6 of 9. Read every success column as "the API answered".
- **The benchmark claim is self-run and relabeled.** treg.to/people-search shows "Claude Code 43% →
  Claude Code + treg 78.2%, % of tasks answered correctly" from LessieAI's PeopleSearchBench. The
  43 is Lessie's published B2B composite score (0–100 average of three metrics), not a % correct.
  The 78.2 is not on Lessie's leaderboard; treg ran it themselves.
- **Call counts can't be checked** (QuickEnrich 3.1M, Kitt 2.0M for a 3-month-old product). The
  founder posted that "6 grok bots brought us 1M+ views on X" and several accounts posted launch
  copy word for word (eesel review, 2026-09-29).
- **"100% open source · AGPL" is false.** The LICENSE is Apache 2.0 plus terms that bar offering it
  as a hosted service. Irrelevant to us unless we self-host to resell.
- **"0% markup" has a catch.** Rates equal the vendor's entry-plan list price per credit (no volume
  discount passed on). And treg keeps an archive of answers: "Your team's first call on a question
  costs full price either way; from your second call on, a hit costs 10%." So a cached, possibly
  stale answer can bill at full price. Send `Cache-Control: no-cache` for live data.

## Risks for us

- **No SLA.** Terms: "early access with no uptime commitment and no support commitment."
- **Vendor capacity outages.** `503 provider_capacity_unavailable` when treg's own account runs dry;
  Tomba was out mid-run in treg's own published receipt. No automatic failover.
- **Vendor ToS fragility.** treg "carries the subscriptions" and resells per call. No vendor
  agreements are disclosed. If a vendor cuts treg's account, that rung disappears overnight.
- **Our lookups get stored.** Successful catalog answers are archived; no public retention or GDPR
  policy (asked on Product Hunt at launch, still unanswered as of eesel's 2026-09-29 review).
- **Exa people search is in the catalog** ($0.007/call). Our 2026-09-10 bake-off measured Exa names
  at 13% verify vs 46% for Apify. Don't use it.

## Verdict

- Use it as a pay-per-use test bench and tail rung for vendors we can't otherwise reach without a
  subscription. Don't make it the backbone of `tools/finder`.
- Value is access, not data quality: coverage of 11–250 PM firms is whatever LeadMagic / Icypeas /
  Findymail / Kitt have, and none of them has been measured on our accounts yet.
- Before any decision: a hands-on run on ~20 already-banked PM accounts (domain → leasing roles →
  Kitt email), compared against what the bank already holds. Expected spend $1–5.

## Sources

- treg.to (home, /people-search, /use-cases/people-search, /use-cases/enrich-a-person,
  /tools/trykitt, /tools/harvestapi, /terms, /llms.txt, /integrate.md)
- github.com/superdesigndev/treg (README, LICENSE)
- github.com/LessieAI/people-search-bench; lessie.ai/blog/ai-people-search-benchmark
- eesel.ai/blog/treg-review (2026-09-29); bestaitoolfinder.com/treg (2026-08-16);
  stevetan.com treg write-up (2026-08-18); coding4food.com (2026-08-18); HN via zeli.app (2026-10-07)
