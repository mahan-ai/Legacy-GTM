---
name: Nightly buyer inbox sweep
area: Buyers
run_by: [Grok bot]
bots: [head-of-buyer-relations]
needs_a_human_go: no
saved_in_grok_as: "Nightly Riverwell buyer inbox sweep"
state_in_grok: Live
status: Draft
read_from_grok: 2026-12-03
---
# Nightly buyer inbox sweep

So we never contact someone at a company we are already talking to.

## When it runs
- Every day at about 21:45 Dubai time.
- Run by Head of Buyer Relations.

## Steps
1. Look for new buyer and stakeholder replies since the last sweep: the inboxes, Smartlead's buyer campaign (read only), the outreach tool's reply state, and the calendars for booked calls.
2. Watch for a colleague answering in place of the person we emailed.
3. Update the Buy-side sheet: the replier is "replied", colleagues are "hold", the company is live, booked calls go in Calls.
4. Stop queued steps for the replier and their colleagues. Dry run first, then apply.
5. Tell the networker bot that owns the company to hold.
6. Report to Luka in at most 6 lines. Nothing new: one line saying so.

## Never
- Send, draft or reply to anyone outside.
- Touch campaigns or the LinkedIn engine.
- Touch the Sell-side sheet.

## Result
- The sheet shows who is live, and every networker knows which companies to hold.

## Run by
- [Head of Buyer Relations](../bots/head-of-buyer-relations.md)

## The instruction as saved in Grok (2026-12-03)

Copied word for word, except that seller names are removed (this repo keeps them out of git).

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
