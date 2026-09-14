# API access: minimum spend per vendor (2026-09-11)

**Why this exists.** The prior audit asked "can credits be bought without a plan", never "does the free tier issue an API key". Enrow exposed the gap: free finds worked, no key was issued. This pass asks only the key question, plus the cheapest unlock where the answer is no.

**Method.** Find pass, then refute pass, per vendor. "Unclear" means pages disagree, or the vendor disagrees with a hands-on test.

Prospeo is already purchased (5,000 credits, one month, coupon). API access on that plan was not checked here. Confirm in the dashboard first.

## 1. Minimum spend to get an API key

| Vendor | Key on free tier | Cheapest API unlock | PAYG pack has API | Evidence | Confidence |
|---|---|---|---|---|---|
| Enrow | **Unclear.** Owner test: no. Docs: "Sign up at app.enrow.io, Click API in the left menu, Copy your API key". Pricing table has no free column. | Start, "$17/month / 1 000 Credits", recurring. "API Access" checked on Start/Pro/Scale. | Unclear. PAYG tab exists, price rendered by JS, not captured. | https://enrow.io/en/pricing, https://docs.enrow.io/authentication | Medium on $17. Low on free tier. Owner test wins. |
| Findymail | **Yes.** "Free API access on all plans." "Get your API key instantly from your dashboard after signing up." Free = "10 credits", no card. | None needed. | No pack. | https://www.findymail.com/pricing/, https://www.findymail.com/api/ | High. Two aggregators say paid-only; vendor pages win. |
| Tomba.io | **Yes.** "Full API Access on Free Plan." "Free: 25 credits/month." Rate limit "Free: 25 requests" per hour. | None needed. Next: "Startup: 5,000 credits/month ($49/month)". | Yes. "Monthly subscription or one-time credits." | https://tomba.io/solutions/for-startups, https://docs.tomba.io/faqs | High. |
| Wiza | **Unclear, leans no.** Free plan lists "20 valid emails, 5 phone numbers", no API. Newer help article: self-serve key in Settings. Older: "reach out to our customer support team" to enable. | One-time pack: "Minimum purchase: 2,000 credits. Example: 2,000 credits = $50." "no API plan required". Card on file. | Yes. | https://help.wiza.co/en/articles/13551713-how-to-purchase-api-credits, https://wiza.co/pricing | Medium. Pack is solid. Free key unresolved. |
| Anymailfinder | **Yes.** "100 free credits instantly to explore all features including single search, bulk, and API." Card verified, "not charged". Expire "After 14 days". | None needed. Next: "400 credits / mo $29 / mo". | No pack. | https://help.anymailfinder.com/en/article/how-can-i-try-anymail-finder-9w2zxw/, https://anymailfinder.com/pricing | High. One 2024 forum post claims a "250 API request limit" on trial. Unverified. |
| Icypeas | **No.** Clay docs: "API key usage is only available on paid plans. Please upgrade to access the API key." Trial "50 Free Data Enrichment Credits" is UI only. | Basic, "$19 +VAT/Month", "1,000 found emails", "API access", recurring. Credits "never expire, even if you downgrade or cancel". | No pack. | https://university.clay.com/docs/icypeas-integration-overview, https://www.icypeas.com/pricing | High. Gate documented by Clay, not verbatim on Icypeas. |
| LeadMagic | **Yes. Refuted from "no".** Find pass: key only after subscribing. Refute pass: "Sign up now to get free credits and start testing immediately." Third parties: "100 free credits on signup; no credit card required". | None needed. Cheapest paid: "Basic \| 2,000 \| $49.99" per month. Pricing page shows "$41/mo... Billed $490/year". Unresolved. | No pack. | https://leadmagic.mintlify.app/v1/introduction, https://www.explorium.ai/compare/leadmagic/ | High on free key. Low on Basic price. |
| Datagma | **Yes.** "Free $0 forever... API access... No credit card needed." Allowance "90 emails/month" on pricing page vs "Emails/year 90" on API page. | None needed. Next: "$39/mo billed annually ($49/mo month-to-month)". | No pack. | https://datagma.com/en/pricing, https://datagma.com/api/ | High on key. Unclear on allowance period. |
| Hunter.io | **Yes.** "Free for everyone. You don't need a premium Hunter plan to use our API." Free = "50 credits per month". | None needed. Next: Starter "49€/mo (34€/mo billed yearly)". | Yes. "Take a subscription just for one month and cancel." | https://hunter.io/api/discover, https://hunter.io/pricing | High. Aggregators saying paid-only cite stale numbers. |

**Refuted claims.** LeadMagic "no free tier at all" is refuted. The prior audit's Enrow "API without a plan: yes" fails the owner's test; marked unclear.

**Hands-on result, same evening: LeadMagic also requires a subscription to
enable the API.** The refute pass above was wrong; it trusted marketing text
("start testing immediately") and third-party aggregators over the product.
That is two vendors out of two tested where a page-based "free API key: yes"
failed in practice. Standing rule from here: a free-tier API claim counts only
after a hands-on signup, never from research. Treat every "yes" in the table
above as unverified until someone has held the key.

## 2. What this means for the test

**Testable for $0 (six vendors).** Findymail, Tomba, Anymailfinder, LeadMagic, Datagma, Hunter. Anymailfinder needs a card on file but is "not charged".

**Need a first payment (three vendors).**

- Enrow: "$17/month" Start. Recurring. Cancel after the test.
- Icypeas: "$19 +VAT/Month" Basic. Recurring. Credits survive cancellation.
- Wiza: "$50" one-time pack. No subscription.

**Total minimum cash to test the whole waterfall.** $17 + $19 + $50 = $86, plus VAT on Icypeas. Assumes each recurring plan is cancelled after month one.

**Caveats.**

- Wiza may issue a free key if the newer help article is current. Then the total is $36 plus VAT. Test signup before buying the pack.
- Enrow docs promise a free key. The owner got none. Do not re-test.

## 3. Recommendation

Rung labels come from the audit's vendor roster. Only Icypeas has a quoted rung claim ("Catch-All verification").

**Run the free rungs first.** Name+domain finder on all six $0 vendors. Same domain sample across all.

**Then buy the smallest set covering the three rung types.**

1. **Name+domain finder:** free vendors cover it. No purchase.
2. **LinkedIn URL finder:** Prospeo is paid. Confirm API access on that plan in the dashboard. If yes, no purchase. If no, Wiza's "$50" pack is the fallback, after checking for a free key in Settings.
3. **Catch-all aware finder:** Icypeas Basic, "$19 +VAT/Month". One month. Credits "never expire".

**Enrow.** Buy only if the free name+domain vendors underperform. $17 ceiling.

**Minimum recommended spend:** $19 plus VAT (Icypeas), assuming Prospeo's API is included. Ceiling with every fallback: $86 plus VAT.

**Open items before spending.**

- Confirm Prospeo API access on the coupon plan.
- Test Wiza free signup for a key before the pack.
- Fetch docs.enrow.io rate limits if Enrow is bought.
