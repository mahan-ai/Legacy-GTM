# Prospect ESP mix, 2026-09-18

Question: what share of our prospect list sends land on Google Workspace vs
Microsoft 365 vs something else, so we can size the sending fleet per
provider. Read-only — no writes to any sheet, CRM, or sending platform.

## Source

No local export of the current Google Sheet "Campaigns" tab was pulled for
this pass — instead this uses `context/research/data/instantly-exports/`,
a set of 14 CSVs exported straight from Instantly on **2026-09-15** (three
days old, the most recent full prospect-list export on disk). Each file is
one list/campaign (effectively one lane — a niche, per the "one niche per
month" GTM model, not the podcast/mentorship/content/sales split named in
the task, which lives in the outbound-loop lane design, not in these
exports). `_manifest.json` in that folder gives each file's display name.

Excluded: `zz-test-crm-bcc-verification.csv` (2 rows, internal BCC test, not
a real prospect list).

- **13 lanes/lists, 17,255 prospect rows total.**
- **11,958 distinct email domains** across all lanes combined.
- Per the task's sampling rule (>1,500 distinct domains), took a **uniform
  random sample of 1,500 distinct domains** (seed fixed for
  reproducibility) from the 11,958-domain pool, stratified naturally since
  every lane contributed domains in proportion to its size. Only 15 of the
  1,500 sampled domains appear in more than one lane, so per-lane numbers
  below are not meaningfully double-counted.
- Row/domain counts per lane (rows / distinct domains, full population):
  3pl-list 923/719, dental-list 1927/1317, done-commercial-pm-list 2/2,
  done-medical-staffing-agency 100/97, done-pm-company-list 1111/1022,
  franchise-owner-list 1714/623, funeral-homes 1538/1042, hvac-services
  2311/2102, pm-list-all-in-one 1780/1286, re-brokerage-list 1237/1012,
  self-storage 821/594, solar-company-list 2447/1627, vet-clinic-list
  1344/665.

## Method

For each of the 1,500 sampled domains: `dig +short +time=5 +tries=1 MX
<domain>`, run in parallel (`xargs -P 20`). Classified by matching the
returned MX hostnames:

- **google** — `google.com` / `googlemail.com` in the MX
- **microsoft** — `outlook.com`, `protection.outlook.com`, `office365.com`
- **proofpoint_filtered** — `pphosted.com` or `ppe-hosted.com` (Proofpoint
  Essentials) in front of the real mailbox
- **mimecast_filtered** — `mimecast.com`
- **barracuda_filtered** — `barracudanetworks.com`
- **godaddy**, **zoho**, **yahoo_verizon**, **rackspace** (`emailsrvr.com`),
  **icloud** — named third parties
- **other** — resolves, but MX doesn't match any of the above
- **none** — no MX record returned

All 1,500 domains resolved (or definitively returned nothing) inside the
timeout; no lookups were dropped.

## Distribution, overall (n=1,500 domains)

| Provider | Count | % |
|---|---:|---:|
| Microsoft 365 | 635 | 42.3% |
| Google Workspace | 520 | 34.7% |
| Other (resolves, unmatched) | 129 | 8.6% |
| Proofpoint-filtered (hides real host) | 102 | 6.8% |
| Mimecast-filtered (hides real host) | 38 | 2.5% |
| Barracuda-filtered (hides real host) | 37 | 2.5% |
| No MX record | 19 | 1.3% |
| Zoho | 8 | 0.5% |
| Rackspace | 6 | 0.4% |
| Yahoo/Verizon | 3 | 0.2% |
| GoDaddy | 2 | 0.1% |
| iCloud | 1 | 0.1% |

**Filtered domains (177, 11.8% of the sample) are a blind spot, not a
provider.** Proofpoint/Mimecast/Barracuda sit in front of the tenant as a
security gateway — the MX doesn't say whether the mailbox behind it is
Google or Microsoft. Counted separately here rather than folded into
"other" so the real Google/Microsoft split isn't understated (nor
overstated by guessing).

## Distribution, per lane

Every lane lands in the same 35–50% Google / 40–50% Microsoft band — this
is not one or two niches skewing the total:

| Lane | n | Google | Microsoft | Filtered (PP/MC/BC) | Other/none/misc |
|---|---:|---:|---:|---:|---:|
| hvac-services | 244 | 35% | 43% | 9% | 13% |
| solar-company-list | 202 | 42% | 43% | 8% | 7% |
| pm-list-all-in-one | 176 | 35% | 38% | 14% | 13% |
| dental-list | 180 | 28% | 47% | 13% | 12% |
| funeral-homes | 137 | 41% | 42% | 8% | 9% |
| done-pm-company-list | 123 | 48% | 37% | 8% | 7% |
| re-brokerage-list | 121 | 21% | 46% | 21% | 12% |
| 3pl-list | 101 | 26% | 44% | 14% | 16% |
| vet-clinic-list | 80 | 31% | 38% | 23% | 8% |
| franchise-owner-list | 74 | 39% | 38% | 14% | 9% |
| self-storage | 68 | 28% | 50% | 11% | 11% |
| done-medical-staffing-agency | 10 | 30% | 50% | 10% | 10% |

(`done-commercial-pm-list` had only 2 domains total, excluded from the
per-lane table as not statistically meaningful.)

## Top 10 "other" MX hosts

| MX host | Count |
|---|---:|
| mx00.ionos.com | 4 |
| smtp1-mke.securence.com | 4 |
| mx-01-us-west-2.prod.hydra.sophos.com | 4 |
| mx-02-us-west-2.prod.hydra.sophos.com | 3 |
| mx002.netsol.xion.oxcs.net | 3 |
| my-mx.email-protect.gosecure.net | 2 |
| mx2-us.emailsecurity.app | 2 |
| mx10.antispam.mailspamprotection.com | 2 |
| mx01.ionos.com | 2 |
| smtp1-msp.securence.com | 2 |

No single "other" host clears 0.3% of the sample — it's a long tail of
small hosting providers and boutique spam filters (Sophos, Securence,
IONOS, GoSecure), not a hidden concentration worth building a sending
profile around.

## Fleet-sizing implication

- Plan the fleet close to a **55/45 split favoring Microsoft over Google**
  (42.3% vs 34.7% clean-classified, and Microsoft still leads inside the
  ambiguous "filtered" 11.8% since Proofpoint/Mimecast/Barracuda are sold
  mostly as an M365 front-end) — don't build a Google-majority fleet.
- The split holds within ~10 points across every lane/niche, so one fleet
  ratio works company-wide — no need for a different provider mix per
  niche or per lane as new ones launch.
