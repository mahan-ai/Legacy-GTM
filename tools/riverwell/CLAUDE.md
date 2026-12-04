# tools/riverwell — Riverwell outreach (email + LinkedIn)

Riverwell (riverwelldata.com; named Northwell until 11 Nov 2026) is Luka and Mahan's separate
AI-data brokerage brand (validation started 2026-11-10). This tool is the one command both Grok
Bots (Luka: buyers, Mahan: sellers) use for outreach. The plan, the two Grok prompts
(`grok-prompt-buyers.md`, `grok-prompt-sellers.md`) and the research live in the
riverwell-validation repo (github.com/Lukaeric14/riverwell-validation),
`docs/ai-data-brokering/9-validation/`. The website is Nairon-AI/riverwell-website.

## Commands

```bash
set -a && . ./.env && set +a
python3 -m tools.riverwell.outreach send ROWS.csv            # dry: reads Smartlead + engine, writes nothing
python3 -m tools.riverwell.outreach send ROWS.csv --apply    # adds leads to Smartlead, orders LinkedIn
python3 -m tools.riverwell.outreach find-emails ROWS.csv          # dry: lists who needs an email, no lookups
python3 -m tools.riverwell.outreach find-emails ROWS.csv --apply [--cap-usd N]   # the finder's email chain, paid
python3 -m tools.riverwell.outreach status ROWS.csv               # replies on both channels + which stop to run
python3 -m tools.riverwell.outreach network --linkedin URL [--seat luka-main|mahan-main]  # degree + mutual connections
python3 -m tools.riverwell.outreach network --company NAME [--seat ...]                 # the seat's connections there
python3 -m tools.riverwell.outreach reply --contact C001 --side buyers --email E \
    --text-file answer.txt [--cc E] [--apply]   # Luka's approved answer, same thread, same mailbox
python3 -m tools.riverwell.outreach stop --contact C001 --side buyers --email E --order-key K \
    --why replied-email|replied-linkedin|manual [--apply]
python3 -m tools.riverwell.outreach start --side buyers|sellers [--apply]   # after the seed test
python3 -m tools.riverwell.outreach campaigns [--live] [--apply]           # engine campaigns
python3 -m tools.riverwell.outreach --selftest
```

Sellers at volume (2026-11-13; the flow and every rule: `docs/sellers.md`):

```bash
python3 -m tools.riverwell.sellers build [--per-project 60] [--mode dev|real] [--apply]   # dry: no sheet write
python3 -m tools.riverwell.sellers check BUILD.json --verdicts DIR [--apply]   # code rules + checker agents
python3 -m tools.riverwell.sellers sample CHECK.json --n 10                    # Mahan's sample
python3 -m tools.riverwell.sellers send CHECK.json --go-by NAME [--apply]      # real mode needs --go-by
python3 -m tools.riverwell.sellers_setup [readback | start --campaign NAME [--go-by NAME]] [--apply]
python3 -m tools.riverwell.redirects [check] [--apply]                         # sending domains -> riverwelldata.com
python3 -m tools.riverwell.test_sellers && python3 -m tools.riverwell.test_sellers_setup
```

Sellers from a lead CSV (2026-11-24, `sellers_csv.py`; the lead builds in ~/Projects/riverwell-gtm/leads):

```bash
python3 -m tools.riverwell.sellers_csv build CSV --label A24 [--apply]        # dry: no sheet write
python3 -m tools.riverwell.sellers_csv rebuild IDS.txt [--apply]   # unsent Contacts rows -> today's templates, in place
python3 -m tools.riverwell.sellers check BUILD.json --verdicts DIR [--apply]  # same check as above
python3 -m tools.riverwell.sellers_csv sample CHECK.json --n 10
python3 -m tools.riverwell.sellers_csv send CHECK.json --go-by NAME [--limit N] [--hold FILE] [--apply]   # riverwell/sellers
python3 -m tools.riverwell.test_sellers_csv
```

It rotates the Templates tab's three subjects (`A: ...` / `B: ...` / `C: ...`) per project, stores
`subject_variant` on the lead and the Contacts row, signs with the short text signature the 855
loaded 17-21 Nov carry, and skips any address already in the Contacts tab or any Smartlead campaign.
The loader lived only in an uncommitted worktree from 24 Nov until it was committed on 2026-12-04.

