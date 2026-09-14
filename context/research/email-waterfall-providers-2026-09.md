# Email waterfall providers (2026-09-10)

Extends `contact-finders.md` "The contact step". Target: ~1,000 L2-L4 names at US PM firms (11-250 staff) with no email after Instantly SuperSearch. Inputs: first, last, domain, company LinkedIn, person LinkedIn (~60%), title.

Own baseline (full numbers in `people-finder-bakeoff-2026-09-10.md`): SuperSearch by domain covers 64% of accounts at ~3 senior emails each. Learned convention plus Instantly verify (0.25 credit) resolved 46% of Apify-sourced names and 13% of Exa-sourced names (457 tried). Apify's own email mode returned addresses for 67% of roster profiles, of which 68% verified, at ~$0.04 per verified email. Instantly credit value: the 50k add-on is $425, so ~$0.0085 per credit; a verify costs ~$0.002.

## The waterfall we should run

Every paid rung is pay-on-found. A miss costs nothing, so order only decides who gets paid for overlapping finds. Cheapest first.

| Step | Provider | Input used | Why this position | Price per found | Expected incremental hit |
|---|---|---|---|---|---|
| 0 | Instantly SuperSearch (done) | domain | already run | in plan | 64% of accounts, ~3 seniors each (measured) |
| 1 | Learned convention + Instantly verify | first, last, domain | free string build, verify only | 0.25 credit/verify (Reoon alt $0.0007-0.0012) | 46% on roster-sourced names, 11% blind 3-pattern guess (measured, n=457 and 100) |
| 1b | Apify roster email mode | company LinkedIn URL | whole roster, no per-name lookup, ~$0.04 per verified | $12 per 1k profiles | 67% carry an address, 68% of those verify (measured, 240 profiles) |
| 2 | Enrow | first, last, domain | cheapest; independent 40.9% hit, 2.3% bounce | $0.017 (Start) to $0.0087 | assume ~20% of residual |
| 3 | Datagma | first, last, domain | catch-alls never billed; verify built in | $0.0163 ($49 tier) | not published |
| 4 | Prospeo | name+domain or LinkedIn URL | takes both input shapes; third parties cite ~83% | $0.012-$0.025 | assume ~15% of residual |
| 5 | LeadMagic | name+domain; Profile-to-Email 5cr | resolves catch-alls; API on every plan | $0.025 (Basic) to $0.0085 | not published (fair-use floor 10%) |
| 6 | Anymailfinder | name+domain or LinkedIn URL | highest self-published coverage | $0.0725 entry; $0.034 effective in own test | 86.4% (vendor-run) |
| 7 | Findymail | name+domain, LinkedIn URL | catch-all resolution rung; <5% bounce guarantee | $0.049 (Basic) to $0.017 | ~30% more reachable on catch-alls (vendor) |
| 8 | Mobile (optional) | LinkedIn URL or name+domain | LeadMagic 5cr, then Prospeo 10cr | $0.042-$0.125; $0.12-$0.39 | Prospeo 25/25 US mobiles (ColdIQ, N=53) |

Datagma bills 30 credits per mobile in one doc; FullEnrich shows 10 credits and 0.25 credit on the same page. Confirm before any phone run.

Projected cost per 1,000 names. Rung hit shares are assumptions, haircut below published rates because the residual is the hard tail.

60% scenario, two paid rungs (Enrow, Prospeo):
- Step 1: 1,000 verifies = 250 Instantly credits, or $1.20 via Reoon at $0.0012. Finds 400.
- Enrow: 120 x $0.017 = $2.04. Prospeo: 80 x $0.025 = $2.00.
- Credits: $5.24 for 600 emails = $0.009 marginal.
- Floors: Enrow Start $17 + Prospeo Starter $49 = $66.
- All-in: $71.24 / 600 = $0.12 per resolved email.

75% scenario, add Findymail:
- 400 built + 150 Enrow ($2.55) + 120 Prospeo ($3.00) + 80 Findymail ($3.92) = 750.
- Credits: $9.47 + $1.20 = $10.67 = $0.014 marginal.
- Floors: $66 + $49 = $115. All-in: $125.67 / 750 = $0.17 per resolved email.

At 1,000 names the subscription floors are the cost, not the lookups. At ~10k/month the marginal rate ($0.01-$0.02) dominates.

## Provider table

V = vendor-run, I = independent, corr. = corrected on verification 2026-09-10. SMB or PM-specific evidence: none published by any provider. Reoon's YellowPages scraper is the only local-business product found, and it is a directory scraper, not a finder.

