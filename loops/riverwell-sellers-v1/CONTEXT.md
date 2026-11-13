# Riverwell Seller Outreach v1: context for the loop

Read at kickoff, consult as needed. Decisions here come from Luka's grill on 2026-11-13 (this session) and the approved `PRD.md`.

## Read first
- `tools/riverwell/CLAUDE.md` (the Riverwell command, its rules and gotchas) and `tools/riverwell/outreach.py` (reuse `read_rows`, `build_lead`, `text_problem`, `send_rows`, `write_results`, `history_items`).
- `tools/ingest/CLAUDE.md`: "The Smartlead provider", "Webhooks, event ingress", "Deploy" lines. `tools/ingest/docs/smartlead.md` for the provider.
- `PRD.md` in this folder.

## Mahan's inputs (READ-ONLY, never write to them)
- Lists sheet `1p1tCFwqojjm65iXwfYavt4dthLxMkjrm045JZ45uT3s`. Tabs: Overview, `Freight brokers and 3PLs` (781 rows), `Manufacturers and distributors` (995), `Engineering firms` (985), `Contractors and trades` (978), `Game studios` (597). Columns: Company, Website, Company LinkedIn, City, State/Province, Country, Staff, Founded, Industry, What they do, Contact, Title, Email, Email found by, Contact LinkedIn, Contact found via, Check before sending, Batch.
- Projects doc (the brief) `1mLF6RDqZtONJy3zpkN6N2H_SCsYRWxi3POd_CshdQYk` (`~/bin/gsheets doc-get`). Evidence sheet `1xVcBrhiTPDag-bZHzPQAkRSZQIcgmDV6Upt_ZA2I3YI`.
- Read Sheets/Docs only through `~/bin/gsheets` (acts as crm@naironai.com).

