# Contact-data vendor discovery, 2026-09-11

Need: verified work email (mobile optional) for ~10,000 people/month at US property-management firms, 11-250 staff. Prospeo found 19% of a 954-name residual. Also need a domain-to-staff pull to replace Instantly SuperSearch.

## 1. New vendors, quoted

Sorted by cheapest API-including paid tier. "n/a" = pack, nothing to cancel.

| Vendor | What | Inputs | Tier | Price | Credits | Billing | Cancel after 1 mo | Catch-all | Price per found | Domain-to-employees | URL | Quoted API row |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| YepAPI | Finder + domain search | name+domain, LinkedIn URL, domain | Pay-per-call | $0 minimum | none, $5 free | per call | n/a | acceptAll flag + status | $0.02/lookup | Yes, $0.003/email | yepapi.com/email-api | "Email Finder $0.02 ... POST /v1/email/finder" |
| Verifox AI | Finder + domain roster | domain, name+company, CSV | 1,000-credit pack | ~$9 | 1,000 (100 finds) | one-time, never expire | n/a | AI-confidence pass, no policy | $0.09 to $0.019 | Yes, 10 credits/reveal | verifox.ai/pricing | "packs starting at $9 ... One REST call" |
| emailfinder.dev | Live SMTP finder | name+domain, LinkedIn URL, domain, role | Starter | €19/mo | 1,000 | monthly | not seen | not seen | ~€0.019 | Yes, 5 credits (~€0.095) | emailfinder.dev | "Costs 1 credit per verified result. Not-found results are free." |
| emailapi.ai | Waterfall finder | name+domain only | 500-credit pack | $25 | 500, never expire | one-time | n/a | not seen | $0.05 to $0.0104 | No | emailapi.ai | "1 credit = 1 verified email ... Risky emails are always free." |
| LinkFinder AI | Domain/role lead finder | domain, company URL, name+company | Small pack (or Starter $49/mo) | $25 | 1,000 | one-time, no expiry | n/a | not seen | ~$0.196 (20 credits at Starter) | Yes, ~11 credits/person | linkfinderai.com/pricing | "Every plan includes full REST API access." |
| CUFinder | LinkedIn URL to email | LinkedIn URL | Lite | $49/mo | 1,000 | monthly | not seen | not seen | $0.049 | not confirmed | cufinder.io/pricing | API checkmark on Lite in compare table |
| SignalHire | Person + Search API | LinkedIn URL, email, phone, UID | Emails | $57/mo annual, $69 monthly | 12,000/mo annual, 1,000 monthly | annual or monthly | not seen | not seen | ~$0.0048/credit, ratio unclear | Company API on request, price not seen | signalhire.com/pricing | "API access" checked under Emails |
| Scrupp | Waterfall finder | name+domain, LinkedIn URL, search URL, CSV | Pro | $59/mo | 5,000, rollover | monthly; packs lack API | not seen | not seen, misses free | ~$0.024-0.047 | No | scrupp.com/price | "REST API access" on Pro/Enterprise |
| Enrichley | Role-matched finder | saved People Search | $59 plan | $59/mo | not visible, rollover | monthly, cancel anytime | yes | real-time SMTP on catch-all | 3 credits (~$0.05-0.08) | No | enrichley.com/pricing | "full API access on every tier" |
| Huntr | Search + email endpoints | name+domain, filters, LinkedIn URL | Starter | $99/mo | $120 credits | monthly + metered | not seen | not seen | $0.005/email | Yes, $0.0002 + $0.005 | tryhuntr.com/pricing | "/person-email: $0.005/found" |
| Explorium | Prospect match + contacts | prospect_id from Match Prospects | Starter | $99.99 | 2,500, 12 mo | one-time | n/a | status field: valid/invalid/catch-all | $0.08 email, $0.20 email+phone | Via Match Prospects, price not seen | explorium.ai/pricing | "Starter $99.99 2.5k Credits $0.04 per credit" |
| Bytemine | Contact graph finder | name+domain, LinkedIn URL, phone | Pro | $250/mo (inconsistent: $50, $1,000 also cited) | 15,000 | monthly, cancel anytime | yes | SMTP + catch-all detection flag | ~$0.017 | No | bytemine.ai/email-finder-api | "Pro is $250/month with 15,000 credits." |
| Crustdata | LinkedIn search + contact enrich | LinkedIn URL | Enterprise for contacts | not visible (~$95/mo third-party) | 1-5 credits/contact | credit, 6-mo validity | not seen | not seen | not visible in $ | No single call, Enterprise-gated | docs.crustdata.com/general/pricing | "/person/contact/enrich ... Enterprise plans." |
| Adapt.io | Domain contact search | domain, title, level | Custom | not visible | custom | quote | not seen | not seen | not visible | Yes (ABM upload), API custom only | adapt.io/pricing | "API Access" only on custom row |
| UpLead | Prospector API by domain | domain + title/level | Professional | not visible, annual only | custom | annual | no | not seen | ~$0.50-0.58 on non-API tiers | Yes, 1 credit/result, price not seen | uplead.com/data-api | "Full API Access" Professional only |
| SalesIntel | Verified contacts by domain | domain, name+domain+title | single plan | not visible | unlimited/user | subscription | not seen | not seen | not visible | Yes, price not seen | salesintel.io/pricing | API not a plan row |

