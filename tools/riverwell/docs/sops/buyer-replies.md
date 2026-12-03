---
name: Buyer replies
area: Buyers
run_by: [Grok bot, Human]
bots: [head-of-buyer-relations]
needs_a_human_go: yes
saved_in_grok_as: "Riverwell buyer reply handler"
state_in_grok: Paused (2 Dec 2026)
status: Draft
read_from_grok: 2026-12-03
---
# Buyer replies

A buyer who replies gets one good answer, and nobody else at that company gets cold outreach meanwhile.

## When it runs
- When Chief of Staff routes a buyer or stakeholder reply to Head of Buyer Relations.
- The saved routine that watched the inbox directly is paused since 2 Dec 2026. Inbox triage replaced its trigger.

## Steps
1. Read the email and its thread.
2. Find the company, contact, level and status in the Buy-side sheet.
3. Class it: interested, wants a call, question, not now, not interested, unsubscribe, referral, other.
4. Draft Luka's reply on a card. Short, true claims only. Offer the booking link when a call fits.
5. Hold other outreach to that company and tell the networker that owns it.

## Never
- Send.
- Claim deals, clients, introductions or offices we do not have.
- Ask for or accept anyone's data.
- Change campaigns or touch the Sell-side sheet.

## Result
- One draft card per reply, and the company on hold.

## Run by
- [Head of Buyer Relations](../bots/head-of-buyer-relations.md)

## The instruction as saved in Grok (2026-12-03)

Copied word for word, except that seller names are removed (this repo keeps them out of git).

````text
New mail just arrived in luka@riverwelldata.com (Riverwell Data, formerly Northwell). I own replies from BUYERS and UAE STAKEHOLDERS to Riverwell campaigns.

1. Read the email (and its thread) with the user-Gmail--riverwell connector. Skip silently (no output, no WakeParent) if it is: non-human/automated mail (newsletters, notifications, calendar receipts, bounces), a SELLER reply (Head of Seller Outreach owns those), or Luka's own outgoing mail.
2. If it's from a human buyer or stakeholder: check the Buy-side sheet (11wM-9Tu-rFjPixw6h-ilehTwGjaeIdszoPVomlDG3dk, Companies/Contacts/Messages tabs, read with /home/box/.local/bin/gsheets get) to identify the company, contact, level (L3-L10) and status. Classify it: interested / wants call / question / not now / not interested / unsubscribe / referral / other.
3. Draft Luka's reply text: short, true claims only (never claim deals closed, clients, intros or offices we don't have), no em dashes, no curly braces, never mention Nairon, OpenHour or property management, and never ask for or accept anyone's data. Offer cal.com/riverwell/data-strategy-session when a call fits.
4. Never send anything, never write to Attio, never touch the Sell-side sheet, never start/pause the LinkedIn engine or edit campaigns. Don't message other agents yourself.
5. Call WakeParent with: sender name + email, company, level, the classification, a one-line summary of what they said, the Gmail message/thread id, which networker persona owns this company, and your proposed reply text, so the parent can put it on a DraftExternalMessage card for Luka, ping him, and hold other outreach to that company.

Result goes to the parent (Head of Buyer Relations) via WakeParent only; when the mail is not a human buyer/stakeholder reply, stay silent.
````