| Provider | Inputs | Pay on found | $/found email | $/mobile | Verify / catch-all | Free tier | API | Hit rate | Verified on |
|---|---|---|---|---|---|---|---|---|---|
| Enrow | name+company | yes | $0.017 to $0.0087 | 40cr, $0.68 to $0.32 (corr.) | 0.25cr verify; deterministic catch-all | 50 + 200 verifies | REST, webhooks | I: 40.9%, 2.3% bounce | enrow.io/en/pricing |
| Datagma | name, LinkedIn URL | yes | $0.0163 to $0.0111 | 30cr, $0.33-$0.40 | built in; catch-all free | 90 emails (mo or yr, sources conflict) | all tiers | not published | datagma.com/pricing |
| Prospeo | name+domain, LinkedIn URL | yes | $0.012-$0.039 | 10cr, $0.12-$0.39 | 0.5cr verify | 75-100cr/mo | Starter+ | I: 85% mobile accuracy; V: ~98% | help.prospeo.io (corr.: 2,000/5,000/15,000cr tiers, no Business) |
| LeadMagic | name+domain, LinkedIn URL | yes | $0.025 to $0.0085 | 5cr, $0.042-$0.125 | 0.25cr verify; resolves catch-alls | none found | all plans, MCP | fair-use floor 10% | leadmagic.io/pricing (corr.: annual $41/$83/$208) |
| Anymailfinder | name+domain, LinkedIn URL | yes | $0.0725 to $0.0199 | not published | live SMTP; catch-all checks (corr.); verify 0.2cr always billed | 100cr | bulk 100k rows | V: 86.4% | anymailfinder.com/pricing |
| Findymail | name+domain, LinkedIn URL | yes, bounce refund | $0.049 to $0.017 | 10cr, $0.166-$0.49 | 1:1 verify credits; proprietary catch-all (corr.) | 10 + 10 | all plans | V: #1 in Clay benchmark | findymail.com/pricing |
| Icypeas | name+domain | yes | $0.019 to $0.005 | none yet | 0.1cr verify; catch-all paid tiers | 50cr | all tiers | I: 31.6%, ~$0.06 effective | icypeas.com/pricing |
| Hunter.io | name+domain | find free on miss; 0.5cr verify billed | $0.0185 to $0.0104 | none | catch-all not detailed | 50cr/mo | separate pools | 57.6% (Anymailfinder test) | hunter.io/pricing |
| Tomba.io | name+domain, LinkedIn | yes | $0.0196-$0.0178 | none | free 1:1 verify | 25cr/mo | published limits | V: 99% | tomba.io/pricing (corr.: slider, min 5,000cr) |
| Snov.io | name+domain | partial, "unknown" billed | ~$0.039 Starter | none | 1cr verify always billed | 50cr/mo | Starter+ | 46.1% (Anymailfinder test) | unverified today |
| GetProspect | name+domain | yes | $0.049 to $0.00998 | none | 2x verify bundled | 50/mo | yes | 71.2% (Anymailfinder test) | getprospect.com/pricing |
| Skrapp.io | name+domain, LinkedIn | catch-all billed as found | $0.020 to $0.005 | none | 1cr verify | 50cr | Enterprise only | 49.4% (Anymailfinder test) | skrapp.io/pricing |
| Dropcontact | name+domain | yes, refund | not published | none | native; advanced catch-all | not found | API, MCP | not published | dropcontact.com/pricing |
| Muraena | LinkedIn URL, email | yes | $0.019 to $0.0089 | bundled | none distinct | 50cr/mo | Business+ | not published | muraena.ai/pricing |
| Forager | name, LinkedIn handle | partly confirmed | $0.11 to $0.08 | 15cr | none distinct | 100cr/mo | REST | not published | docs.forager.ai |
| Reoon | verifier only | 1cr per definitive | n/a | n/a | the product; flags catch-all | 600/mo | bulk 50k | V: >99% | reoon.com/email-verifier |
| FullEnrich | name+domain, LinkedIn URL | yes | $0.029-$0.055 | 10cr or 0.25cr (corr.) | triple verify; catch-all billed | 50cr | REST, MCP | V: 80-87%; I: 48.3%, 3.6% bounce | fullenrich.com/pricing |
| BetterContact | name+domain, LinkedIn URL | yes | $0.075 Starter; Pro not confirmable (corr.) | $0.49 Pro | Bouncer catch-all free, Pro+ | 50cr | Pro+ | V: 87-95% | bettercontact.rocks/pricing |
| Clay | name+domain, LinkedIn URL | no, per attempt | ~$0.10-$0.25 effective | ~$0.35-$1.25 | depends on rung | 100cr/mo | yes | V: ~80% 3-source; users report 40% burn on misses | unverified |
| Persana | name+domain, LinkedIn URL | yes per wording | ~$0.03 (3rd-party math) | ~$0.30 | bounce checks | 50-100cr | Growth+ | none | persana.ai/pricing (corr.: no $ shown) |
| Surfe | name+domain, LinkedIn | implied | $0.08-$0.95 (page contradicts itself) | not stated | ZeroBounce | 20 + 5/yr | Enterprise | V: 85-93% | surfe.com/pricing (corr.: Essential $49) |
| Cleanlist | name+domain, LinkedIn | yes | $0.05-$0.06 | 11cr Full only (corr.) | triple verify, catch-all free | 30cr | bulk 250/request | V: 98% | cleanlist.ai |
| Wiza | LinkedIn, CSV | yes | $0.033-$0.49 | $0.35 | real-time | 20 + 5/mo | all paid | not published | wiza.com/pricing |
| ContactOut | LinkedIn URL | not published | not published | not published | not published | 5/day | Team tier | not published | page client-side |
| Kaspr | LinkedIn extension | per reveal | unlimited B2B email Starter+ | ~$0.30-$0.49 | not published | 15 + 5/mo | 20 req/hr Starter | not published | kaspr.io/pricing |
| Lusha | LinkedIn, name+company | yes | $0.09-$1.25 | 5 or 10cr (docs conflict) | not published | 40cr/mo | Premium+ | V: 95% | lusha.com/pricing |
| RocketReach | LinkedIn URL, name+company | yes, refund | not published | not published | not published | 5 lookups | API plans | not published | rocketreach.co/pricing |
| Apollo | database, LinkedIn, name+domain | on reveal | ~$0.0196 Basic annual | 8cr, ~$0.157 | not published | 900/yr | Organization | 3rd party ~73% | apollo.io/pricing |
| Nimbler | database, name+company | claimed | not published | not published | real-time validation | trial | yes | 3rd party 96% validity | page failed to fetch |

