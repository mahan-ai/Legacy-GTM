---
name: Buyer replies
area: Buyers
run_by: [Grok bot, Human]
bots: [head-of-buyer-relations]
needs_a_human_go: yes
saved_in_grok_as: "Riverwell buyer reply handler"
state_in_grok: Reply handler paused (2 Dec 2026); nightly check live
also_in_grok: "Nightly Riverwell buyer inbox sweep" (step 6)
status: Approved
approved: 2026-12-04
read_from_grok: 2026-12-03
---
# Buyer replies

A buyer who replies gets one good answer, and nobody else at that company gets cold outreach meanwhile.

## When it runs
- When Chief of Staff routes a buyer or stakeholder reply to Head of Buyer Relations.
- The saved routine that watched the inbox directly is paused since 2 Dec 2026. Inbox triage replaced its trigger.
- Step 6 runs on its own every night at about 21:45 Dubai time.

## Steps
1. Read the email and its thread.
2. Find the company, contact, level and status in the Buy-side sheet.
3. Class it: interested, wants a call, question, not now, not interested, unsubscribe, referral, other.
4. Draft Luka's reply on a card. Short, true claims only. Offer the booking link when a call fits.
5. Hold other outreach to that company and tell the networker that owns it.
6. Nightly safety net: check the inboxes, Smartlead's buyer campaign (read only), the outreach tool and the calendars for any buyer reply or booked call missed during the day. Mark the company live in the Buy-side sheet, put colleagues on hold, stop their queued steps and tell the networker. No draft is written in this step.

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

## The nightly check (step 6), as saved in Grok (2026-12-03)

Saved in Grok as its own routine, "Nightly Riverwell buyer inbox sweep". It was its own SOP until 2026-12-04, when Luka folded it into this one. Copied word for word, except that seller names are removed.

````text
Run the nightly Riverwell Data buyer inbox sweep so we never contact someone at a company we're already talking to (Luka: "make sure we don't embarrass ourselves").

1. Look for new buyer and stakeholder replies since the last sweep: luka@riverwelldata.com (the Gmail account labelled riverwell), Luka's other connected Gmail accounts, reply data from Smartlead riverwell/buyers (read-only), the outreach tool's reply state, and his calendars for booked Riverwell calls. Watch for replies from a different person at the company than the one we emailed, like [example removed].
2. Update the Buy-side sheet (11wM-9Tu-rFjPixw6h-ilehTwGjaeIdszoPVomlDG3dk) as crm@ via the gsheets helper, never printing the token:
   - Set the replier to "replied" and log the reply in Messages.
   - Set colleagues to "hold: active convo with <name>".
   - Mark the company live in Companies.
   - Add booked calls to Calls.
   - Append the company to /workspace/buyer_convos_20261117.csv.
3. Stop the replier and any colleague who has queued email or LinkedIn steps, using the outreach tool's stop (dry run first, then apply).
4. Tell the owning networker bot in Grok Bot which company to hold and who is involved, with priority true. Bots: L3 peers 17760bba-88c2-40a4-b39a-a929e5639e96, L4 principal merchants 57250faa-54fc-42a5-b66e-9071bb60651c, L4-L8 data labs 3e5a2bf5-e1a3-44d3-bb1d-cb049c289da4, L5 specialist 535ca252-d513-48b6-b29a-b2ee37845818, L9 frontier labs 383d501d-bbb1-4006-9915-a8e943adbc67, UAE buyers e3a3e18c-501f-4936-a84f-22f37088bd45, UAE L10 stakeholders 80e4f66c-7888-4348-806e-0fc12f625d12. A different bot holding a contact at that company gets told too.

Never send, draft or reply to anyone outside the bots. Never start, pause or resume the LinkedIn engine, and never create or edit campaigns. Never touch the Sell-side sheet. Never mention Nairon in anything.

Result goes to Luka in this Grok Bot chat. Keep it to at most 6 short lines and under 80 words: new live companies, who replied, intent, any call booked, and what was held. If nothing is new, send one short line saying no new buyer replies tonight.
````
