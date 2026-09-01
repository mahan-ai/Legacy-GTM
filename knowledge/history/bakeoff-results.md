# Bake-off results — can we get from 1.5 to 10 people per company?

Run 2026-08-13 against **40 real in-ICP PM accounts from Attio**, deliberately
the ones holding the fewest people (20 at `11-50`, 20 at `51-250`). Same sample
through both arms. Scored against the **29 L1–L4 target roles** in
`knowledge/sourcing/target-roles.md`; L0 roles do not count.

**A person counts as USABLE only if:** named human · has a LinkedIn URL · holds a
**current** role · at the **target company** · mapping to one of the 29 targets.

---

## Headline: yes, and by more than the target

| Arm | Band | n | People found | Usable (target roles) | **Usable / company** |
|---|---|---|---|---|---|
| **Exa** | 11-50 | 19 | 266 | 180 (68%) | **9.5** |
| **Exa** | 51-250 | 20 | 545 | 365 (67%) | **18.2** |
| **Exa** | *all* | 39 | 811 | **545** | **14.0** |
| **Apify** | 11-50 | 9 | 201 | 115 (57%) | **12.8** |

**526 of the 545 Exa finds are net-new** — only 3.5% already sit in Attio.
Only **1 of 40** companies returned nothing from Exa (`303rent.com`) — and Apify
found 15 usable people there.

## The two sources find different people

Head-to-head on the 9 companies where both ran (all `11-50`):

```
per company     Exa 7.8      Apify 12.3      UNION 15.4
name overlap    42 of 70 shared = 60%
union lift      1.25x over the better single source
```

They agree on about six in ten and each finds a distinct 40%. **Running both
beats running either.**

## Cost, measured not estimated

| | Spend | Usable people | **Cost per usable person** |
|---|---|---|---|
| **Exa** — 120 queries + 40 company lookups | **$2.92** | 545 | **$0.0054** |
| **Apify** — ~10 runs, Short mode | **$0.09** | 115 | **$0.0008** |

Exa is $0.024/query at `numResults=25` (base $0.007 + 15 extra results).

### Extrapolated to all 904 in-ICP accounts

```
Exa alone     ~$66     ≈12,300 usable   ≈11,900 net-new
Apify alone   ~$98     (+ paid plan)    higher yield at 11-50
Both          ~$165    ≈1.25x the people
```

**You need +7,703. Exa alone clears it.**

## Answers to the four tests

**1 · Overlap — do 3 queries return 3 different sets?** Yes, with real but
partial repetition. 1,420 per-query hits collapsed to **811 unique people —
a 1.75x duplication factor**. Each extra query pays for itself.

**2 · Does it work below 50 employees?** Yes. 9.5/company from Exa, 12.8 from
Apify, 15.4 combined. I predicted 6–7 and called 10 "above the ceiling."

**3 · Account quality.** Exa resolved a real company name for **40 of 40**
domains — which matters because **79% of your in-ICP companies have the domain
as their name** in Attio. Visible mis-resolutions: `acmhoa.com` → "Lakewood
Realty Co" (wrong), `12oaks.com` → "12 Oaks Senior Living" and
`ajbconsulting.biz` → "AJB Consulting" (possibly not PM firms).

**4 · Free alternatives.** Not run — no Apollo key.

---

## Three things I had wrong

1. **"10 per company at 11-50 is above the ceiling; realistic is 6–7."**
   Measured 9.5 / 12.8 / 15.4. Wrong.
2. **"Maintenance and finance — ~26,000 people with no good source."**
   Exa returned 43 maintenance + 40 finance across 39 companies; Apify 10 + 9
   across 9. Both land at ~2.1 per company. Wrong.
3. **"Exa's benchmark doesn't cover this ICP, so treat it as unknown."**
   It works here — 67–68% of everything it returns is an on-target role.

## Role mix returned (Exa, 545 usable)

```
Property Management 281   ·  C-Suite 140  ·  Maintenance 43
Finance 40                ·  Leasing 34   ·  Business Development 7

top roles: Property Manager 193 · CEO/President 99 · Regional Manager 45
           Maintenance Supervisor 33 · Leasing Agent 27 · Owner 26
           Controller 20 · Property Accountant 17
```

Business Development is the thin one — 7 across 39 companies against a TAM
expectation of ~5,400 in-ICP. Worth a dedicated query cluster.

---

## Blockers found — all real, all measured

| # | Blocker | Impact |
|---|---|---|
| 1 | **Apify free tier = 10 runs total**, and 25 items per run | Cut the Apify arm off at 10 of 20 companies. Scale needs a paid plan |
| 2 | Apify returns **obfuscated LinkedIn URNs** (`/in/ACwAAD1Vs...`), not public slugs | Fine for dedupe; may not resolve in an email waterfall |
| 3 | **79% of in-ICP companies have no real name** in Attio | Breaks name-based queries. Fixed by an Exa company lookup first ($0.007/co) |
| 4 | Company matching by **name** is the precision risk — 36% of matches came only via the resolved name | Mostly my matcher being strict on abbreviations (`accessmgt` → "Access Management Group"), but `acmhoa.com` was genuinely wrong |
| 5 | Apify "all at once" mode caps at 20 companies and degrades above 10 | Must run one company per run |

**Design conclusion from #3 and #4:** join on the **LinkedIn company URL**, not
the company name. Attio already holds it for **892 of 904** accounts, and Apify
returns `companyLinkedinUrl` on every position. That removes the whole
name-matching failure class.

## What still isn't tested

1. **Apollo** (0-credit people search) — no key.
2. Whether a 4th or 5th query cluster keeps adding people or flattens.
3. Title accuracy — I trusted the returned `title` string without spot-checking
   against the live profile.
4. Whether Apify's yield holds at `51-250` — the free-run cap meant every Apify
   company was `11-50`.