## Builder rules (item 4)
- Per batch: 60 per project tonight (`--per-project`), daily target 300 new sellers until Luka changes it (one constant).
- Skip: no Email; a non-empty "Check before sending"; anyone already in any Smartlead campaign (Nairon or Riverwell: reuse the `campaigns_holding` check in `send_rows`) or already in the Contacts/Dev tab.
- Stagger: one executive per company (company = website domain) per batch, best title first (owner/CEO/President/founder/managing principal/studio head, then COO, CFO/Controller, IT/CAD/BIM/VP Engineering). The next executive at a company only after 7 days from the first opener and only if nobody at that domain replied (`history_items`).
- California included. Rows with Country outside US/Canada go to `riverwell/sellers-me` (Asia/Dubai); the rest to `riverwell/sellers`.
- Value range by project (quote as a range for companies like theirs, NEVER a figure for their company; Mahan's rule):
  - Freight brokers and 3PLs: $280K to $650K (60 to 150 staff)
  - Manufacturers and distributors: $300K to $1.2M (60 to 200 staff)
  - Engineering firms: $150K to $450K (50 to 150 staff)
  - Contractors and trades: $275K to $450K
  - Game studios: $100K to $1M (advertised only)
- Fill variables by code: first name, short company name (strip Inc/LLC/Ltd/Co/Corp/Group, keep it how people say it), staff, years in business (2026 minus Founded), what they do (short), the range. A template variable with no value holds the row (never send a brace).
- Copy rules the checker enforces: no em dashes, no `{`/`}`, short company names, no figure for their company, ranges only from the list above, facts match the row, no claim of deals/clients/offices beyond the signature, no opt-out line (Luka's rule), signed Luka.

## Templates tab (new, Sell-side sheet)
- Sell-side validation sheet `1YV4A6QoPDkMNDP6qeIdMiZg1OFOAi1cMIlIQOn1srg4`: add a `Templates` tab: project | subject | email_1 | email_2 | status (draft / approved) | notes. Mahan owns the copy ("mahan will decide on copy... employee size, years in business, calculation of value of data"). The loop writes FALLBACK drafts from his brief, status `draft`; dev tests may use drafts; real sends will require `approved` (enforce in the builder: real mode refuses draft templates).
- Add a `Dev` tab with the Contacts header for every test row. Real Contacts tab: never written by the loop.

## Signature
- `~/.superset/projects/northwell-website/riverwell-brand/kit/signature/luka-signature.html` (+ `.txt`); Nairon-AI/riverwell-website. Images load from riverwelldata.com. Copy the HTML into `tools/riverwell/` and append it to every email body; send with `add_signature: false` (moved mailboxes keep their own signature untouched for when Nairon resumes).

## Smartlead (item 1, 6)
- Shared account with Nairon. Every Riverwell campaign name starts `riverwell/` (Nairon's reply agent ignores that prefix: `events.FOREIGN_CAMPAIGN_PREFIXES`). Never touch `riverwell/buyers` 4439088. `riverwell/sellers` is 4439097 (10 mailboxes on nairongroup/naironglobal at 10/day today; raise to 20/day).
- Create `riverwell/sellers-me` and `riverwell/dev-sellers` drafted. Sequence: step 1 `{{subject_1}}` / `{{email_1}}`, step 2 blank subject (threads) / `{{email_2}}`; `Step.delay_after_days` is the wait AFTER a step: `[3, 0]`, the provider inverts. Schedule write needs the flat fields incl. `days_of_the_week` (0 = Sunday; every day = 0-6). Seller campaigns: America/Chicago 08:00-18:00; `-me`: Asia/Dubai 09:00-18:00.
- Provider: `tools.ingest.provider.get(dry_run=False, name="smartlead")`; `api_key` rides in the query: never log a URL. `STOPPED` is permanent and refused; pause, don't stop. Mailbox limit updates: `POST /email-accounts/{id}`; attach: `POST /campaigns/{id}/email-accounts`.
- Mailboxes: 143 on 29 domains (5 each), 80 Outlook + 63 SMTP. Nairon's 6 ACTIVE campaigns (content/podcast/mentorship lanes): pause them. Pick about 40 for sellers from whole domains: exclude `getnairon.com` (pulled for spam), `naironpartners.com` (buyers), any with warm-up reputation under 90% or on InboxKit's high-bounce list; prefer Google over Outlook (Microsoft mailboxes ramp slowly).

## Domain redirects (item 2)
- The 3 Riverwell domains (naironpartners, nairongroup, naironglobal) + every domain whose mailboxes moved (expect 8): web root and www forward to https://riverwelldata.com (301). DNS is on Cloudflare via InboxKit: use the `inboxkit` MCP (`list_cloudflare_domains`, `manage_cloudflare_domains`, `manage_domain_dns_settings`) or Cloudflare redirect rules. Never touch MX, SPF, DKIM, DMARC; record `dig` before and after.

## Reply pings (item 3)
- `tools/ingest/events.py` `handle_smartlead`: the `foreign_campaign` branch stops every riverwell/ event silently. Change only that branch: an EMAIL_REPLY on a riverwell/ campaign is classified with `events.REPLY_CLASSIFIER` (Jev, `tools/ingest/jev.py`; no answer = fail open = human); human → one card in #alerts through the existing Slack helper events already uses for unmatched replies (name, email, company, campaign, the reply's first lines, Smartlead link); auto-reply/out-of-office → logged only. No Attio, no reply agent, Nairon campaigns unchanged. Selftests next to #20n.
- Deploy: `./tools/ingest/deploy/deploy-clean.sh <FULL sha> dev`, prove, then prod (the sha must be on origin/main and dev must run it). Gotchas: a short sha passes dev but prod's deploy.sh refuses; the rollback-zip download can hang: if it shows no progress for 5 minutes, kill that curl (nothing deployed yet) and rerun; the worktree needs `.env` symlinked to `~/.superset/projects/gtm-hub/.env`.
- Synthetic proof: `aws lambda invoke` on `gtm-ingest-dev`/`gtm-ingest` with `{requestContext:{http:{method:"POST",path:"/webhook/smartlead"}}, queryStringParameters:{k:<WEBHOOK_SECRET from the Lambda config, never printed>}, body}`; check the Lambda's `GTM_COMMIT` first and refuse if it is not the new sha; a fresh `x-request-id` per run (dedupe). Delete only your own test cards, by exact ts.

## Test recipients (items 6, 7)
- Test addresses only: `luka+rw-test-01@naironai.com` .. `-10` (Smartlead treats +aliases as new leads). For the reply test, a recipient you can answer from: an unattached Nairon mailbox read and answered through InboxKit (`list_email_threads`, `get_email_thread`, `manage_email_messages`), or Luka replies by hand (then BLOCKED until he does).
- Real-data guard for item 7: `riverwell/sellers` and `-me` lead count 0; Sell-side Contacts row count unchanged from kickoff (record it at turn 1).

## Never
- Print `.env` values or Unipile links; run `fleet_order --apply`; bulk-delete Slack; edit Mahan's files; send to a non-test address; start a real seller campaign.

## Docs to update when done
`tools/riverwell/CLAUDE.md` (sellers commands, Templates/Dev tabs, rules), `tools/README.md` row, `context/process/decisions.md` (2026-11-13 entry quoting Luka's grill answers).