Cargo, Reverse Contact, Kitcart, Dux-Soup: not this product family.

## Aggregators vs building our own

| Option | Cost model | Control | Where results live | Lock-in |
|---|---|---|---|---|
| FullEnrich | pay on found, $0.029-$0.055 | fixed rung order | returned to us; retention not published | low, credits roll 3-12 mo |
| BetterContact | pay on found, $0.075 verified | 20+ vendors, BYOK on Enterprise | not published | low |
| Clay | per attempt, $0.10-$0.25 effective | fully configurable | Clay tables, export needed | high |
| Instantly custom_flow | 2 Instantly credits per finder action | ordered provider list | our Instantly lead list | low, already our sender |
| Chain single APIs ourselves | $0.0087-$0.049 marginal plus floors | total | our repo and CRM | none |

Aggregators charge roughly 2-4x the cheapest single rung for one call. Clay bills misses, the wrong shape for a hard-tail list.

MVP: run the chain ourselves in `tools/ingest`, or via Instantly custom_flow. Free tiers cover the 50-account test (Enrow 50, Datagma 90, Prospeo 75-100, Anymailfinder 100, Icypeas 50). Two paid rungs at $66/month after that.

Scale: keep the self-built chain and move each rung to its ~10k tier (Enrow Pro $87/10k, LeadMagic Growth $208/20k annual). Revisit BetterContact only if five API keys cost more engineering time than $0.03/email saves.

## What the benchmarks say

- Independent Dropcontact benchmark, 20k contacts: FullEnrich 48.3% hit, 3.6% bounce; Enrow 40.9%, 2.3% bounce, third of 15 tools. Vendor pages claim 80-95%.
- Anymailfinder's own comparison at $149/5k-class tiers: Anymailfinder 86.4%, GetProspect 71.2%, Hunter 57.6%, Skrapp 49.4%, Snov 46.1%. Vendor-run.
- satellyte.ai on Icypeas: 31.6% on a real list, effective ~$0.06 per email, not $0.019.
- ColdIQ, N=53: Prospeo 25/25 US mobiles, 85% accuracy, beat FullEnrich on price and speed.
- Third-party citations: Prospeo ~83%, Apollo ~73%. Not audited.
- Incremental lift per provider added: not published. Clay cites ~80% for a 3-source waterfall (vendor).
- Ordering evidence: not published. The durable rule is that pay-on-found makes cheapest-first cost-optimal.
- Independent numbers sit at roughly half of vendor claims. Our list is smaller and less visible than any benchmark list, so expect lower.

## Instantly native path

- `enrichment_create` type `custom_flow` takes an ordered provider list, e.g. `["instantly","findymail","leadmagic"]`, on a lead list we already hold. Verification is applied automatically.
- Finder rungs in our workspace's integrations list, credits per action: Findymail 2, LeadMagic 2, Prospeo 2, IcyPeas 2, Wiza 2, BetterContact 2 (LinkedIn URL required), ContactOut 4 (LinkedIn URL only).
- Bring-your-own-key rungs at 0 credits: FullEnrich, RocketReach, A-Leads. None connected today.
- Not available inside Instantly: Enrow, Datagma, Anymailfinder.
- Whether the 2 credits land on a miss is not stated. Dollar value of an Instantly credit: ~$0.0085 (50k add-on at $425), so a 2-credit finder action is ~$0.017, in line with the cheapest single rungs.
- MVP verdict: yes for the first slice. Leads, verification and sender already live there and there is nothing to build. It stops being the MVP if credits land on misses or if it blocks the three cheapest rungs.

## Open questions to test on our own 50 accounts

1. Does the 2-credit custom_flow charge apply on a miss? Run `["instantly","findymail","prospeo"]` on 100 names, compare credits burned to emails found. Cost: up to 600 credits.
2. Does Enrow's independent 40.9% hold on our residual? 50 free credits, $0.
3. Does construction improve with all 16 conventions instead of one? Verify up to 4 patterns per name on 100 names. Cost: 100 Instantly credits.
4. What share of our 1,033 domains is catch-all, and does Findymail resolve them? 10 free credits, then $49 Basic.
5. Does the LinkedIn URL lift Prospeo above name+domain on the same 100 names? 100 free credits, $0.
