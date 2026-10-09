Read ~/.claude/skills/outreach-hooks/SKILL.md and ~/.claude/skills/human-copy/SKILL.md in full before answering.

Judge specificity, voice and diversity across these ten hooks. Return 'pass' when a hook is good as written, or 'rewrite' with a corrected hook that fixes every listed required fix. Never name the company. No em dashes. Lowercase the first word. Return 'hold' (reasons say why) when the person must get no email: the person left or is deceased, the listing is gone, not theirs, commercial or over 70 days, or the firm is outside the ICP.

Sales-tier people (tier: sales) are LinkedIn sales picks. Their hook is one personal line of 30 to 45 words, [provenance] + [the thing, one light phrase], and it ends on the thing: NO invite and NO ask, never a question, never a pitch, never a mention of AI, tours, the offer or the podcast. It sits alone between "{{first_name}}," and the fixed message, which carries the proof and the ask ("Carroll, the Atlanta apartment operator, booked 40% of its tours with an ai assistant that answered every call. ... Want me to send a short video of it booking a tour?"). With no real artifact (artifact kind none), use the no-artifact linkedin form, e.g. "i was looking for property management operators in <city> and found you on linkedin." (it may be shorter than 30 words), worded differently for each person. Sender voice comes from the pick's campaign id: '-mahan-' sends from Mahan's LinkedIn, so the hook speaks as Mahan and never tells Luka's own story; '-luka-' speaks as Luka. Same voice rules as every hook: first word lowercase, no em or en dashes, never name their company, never a discovery verb.

### 70bc69bc-bc47-4660-9ed5-de149bb2b6cf
- tier: sales
- angle: linkedin feed
- theme: investing in your own growth even once you've already made it to the top
- hook: scrolling through louisville property managers on linkedin, your post about finishing a USF corporate training course came up. Nice to see someone at your level still going back to class.
- required fixes: none

### 7d80b741-8194-44e0-b81d-da39a67392df
- tier: sales
- angle: searching linkedin for a topic
- theme: climbing every rung of a career without ever leaving the one company
- hook: i was searching linkedin for student housing operators and landed on your profile, the whole climb from regional manager to VP without ever switching firms. You don't see that kind of run much anymore.
- required fixes: none

### a02bd9d1-9cb1-436d-88bd-4cfeef9804af
- tier: podcast
- angle: looking for guests
- theme: building a team that shows up to get better even when nobody's making them
- hook: i was scouting guests for my podcast and found your post on the monthly training your team chooses to show up for. Would you talk about building a team like that on the show?
- required fixes: none

### a5b871ae-8f8f-4cfc-a43d-f69ce6eab564
- tier: podcast
- angle: listened to a podcast
- theme: swapping war stories about a build with the trade partners who were there for it
- hook: a tile supplier's linkedin post had your tile happy hour episode in it, recorded right on a long island job site. I would love to hear more of those build stories on my podcast.
- required fixes: none

### bf31a27c-64e8-4e8b-962e-543b2a7cb13a
- tier: mentorship
- angle: rabbit hole on a topic
- theme: four decades in, still the one accepting the award for the deals you built
- hook: spent an evening on long island housing history and your 2024 developer of the year award was in there, forty plus years of deals and still at it. That's the kind of career i'd love to learn from.
- required fixes: none

### d077f9c7-6b31-4cd5-9b2e-75e3821e1820
- tier: podcast
- angle: googled the company
- theme: pairing high-end design with the kind of care that actually makes a place feel like home
- hook: i was digging into luxury rentals around clayton and a ladue news piece had you talking about pairing great design with real care. If you're open to it i'd love to get into what makes a building feel like home on my podcast.
- required fixes: none

### ef6674b6-96c9-48d2-ba4d-db1adcf36be5
- tier: podcast
- angle: chatgpt
- theme: 
- hook: found you on linkedin while looking for property managers around the east bay. I'd love your read on where AI actually fits in this business, maybe even on my podcast.
- required fixes: none

This batch has 7 people; your people array must have exactly 7 entries with these keys: 70bc69bc-bc47-4660-9ed5-de149bb2b6cf, 7d80b741-8194-44e0-b81d-da39a67392df, a02bd9d1-9cb1-436d-88bd-4cfeef9804af, a5b871ae-8f8f-4cfc-a43d-f69ce6eab564, bf31a27c-64e8-4e8b-962e-543b2a7cb13a, d077f9c7-6b31-4cd5-9b2e-75e3821e1820, ef6674b6-96c9-48d2-ba4d-db1adcf36be5.

Respond with JSON matching this schema exactly:
```json
{"stage":"judge","batch":2,"people":[{"key":"","verdict":"pass|rewrite|hold","reasons":[""],"hook":""}]}
```

Write the JSON to: /Users/lukaeric/.superset/projects/gtm-hub/tools/research/runs/2026-10-09-loop-oct09-b17-hooks/responses/judge-02.json
Write that JSON file and nothing else.