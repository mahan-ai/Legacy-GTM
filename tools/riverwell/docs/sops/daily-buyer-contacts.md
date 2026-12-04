---
name: Daily buyer contacts
area: Buyers
run_by: [Grok bot, Human]
bots: [head-of-buyer-relations]
needs_a_human_go: yes
saved_in_grok_as: "Daily 15 buyer contacts for Luka"
state_in_grok: Live (first run due 4 Dec 2026)
status: Approved
approved: 2026-12-04
read_from_grok: 2026-12-03
---
# Daily buyer contacts

Luka gets a steady batch of new buyer contacts to approve, each with its draft already written.

## When it runs
- Weekdays at about 10:00 Dubai time.
- Run by Head of Buyer Relations.
- Open question: on 3 Dec 2026 Luka said he prefers one bench a week, worked daily. The bot is waiting for his choice.

## Steps
1. Read the Buy-side sheet.
2. Find 15 new contacts across the buyer groups. Skip companies with a reply or a live thread, companies rated high on shadiness, and the do-not-contact list.
3. Check each person's current role and the source.
4. Pick one channel per contact and write the draft in Luka's voice.
5. Add them to the Contacts tab as "awaiting Luka", with the approved column blank.
6. Hand the list to the bot's main chat, which walks Luka through them one at a time.

## Never
- Send anything.
- Start a campaign or the LinkedIn engine.
- Open the Sell-side sheet.
- Spend more than $2 a run on email lookups.

## Result
- 15 rows waiting for a yes.
- Standing approval (3 Dec 2026): big AI lab contacts as LinkedIn connects with no note. They do not count towards the 15.

## Run by
- [Head of Buyer Relations](../bots/head-of-buyer-relations.md)

## The instruction as saved in Grok (2026-12-03)

Copied word for word, except that seller names are removed (this repo keeps them out of git).

````text
Daily buyer-side approval batch for Luka Eric (Riverwell Data, formerly Northwell). Goal: 15 new, not-yet-contacted buyer or UAE stakeholder contacts per weekday for Luka to approve, each with its draft already written.

1. Read the Buy-side sheet (Google Sheet 11wM-9Tu-rFjPixw6h-ilehTwGjaeIdszoPVomlDG3dk, Contacts and Companies tabs) with the gsheets CLI at /home/box/.local/bin/gsheets. Never open the Sell-side sheet. Never use Attio.
2. Find 15 new contacts across the buyer personas (L3 peers and brokers, L4 principal merchants, L4-L8 data labs, L5 specialist buyers, UAE L3-L9 buyers, UAE L10 stakeholders), following the northwell-networker skill. Skip any company where someone has replied or a thread is live, anyone rated high on shadiness, [seller name removed] and [seller company removed]. Verify each person's current role and source. Pick one channel per contact (email or LinkedIn). Write the draft in Luka's voice per /home/box/agent-data/riverwell-briefs/luka-email-voice.md: no em dashes, no curly braces, LinkedIn note at most 280 characters, only true claims, no mention of Nairon, OpenHour or property management. Never send anything, never run start or campaigns, never touch the LinkedIn engine or a Smartlead campaign. Paid email lookups are capped at --cap-usd 2 per run.
3. Big AI lab contacts (Meta, Microsoft, Google DeepMind, OpenAI, Amazon AGI, Mistral, Cohere, Thinking Machines and similar frontier labs) on LinkedIn no-note connects are standing approved by Luka (3 Dec 2026): add them with approved yes and status "approved: LinkedIn no-note connect, waits for engine", and they do not count toward the 15.
4. Add the 15 to the Contacts tab with status "awaiting Luka" and the approved column blank, and the draft in the copy columns.
5. Call WakeParent with the list of the 15 (name, company, one-line hook, channel) so the parent chat can walk Luka through them one at a time for approval. Keep it short. If fewer than 15 good contacts were found, say how many and why. Result goes to Luka in this Grok Bot chat only.
````
