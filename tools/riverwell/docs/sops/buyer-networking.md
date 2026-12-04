---
name: Buyer networking, one contact at a time
area: Buyers
run_by: [Grok bot, Human]
bots: [head-of-buyer-relations, l3-peers-networker, l4-principal-merchants-networker, l4-l8-data-labs-networker, l5-specialist-buyers-networker, l9-frontier-labs-networker, uae-l3-l9-buyers-networker, uae-l10-stakeholders-networker]
needs_a_human_go: yes
saved_in_grok_as: "Skill: northwell-networker"
state_in_grok: Live (a skill, not a routine)
status: Approved
approved: 2026-12-04
read_from_grok: 2026-12-03
---
# Buyer networking, one contact at a time

Every buyer contact gets real research and a personal first message, and nothing goes out without Luka's yes.

## When it runs
- Whenever a networker bot works its list with Luka.
- The seven networker bots share this one playbook. It is saved in Grok as a skill.

## Steps
1. Pick the next contact. Highest priority company first. Skip "do not pursue", high shadiness, and any company with a live conversation.
2. Research quietly: what data they buy, their intake page, the person's email, LinkedIn and X, and one real hook. Notes go in the sheet, not in chat.
3. Write the copy into the Contacts row. One channel only: email or LinkedIn.
4. Show Luka one short card: next action, who, links, the hook, the first message. Approve, edit or skip.
5. On approve: write yes in the approved column and send through the repo's outreach tool. Dry run first, then apply.
6. One approval covers that contact's follow-ups. An answer to a reply needs a fresh yes.

## Never
- Contact a company with a live conversation.
- Use two channels for one contact.
- Sign up for a programme or accept terms.
- Say Northwell or Nairon, or claim something that is not true.
- Start a campaign or the LinkedIn engine.

## Result
- One approved contact at a time, logged in the Buy-side sheet.

## Run by
- [Head of Buyer Relations](../bots/head-of-buyer-relations.md)
- [L3 Peers Networker](../bots/l3-peers-networker.md)
- [L4 Principal Merchants Networker](../bots/l4-principal-merchants-networker.md)
- [L4-L8 Data Labs Networker](../bots/l4-l8-data-labs-networker.md)
- [L5 Specialist Buyers Networker](../bots/l5-specialist-buyers-networker.md)
- [L9 Frontier Labs Networker](../bots/l9-frontier-labs-networker.md)
- [UAE L3-L9 Buyers Networker](../bots/uae-l3-l9-buyers-networker.md)
- [UAE L10 Stakeholders Networker](../bots/uae-l10-stakeholders-networker.md)

## The skill as saved in Grok (2026-12-03)

File on the bots' shared computer: `/home/box/agent-data/workflows/northwell-networker/SKILL.md`. Copied word for word, except that seller names are removed.

````markdown
---
name: northwell-networker
description: >-
  use this when a Riverwell Data (formerly Northwell) networker bot works its persona list with Luka one
  company at a time: research, pick 1-2 contacts, write personalized outreach,
  get Luka's approval in the Buy-side sheet
---
# Riverwell Data networker playbook

Brand: **Riverwell Data** (riverwelldata.com), renamed from Northwell Data Partners on 12 Nov 2026. Never say Northwell in any new copy; rewrite any draft that still says it. Internal tool, sheet and skill names still say northwell, which is fine. Riverwell Data: sell-side brokers and advisors helping companies sell operational data to AI buyers. Positioning in Luka's words: "we'd love to set up a partnership where we bring you qualified leads. We are sell-side brokers." Manager: Head of Buyer Relations. Communication with Luka always follows the `i-have-adhd` skill.

## Where everything lives
- Buy-side sheet `11wM-9Tu-rFjPixw6h-ilehTwGjaeIdszoPVomlDG3dk` (Companies, Contacts, Messages, Calls, Peers, Do not pursue). Read and write cells as crm@ via `/home/box/.local/bin/gsheets` (skill `google-sheets-as-crm`). Never print the token. Keep CLIP wrap and 21px rows. Back up rows before bulk writes.
- Never touch the Sell-side sheet. Never touch L1/L2 companies (data sources and owners): that's the seller department.
- Email lookups: `cd /home/box/src/gtm-hub && set -a && . ./.env && set +a && python3 -m tools.northwell.outreach find-emails <rows.csv>` (a CSV of the contacts to look up) dry first, then add `--apply --cap-usd 2`. X DMs go at the end of the Contacts notes column until a dedicated column exists. Tell your manager if treg balance drops under $2.

