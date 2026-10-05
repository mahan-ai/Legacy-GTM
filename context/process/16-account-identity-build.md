# 16 · Account identity fix (2026-10-05)

Luka: "can we introduce this fix in the default process so we dont waste accounts" → "go, with a swarm of agents please. yes fix." (decisions.md 2026-10-05, "Accounts with nobody found are marked in Attio" and this file).

## Why

Evidence from the 50 proof accounts (`tools/finder/runs/2026-10-05-proof*-find.json`, `context/process/loop-ledger.md` 2026-10-05 18:18):

- 41 people were stopped `label:different_company` on 19 of 50 accounts. The label model compares a person's LinkedIn employer to the account's Attio NAME, and 13 of 50 Attio names are a building or a parent brand from the Google Maps import ("Highland Ridge Apartments" for irtliving.com, "The Parq at Cross Creek" for robbinspropertyllc.com, "Coldwell Banker Realty Rental Division-Hyde Park" for chicagoapartmentfinders.com, "Mosaic Campus Apartments" for archwaycommunities.org). Real staff are thrown out.
- 2 of 50 had another firm's LinkedIn page (artisanproperties.com had Atesian Properties; cclmanagement.com had CCI Management, Maryland). All four pulls came back empty, or returned the other firm's people.
- Team pages at `/meet-our-team/` and `/contact-us/` were missed (paths added 2026-10-05, `6381f27`).

## The fix (three parts, all inside the existing find → bank chain)

1. **Identity station (free).** Before the LinkedIn pulls, read the firm's homepage once (the website reader reuses it) and take the firm's own name as the site writes it, plus any LinkedIn company link on the page.
2. **Labelling sees the site's name.** The label model's `account` text carries both names, so a building name in Attio no longer rejects real staff. The team-page Exa query uses the site name too.
3. **Repair on empty (about $0.07 per empty account).** When all four pulls of an account answer empty (or the account has no company LinkedIn page), look for the right page: the homepage link first (free), else one Exa company search by domain ($0.007). If a different page is found, run the four pulls once more on it. Never more than one repair per account per run.
4. **Corrections reach Attio through the bank (C2).** The finder never writes Attio. The accounts CSV carries the corrections; the ingest stamp writes them under `--apply`: the company `name` when the identity station says `write`, the company `linkedin` when the repair found a different page. A separate identity-only ingest run backfills names for accounts already searched.

## Contracts

**C8 · `tools/finder/identity.py`** (pure functions + one Exa call; no Attio)

```python
@dataclass
class Identity:
    domain: str
    attio_name: str | None
    site_name: str | None        # the firm's own name, copied VERBATIM from its homepage
    name_source: str | None      # 'og_site_name' | 'json_ld' | 'title' | None
    name_action: str             # 'write' | 'keep' | 'unverified'
    attio_linkedin: str | None
    linkedin: str | None         # the company page the pulls use
    linkedin_source: str | None  # 'attio' | 'homepage' | 'exa' | None
    linkedin_action: str         # 'write' | 'keep' | 'none'
    detail: str = ''

def site_identity(account: Account, home: Page | None) -> Identity
def repair_linkedin(account: Account, identity: Identity, home: Page | None, *, transport, api_key: str | None, config: dict) -> tuple[Identity, float]
def label_account_text(account: Account, identity: Identity | None) -> str
```

Name rules (decide `name_action`):

- Candidates, in order: `og:site_name`; a JSON-LD `name` on an Organization / LocalBusiness / RealEstateAgent / Corporation node; the `<title>` split on `|`, `–`, `—`, ` - `, `:`, `•`, with generic segments dropped ("Home", "Welcome", "Homepage", segments that are only a location or a service phrase like "Property Management in Beaufort SC").
- A name is **verified** when it shares a meaningful token (3+ letters, not a stop word like property / management / realty / apartments / group / inc / llc / the) with the domain label, also matching a token inside a run-together domain (`irtliving` holds `irt` and `living`; `texasbmg` holds `bmg`).
- `write` only when the Attio name is NOT verified against the domain AND a site candidate IS. This targets exactly "building or parent name instead of the firm" and never rewrites a good name into a shorter one ("Robbins Property Associates LLC" stays).
- `unverified` when neither the Attio name nor any site candidate verifies (a human looks; the report lists them). Nothing is written.
- `keep` otherwise. The written name is the candidate verbatim, trimmed, 2–80 characters, never a URL, never all-lowercase domain text.

LinkedIn rules (decide `linkedin_action`):

- Normal run: the pulls use the Attio page; the homepage link is used only when Attio has none (`linkedin_source 'homepage'`, `write`).
- Repair (only when all four pulls answered empty, or `linkedin:no_company_linkedin`): exactly one distinct `linkedin.com/company/...` link on the homepage → use it; else one Exa search `{"query": <domain>, "category": "company", "numResults": 3, "contents": {"text": {"maxCharacters": 1500}}}` and take the result whose `url` bare domain equals the account domain; its LinkedIn is the `linkedin.com/company/<slug>` in the result text (verified live 2026-10-05: artisanproperties.com → `linkedin.com/company/artisan-properties`; cclmanagement.com → `cci-management`, the wrong page Attio already had, so no change). A page equal to the one already tried is not a repair. A found page → `write`. Cost `costDollars.total` from the response, charged to the budget as `exa`.
- Slugs compare case-insensitively without scheme, `www.` and trailing slash.

`label_account_text`: `"<attio name> (<domain>)"` when `name_action` is `keep`; `"<attio name>, which calls itself <site name> on its website (<domain>)"` otherwise when a site name exists.

**C9 · find integration** (`tools/finder/find.py`, `teampage.py`, `pulls.py`, `persona.py`, `reasons.py`, `__main__.py`, `config.json`)

