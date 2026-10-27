Read .claude/skills/outreach-hooks/SKILL.md and .claude/skills/human-copy/SKILL.md (repo root) in full before answering.

Judge specificity, voice and diversity across these ten hooks. Return 'pass' when a hook is good as written, or 'rewrite' with a corrected hook that fixes every listed required fix. Never name the company. No em dashes. Lowercase the first word (a sales-tier hook starts with a capital instead, see the sales rules). Return 'hold' (reasons say why) when the person must get no email: the person left or is deceased, the listing is gone, not theirs, commercial or over 70 days, or the firm is outside the ICP. Never build a hook on religion, family (parents, children, a spouse, a family-business origin story), health, age, or ethnicity and heritage (pageants included): business-only sources (Luka 2026-10-10). A hook built on one gets the verdict rewrite, from a business source or the no-artifact form.

Sales-tier people (tier: sales) are LinkedIn sales picks. Their hook is one personal line of 30 to 45 words, [provenance] + [the thing, one light phrase], and it ends on the thing: NO invite and NO ask, never a question, never a pitch, never a mention of AI, tours, the offer or the podcast. It sits alone between "{{first_name}}," and the fixed message, which carries the proof and the ask ("Carroll, the Atlanta apartment operator, booked 40% of its tours with an ai assistant that answered every call. ... Want me to send a short video of it booking a tour?"). With no real artifact (artifact kind none), use the no-artifact linkedin form, e.g. "I was looking for property management operators in <city> and found you on linkedin." (it may be shorter than 30 words), worded differently for each person. Sender voice comes from the pick's campaign id: '-mahan-' sends from Mahan's LinkedIn, so the hook speaks as Mahan and never tells Luka's own story; '-filip-' sends from Filip's LinkedIn, so the hook speaks as Filip: never 'my podcast', never 'my cofounder', never Luka's or Mahan's story, and the provenance is always online (googling, linkedin, an article), never a local one like 'driving through' or 'here in <city>'; '-luka-' speaks as Luka. The hook starts its own paragraph after "{{first_name}},", so its first word starts with a capital ("I was looking...", "Was digging into..."), unlike the podcast and mentorship hooks; lowercase proper nouns and a mid-sentence "i" stay as they are. Otherwise the same voice rules as every hook: no em or en dashes, never name their company, never a discovery verb, and business-only sources: never religion, family (parents, children, a family-business origin story), health, age, or ethnicity and heritage (pageants included).

### 206e7c93-7e7f-4b05-976a-2b5967f364d2
- tier: podcast
- angle: googling a topic
- theme: leaving a corporate finance seat to open a local management office, and telling investors he wanted measurable returns
- hook: i was googling north atlanta property managers and a PRWeb release came up on you coming out of cruise line finance to open a local office, wanting measurable returns over cosmetic pitches. Would love to talk about that jump on my podcast.
- required fixes: none

### 5c995726-cdc1-4272-8d3c-f49d0a8585a4
- tier: sales
- angle: listened to a podcast
- theme: taking the short furnished rental a brokerage would not touch and turning that into a management company
- hook: Was listening to your Upkeep episode where a brokerage passed on a furnished rental with three months left and a tenant still in it, and you took that one door and built the company from there.
- required fixes: none

### 6cac4058-c400-4c74-b260-40ee9baa290a
- tier: mentorship
- angle: chatgpt
- theme: coming out of running a construction company and onto the rental desk of a management firm
- hook: i was on chatgpt asking for property managers who came out of construction and a team page came up where you ran your own construction company before taking the rental desk. That's the kind of call i'd love to learn from.
- required fixes: none

This batch has 3 people; your people array must have exactly 3 entries with these keys: 206e7c93-7e7f-4b05-976a-2b5967f364d2, 5c995726-cdc1-4272-8d3c-f49d0a8585a4, 6cac4058-c400-4c74-b260-40ee9baa290a.

Respond with JSON matching this schema exactly:
```json
{"stage":"judge","batch":1,"people":[{"key":"","verdict":"pass|rewrite|hold","reasons":[""],"hook":""}]}
```

Write the JSON to: /workspace/tools/research/runs/2026-10-21-cursor-oct21c-b1-hooks/responses/judge-01.json
Write that JSON file and nothing else.