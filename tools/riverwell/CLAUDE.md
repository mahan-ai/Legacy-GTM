# tools/northwell — Northwell Data Partners outreach (email + LinkedIn)

Northwell is Luka and Mahan's separate AI-data brokerage brand (validation started
2026-11-10). This tool is the one command both Grok Bots (Luka: buyers, Mahan: sellers) use for outreach. The plan, the
two Grok prompts (`grok-prompt-buyers.md`, `grok-prompt-sellers.md`) and the research live in the nairon-validation repo,
`docs/ai-data-brokering/9-validation/`.

## Commands

```bash
set -a && . ./.env && set +a
python3 -m tools.northwell.outreach send ROWS.csv            # dry: reads Smartlead + engine, writes nothing
python3 -m tools.northwell.outreach send ROWS.csv --apply    # adds leads to Smartlead, orders LinkedIn
python3 -m tools.northwell.outreach find-emails ROWS.csv          # dry: lists who needs an email, no lookups
python3 -m tools.northwell.outreach find-emails ROWS.csv --apply [--cap-usd N]   # the finder's email chain, paid
python3 -m tools.northwell.outreach status ROWS.csv               # replies on both channels + which stop to run
python3 -m tools.northwell.outreach reply --contact C001 --side buyers --email E \
    --text-file answer.txt [--cc E] [--apply]   # Luka's approved answer, same thread, same mailbox
python3 -m tools.northwell.outreach stop --contact C001 --side buyers --email E --order-key K \
    --why replied-email|replied-linkedin|manual [--apply]
python3 -m tools.northwell.outreach start --side buyers|sellers [--apply]   # after the seed test
python3 -m tools.northwell.outreach campaigns [--live] [--apply]           # engine campaigns
python3 -m tools.northwell.outreach --selftest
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
| Smartlead | `northwell/buyers` 4439088 on naironpartners.com (5 mailboxes); `northwell/sellers` 4439097 on nairongroup.com + naironglobal.com (10). Every email per contact: `{{subject_1}}`, `{{email_1}}`, `{{email_2}}`, `{{email_3}}`, days 0/3/8, Dubai 09:00-18:00 Mon-Fri |
| LinkedIn engine | `li-northwell-luka` (luka-main), `li-northwell-mahan` (mahan-main), note on every invite, recipient-local 09:00-17:00 Mon-Fri |

## Hard rules

- **No Attio** (Luka 2026-11-10). Engine orders carry `attioRecordId: ""`; the engine's
  Attio mirror skips them (`convex/attio.ts` `runMirror`).
- **Nairon's reply agent never sees Northwell.** `tools/ingest/events.py`
  `foreign_campaign` stops every Smartlead event from a `northwell/` campaign. Keep every
  Northwell campaign name starting `northwell/`.
- **Email only from Luka's mailboxes;** LinkedIn from both seats.
- **Nobody hears from both brands:** `send` skips an email already in any Nairon
  Smartlead campaign and a LinkedIn profile on the OpenHour list.
- **A reply on one channel stops the other** (`stop --why replied-email` cancels the
  LinkedIn order; `--why replied-linkedin` pauses the Smartlead lead).
- Only rows with `approved = yes` send. No em dashes, no `{` left in any text, LinkedIn
  note at most 280 characters.

## State (2026-11-10)

- `northwell/buyers` ACTIVE since 10 Nov (seed contact SEED1, `luka+northwell-seed@naironai.com`;
  leave it). `northwell/sellers` still a draft: seed-test it before its first seller.
- Engine: `li-northwell-luka` and `li-northwell-mahan` live; global kill switch off since 10 Nov
  (`control:resume`, by luka); OpenHour's 4 `li-uae-network-*` and Filip's
  `li-sales-l4-filip-no-note` paused first, so only Northwell can send.
- Booking: https://cal.com/team/nairon-ai/northwell-intro, books on Luka's calendar (Mahan has
  no Cal.com calendar; Grok adds him to each invite).

## Gotchas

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
