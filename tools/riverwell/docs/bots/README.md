# Riverwell's Grok bots

13 bots are documented here, as read from Luka's Grok account (team "Riverwell Data") on 2026-12-03.

Two bots were dropped on Luka's word on 2026-12-04: Head of Seller Relations (merged into Head of Sellers) and UAE Counsel (Head of Legal is the only legal bot). Both were deleted in Grok on 2026-12-04. Their hand-over notes are on the bots' shared computer, in `/home/box/agent-data/riverwell-briefs/`: `seller-relations-handoff.md`, `uae-counsel-handoff.md` and `uae-legal-map-2026-11-09.md`.

Why it is here: Grok has no settings page for a bot's rules. They sit in each bot's memory, in routines and in skills. This folder is the copy a person or Claude Code can read, review and diff.

| Bot | Job | Department | SOPs |
|---|---|---|---|
| [Chief of Staff](chief-of-staff.md) | Front door for the Riverwell inbox and calls: sorts every email, preps calls, logs call notes in Attio. | Company | [inbox-triage](../sops/inbox-triage.md), [granola-notes-to-attio](../sops/granola-notes-to-attio.md) |
| [Head of Sellers](head-of-sellers.md) | Runs the seller side: outreach numbers, seller replies, live deals, call briefs, NDA and LOI with Legal. | Sellers | [seller-outreach-daily-report](../sops/seller-outreach-daily-report.md), [seller-replies](../sops/seller-replies.md) |
| [Head of Buyer Relations](head-of-buyer-relations.md) | Runs the buyer side: scouts buyers and UAE stakeholders, drafts outreach and replies, books and briefs calls. Manages the seven networker bots. | Buyers | [daily-buyer-contacts](../sops/daily-buyer-contacts.md), [buyer-replies](../sops/buyer-replies.md), [buyer-networking](../sops/buyer-networking.md) |
| [L3 Peers Networker](l3-peers-networker.md) | Buyer networker for L3 peers: other US data brokers and connectors. | Buyers | [buyer-networking](../sops/buyer-networking.md) |
| [L4 Principal Merchants Networker](l4-principal-merchants-networker.md) | Buyer networker for L4 principal merchants: US firms that buy company data and resell it to AI labs. | Buyers | [buyer-networking](../sops/buyer-networking.md) |
| [L4-L8 Data Labs Networker](l4-l8-data-labs-networker.md) | Buyer networker for L4-L8 data labs: US full-stack data labs. | Buyers | [buyer-networking](../sops/buyer-networking.md) |
| [L5 Specialist Buyers Networker](l5-specialist-buyers-networker.md) | Buyer networker for L5 specialist buyers: US robotics, physical-world and expert-data buyers. | Buyers | [buyer-networking](../sops/buyer-networking.md) |
| [L9 Frontier Labs Networker](l9-frontier-labs-networker.md) | Buyer networker for L9 frontier labs: finds the data partnership owners and warm intro paths. | Buyers | [buyer-networking](../sops/buyer-networking.md) |
| [UAE L3-L9 Buyers Networker](uae-l3-l9-buyers-networker.md) | Buyer networker for UAE and Gulf buyers, L3 to L9: brokers, data producers and Gulf AI labs. | Buyers | [buyer-networking](../sops/buyer-networking.md) |
| [UAE L10 Stakeholders Networker](uae-l10-stakeholders-networker.md) | Buyer networker for UAE L10 stakeholders: regulators, data lawyers, advisors and ecosystem bodies. | Buyers | [buyer-networking](../sops/buyer-networking.md) |
| [X bot](x-bot.md) | Reply radar on X: flags posts worth a reply from about 32 watched accounts and drafts two reply angles. | Marketing | [x-reply-radar](../sops/x-reply-radar.md) |
| [Head of Legal](head-of-legal.md) | Legal desk: research and coordination across Riverwell and Nairon, briefs Luka, flags when a licensed lawyer is needed. | Company | [seller-replies](../sops/seller-replies.md) |
| [Head of Finance](head-of-finance.md) | Keeps our books in Zoho Books: daily bank lines, invoices, forecasts and spend. | Company | [bookkeeping](../sops/bookkeeping.md) |

## How the bots fit together

1. Chief of Staff watches the inbox and routes each reply.
2. Head of Sellers handles the seller side. Head of Buyer Relations handles the buyer side and manages the seven networkers.
3. Head of Legal answers legal questions from the others.
4. X bot and Head of Finance work alone.
5. Every bot drafts. Luka approves and sends.

## Where the live setup is

- Routines: grok.com, Settings, Automations. The saved text of each is in `../sops/`.
- Skills written for us: `/home/box/agent-data/workflows/` on the bots' shared computer (8 skills). Five are copied in [`../skills/`](../skills/README.md).
- Approval rules and connected apps, shared by every bot: [account-wide.md](account-wide.md).
- Shared files: `/home/box/agent-data/riverwell-briefs/` (voice guide, call briefs, handoff notes).
- Memory: per bot. The only way to read it is to ask the bot.
- The readable version of this roster: the Bots database in the Riverwell Data Wiki (Notion).

## Full rules

`rules/` holds one file per bot: what the bot itself said its rules are, when asked on 2026-12-03, plus its profile description. The files in this folder are the short version. Those are the long one.

Removed from them, with a marker left where it matters:

1. Seller names. This repo keeps them out of git.
2. Names of people outside the team. Company names stay. This was Claude Code's choice, not a rule Luka gave.
3. Anything about personal money, tax or another company's matters, and the Head of Finance rules that hold salary, bank or client detail. They stay in Grok.
4. Status notes of 2026-12-03 about named contacts. They are pipeline state, not rules.

Three bots were given new rules on 2026-12-04 and have not been re-read: Chief of Staff, Head of Sellers, Head of Legal. Each of their files says what changed.

## Keeping this current

After changing a bot in Grok, update its file here, its file in `rules/` and its Notion row in the same sitting. `read_from_grok` in each file is the date it was last checked against Grok.
