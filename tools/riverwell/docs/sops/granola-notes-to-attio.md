---
name: Call notes to Attio
area: Company
run_by: [Grok bot]
bots: [chief-of-staff]
needs_a_human_go: no
saved_in_grok_as: "Granola Riverwell notes to Attio"
state_in_grok: Live
status: Approved
approved: 2026-12-04
read_from_grok: 2026-12-03
---
# Call notes to Attio

Every Riverwell call lands on the right company and person in Attio, with the full transcript.

## When it runs
- When a Granola note gets its summary, or changes.
- Run by Chief of Staff.

## Steps
1. Read the note: title, folder, attendees, summary, full transcript.
2. Decide if it is a Riverwell note. The Riverwell folder: yes. Client and personal folders: no. No folder: judge by attendee email domains, then title, then content.
3. An internal call about one buyer, seller or partner is logged on that company as "Internal: topic". General process and standup calls are skipped.
4. Check Attio for a note that already holds this Granola link. If it exists, add only what changed.
5. Otherwise find the company and people in Attio, create any that are missing, and add the note on each.
6. Note layout: highlights on top (title, date, summary, next steps, link), full transcript below. Past about 50,000 characters, split into "Transcript (part N)".
7. Tell Luka in one line per note which records it went to.

## Never
- Email or message anyone.
- Create a second copy of a note or an obvious duplicate record.
- Push a note it cannot place. It asks Luka first.

## Result
- One Attio note per company and per person, with the Granola link.

## Run by
- [Chief of Staff](../bots/chief-of-staff.md)

## The instruction as saved in Grok (2026-12-03)

Copied word for word, except that seller names are removed (this repo keeps them out of git).

````text
One or more of Luka's Granola notes just got an AI summary or changed. The wake lists each one's note_id and title. The same note can come back after later edits, so handle each note_id once.

For each note:
1. Read it through the connected Granola connector, using its meeting read, search and transcript tools with that note_id: title, folders, attendees, summary, and the full transcript. The transcript tool pages its output (default about 40,000 bytes): request a large limit (for example 200,000 characters), and if it reports truncated: true, keep fetching from next_offset until you have all total_chars.
2. Decide whether it's a Riverwell Data note (Riverwell is Luka's AI training data brokerage, riverwelldata.com, formerly Northwell; it covers data sellers, data buyers, labs, brokers and partners such as Polyshares).
   - If it's in the Granola Riverwell folder (fol_h1ux4hrg96cms7), it's Riverwell.
   - If it's in the Keylead (fol_czvz3772ndadv7) or Mellow/Mello (fol_v7pfbws53ph87e) folder, skip it. Also skip KeyLead or Kiwi product work, Mellow, Nairon-internal dev or ops, personal or family notes, and anything else.
   - If it has no folder, judge from the attendee email domains, then the title, then the summary content.
   - Internal Riverwell meetings (only Luka, Mahan, Obaid or other Riverwell/Nairon people) are pushed when they substantially discuss one or more specific buyers, sellers or partners, for example a brief or debrief after a call. Log them on each of those companies (and on the external people discussed, where clear), titled "Internal: <topic>". Skip internal meetings that are only general process, strategy, goals or standups with no specific counterparty.
   - If you still can't tell, don't push it. Tell Luka in one line with the note title and its link (https://notes.granola.ai/d/<note_id>), and ask whether it's Riverwell.
3. For a Riverwell note, first check Attio for an existing note that contains this Granola link. If one exists, it was already pushed; at most add the changes (including a transcript if it's missing), and never add a second copy. Otherwise push it to Attio through the connected Attio connector. Find the company and people by attendee email or domain and by the names in the note, and create any that are missing. Add a note on the company record, and on each person. Each note has this layout:
   - Highlights at the top: meeting title, date (Dubai time), a short summary, next steps, and the Granola link.
   - Below them, a "Full transcript" section with the complete, unabridged Granola transcript, with speaker labels where Granola provides them. Attio notes are capped at about 50,000 characters, so if a note would go over, split the transcript across consecutive notes titled "Transcript (part N)" rather than cutting it short.
   Luka is cleaning up Attio, so match existing records carefully and don't create obvious duplicates.
4. Never send email or messages to anyone.

Where the results go: this chat with Luka. After a push, send one short line per note naming it and the Attio records it went to. Send nothing for notes skipped as non-Riverwell or already pushed.
````