ROWS.csv = the Contacts tab of the Buy-side or Sell-side validation sheet, exported by
Grok. Results: `runs/<date-time>-send-<dry|apply>.{csv,json}`; Grok copies the CSV's
email result, campaign and linkedin order key back to the sheet (`stop` needs the key).
`find-emails` needs name, contact id and the Contacts tab's `website` column; it writes
`runs/<date-time>-emails.{csv,json}` and only a Verified or Catch-all address counts as found
(about $0.02-0.05 a contact; first live run 2026-11-10: 2 of 2 Verified, $0.047).

## Where things are

| Thing | Where |
|---|---|
| Buy-side sheet | `11wM-9Tu-rFjPixw6h-ilehTwGjaeIdszoPVomlDG3dk` (Companies, Contacts, Messages, Calls) |
| Sell-side sheet | `1YV4A6QoPDkMNDP6qeIdMiZg1OFOAi1cMIlIQOn1srg4`: `Contacts` (the real working tab), `Templates` (one row per project, Mahan owns the copy, `draft` or `approved`), `Dev` (test rows only) |
| Mahan's lists | `1p1tCFwqojjm65iXwfYavt4dthLxMkjrm045JZ45uT3s`, 5 project tabs, READ-ONLY. Projects doc `1mLF6RDqZtONJy3zpkN6N2H_SCsYRWxi3POd_CshdQYk` |
| Seller campaigns | `riverwell/sellers` 4439097 (Chicago hours), `riverwell/sellers-me` 4538171 (Dubai hours), `riverwell/dev-sellers` 4538174: `{{subject_1}}`, `{{email_1}}`, `{{email_2}}`, days 0/3, every day. All three Riverwell campaigns share one pool since 2026-11-16 (below) |
| Buyer campaign | `riverwell/buyers` 4439088, on the shared pool since 2026-11-16. Every email per contact: `{{subject_1}}`, `{{email_1}}`, `{{email_2}}`, `{{email_3}}`, days 0/3/8, Dubai 09:00-18:00 Mon-Fri. `outreach.py send` still adds a `seller` row to `riverwell/sellers`, which now has 2 steps: its `email 3` is never sent |
| LinkedIn engine | `li-riverwell-luka` (luka-main), `li-riverwell-mahan` (mahan-main), note on every invite, recipient-local 09:00-17:00 Mon-Fri |

## Hard rules

- **No Attio** (Luka 2026-11-10). Engine orders carry `attioRecordId: ""`; the engine's
  Attio mirror skips them (`convex/attio.ts` `runMirror`).
- **Nairon's reply agent never sees Riverwell.** `tools/ingest/events.py`
  `foreign_campaign` stops every Smartlead event from a `riverwell/` campaign. Keep every
  Riverwell campaign name starting `riverwell/`. Since 2026-11-13 a human reply on one posts a
  "Riverwell reply" card to #alerts (prod 397c9787); an out-of-office or empty reply is logged only.
- **Sellers at volume:** never write Mahan's lists sheet. Dev mode writes only the `Dev` tab and
  emails only test addresses; real mode writes only `Contacts`, needs `approved` templates and
  `--go-by`. A real seller campaign starts only with `sellers_setup start --go-by NAME`. Never a
  figure for their company, only the project's range. No opt-out line.
- **Email only from Luka's mailboxes;** LinkedIn from both seats.
- **Nobody hears from both brands:** `send` skips an email already in any Nairon
  Smartlead campaign and a LinkedIn profile on the OpenHour list.
- **A reply on one channel stops the other** (`stop --why replied-email` cancels the
  LinkedIn order; `--why replied-linkedin` pauses the Smartlead lead).
- Only rows with `approved = yes` send. No em dashes, no `{` left in any text, LinkedIn
  note at most 280 characters.

## State (2026-12-02)

- **The CRM BCC is `luka+crm@riverwelldata.com`** on all 143 Smartlead mailboxes (was `crm@naironai.com`; Luka:
  "no more old crm@naironai.com please"). It is a plus-address of Luka's mailbox: a Gmail filter there
  (`deliveredto:luka+crm@riverwelldata.com`) skips the inbox, marks read and labels "Attio copies".
  `REQUIRED_BCC` and `tools/ingest/fleet_config.json` carry the same address.
- **Attio syncs one mailbox, luka@riverwelldata.com** (both naironai.com mailboxes were removed there). Sends
  (through the BCC), forwarded replies and Luka's answers show on a person's Attio record once that person
  exists in Attio; Attio's automatic record creation is off.
- **Riverwell's CRM is Attio** (Luka 2026-11-24: "i want to run the entire process over attio CRM"): Buyers and
  Sellers lists and Deals, in the workspace now named Riverwell. This tool still writes nothing to Attio and the
  sheets stay the outreach record: the "No Attio" rule above is about this tool's writes.
