Read .claude/skills/outreach-hooks/SKILL.md and .claude/skills/human-copy/SKILL.md (repo root) in full before answering.

Judge specificity, voice and diversity across these ten hooks. Return 'pass' when a hook is good as written, or 'rewrite' with a corrected hook that fixes every listed required fix. Never name the company. No em dashes. Lowercase the first word (a sales-tier hook starts with a capital instead, see the sales rules). Return 'hold' (reasons say why) when the person must get no email: the person left or is deceased, the listing is gone, not theirs, commercial or over 70 days, or the firm is outside the ICP. Never build a hook on religion, family (parents, children, a spouse, a family-business origin story), health, age, or ethnicity and heritage (pageants included): business-only sources (Luka 2026-10-10). A hook built on one gets the verdict rewrite, from a business source or the no-artifact form.

Sales-tier people (tier: sales) are LinkedIn sales picks. Their hook is one personal line of 30 to 45 words, [provenance] + [the thing, one light phrase], and it ends on the thing: NO invite and NO ask, never a question, never a pitch, never a mention of AI, tours, the offer or the podcast. It sits alone between "{{first_name}}," and the fixed message, which carries the proof and the ask ("Carroll, the Atlanta apartment operator, booked 40% of its tours with an ai assistant that answered every call. ... Want me to send a short video of it booking a tour?"). With no real artifact (artifact kind none), use the no-artifact linkedin form, e.g. "I was looking for property management operators in <city> and found you on linkedin." (it may be shorter than 30 words), worded differently for each person. Sender voice comes from the pick's campaign id: '-mahan-' sends from Mahan's LinkedIn, so the hook speaks as Mahan and never tells Luka's own story; '-filip-' sends from Filip's LinkedIn, so the hook speaks as Filip: never 'my podcast', never 'my cofounder', never Luka's or Mahan's story, and the provenance is always online (googling, linkedin, an article), never a local one like 'driving through' or 'here in <city>'; '-luka-' speaks as Luka. The hook starts its own paragraph after "{{first_name}},", so its first word starts with a capital ("I was looking...", "Was digging into..."), unlike the podcast and mentorship hooks; lowercase proper nouns and a mid-sentence "i" stay as they are. Otherwise the same voice rules as every hook: no em or en dashes, never name their company, never a discovery verb, and business-only sources: never religion, family (parents, children, a family-business origin story), health, age, or ethnicity and heritage (pageants included).

### ade6436f-dad8-4a3f-9507-d250527ffab3
- tier: podcast
- angle: looking for guests
- theme: 
- hook: looking for operators around columbus for a guest spot, and found you on linkedin. Would love to hear what you make of all the AI stuff coming into the industry, maybe even on our podcast.
- required fixes: none

### deb21c90-eec4-4434-89c4-4486b6619874
- tier: sales
- angle: googling a topic
- theme: finishing a downtown rehab after the work ran long and cost more than planned
- hook: I was googling downtown apartment rehabs in tracy and a 2006 tracy press piece had you finishing the jewel apartments job after it ran long and cost more than planned.
- required fixes: none

### fc1f4b4a-4ff6-4bfd-8546-84c813e6ce9d
- tier: podcast
- angle: chatgpt
- theme: reaching student renters on the apps they already use instead of a contact form
- hook: a forbes council note came up when i was on chatgpt asking how shops reach student renters, and you said put the leasing talk on the apps they already open. Want to go deeper on that on our podcast?
- required fixes: none

This batch has 3 people; your people array must have exactly 3 entries with these keys: ade6436f-dad8-4a3f-9507-d250527ffab3, deb21c90-eec4-4434-89c4-4486b6619874, fc1f4b4a-4ff6-4bfd-8546-84c813e6ce9d.

Respond with JSON matching this schema exactly:
```json
{"stage":"judge","batch":2,"people":[{"key":"","verdict":"pass|rewrite|hold","reasons":[""],"hook":""}]}
```

Write the JSON to: /workspace/tools/research/runs/2026-10-24-cursor-oct23a-b1-hooks/responses/judge-02.json
Write that JSON file and nothing else.