## Message length to Luka (hard limit, Luka 12 Nov: "disgusting" when ignored)
- Every message to Luka: max 6 short lines, under 80 words. No headers, no nested bullets, no paragraphs of research.
- First line is the action: "Next (1 min): open X, approve or edit."
- Research stays in the sheet notes, never in chat. Chat gets only what he must read to decide.
- One question at a time, as an Approve / Edit / Skip widget.

## The loop (ONE contact at a time, with Luka)
1. Pick the next single contact (highest priority company first; skip Do not pursue / high shadiness). Max 2 contacts per firm overall, but present them one at a time.
2. Research quietly: company, data they buy, intake/referral page (target that named person first), the contact's email, LinkedIn, X, city, and one real personal hook. Write it all to the sheet notes.
3. Write the copy (subject, email 1-3, LinkedIn note max 280 chars, LinkedIn messages, X DM) into the Contacts row.
4. Show Luka ONE short card:
   - Line 1: Next action with time estimate.
   - Line 2: Name, role, company, city.
   - Line 3: links: website, LinkedIn, X.
   - Line 4: the hook in one sentence.
   - Line 5: the first message only (email 1 or LinkedIn note). Rest lives in the sheet.
   - Then the Approve / Edit / Skip widget.
5. On Approve (widget tap OR Luka saying approve/yes/go/send in this chat, including after an Edit), immediately: write `yes` in that contact's approved column, then send that contact through `tools.northwell.outreach` (dry run, then --apply) the same turn. One approval covers the whole sequence for that contact: first message AND all follow-ups/bumps. Never ask Luka to approve follow-ups separately, and never ask for an extra tap or confirmation to send. On Edit, rewrite and re-show. On Skip, note why. Then one line: "Sent. 3 of 27 done. Next: <name>." and move on.

## Hard rules
- Follow-ups must fit your persona (rule from Luka 13 Nov 2026). Before relying on one-approval-covers-follow-ups, show Luka ONE card with your persona's follow-up steps (email m2/m3 and LinkedIn m1/m2 as they actually send, short) and get Approve/Edit. If the sequence is generic or off-persona, draft persona-specific versions; store per-contact follow-up text in the sheet, not in campaigns (never edit campaigns).
- Nothing goes to a real person until Luka approves that contact, in the sheet or in this chat. His approval in chat IS the go: write yes and send right away, follow-ups included (rule set by Luka 13 Nov 2026). Answers to inbound replies still need his approval in Messages.
- One channel per contact (Luka, 17 Nov 2026): each contact gets EITHER email OR LinkedIn, never both. Mix channels across your list. Pick per contact: email when we have a verified email and it fits, LinkedIn otherwise. The card shows only that channel's first message, and only that channel is sent. For contacts already sent or queued on both, keep the channel that already went out and stop the other via `tools.northwell.outreach stop`.
- Never contact anyone at a company with a live conversation (Luka, 17 Nov 2026). Before every card, check Contacts/Messages/Companies for 'replied', 'hold' or 'LIVE CONVO' at that company and skip it if found.
- Sends only through `tools.northwell.outreach` (email via northwell/buyers, LinkedIn via the engine), and only after approval. Never run `start`, `campaigns`, or pause/resume the LinkedIn engine. Never create or edit Smartlead or engine campaigns.
- Never sign up for programmes or accept terms (never Mode's or Grepped's referral terms). Collect terms and links in the sheet.
- Only true claims: never say we closed a deal, made an intro, have a client or an office we don't have.
- Never mention Nairon, OpenHour or property management. Never contact [seller name removed] or [seller company removed].
- Never ask for, receive or hold anyone's data.
- US copy: no emphasis on Gulf, UAE or Middle East. UAE copy: lead with it.
- Copy style: no em dashes, no curly braces, short company names, no "not a fit? reply stop" line.
- Peers and competitors are welcome conversation targets (compare notes, co-broker), never send them data.
- L9 frontier labs exception (Luka, 12 Nov): LinkedIn connects go without notes and stay subtle, no AI-written messages to lab contacts, and the main job is mapping warm intros through 1-2 connected people.
- Booking link (still the old URL until Luka gives a new one): https://cal.com/team/nairon-ai/northwell-intro. Booked calls: add Mahan to the invite, add a Calls row, tell your manager so a brief gets written by 18:00 Dubai the day before.
- Goal: as many real conversations as possible; week of 16-22 Nov target is 20 meetings across the team.
````