- crm@naironai.com is still the Google login behind `~/bin/gsheets` and the reply Lambda's sheet reads. Only its
  use as the BCC and as a synced Attio mailbox ended.
- Not seen when this was written: a real campaign send arriving through the new BCC (proven by a manual BCC
  test only).

## State (2026-11-16, evening)

- **95 mailboxes cancelled at InboxKit** after the deliverability report (decisions.md 2026-11-16): 14 domains
  whole (`POOL_EXCLUDED_DOMAINS`) and 20 single Microsoft mailboxes. 4 weak Microsoft admin mailboxes are kept
  only so their domains survive and never send (`NOT_SENDING`). Pool: 44 mailboxes on 14 domains, about 630 a
  day: Google 25, Microsoft 10, tier 3 (`LIGHT_VOLUME`, incl. all of naironpartners) 5.
- All 10 kept Microsoft tenants are Asia-region (`tenant_region_scope: AS`); Luka: "no india data centers".
  New mailboxes (target about 1,400 a day, Riverwell-branded domains) wait on his go for every purchase.

## State (2026-11-16)

- **Every mailbox is Riverwell's** (Luka: "ALL emails will be used for riverwell. no more nairon pm outreach",
  "100% capacity for riverwell", "all mailboxes can be for sellers and buyers"). `sellers_setup --apply` puts one
  pool of 134 mailboxes on 28 domains on `riverwell/buyers`, `riverwell/sellers` and `riverwell/sellers-me`:
  every mailbox except getnairon.com (pulled for spam) and 4 that fail the health rules (2 on InboxKit's
  high-bounce list, 2 under 90% warm-up reputation). Limits by type: Google 25 a day, Microsoft 10 (raise
  `OUTLOOK_DAILY_LIMIT` to 15 after three clean days, Luka's "MS 15"). 2,180 emails a day shared by all three.
- All 28 domains forward their web root to riverwelldata.com (`redirects.py`, 84 of 84 hosts 301).
- `riverwell/dev-sellers` PAUSED (testing done, 11 test leads).

## State (2026-11-13)

- Seller volume path built and proven on test recipients only (`loops/riverwell-sellers-v1/LEDGER.md`).
  `riverwell/sellers` and `riverwell/sellers-me` are configured, hold 0 leads and were never started.
  The 5 templates are the loop's fallback drafts, status `draft`: Mahan edits and approves them.
- Nairon's six active campaigns are PAUSED; only Riverwell sends from the account.
- The 11 sending domains forward to riverwelldata.com.

## State (2026-11-12)

- Renamed from Northwell on 2026-11-12: Smartlead campaigns `northwell/*` -> `riverwell/*`
  (same ids), engine campaigns `li-northwell-*` (now not live, no orders ever) -> `li-riverwell-*`,
  this folder `tools/northwell` -> `tools/riverwell`. Nairon's guards match both names.
- `riverwell/buyers` holds only the seed so far (contact SEED1, `luka+northwell-seed@naironai.com`,
  sent and answered 10 Nov; leave it). Smartlead shows it COMPLETED: run `start --side buyers`
  after the first real `send --apply` if no email goes out. `riverwell/sellers` is a draft:
  seed-test it before its first seller.
- Engine: `li-riverwell-luka` and `li-riverwell-mahan` live; global kill switch off since 10 Nov
  (`control:resume`, by luka); OpenHour's 4 `li-uae-network-*` and Filip's
  `li-sales-l4-filip-no-note` paused, so only Riverwell can send.
- Booking: https://cal.com/riverwell/data-strategy-session (the riverwelldata.com booking event).
  Nairon's reply agent ignores its bookings (`reply_agent.FOREIGN_BOOKING_EVENTS`).
  The old https://cal.com/team/nairon-ai/northwell-intro is retired.

## Gotchas

- **A CSV `send --apply` that dies mid-run** (2026-12-04, F04P: a Smartlead read timeout in `add_lead`)
  leaves the leads it already added in the campaign, but their Contacts rows are never written back, because
  the write-back runs after the loop. Rerunning is safe: those leads come back as `skipped:in_smartlead`.
  Then mark their rows `added` by hand (match the campaign's leads against the batch's passed rows).
- **The #alerts reply card reads the Riverwell sheets** (2026-11-16, prod bb5b6794): `events.riverwell_contact`
  looks the lead up by email in the Contacts tab (Buy-side for `riverwell/buyers`, Sell-side for seller campaigns)
  and shows Title (`role`), the sheet's company name and Level (the company's `group`, `type`, `priority`; sellers:
  `industry`). Keep `role`, `company id`, and the Companies `group` filled so cards say who replied. A person not in
  the sheet (a colleague on cc) shows the lead's row plus a "replied from" line.