## 2. Domain-to-people replacements for SuperSearch

Self-serve with a price:

- YepAPI Domain Search: all emails on a domain with role and seniority. $0.03 per 10 emails, $0.003/email, max 50/call. Pay-per-call, no tier.
- Verifox AI: domain in, ranked roster out, 10 credits per reveal. $0.09/email on the $9 pack, ~$0.019 at 1M credits. API + MCP on every pack.
- emailfinder.dev: up to 20 emails per domain, 5 credits each, ~€0.095/email on Starter €19/mo.
- Huntr: company-search then person-email, $0.0002 + $0.005 per person on Starter $99/mo.
- LinkFinder AI: /v1/leads/find by domain + seniority, ~11 credits/person, ~$0.108 on Starter. Starter price conflicts ($29 vs $49).
- Explorium: Match Prospects then 2 credits per email, ~$0.08 on the $99.99 pack. Match step price not seen.

Sales-gated, no public price: UpLead Prospector (Professional, annual), Adapt.io (Custom), SalesIntel, SignalHire Company API (on request), Crustdata contact enrich (Enterprise).

## 3. Practitioner signal for small local businesses

No practitioner sweep was returned. No vendor published a PM or SMB hit rate. Third-party signals in the sweeps:

- FindThatLead: 55-70% hit rate on clean US/EU lists (syncgtm.com, N unstated).
- Lead411: 96% claimed, ~80-85% in practice per third-party review.
- ScrapIn: ~23% valid email find rate per two independent reviews.
- Nymeria: 30-40% bounce concerns (SyncGTM), 6 G2 reviews.
- Swordfish: real cost $2.40-3.20 per verified contact after fair-use caps (fullenrich.com).

Favoured: finders that charge only on a verified hit (YepAPI, emailfinder.dev, emailapi.ai, Verifox, Enrichley) and explicit catch-all flags (YepAPI, Explorium, Bytemine). Static databases with vendor-only claims are unproven here. Every candidate needs the same residual test Prospeo got.

## 4. Buy candidates for the test

Each adds something Prospeo lacks. Cash covers one month against the 954 residual.

1. YepAPI. Adds domain search and a catch-all flag. Pure pay-per-call. 954 finder calls at $0.02 = $19.08, plus 100 domain pulls at $0.15 max = $15. Total about $34, minus $5 free credit. https://www.yepapi.com/email-api
2. Verifox AI. Adds domain-to-roster and an AI pass on catch-all domains. Verifox ONE $79/mo gives 15,000 credits = 1,500 reveals, covers 954 with room for roster pulls. Total $79. https://verifox.ai/pricing
3. Explorium. Adds mobiles with an explicit catch-all status. Starter pack $99.99 = 2,500 credits = 500 email+phone contacts or 1,250 email-only. Total $99.99, valid 12 months. https://www.explorium.ai/pricing/
4. Huntr. Adds a metered domain-to-staff flow with BounceBan-verified emails. Starter $99/mo includes $120 credits; 954 person-email calls = $4.77. Total $99. https://tryhuntr.com/pricing

Alternate for pay-per-lead data with a bounce credit-back: BookYourData, $99 for 250 credits, API on all paid tiers, 97% deliverability guarantee. https://www.bookyourdata.com/pricing

All four: about $312. Flags: Bytemine's three conflicting prices, LinkFinder's two Starter prices, and every "not visible" tier means a sales call, not a checkout.
