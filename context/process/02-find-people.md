# 2 · Find people

**Job:** find the target personas at an ICP account once, and bank them in
Attio without emails. Emails come later, and only for the people the
planner picks to go live (`04-decision-layer.md`, contact step C4).

**State (2026-10-05):** built as `python3 -m tools.finder find`
(`tools/finder/CLAUDE.md`, build spec `15-process-upgrade-build.md`, design
`../outbound-2026-10.html` tab 2). Every number below was measured on the
pinned 25-account cohort on 2026-10-05. The account identity fix (the
firm's own name and LinkedIn page, `16-account-identity-build.md`, C8/C9)
is part of `find` since 2026-10-05.

## Personas (Luka, 2026-10-05)

| Persona | Level | Who | Not included |
|---|---|---|---|
| C-suite | L4 | any department: Owner, Co-owner, Founder, Co-founder, President, CEO, COO, CFO, any Chief X Officer, Principal / Managing Partner / Managing Member of the firm, Broker-Owner, Designated or Managing Broker | franchise owners of separate locations, look-alike companies, side businesses, board members and advisors, title noise ("Talent Acquisition Partner", "Business Partner", "Development Partner") |
| Head of leasing | L3 | VP / Director / Head of Leasing | |
| Head of operations | L3 | general operations heads only: VP / SVP / EVP / Director / Head of Operations, regional variants | heads of property management, and heads of every other department |
| Leasing manager | L2 | leasing manager, leasing team lead | |
| Leasing agent | L1 | leasing agent, consultant, specialist, professional | |

The definitions live in `tools/finder/personas.json`. Changing who counts
as a persona (a title rule, an exclusion pattern, the best-first order) is
an edit to that file, not code. Adding, renaming or dropping a persona is a
contract change across the finder, ingest, the planner and Attio
(`tools/finder/CLAUDE.md`). The planner reads the same rules through
`persona_for_title` (C7) to label people banked before this build, and
ranks best-first inside a persona through `title_priority` (C6).

## Inputs and outputs

| In | Out |
|---|---|
| accounts: a file of domains or Attio record ids, or one `--account DOMAIN`; each needs its Attio company with a LinkedIn page and a website | `tools/finder/runs/<date>-<label>-people.csv`: one row per person, columns `first_name, last_name, full_name, job_title, linkedin, company_domain, company_name, persona, target_level, role_type, found_via, source_list`; no email columns |
| | `tools/finder/runs/<date>-<label>-accounts.csv`: `record_id, company_domain, people_found, attio_name, site_name, name_action, attio_linkedin, linkedin, linkedin_action` for every account searched, zero included; an account where any source could not run (a budget stop, a failed pull, no model, an Exa or model error) is left out so it is searched again, while the people its other sources found are still banked (2026-10-08). The last six columns are the identity corrections ingest writes (C10) |
| | the ledgered run report `tools/finder/runs/<date>-<label>.json` |
| `python3 -m tools.finder identity --accounts-file PATH --label L` (free: homepages only) | `tools/finder/runs/<date>-<label>-identity.csv`: `record_id, company_domain, attio_name, site_name, name_source, name_action, attio_linkedin, linkedin, linkedin_source, linkedin_action, detail`, plus its ledgered report; prints the name changes it proposes |

The exact file contract is C1 in `15-process-upgrade-build.md`. What happens
next is specified there too, not here:

- **Banking (C2, `tools/ingest`).** The people CSV goes into Attio as banked
  people with persona, `found_via` and no email. Every account in the
  accounts CSV gets `people_found_at = today`, so it is never searched twice.
- **Contact (C4, `python3 -m tools.finder contact`).** Email convention, the
  finder waterfall and the verifier run for the planner's picks only.

## The stations

| # | Station | What happens |
|---|---|---|
| 1 | Account | read the account from Attio by domain, and the people Attio already holds there; it needs a company LinkedIn page and a website |
| 2 | Identity | fetch the homepage once (the website step reuses it) and read the firm's own name and LinkedIn link off it; free, every account passes. The name the label model and the team-page Exa search use comes from here |
| 3 | LinkedIn | four persona pulls on Apify (`harvestapi~linkedin-company-employees`, Short mode), one run per company per pull, all launched at once, current employees only. When all four answer empty, or there is no page, one repair looks for the right page (the homepage link, else one Exa company search, $0.007) and runs the four pulls once more on a different page |
| 4 | Website | fetch the firm's own `/about`, `/team`, `/our-team`, `/leadership`, `/about-us`, `/who-we-are`, `/company`, `/meet-our-team`, `/meet-the-team`, `/staff`, `/our-staff`, `/contact-us`, `/contact` (the last six added 2026-10-05: Archway's team and CCL's staff were on `/meet-our-team/` and `/contact-us/`); one Exa site search when none of them names people |
| 5 | Extract | the cheap model copies name + title from the page text; anything not written verbatim on the page, or a title that is not next to its name, is stopped |
| 6 | Label | rules from `personas.json` decide the persona or the exclusion; the cheap model only sees titles the rules cannot decide and the owner titles that need a company check, and it reads the account as "<Attio name>, which calls itself <site name> on its website" when the Attio name is not the firm's. A row the model does not answer is never banked on a guess |
| 7 | Merge | dedupe across sources by LinkedIn URL, else normalised full name, else one other spelling of it ("Tom" / "Thomas"); a LinkedIn URN is swapped for the public LinkedIn URL Attio already holds for that person; `found_via` records every source that saw the person |
| 8 | Result | the two CSVs and the report; an account where a source failed or the model left rows unanswered is left out of the accounts CSV, so it is searched again |

The four LinkedIn pulls, as tuned on 2026-10-05
(`tools/finder/runs/2026-10-05-persona-filter-runs.json`, `recommended`):

| Pull | Filter | Finds |
|---|---|---|
| E | seniority CXO (310) + Owner/Partner (320) | most C-suite |
| L | title contains "Leasing" | every leasing persona |
| O | seniority VP (300) + Director (220) AND title "Operations" | heads of operations |
| X | owner titles (Owner, President, CEO, CFO, Chief, Founder, Designated / Managing Broker, Broker/Owner, Partner, Principal, ...), excluding seniority 310/320 | owners LinkedIn does not tag as CXO; never pays twice for E's people |

## Measured evidence (2026-10-05, 25 accounts)

Truth set: `tools/finder/runs/2026-10-05-deep-merged.json`, every executive
found by four sources and checked by hand (87 executives, 63 of them
findable on LinkedIn; 26 findable heads or managers of leasing; 22 findable
heads of operations).

**LinkedIn filter tuning.**

| Run | Pulls | Profiles paid | $ per account | Exec recall | Leasing recall | Ops-head recall | Precision |
|---|---|---|---|---|---|---|---|
| 1 | E + L | 411 | 0.08 | 52/63 | 24/26 | 2/22 | 0.90 |
| 2 | E + L + X + O (O also matched "Property Management") | 639 | 0.14 | **57/63** | 24/26 | 20/22 | 0.64 |
| 3 | run 2, X excluding VP/Assistant/Board titles, O on "Operations" only | 483 | 0.13 | 52/63 | 24/26 | 20/22 | 0.81 |

- **Recommended set:** E, L and O from run 3, X from run 2. Excluding "Vice
  President" from X cost 5 executives to save 126 profiles, so X stays
  unexcluded. Estimated ~614 profiles per 25 accounts, **about $0.14 an
  account**. The combination was not run as one batch; each pull's
  behaviour was measured in runs 2 and 3.
- **Leasing supply is far larger than the old roster showed.** The L pull
  returned 230 leasing people who were not in the truth set, because the
  50-profile roster of 2026-09 cut them off.

**Team pages.** The firm's own team / about / leadership pages found **31
of the 45 executives** the old finder missed; **8 of them nowhere else**.
24 of 25 firms had a usable page (`2026-10-05-deep-website.json`).

**Labelling.** Persona rules removed **65 false executives** on 10-05:
franchise owners of separate locations 18, look-alike companies 17, title
noise 8, senior titles outside the persona list 7 (Managing Director,
Development Partner), board and advisors 7, not current 5, side businesses
3. Executives are kept whatever their department: the old function map
dropped CFO, CMO, Broker/Owner and Designated Broker.

## Account identity (2026-10-05)

**Why.** On the 50 proof accounts, 13 Attio names were a building or a
parent brand from the Google Maps import ("Highland Ridge Apartments" for
irtliving.com), so the label model compared real staff with the wrong firm
and stopped 41 of them `label:different_company`. 2 accounts had another
firm's LinkedIn page, so every pull came back empty.

**The rule** (C8, `tools/finder/identity.py`). A name is verified when one of
its words (3+ characters, not an industry word like property, management,
realty, apartments) is a word of the domain, run-together domains included
(`irtliving` holds `irt`; a word buried inside another, like "now" in
snowdenproperties, does not count). Attio's name is replaced only when it
is NOT verified, the homepage does not write it either, and a homepage name
that reads as a firm's IS verified: a good name is never shortened, and a
person ("Emily Kelley") or a call to action ("Apply Now") is never written.
When nothing verifies, nothing is written and the run lists the account for
a human. Homepage names come from `og:site_name`, JSON-LD organisation
names and the page title, with page names ("Home"), service phrases and
places ("Property Management Raleigh NC") dropped.

**Free check on the 50 proof accounts.** First run
(`runs/2026-10-05-identity-accept-{1,2}.json`): 3 names to write, 36 kept,
11 for a human. An adversarial review then found the rule could replace a
right name with a city's SEO title ("Raleigh Property Management" over "KRS
Property Management"), a person's name or "Apply Now"; after the fix
(`runs/2026-10-05-identity-review-{1,2}.json`): **2 names to write** (IRT
Living, New Hope Housing), 43 kept, 5 for a human. BMG Texas is no longer
written: the site's own og:site_name is "Bay Management Group Texas", the
Attio firm. The fix itself reaches Attio through the bank (C10), never from
the finder.

## Why this order

- **Pay for names only of the personas we contact.** The 2026-09 roster
  paid for any staff member up to 50 an account, and 31% of its titles
  mapped to nothing. Persona filters make LinkedIn return mostly target
  titles (precision 0.64 to 0.90 above).
- **Two sources, because neither is complete.** LinkedIn misses owners who
  never list the firm; the team page misses staff the site does not name.
- **Rules before the model.** A rule is written down and reviewable; the
  model is only asked about the titles the rules cannot decide.
- **Contact data only for picks** (decisions 2026-10-05). Email lookup is
  the per-person cost that scales with everyone found, and most people
  found are not sequenced in a given cycle. People are found once per
  account; a later cycle pays only for the picked people's emails.

## Open

1. **Persona replay numbers.** `python3 -m tools.finder.persona --replay`
   labels the stored 10-05 people offline and prints executive recall and
   precision against the truth set (the 81 truth executives the LinkedIn or
   website sources found). With the cheap model (2026-10-05, after the
   review fixes, $0.003 of model spend): recall **70/81 (86%)**, precision
   **66%**. Below the 90% target, and why:
   - 7 of the 11 misses have no title in either source and 2 are website
     rows with a first name only ("Daniel", "Tom" at houst.com); no
     labeller can bank them.
   - 1 is a scoring artifact: the truth file spells "Basil Donnelly NY";
     the website row is labelled C-suite.
   - 2 are "Vice President of Commercial Real Estate" titles; the persona
     table does not include department VPs, so `not_target` is the spec.
   - Precision is the rules' own: the stored files carry no profile
     company, so the model's company check cannot see franchise locations
     and look-alike firms in the replay and confirms them. It is measured
     only on a live find.
   - Without the model (`--no-model`), check rows are not banked: recall
     59/81, precision 92%.
2. **Public records** (BBB, state licenses) found 23 new executives on
   10-05, 6 nowhere else. Deferred by Luka (decisions 2026-10-05).
3. **C-suite priority order** inside `personas.json` (which title goes first
   when an account has several executives) is a first draft; Luka to
   confirm.
4. **Identity: accounts left for a human** (2026-10-05 free check, after
   the review fix). Short brand names do not verify ("3L Living" for
   3lliving.com, Attio "820 Michigan"; "AG Living" for aglivingapts.com:
   "3l" and "ag" are under 3 characters). realestate-elevated.com names a
   person ("Emily Kelley"). robbinspropertyllc.com and jewishhomelife.org
   answer the fetch with 403. chicagoapartmentfinders.com is now kept, not
   listed: its homepage titles itself "Coldwell Banker Rental Division",
   the Attio parent brand, so the site confirms the Attio name.
5. **Identity: a city is not told from a brand.** "Raleigh Property
   Management" on raleighproperty.management reads exactly like "Archway
   Communities" on archwaycommunities.org. When the homepage names the
   Attio firm anywhere, the Attio name is kept; when Attio holds a
   building name, the domain holds a city and the homepage never names the
   firm, the city's SEO title can still be written. Closing it needs place
   knowledge (a list of US places, or the Attio company's location): Luka's
   call.

## History: the email-first finder (2026-09)

The `run` path in `tools/finder` (still in the repo for history and
replays) found people and their emails in one pass: roster, rank,
convention, finders, verify. It was measured on 50 held accounts on
2026-09-10 and 09-11 (`../research/people-finder-bakeoff-2026-09-10.md`).
The finder waterfall and the verifier live on in the contact step (C4).

| Step | Provider | What happens | Measured |
|---|---|---|---|
| 1. Roster | Apify `harvestapi/linkedin-company-employees`, Short mode | company LinkedIn URL in, staff out with name, title, location, obfuscated LinkedIn URN | ~30 per account, 43 of 48 accounts covered, $0.07 per account |
| 2. Classify and rank | `tools/ingest/enrich.py` | title to L1 to L4 and function (the **slice**); pick ~4 to 10 per account | L4 8%, L3 16%, L2 11%, L1 34% of a roster, 31% unmapped titles |
| 3. Resolve and check | Apify `harvestapi/linkedin-profile-scraper` | URN to public LinkedIn URL plus current employer; leavers dropped | 10 of 10 resolved, $0.004 each, caught one leaver |
| 4. Convention | our code | learn the domain's email pattern, build the rest, verify | 46% of roster names where a pattern is known; 11% by blind guessing |
| 5. Finders, pay-on-found | Findymail, then Prospeo, then Anymailfinder | name + domain + slug in, verified address out; a miss costs nothing | 20%, 19%, 18% on the hard residual; two vendors reach 21%, not 29% |
| 6. Verify | Apify `vulnv/email-validator` | every address; catch-all domains get their own state | 217 of 218 agreement with Instantly's verifier, $0.002 |
| 7. Hand off | CSV into `tools/ingest` | everyone, with or without email | 10 rows in 113 s |

Lessons kept from that design:

- **Names must be precise before any paid email step.** Roster names
  verified at 46% by convention, Exa people-search names at 13%.
- **Free before paid.** Convention plus verification produced more verified
  emails than any vendor, at a fraction of the cost.
- **Cheapest pay-on-found first.** Misses are free, so order only decides
  who gets paid for overlapping finds.
- **Apify's own email mode is out for our band.** 67% address rate on large
  firms, 3% at the company domain on 11-50 staff firms.

What 1,000 ranked names became on a first run:

| Rung | In | Found | Left | Cost |
|---|---|---|---|---|
| Pre-check, slug, employer | 1,000 | | 930 | $4 |
| Convention | 930 | 215 | 715 | $1 |
| Findymail | 715 | 143 | 572 | $7 |
| Prospeo | 572 | ~46 (8% incremental, haircut) | 526 | $1 |
| Anymailfinder | 526 | ~26 (5% incremental, haircut) | 500 | $2 |
| Verify | 430 | 417 pass, ~65 on catch-all domains | | $1 |

About 350 send-ready, 65 catch-all, 585 without an email, $16.

On 2026-09-15 the bench was widened (3 per function x level, 12 an account):
on the pinned 25-account cohort, emailable contacts went from 2.0 to 8.4 an
account, $0.020 per emailable contact (`context/history/finder-build-history.md`, "the rank-cap postmortem").

Providers as decided 2026-09-14:

| Provider | Role | Plan | Evidence |
|---|---|---|---|
| Apify | roster, URN resolve, verification | usage-billed, STARTER | measured |
| Prospeo | finder rung, returns the public slug free, mobiles | 5,000 credits to ~Oct 11, then Starter $49 | 19% on the residual, 97% verify |
| Findymail | finder rung, catch-all aware, refund | Business $249, 15,000 finds + 15,000 verifier credits a month | 20% on the same names |
| Anymailfinder | third rung, on probation | $29 / 400 now | 18% |
| GetProspect, Hunter, Tomba, Wiza, YepAPI, Verifox, Icypeas, Enrow | tail options | not bought | `../research/free-tier-api-access-2026-09-11.md`, `paid-api-entry-tiers-2026-09-11.md` |

Rule learned twice the hard way: a vendor's free tier includes an API key
only when a hands-on signup proves it.
