# Hiring signal: contact accounts that are hiring leasing agents

**Status: parked idea, not approved to build** (Luka, 2026-10-23: "we'll implement it later … we'll probably test before we launch"). This is a wish, not a go ("no new process without Luka"). Nothing here is built.

## 1 · The idea

- An In-ICP property manager posting a **leasing agent / leasing consultant / leasing manager** job is telling us, today, that leasing capacity is a problem. That's the exact problem our 30-day leasing voice agent solves.
- Use it as **another angle**: pick accounts *because* they're hiring, and open with it ("saw you're hiring a leasing agent in Tampa").
- It works like the slow-listing signal we already run. The data picks the account, and one line speaks to it ([[outreach-copy-voice]]: data selects, curiosity speaks).

## 2 · Why job boards, not Exa (first principles)

| | Exa (our research search engine) | Job-posting data |
|---|---|---|
| Question it answers well | "What's true about *this* company?" | "**Which** companies are hiring X right now?" |
| Complete list of who's hiring | No. It sees a sample of job pages | Yes. It's the system of record for hiring |
| Posting date, title, city | Unreliable | Structured fields |
| Fit | A hook detail on accounts already picked | **Picking who to contact (a campaign)** |

- Exa today does research only (listings, hooks, opener checks, finder team-page fallback, reply-agent lookups). It does **not** find emails. Emails come from our guess + verify, then Findymail → Prospeo → Anymailfinder.
- A job source gives the hook data directly (title, city, date), so this angle needs no extra Exa spend.

## 3 · How it would slot into the batch system

1. **Pull:** query job postings for leasing titles in the US. Keep only postings from the last ~14–30 days.
2. **Match:** map each posting's employer to an account in Attio (domain first, then name + city). Keep only In-ICP accounts (niche PM, 11–250, [[icp-classification-rules]]).
3. **Stamp:** write the signal on the account: title hired for, city, posting date, source URL.
4. **Route:** the planner treats "hiring leasing" like a listing group, as either its own campaign or an opener type (decision 6.1).
5. **People:** the usual finder + email chain, same target roles ([[leasing-only-target-roles]]: C-suite, heads of leasing/ops, leasing managers; never property or community managers). Pointer asks go to the head of leasing ([[pointer-ask-targets]]).
6. **Copy:** problem-first ([[problem-first-copy]]), short company names ([[short-company-names-in-copy]]), the human-copy rules.

## 4 · Source options (none tested yet)

| Source | What we know | Billing fit ([[vendor-billing-rule]]: PAYG / prepaid only) |
|---|---|---|
| **Prospeo job-posting filter** | Included in our existing Starter plan ($49/mo), per Prospeo's plan page. **Unverified:** whether the API exposes it and what it costs per result | Already paying |
| **Apify job-board scrapers** (Indeed, LinkedIn Jobs) | Pay per result; we already have an Apify account | Usage-based on our existing plan |
| **TheirStack** | 192M jobs, 315K+ sources incl. 16K ATS; filters by company size/industry in one call; free 200 credits/mo, $59 for 1.5K; credits valid 12 months (`context/research/account-finder-vendors.md` §Class 4) | Prepaid packs, OK if not auto-renewing |
| Company careers pages | Free, but unstructured; needs a fetch + parse per account | Free |
| Exa | Fallback only, for a single account | Existing |

Earlier research (`context/research/contact-finders.md`): job postings "prove the role exists, at that firm, right now — and often name the hiring manager". That's a signal source, not a people finder.

## 5 · Test before launch

**Hand test first ([[falsify-contract-by-hand-first]]).** About 30 minutes, under $2:
1. Take 20 accounts from the In-ICP pool, a mix of 11–50 and 51–250.
2. Check each against Prospeo (job filter), one Apify job scraper and TheirStack's free tier.
3. Record how many are hiring leasing roles now, posting age, match accuracy (right company?) and cost per hit.

**Then a pilot batch,** if the hand test shows a big enough pool:
- One batch of hiring-signal accounts through the normal system, with the same bars as any batch.
- Compare reply rate against the slow-listing sales campaign.

**Go / no-go questions:**
- Pool size: how many In-ICP accounts are hiring leasing roles in a 30-day window? It needs to be enough to fill batches.
- Freshness: are postings dated, and are most under 30 days old?
- Match rate: what % of postings map cleanly to an Attio account?
- Cost per matched account vs our ~$0.18–0.23 per account today.

## 6 · Open decisions (Luka)

1. **Own campaign or opener type?** On 2026-10-06 Luka ruled "one opener, not more campaigns" ([[one-opener-not-more-campaigns]]). On 2026-10-23 he described hiring as "another campaign, another angle". Pick one before building.
2. **Which source** wins after the hand test.
3. **Window:** how fresh a posting must be (14 vs 30 days).
4. **Which accounts:** only hiring accounts we've never contacted, or also accounts already in a sequence (check cross-lane exclusion, [[cross-lane-exclusion-gap]]).

## 7 · Pointers
- Account and hiring-signal vendor landscape: `context/research/account-finder-vendors.md`
- Signal-hunting skill (hiring, job changes, intent): `lead-signals`
- Current listing-signal campaigns: `context/strategy/campaign-copy-2026-10.md`
