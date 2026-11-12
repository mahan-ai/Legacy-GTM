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
| Sell-side sheet | `1YV4A6QoPDkMNDP6qeIdMiZg1OFOAi1cMIlIQOn1srg4` |
| Smartlead | `riverwell/buyers` 4439088 on naironpartners.com (5 mailboxes); `riverwell/sellers` 4439097 on nairongroup.com + naironglobal.com (10). Every email per contact: `{{subject_1}}`, `{{email_1}}`, `{{email_2}}`, `{{email_3}}`, days 0/3/8, Dubai 09:00-18:00 Mon-Fri |
| LinkedIn engine | `li-riverwell-luka` (luka-main), `li-riverwell-mahan` (mahan-main), note on every invite, recipient-local 09:00-17:00 Mon-Fri |

## Hard rules

- **No Attio** (Luka 2026-11-10). Engine orders carry `attioRecordId: ""`; the engine's
  Attio mirror skips them (`convex/attio.ts` `runMirror`).
- **Nairon's reply agent never sees Riverwell.** `tools/ingest/events.py`
  `foreign_campaign` stops every Smartlead event from a `riverwell/` campaign. Keep every
  Riverwell campaign name starting `riverwell/`.
- **Email only from Luka's mailboxes;** LinkedIn from both seats.
- **Nobody hears from both brands:** `send` skips an email already in any Nairon
  Smartlead campaign and a LinkedIn profile on the OpenHour list.
- **A reply on one channel stops the other** (`stop --why replied-email` cancels the
  LinkedIn order; `--why replied-linkedin` pauses the Smartlead lead).
- Only rows with `approved = yes` send. No em dashes, no `{` left in any text, LinkedIn
  note at most 280 characters.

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
