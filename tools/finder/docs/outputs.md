# tools/finder — outputs (contract C1/C9)

Covers: the people CSV, accounts CSV, identity CSV and run-report shapes
the `find`/`identity` commands write, and who depends on each column.
Moved verbatim from tools/finder/CLAUDE.md on 2026-10-10; the rules an
agent needs every turn stay in that file.

---

### Outputs (contract C1, exactly)

- `tools/finder/runs/<date>-<label>-people.csv`, columns exactly
  `first_name,last_name,full_name,job_title,linkedin,company_domain,company_name,persona,target_level,role_type,found_via,source_list`.
  One row per person after dedupe and the bank cap (2026-10-12: at most 3
  per target level and 12 per account, `cap.py`; the people cut are in the
  report, not the CSV). `linkedin` may be blank (team-page-only people).
  No email columns.
  - `persona`: one of the five persona names in `personas.json`.
  - `target_level`: the persona's level (C-suite L4, heads L3, leasing
    manager L2, leasing agent L1).
  - `role_type`: Attio's existing options. C-suite is `Executive / Owner`
    unless the title names a department (`department_role_types`: a CFO is
    `Finance`, a COO `Operations`, a CMO `Sales & BD`); heads and leasing
    staff are `Operations` or `Leasing`.
  - `found_via`: `linkedin`, `website` or `linkedin, website`.
  - `source_list`: `finder-persona-<date>`.
- `tools/finder/runs/<date>-<label>-site-email-facts.json` (2026-10-08),
  only when a team page printed someone's own address: C1 has no email
  columns, so the address rides beside the CSV as an R1-shaped facts file
  (`tools/ingest/site_emails.py` writes and reads it; scope `person`, name
  `site_email`, the person named by LinkedIn else full name + domain,
  `source_url` the page, `expires_at` +30 days). `run --source finder`
  reads it from beside the people CSV and banks the address as
  `email_verification = Unknown`; see "Email waterfall: the free checks".
- `tools/finder/runs/<date>-<label>-accounts.csv`, columns
  `record_id,company_domain,people_found,attio_name,site_name,name_action,attio_linkedin,linkedin,linkedin_action`
  (C9; the first three unchanged and first): every account searched,
  including accounts with zero people. `people_found` is the account's
  rows in the people CSV, after the bank cap. An account where any source could
  not run is left out (its people are still in the people CSV), so
  `people_found_at` is not stamped and it is searched again. The ingest
  stamp writes `name = site_name` when `name_action` is `write` and
  `linkedin` when `linkedin_action` is `write` (C10); the finder never
  writes Attio.
- `python3 -m tools.finder identity` writes only
  `tools/finder/runs/<date>-<label>-identity.csv`
  (`record_id,company_domain,attio_name,site_name,name_source,name_action,attio_linkedin,linkedin,linkedin_source,linkedin_action,detail,confirmed_by,attio_icp_status,icp_verdict,icp_evidence`;
  the last four added 2026-10-08, readers that name their columns are
  unaffected) and its report (with an `icp` block: model, asked, verdict
  counts, why not asked, every out account with its quote, spend). Attio
  reads and one homepage fetch per account (free); no pulls, no Exa, so no
  repair (`linkedin` is Attio's page, or the homepage's when Attio has
  none). The ICP pre-check is one cheap-model call per confirmed account
  with a blank icp_status, capped by `icp.cap_usd` ($0.50 a run;
  `--icp-cap-usd`); `--no-icp` makes the command free again. No 25-account
  cap.
- `tools/finder/runs/<date>-<label>.json`: the ledgered run report, written
  even when a stage does not balance (the CLI then exits 1). Beyond the
  ledger it carries spend by vendor and per account, persona and
  `found_via` counts, model use, `partial_accounts` (marked searched, with
  persona-model rows unanswered), `incomplete_accounts` (the accounts left
  out of the accounts CSV: the failed sources and the `people_found` still
  banked), `budget_skipped` (what the cap stopped) and `bank_cap` (the
  limits, found vs banked, every account the bank cap touched, and every
  person it cut: name, title, persona, level, stop code). Per account,
  `accounts[].people_found` is merge's count and `people_banked` the CSV's.
- People are ordered by account (input order), then persona table order,
  then the persona's title priority, so the CSV reads best-first.

