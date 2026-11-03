# UAE LinkedIn sourcing — 2026-11-02

## Vendor failures (flag first)

- **Gojiberry MCP** — every call (`search_leads`, `get_directory_locations`, `get_directory_industries`) returned `401 Unauthorized`. Not a credits issue — the connector itself is not authenticated. Zero usable data, zero spend. Needs a session/API-key refresh before this vendor can be used again.
- **treg MCP** — `catalog_search` worked (read-only catalog browse), but `balance`, `my_tools`, and the one `call()` I attempted (HarvestAPI LinkedIn profile search, $0.004/call) all returned `"not signed in, or this token is invalid or expired"`. treg needs `treg login` + `treg mcp install` to refresh this session's token. Zero usable data, zero spend.

Both paid/connected vendors were dead on the hand-test. I did not silently skip them — see above — and did not spend anything against either.

## What I used instead

**Exa web search (`category:people`)** — hand-tested with 10/10 usable results on the first query (UAE real estate CEOs/Founders with rich company detail: title, employee count, HQ, segment-revealing description, all in one hit). Scaled this to ~15 further queries varying by emirate (Dubai, Abu Dhabi, Sharjah, Ajman, Ras Al Khaimah, Umm Al Quwain, Fujairah) and by title/segment (CEO/Founder, Managing Director, Partner/Managing Partner, COO/GM, President/Chairman, property-management-specific, named brokerages). Exa doesn't have hard title/location filters — it's semantic search — but the result snippets already contain company LinkedIn URL, employee-count band, HQ, and a company description detailed enough to classify segment directly, so no second enrichment step was needed.

Why Exa and not the others: it was the only source that actually worked, and at ~$0.007/call (flat, regardless of result count per prior Exa billing notes) it was far cheaper than any per-profile vendor would have been even if they'd worked.

## Spend

| Vendor | Status | Spend |
|---|---|---|
| Gojiberry | Failed (401, not authenticated) | $0 |
| treg / HarvestAPI | Failed (not signed in) | $0 |
| Exa | Used — ~19 web searches | ~$0.13 |
| **Total** | | **~$0.13 of $15 cap** |

## Result

- **181 people** across **171 distinct companies** (max 2 people/company enforced; 10 companies have 2 contacts — mostly where two co-founders or two branch leads both qualified).
- All rows have a live `linkedin.com/in/...` URL (0 dropped for missing URL — any candidate without one was excluded before counting).
- Deduped by LinkedIn public identifier.

### Rows by segment
| Segment | Count |
|---|---|
| brokerage_with_leasing | 82 |
| unclear (couldn't confirm leasing/PM from the snippet in a few seconds — kept per instructions, not dropped) | 50 |
| property_management | 42 |
| holiday_home (flagged, not dropped) | 7 |

### Rows by company size band
| Band | Count |
|---|---|
| 2-10 | 108 |
| 11-250 | 61 |
| 251-1000 | 12 |

Most Dubai/UAE brokerages genuinely run as small teams (1-10 on LinkedIn), so the pool skews small despite the 11-250 preference in sourcing. Size is tagged on every row for filtering.

### Rows by title group
| Title group | Count |
|---|---|
| Founder/Co-Founder | 48 |
| CEO | 47 |
| Managing Director | 25 |
| Managing Partner | 16 |
| COO | 13 |
| Chairman/Chairwoman | 12 |
| General Manager | 8 |
| Owner | 7 |
| Partner | 3 |
| President | 2 |

### Rows by emirate
| Emirate | Count |
|---|---|
| Dubai | 126 |
| Abu Dhabi | 35 |
| Sharjah | 8 |
| Ajman | 8 |
| Umm Al Quwain | 2 |
| Ras Al Khaimah | 1 |
| Fujairah | 1 |

Dubai dominates (as expected — it's where the overwhelming majority of UAE brokerages/PM firms sit), but all 7 emirates are represented.

### 10 sample rows

| Name | Title | Company | Location | Size | Segment | LinkedIn |
|---|---|---|---|---|---|---|
| Manish Lakhwani | Founder & CEO | DNL Properties | Dubai | 20-30 | brokerage_with_leasing | linkedin.com/in/manishlakhwani |
| Ahmed Al Suwaidi | Managing Director | Dubai Residential | Dubai | 80-90 | property_management | linkedin.com/in/ahmed-al-suwaidi-a6915972 |
| Sana Baali | Managing Partner | Nova Vision Real Estate | Abu Dhabi | 1-10 | brokerage_with_leasing | linkedin.com/in/sana-baali-072254174 |
| Igor Balakhchi | COO | Livrichy Real Estate | Dubai | 40-50 | brokerage_with_leasing | linkedin.com/in/igor-balakhchi-a43b5aa5 |
| Nick Lee | Co-Founder | Aventa Realty | Dubai | 1-10 | brokerage_with_leasing | linkedin.com/in/nick-lee-01b57a109 |
| Deepu Kumar | CEO | Al Nasser Properties | Abu Dhabi | 30-40 | property_management | linkedin.com/in/deepu-kumar-0a943758 |
| Alexander Karabet | Founder & CEO | Mansions Owners Association Management | Dubai | 30-40 | property_management | linkedin.com/in/alexander-karabet |
| Faysal Karim Joni | Founder & Managing Director | Ghaimat Al Wedad Real Estate L.L.C | Dubai | 1-10 | unclear | linkedin.com/in/faysal-karim-joni-77b517400 |
| Olga Sapegina | Founder & CEO | Sape Space Real Estate Brokerage LLC | Dubai | 11-50 | unclear | ae.linkedin.com/in/olgasapegina |
| Bharat Bedi | Founder & Managing Director | Think Properties Real Estate | Dubai | 10-20 | brokerage_with_leasing | linkedin.com/in/bharatbedi |

## Notes / caveats

- Target was 300, minimum 150. Landed at **181** — above minimum, below target. Pushing further would have meant lowering the bar on title/location/industry fit (the two live vendors that could have cheaply filled the gap, Gojiberry and treg, were both broken), so I stopped at a quality-over-quantity point rather than pad the list.
- Every row came from an actual Exa search result I read — nothing invented.
- "unclear" segment (50 rows) = the company clearly does real estate (brokerage or PM) in the UAE, person/title qualifies, but the snippet didn't explicitly say "leasing" or "rental" vs. pure off-plan sales. Kept per the brief's instruction to flag rather than drop when unsure, rather than holiday_home (that flag is reserved for confirmed short-term/holiday-home operators).
- `company_domain` is blank on every row — Exa's snippets gave LinkedIn company pages, not websites, and pulling a domain per company would have meant a second lookup per company (171 of them) which wasn't worth the time for an MVP list; LinkedIn company URL is populated instead wherever Exa surfaced it.
