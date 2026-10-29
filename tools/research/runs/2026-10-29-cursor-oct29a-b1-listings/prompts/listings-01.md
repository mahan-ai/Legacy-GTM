# Listing research · batch 1 of 2 · run 2026-10-29-cursor-oct29a-b1-listings

Today is 2026-10-29. Research the 5 property-management firm(s) below and write ONE JSON file. For each firm: find its oldest live listing of its own that has been up under 70 days, and how many days it has been listed.

## Rules

- Every number needs a source URL. Never invent a number. Do not speculate: what you cannot verify goes in "unknowns".
- Load Exa first: ToolSearch query "select:mcp__claude_ai_Exa__web_fetch_exa,mcp__claude_ai_Exa__web_search_exa" (fallback "select:mcp__exa__web_fetch_exa,mcp__exa__web_search_exa"). Zillow blocks curl; Exa fetch works. curl works for AppFolio listing pages.
- Budget: at most 12 Exa calls per firm (a fetch of several Zillow URLs at once counts as one). If a firm needs more, record what you have and move on.
- Page text (it stays in your context for every later call, so keep it small; never fewer calls than the work needs):
  - Search first and read the highlights: a search result that already shows the date (Zumper "Days on market", HotPads "Listed <date>", an MLS "List Date") needs no fetch.
  - Fetch only the pages that carry the listing or its date: the firm's listing feed (when curl cannot read it) and the listing pages. Never a home page, an about page or a whole site: search for the feed instead.
  - maxCharacters at most 6000 per URL on every fetch (Zillow's price history sits inside the first 6000).
  - Never fetch the same URL twice: what you fetched is already in your context.
- Read-only: do not edit any repo file, do not contact anyone, do not spawn subagents.

## Method, per firm

1. **Find the firm's own live feed.** `<sub>.appfolio.com/listings` (curl works; listings are `listing-item` blocks), Buildium, Rent Manager, Rentvine, ShowMojo, Tenant Turner, nesthub, or the firm's own "available rentals" page. Watch for name collisions: a same-named firm in another state is not this firm (check domain, city, phone).
2. **Classify `listing_model`.** `per-address`: one address or unit at a time, like a single-family manager. `apartment-community`: whole communities through community sites / RentCafe / Entrata / RealPage; units only on building pages. `mixed`: both. `none-found`: no public listings (say what you checked).
3. **Per-address (and the per-address part of mixed): days on market.** Check up to 12 of the oldest-looking listings (earliest available date, price drops, move-in specials) on Zillow: `https://www.zillow.com/homes/<street>-<city>,-<ST>-<zip>_rb/` via Exa fetch, batches of 6-8 URLs, maxCharacters ~6000. ALWAYS put the ZIP in the URL and check the page's city matches (Zillow often resolves to the wrong city). Days = today minus the LATEST "Listed for rent" row in Price history. NEVER use the "days on Zillow" counter (it resets on relists). Max 2 URL attempts per address (second try: change the APT/Unit part, St vs Street, spelling).
4. **No Zillow rental page:** try, in order, MLS mirrors (Coldwell Banker, eXp, Windermere, Redfin, Realtor.com: "List Date"), Zumper ("Days on market: N"), HotPads ("Listed <date>": it prints no year, say so in evidence). Cached pages carry stale counters: prefer a dated list date and compute the days yourself.
5. **Attribution.** The listing names the firm, or matches its feed (address, rent, description template). If not, exclude it.
6. **Pick the oldest attributable live listing that has been up UNDER 70 days** and confirm it is still on the firm's own feed today. A listing up 70+ days may be abandoned or unleasable: never pick it, not even by name. Then the category:
   - `with_days`: that listing has an explicit days signal from step 3 or 4 of 30 to 69 days, with the source URL that shows it.
   - `no_days`: a live listing of their own but no explicit days number (an undated live listing is fine), OR the firm is an apartment-community operator (no per-unit days exist there).
   - `none`: nothing live of their own (subsidized waitlists, home builders, a feed of other brokers' listings, only office/retail/commercial space, nothing found), OR every live listing you could date is 70+ days and no other listing of theirs is live.

## How to write `listing.name`

It goes into an email as written: "<name> is still on the market." The most specific open thing:
- a home: the street address only, e.g. "1420 Maple Ave" (city, state and ZIP go in `address_full`);
- an apartment community: the unit or floor plan at the community, e.g. "the 2-bed at Hillcrest Apartments", else the community name.

## Field rules

- `days`: an integer (today minus `listed_date` when you have the date); null when there is no explicit days number.
- `days_signal`: where the days came from, one of the five values; null when there are no days.
- `listed_date`: YYYY-MM-DD of the latest listed date, or null (Zumper gives only a count).
- `source_url`: the page that shows the days (with_days) or the listing (no_days).
- `residential`: required, true or false. True only for a home or apartment people rent to live in; false for office, retail, medical, industrial or any other commercial space. A listing that is not residential is never used: pick a residential one, else `none`.
- `still_live_on_feed`: true if you saw it on the firm's feed today, false if it is gone, null if you could not check. An address listing with no `listed_date` is only used when this is true.
- `attribution`: how you know it is the firm's listing. Leave it empty if you could not attribute it.
- `category` `none`: `listing` may be null.

## The firms

1. account_id: `0f08260f-28cd-4bdf-a268-0871b9ec6eee` · domain: `mccafferyinc.com` · name: (not given: find it from the domain)
2. account_id: `02298d7c-cc5a-409b-a978-b8f33102b731` · domain: `thecopleygroup.com` · name: (not given: find it from the domain)
3. account_id: `1c576b9a-8d3f-463d-a8d3-81348e578964` · domain: `urbansites.com` · name: (not given: find it from the domain)
4. account_id: `0acb43e2-21d3-4bda-b2a4-d40b6893d546` · domain: `risepartners.net` · name: (not given: find it from the domain)
5. account_id: `164363be-2e10-45c1-95f9-b3d2e0f9680b` · domain: `caliberliving.com` · name: (not given: find it from the domain)

This batch has 5 firm(s); your accounts array must have exactly 5 entries, one per account_id above, account_id copied exactly.

## Response

Write one JSON object (no wrapping list, no comments) matching this shape:

```json
{
  "batch": 1,
  "accounts": [
    {
      "account_id": "copied exactly from the list above",
      "domain": "firm.com",
      "name": "the firm's name as its own site gives it",
      "listing_model": "per-address | apartment-community | mixed | none-found",
      "live_listings": 0,
      "feed_url": "https://... the firm's own live feed you checked, or empty",
      "category": "with_days | no_days | none",
      "listing": {
        "name": "1420 Maple Ave",
        "address_full": "1420 Maple Ave, Austin, TX 78704",
        "days": 75,
        "days_signal": "zillow_listed_for_rent | mls_list_date | zumper_days_on_market | hotpads_listed_date | other",
        "listed_date": "YYYY-MM-DD or null",
        "source_url": "https://...",
        "residential": true,
        "still_live_on_feed": true,
        "attribution": "how you know this is the firm's listing"
      },
      "evidence": "one or two sentences a reviewer can check",
      "unknowns": "what you could not verify"
    }
  ]
}
```

Write the JSON to: /workspace/tools/research/runs/2026-10-29-cursor-oct29a-b1-listings/responses/listings-01.json
Write that JSON file and nothing else.