- New stage `identity` (ledger unit `acct:<domain>`, every account passes; flags `identity:name_fix`, `identity:name_unverified`, `identity:linkedin_from_homepage`). The homepage is fetched once per account and handed to the website reader (no second fetch).
- Repair: flag `linkedin:repaired` (detail old → new) on the account; the second set of pulls is ledgered like the first (unit `pull:<domain>:<E|L|O|X>:r`). A repair that finds nothing new flags `linkedin:repair_none`.
- Label rows carry `label_account_text(...)`; the team-page Exa query uses the site name when `name_action` is `write`.
- **Accounts CSV (C1) columns become:** `record_id,company_domain,people_found,attio_name,site_name,name_action,attio_linkedin,linkedin,linkedin_action` (the first three unchanged and first).
- `python3 -m tools.finder identity --accounts-file PATH --label L` (free: homepage fetches only, no pulls, no Exa, no model) writes `tools/finder/runs/<date>-<label>-identity.csv` with columns `record_id,company_domain,attio_name,site_name,name_source,name_action,attio_linkedin,linkedin,linkedin_source,linkedin_action,detail` plus its ledgered run report, and prints the name changes it proposes.

**C10 · bank writes the corrections** (`tools/ingest/bank.py`, `run.py`, `reasons.py`, tests)

- `read_accounts_file` reads the new columns when present (all optional; old files still read).
- The `stamp` station additionally writes, under `--apply`, `name = site_name` when `name_action == 'write'` and `linkedin = linkedin` when `linkedin_action == 'write'`, in the same PUT as `people_found_at`. Flags `stamp:name_fixed` (detail `old -> new`) and `stamp:linkedin_fixed`. Any other action writes nothing.
- `python3 -m tools.ingest.run identity IDENTITY.csv [--apply] [--label L]`: the same name / linkedin writes for an identity CSV, no `people_found_at`, no `people_found`. Its own ledgered stage `identity` with a closed vocabulary (`identity:no_record_id`, `identity:no_company`, `identity:nothing_to_write`, `identity:failed`). Dry by default.

## Guardrails

- Tests use fixtures; no network. Never pass `--apply`. The free `identity` command and read-only Attio reads may run live in acceptance; no Apify, no Exa, no model in acceptance.
- Ledger law (`tools/CLAUDE.md`). Agents never commit; the orchestrator verifies and commits.
- Disk is nearly full on this machine: write no large files, delete nothing outside your own temp output.

## As built (2026-10-05, workflow `wf_d5e0bac9-8a2`, 6 agents: 2 builders, 2 adversarial reviewers, 2 fixers)

The review narrowed the C8 name rules; every change only removes `write` cases, never adds one:

1. The Attio name also counts as verified when the homepage itself writes it (a shared meaningful word, or the same words). A city SEO title ("Raleigh Property Management" on raleighproperty.management) can no longer replace a correct Attio brand ("KRS Property Management").
2. A written name must read as a firm (an industry or legal word, or every word in the domain). A person's name ("Emily Kelley") is never written.
3. Domain verification needs a WORD of the domain label, not a raw substring ("Apply Now" no longer verifies on snowdenproperties).
4. The place rule is narrowed: "Bay Management Group Texas" stays a name; "Texas Property Management Company" is dropped.
5. Title segments made of industry words plus a place are dropped as SEO phrases.

Ingest: a correction is written only while Attio still holds what the finder read (`stamp:name_stale` / `stamp:linkedin_stale` otherwise), so a stale CSV never overwrites a later human fix.

**Live result on the 50 proof accounts (free identity run):** 2 write, 43 keep, 5 unverified. Applied: Highland Ridge Apartments → IRT Living, NHH Berry Apartments → New Hope Housing (`tools/ingest/runs/2026-10-05-identity-proof50.json`). My earlier "13 of 50 bad names" was a crude word check: 7 of those 13 are names the firm's own site confirms (Coldwell Banker Rental Division, Irwin R. Rose & Company, KRS, Middleton Street, Bay Management Group, Magnolia, Roberts Communities). Unverified, left for a human: 820 Michigan (3lliving.com, site says 3L Living), The Parq at Cross Creek (robbinspropertyllc.com, site blocks us, LinkedIn `robbins-p-a`), The Meyer and Roslyn Balser Tower (jewishhomelife.org, site blocks us, LinkedIn `jewish-homelife`), Vision Real Estate & Property Management (realestate-elevated.com, an agent's site), AG Living (name already right; the domain check cannot confirm a 2-letter word).

**Open (Luka):** a city cannot be told from a brand without a places list or the Attio location field; a building name plus a city domain plus a homepage that never names the firm can still write the city's SEO title. Logged as open item 5 in `02-find-people.md`.

## Binned when unconfirmed (Luka, 2026-10-05 20:15)

"if couldn't be confirmed automatically just bin them. mark them as uncontactable so we dont run the account again."

- **Finder:** an `unverified` account stops `identity:unverified` at the identity station, before any pull (no spend). It is listed in the report's `identity.binned` and written to the accounts CSV with `people_found` blank.
- **Bank:** the stamp and the identity run write `companies.icp_status = Unreachable` for it (flags `stamp:binned` / `identity:binned`), held back like a name when Attio's name changed after the finder read it (`*:binned_stale`).
- **Planner:** `icp_status` Unreachable stops `accounts:unreachable`, first, even with people banked.
- **Applied:** the 5 unverified proof accounts (820 Michigan / 3lliving.com, The Parq at Cross Creek / robbinspropertyllc.com, The Meyer and Roslyn Balser Tower / jewishhomelife.org, Vision Real Estate / realestate-elevated.com, AG Living / aglivingapts.com) are Unreachable. The dry split drops from 96 picks at 47 accounts to 88 at 42.
