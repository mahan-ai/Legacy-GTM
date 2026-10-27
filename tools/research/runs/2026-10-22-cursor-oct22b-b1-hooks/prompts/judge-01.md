Read .claude/skills/outreach-hooks/SKILL.md and .claude/skills/human-copy/SKILL.md (repo root) in full before answering.

Judge specificity, voice and diversity across these ten hooks. Return 'pass' when a hook is good as written, or 'rewrite' with a corrected hook that fixes every listed required fix. Never name the company. No em dashes. Lowercase the first word (a sales-tier hook starts with a capital instead, see the sales rules). Return 'hold' (reasons say why) when the person must get no email: the person left or is deceased, the listing is gone, not theirs, commercial or over 70 days, or the firm is outside the ICP. Never build a hook on religion, family (parents, children, a spouse, a family-business origin story), health, age, or ethnicity and heritage (pageants included): business-only sources (Luka 2026-10-10). A hook built on one gets the verdict rewrite, from a business source or the no-artifact form.

Sales-tier people (tier: sales) are LinkedIn sales picks. Their hook is one personal line of 30 to 45 words, [provenance] + [the thing, one light phrase], and it ends on the thing: NO invite and NO ask, never a question, never a pitch, never a mention of AI, tours, the offer or the podcast. It sits alone between "{{first_name}}," and the fixed message, which carries the proof and the ask ("Carroll, the Atlanta apartment operator, booked 40% of its tours with an ai assistant that answered every call. ... Want me to send a short video of it booking a tour?"). With no real artifact (artifact kind none), use the no-artifact linkedin form, e.g. "I was looking for property management operators in <city> and found you on linkedin." (it may be shorter than 30 words), worded differently for each person. Sender voice comes from the pick's campaign id: '-mahan-' sends from Mahan's LinkedIn, so the hook speaks as Mahan and never tells Luka's own story; '-filip-' sends from Filip's LinkedIn, so the hook speaks as Filip: never 'my podcast', never 'my cofounder', never Luka's or Mahan's story, and the provenance is always online (googling, linkedin, an article), never a local one like 'driving through' or 'here in <city>'; '-luka-' speaks as Luka. The hook starts its own paragraph after "{{first_name}},", so its first word starts with a capital ("I was looking...", "Was digging into..."), unlike the podcast and mentorship hooks; lowercase proper nouns and a mid-sentence "i" stay as they are. Otherwise the same voice rules as every hook: no em or en dashes, never name their company, never a discovery verb, and business-only sources: never religion, family (parents, children, a family-business origin story), health, age, or ethnicity and heritage (pageants included).

### 01008c9e-c030-4c0d-8181-0088fb42cff7
- tier: mentorship
- angle: searching linkedin for a topic
- theme: 
- hook: i was searching linkedin for property management owners in okemos to learn from, and found you there.
- required fixes: none

### 11b0e25c-3fd5-42b6-a003-4dcbe9a67cf0
- tier: podcast
- angle: googling a topic
- theme: giving a builder's sales team a way to close buyers who still have a house to sell
- hook: i was googling how builder sales teams get the tools to close more homes, and your post on a new orleans meeting came up. I would love for you to share how you get a sales team those tools, on our podcast.
- required fixes: none

### 3f5d0336-ddce-43e2-86ec-8e3bb817c980
- tier: mentorship
- angle: googled the company
- theme: managing someone else's rental the way you would manage your own, with the fee and the numbers in the open
- hook: was googling how bend and redmond managers run someone else's rental, and your about page had you pricing it like your own, fee in the open. That's the kind of thinking i want in my corner.
- required fixes: none

### 53c7f45b-ce98-439b-beaf-48e11d02c0db
- tier: podcast
- angle: reading up on a topic
- theme: redesigning the roles around one outcome each before adding software
- hook: i was reading up on operators who stop once the back office is centralized, and a blueprint interview had you giving each role one outcome before any software goes in. Would love to have you unpack that one on my podcast.
- required fixes: none

### 75800eb1-f3a9-4072-b5ec-b12b3fc88d1f
- tier: podcast
- angle: looking for guests
- theme: a third-party manager who brings the owner a solution instead of a list of problems
- hook: i was looking for podcast guests on how third party managers talk to owners, and your multi-family grit episode came up on bringing a solution instead of a list of problems. Want to go deeper on it on my podcast?
- required fixes: none

### 7fdd0e02-2578-4e1c-895e-658cff059da0
- tier: mentorship
- angle: chatgpt
- theme: building a brokerage around everyone who needs a roof, not only the people buying and selling
- hook: i was on chatgpt asking why brokerages only cover people buying and selling, and a listing agent lifestyle interview had you building the shop around everyone who needs a roof. That's the kind of call i'd love to learn from.
- required fixes: none

### e3b8ab1c-e941-4a2f-9a12-cb3178afc484
- tier: podcast
- angle: linkedin feed
- theme: a local operator going to Washington to speak for the rental business
- hook: a post about you heading to washington with the mid michigan association popped up while i was looking through linkedin. Would you talk about local operators speaking for the rental business on my podcast?
- required fixes: none

### fc7f16ca-1da4-4213-a05b-979802553468
- tier: sales
- angle: listened to a podcast
- theme: building apartments with a factory rhythm so the housing costs less
- hook: Was listening to your lean blog interview on building apartments with a factory rhythm, where materials go out in kits and the next trade gets the right parts, so the housing costs less.
- required fixes: none

This batch has 8 people; your people array must have exactly 8 entries with these keys: 01008c9e-c030-4c0d-8181-0088fb42cff7, 11b0e25c-3fd5-42b6-a003-4dcbe9a67cf0, 3f5d0336-ddce-43e2-86ec-8e3bb817c980, 53c7f45b-ce98-439b-beaf-48e11d02c0db, 75800eb1-f3a9-4072-b5ec-b12b3fc88d1f, 7fdd0e02-2578-4e1c-895e-658cff059da0, e3b8ab1c-e941-4a2f-9a12-cb3178afc484, fc7f16ca-1da4-4213-a05b-979802553468.

Respond with JSON matching this schema exactly:
```json
{"stage":"judge","batch":1,"people":[{"key":"","verdict":"pass|rewrite|hold","reasons":[""],"hook":""}]}
```

Write the JSON to: /workspace/tools/research/runs/2026-10-22-cursor-oct22b-b1-hooks/responses/judge-01.json
Write that JSON file and nothing else.