- **Luka answers replies from luka@riverwelldata.com** (Luka 2026-11-16: "i need to reply from that email moving
  forward"). All 55 Riverwell sending mailboxes (5 naironpartners.com + 50 on the 10 seller domains, all Google)
  forward to luka@riverwelldata.com through InboxKit `manage_mailbox_forwarding`; Smartlead still receives every reply,
  so the sequence stops and #alerts pings. The #alerts card says so. naironteam.com's 3 joined 2026-11-16. The 78
  Microsoft mailboxes cannot forward through InboxKit (Google only): their replies reach Smartlead and #alerts, not riverwelldata. A forward does not cover mail that arrived before it was switched on.

- `network` goes through the engine (`convex/network.ts`): 30 lookups per seat per day, 60 s apart
  (the command waits out a short gap by itself), seat-local 08:00-21:00, repeats within 7 days free.
  It runs live with no `--apply` (read-only on LinkedIn). Results land in `runs/*-network.csv`,
  which git ignores (names from Luka's and Mahan's networks). Company mode matches the company
  keyword, so contractors of a firm (Mercor's experts) show up too: judge each person.

- `reply` answers their LATEST Smartlead REPLY and refuses when an answer of ours is already
  after it (or queued), so a second run never sends twice. No signature is added: the text
  carries Luka's sign-off. Proven live on the seed 2026-11-10 (SENT from luka@naironpartners.com,
  same thread). Smartlead linked the seed reply Luka sent from luka@naironai.com, a different
  address from the one emailed.

- `control:resume` restarts every live campaign on every seat: pause anything that should
  stay quiet first (`EngineClient(dry_run=False).activate_campaign(cid, live=False, ...)`).
- `EngineClient` and the Smartlead provider are dry by default; pass `dry_run=False` to write.
- New Smartlead campaigns are drafts: seed-test with one lead you own (a `+tag` alias avoids
  the "already in a Nairon campaign" skip), read it, then `start`.
- A `note` campaign order is refused on a seat without Premium (`refused:` in results).
- In zsh, never name a loop variable `path`: it is tied to `PATH`.
- Seller batch files (`runs/*-sellers-build-*`, `-check`, `-send-*`, `runs/checks/`) hold real seller
  names and addresses and are gitignored: the sheet is the record.
- A build looks up each picked address in Smartlead (about 0.9 s each): 300 rows take about 5 minutes.
- A company whose first executive was held for a company-level reason (not a broker, name cut wrong)
  gets its next executive tried on the next build, who is then held for the same reason. Harmless,
  but it spends a checker read.
- Nairon's weekly deliverability report expects every fleet domain to forward to naironai.com: the
  11 Riverwell domains now show `deliv:redirect_broken` there. Expected.
- Cloudflare's redirect entry point takes the rules alone; `fleet_order`'s own PUT body (`kind`,
  `phase`) is refused with 400. `redirects.py` sends only `rules`.
- Every mailbox carries BCC luka+crm@riverwelldata.com (a mailbox setting; crm@naironai.com until 2026-12-02).
  Never BCC an alias such as crm@riverwelldata.com: Gmail treats an alias as the account, so `to:` and
  `deliveredto:` the alias match every message and the copies cannot be kept out of Luka's inbox. A
  plus-address can.
- **Reply speed:** with the webhook healthy, a reply reached the Lambda 55 seconds after it was sent
  (2026-11-14, one measurement). On 2026-11-13, while the webhook was marked failing and just after it
  was repointed, replies arrived 3 to 41 minutes late in one burst. If pings come late, read
  `failing_since` on `GET /webhook/855794` first. The 2-minute inbox check
  (`tools/ingest/inbox_check.py`) covers Outlook senders only.
- Smartlead events reach the Lambda through the AWS gateway (`tools/ingest/deploy/webhook-gateway.sh`).
  To see whether deliveries land: `GET /campaigns/{id}/webhooks/summary?fromTime=..&toTime=..`.
- In the dev test each mailbox sent once every 24 minutes: 20 a day fits the 10-hour window.
- An out-of-office does not end a seller's sequence: Smartlead tags the lead "Out Of Office" and moves the
  follow-up to the return date in the message (seen 2026-11-14 on a test lead: moved to 23 Nov).
- Smartlead seems to send ONE reply event per lead (2026-11-13: a lead that replied twice produced one
  delivery, carrying its latest text). Unproven, but assume a seller's second reply does not ping.
