Read ~/.claude/skills/outreach-hooks/SKILL.md and ~/.claude/skills/human-copy/SKILL.md in full before answering.

Judge specificity, voice and diversity across these ten hooks. Return 'pass' when a hook is good as written, or 'rewrite' with a corrected hook that fixes every listed required fix. Never name the company. No em dashes. Lowercase the first word. Return 'hold' (reasons say why) when the person must get no email: the person left or is deceased, the listing is gone, not theirs, commercial or over 70 days, or the firm is outside the ICP.

Sales-tier people (tier: sales) are LinkedIn sales picks. Their hook is one personal line of 30 to 45 words, [provenance] + [the thing, one light phrase], and it ends on the thing: NO invite and NO ask, never a question, never a pitch, never a mention of AI, tours, the offer or the podcast. It sits alone between "{{first_name}}," and the fixed message, which carries the proof and the ask ("Carroll, the Atlanta apartment operator, booked 40% of its tours with an ai assistant that answered every call. ... Want me to send a short video of it booking a tour?"). With no real artifact (artifact kind none), use the no-artifact linkedin form, e.g. "i was looking for property management operators in <city> and found you on linkedin." (it may be shorter than 30 words), worded differently for each person. Sender voice comes from the pick's campaign id: '-mahan-' sends from Mahan's LinkedIn, so the hook speaks as Mahan and never tells Luka's own story; '-luka-' speaks as Luka. Same voice rules as every hook: first word lowercase, no em or en dashes, never name their company, never a discovery verb.

### 09bf6b00-992f-4170-b361-515ba7e31586
- tier: podcast
- angle: chatgpt
- theme: 
- hook: found you on linkedin while looking into long island property management. Would love to hear what you make of all the AI stuff hitting the industry, maybe even on my podcast.
- required fixes: none

### 1156e232-fedb-40d9-bd62-2aa7a0cd6016
- tier: podcast
- angle: googled the company
- theme: bringing affordable workforce housing to an overlooked downtown lot by leaning on deep local market relationships
- hook: i was googling workforce housing in downtown boise and your firm was part of a proposal for the idaho street lot. Would love to have you on my podcast to talk about housing for working people in a city growing this fast.
- required fixes: none

### 142584d4-6e73-46d1-b63a-fab41b63dd03
- tier: podcast
- angle: looking for guests
- theme: building a company's culture and team loyalty over a full decade in one city
- hook: i was looking for san diego owners to have on my podcast and found your post on hitting ten years. Would love to have you on to talk about building a team that sticks around that long.
- required fixes: none

### 281e09c4-581a-4d64-a313-0482dc44866d
- tier: podcast
- angle: their about page
- theme: rising from in-house counsel to sole owner of the firm he helped build
- hook: ended up on your bio looking at who owns what around dc, general counsel in 1987 and buying the whole firm in 1996. I would love to have you on my podcast to talk about going from in-house lawyer to owner.
- required fixes: none

### 2b1adb3b-feb7-4c2d-a52b-eed29be17b88
- tier: mentorship
- angle: reading up on a topic
- theme: chasing one tenant's offhand comment all the way into a cross-country research trip to rethink what residents actually want
- hook: i was reading up on what residents want from apartment life and found the NAA piece on your multi city tour, all because one resident said take me to your favorite places. That's the kind of curiosity i want in my corner.
- required fixes: none

### 4fa41657-87a9-4cea-810e-65894495c82f
- tier: podcast
- angle: digging through company history
- theme: bringing an old, shuttered building back to life for the community
- hook: was going through some pullman history and the daily evergreen had you sizing up whether the shuttered audian theater could reopen for live shows. Would love to have you on my podcast to talk about bringing old buildings back to life.
- required fixes: none

### 5820ea3f-1d93-42a5-b4cb-b309ebffbe83
- tier: podcast
- angle: digging into a market
- theme: a long-tenured employee earning a promotion to lead everything he once helped build piece by piece
- hook: been digging into the north jersey market and real estate nj ran a piece on you taking over all of construction after years on the team. I would love for you to share how you grew into that role on my podcast.
- required fixes: none

### 5900614a-ff8b-441a-b6b2-abe7e35cbc68
- tier: podcast
- angle: rabbit hole on a topic
- theme: two decades building a name in one regional office market before moving to a bigger platform
- hook: went down a rabbit hole on stamford office leasing and found you've been at it for over twenty years across fairfield county. Would love to have you on my podcast to talk about building a name in one market.
- required fixes: none

### 6a0f02d0-30c9-46fc-9f83-802112dab511
- tier: sales
- angle: googling a topic
- theme: 
- hook: ran into you on linkedin while getting to know who runs multifamily around dallas.
- required fixes: none

### 78f927bb-4460-4093-aa77-e527bb113609
- tier: podcast
- angle: googling a topic
- theme: growing up inside one company, from an intern learning the ropes to running the department
- hook: the post about your eight years came up when i was googling how san diego leasing teams grow their own people, high school intern to running leasing. Would love to have you on my podcast to talk about growing up inside one company.
- required fixes: none

This batch has 10 people; your people array must have exactly 10 entries with these keys: 09bf6b00-992f-4170-b361-515ba7e31586, 1156e232-fedb-40d9-bd62-2aa7a0cd6016, 142584d4-6e73-46d1-b63a-fab41b63dd03, 281e09c4-581a-4d64-a313-0482dc44866d, 2b1adb3b-feb7-4c2d-a52b-eed29be17b88, 4fa41657-87a9-4cea-810e-65894495c82f, 5820ea3f-1d93-42a5-b4cb-b309ebffbe83, 5900614a-ff8b-441a-b6b2-abe7e35cbc68, 6a0f02d0-30c9-46fc-9f83-802112dab511, 78f927bb-4460-4093-aa77-e527bb113609.

Respond with JSON matching this schema exactly:
```json
{"stage":"judge","batch":1,"people":[{"key":"","verdict":"pass|rewrite|hold","reasons":[""],"hook":""}]}
```

Write the JSON to: /Users/lukaeric/.superset/projects/gtm-hub/tools/research/runs/2026-10-09-loop-oct09-b13-hooks/responses/judge-01.json
Write that JSON file and nothing else.