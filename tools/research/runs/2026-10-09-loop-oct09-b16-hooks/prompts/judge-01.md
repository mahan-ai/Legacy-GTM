Read ~/.claude/skills/outreach-hooks/SKILL.md and ~/.claude/skills/human-copy/SKILL.md in full before answering.

Judge specificity, voice and diversity across these ten hooks. Return 'pass' when a hook is good as written, or 'rewrite' with a corrected hook that fixes every listed required fix. Never name the company. No em dashes. Lowercase the first word. Return 'hold' (reasons say why) when the person must get no email: the person left or is deceased, the listing is gone, not theirs, commercial or over 70 days, or the firm is outside the ICP.

Sales-tier people (tier: sales) are LinkedIn sales picks. Their hook is one personal line of 30 to 45 words, [provenance] + [the thing, one light phrase], and it ends on the thing: NO invite and NO ask, never a question, never a pitch, never a mention of AI, tours, the offer or the podcast. It sits alone between "{{first_name}}," and the fixed message, which carries the proof and the ask ("Carroll, the Atlanta apartment operator, booked 40% of its tours with an ai assistant that answered every call. ... Want me to send a short video of it booking a tour?"). With no real artifact (artifact kind none), use the no-artifact linkedin form, e.g. "i was looking for property management operators in <city> and found you on linkedin." (it may be shorter than 30 words), worded differently for each person. Sender voice comes from the pick's campaign id: '-mahan-' sends from Mahan's LinkedIn, so the hook speaks as Mahan and never tells Luka's own story; '-luka-' speaks as Luka. Same voice rules as every hook: first word lowercase, no em or en dashes, never name their company, never a discovery verb.

### 36a1e8cf-28fc-493a-be83-b8d8c9d9fc39
- tier: mentorship
- angle: rabbit hole on a topic
- theme: a long-term investor patiently building scale in a new market rather than chasing quick flips
- hook: went down a rabbit hole on phoenix office deals and a connect cre piece had you buying in scottsdale to keep growing out there as a long term owner. That kind of patience is something i'd love to learn from.
- required fixes: none

### 4fc0c9e7-5567-4614-a879-789050680527
- tier: sales
- angle: googling a topic
- theme: making development decisions today with an eye on how they'll look several years out
- hook: i was googling what came out of interface austin multifamily this year and the panel you moderated came up, asking which of today's development decisions we'll be glad about in 2029. Good question for anyone building right now.
- required fixes: none

### 828295f7-0e1f-4bcf-9583-4119622f6ee9
- tier: podcast
- angle: digging through company history
- theme: pivoting into real estate leasing from a completely unrelated career and building deep tenant-rep expertise from scratch
- hook: was digging through old long island business news hire announcements and one had you jumping into leasing after running ops at a hyperbaric medicine company. Would love to hear about switching careers into real estate on my podcast.
- required fixes: none

### 84bba703-003e-4db0-82be-99b57a655447
- tier: sales
- angle: listened to a podcast
- theme: being one of the original few who built an entire industry from nothing
- hook: was listening to an alex and annie episode on the women who built vacation rentals from the ground up, and you were one of the originals they honored. Must have been something to be there at the very start.
- required fixes: none

### 8f60de57-8581-4c1e-a7de-6ee3ac607f80
- tier: podcast
- angle: googled the company
- theme: a fast internal rise earned through operational performance rather than seniority
- hook: your bio came up when i was googling maryland multifamily operators, director of ops to president in about four years. I would love for you to talk about earning your way up through operations on my podcast.
- required fixes: none

### 9b114ab3-bd8d-486f-bfd3-d84db82008a5
- tier: sales
- angle: reading up on a topic
- theme: staying driven and refusing to slow down decades into building a company
- hook: i was reading up on new river valley builders and an old nrv magazine profile had you telling a younger guy that enough was a long time ago when he asked about slowing down. Love that answer.
- required fixes: none

### 9d60e5cd-23fe-42b5-b376-f187c93bd330
- tier: mentorship
- angle: digging into a market
- theme: capping off a multi-decade career of building something lasting and stepping back on his own terms
- hook: ended up on the sun-times story about you selling the portfolio after 50 years while i was reading about chicago's affordable housing market. Building something that lasts that long is the kind of thinking i want in my corner.
- required fixes: none

### d5b8ca77-140a-4fe3-923f-f42f2a206ab7
- tier: podcast
- angle: looking for guests
- theme: a competitive athlete's discipline carrying over into building a second career in business
- hook: i was looking for raleigh owners with a good story and your wake county roundup episode came up, from playing mcenroe on tour to running real estate. I'd love for you to share how tennis shaped the way you run things, on my podcast.
- required fixes: none

### e7aa6593-7200-401d-8dee-3b2b0e3c0ff1
- tier: sales
- angle: linkedin feed
- theme: rising from an entry-level start to leading a whole division through sustained growth
- hook: the post about you joining the leadership team showed up in my linkedin feed this summer, from intern to running the management side. Not many people climb the whole ladder in one place like that.
- required fixes: none

### eb5a130f-b19b-4ed2-aa0d-7a517bcdd39b
- tier: podcast
- angle: chatgpt
- theme: 
- hook: found you on linkedin while looking for property management owners around milwaukee. Would really like to hear what you make of all the AI tools showing up in the industry, maybe even on my podcast.
- required fixes: none

This batch has 10 people; your people array must have exactly 10 entries with these keys: 36a1e8cf-28fc-493a-be83-b8d8c9d9fc39, 4fc0c9e7-5567-4614-a879-789050680527, 828295f7-0e1f-4bcf-9583-4119622f6ee9, 84bba703-003e-4db0-82be-99b57a655447, 8f60de57-8581-4c1e-a7de-6ee3ac607f80, 9b114ab3-bd8d-486f-bfd3-d84db82008a5, 9d60e5cd-23fe-42b5-b376-f187c93bd330, d5b8ca77-140a-4fe3-923f-f42f2a206ab7, e7aa6593-7200-401d-8dee-3b2b0e3c0ff1, eb5a130f-b19b-4ed2-aa0d-7a517bcdd39b.

Respond with JSON matching this schema exactly:
```json
{"stage":"judge","batch":1,"people":[{"key":"","verdict":"pass|rewrite|hold","reasons":[""],"hook":""}]}
```

Write the JSON to: /Users/lukaeric/.superset/projects/gtm-hub/tools/research/runs/2026-10-09-loop-oct09-b16-hooks/responses/judge-01.json
Write that JSON file and nothing else.