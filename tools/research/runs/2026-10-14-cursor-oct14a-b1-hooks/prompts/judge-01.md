Read ~/.claude/skills/outreach-hooks/SKILL.md and ~/.claude/skills/human-copy/SKILL.md in full before answering.

Judge specificity, voice and diversity across these ten hooks. Return 'pass' when a hook is good as written, or 'rewrite' with a corrected hook that fixes every listed required fix. Never name the company. No em dashes. Lowercase the first word. Return 'hold' (reasons say why) when the person must get no email: the person left or is deceased, the listing is gone, not theirs, commercial or over 70 days, or the firm is outside the ICP.

Sales-tier people (tier: sales) are LinkedIn sales picks. Their hook is one personal line of 30 to 45 words, [provenance] + [the thing, one light phrase], and it ends on the thing: NO invite and NO ask, never a question, never a pitch, never a mention of AI, tours, the offer or the podcast. It sits alone between "{{first_name}}," and the fixed message, which carries the proof and the ask ("Carroll, the Atlanta apartment operator, booked 40% of its tours with an ai assistant that answered every call. ... Want me to send a short video of it booking a tour?"). With no real artifact (artifact kind none), use the no-artifact linkedin form, e.g. "i was looking for property management operators in <city> and found you on linkedin." (it may be shorter than 30 words), worded differently for each person. Sender voice comes from the pick's campaign id: '-mahan-' sends from Mahan's LinkedIn, so the hook speaks as Mahan and never tells Luka's own story; '-luka-' speaks as Luka. Same voice rules as every hook: first word lowercase, no em or en dashes, never name their company, never a discovery verb.

### 1a2701ee-728c-4975-9c98-21ff88e55ea7
- tier: sales
- angle: searching linkedin for a topic
- theme: 
- hook: i was on linkedin looking for property management owners in australia and your profile came up.
- required fixes: none

### 1d827092-73e4-49ef-8aae-6bb362c2f601
- tier: sales
- angle: searching linkedin for a topic
- theme: 
- hook: your operations background came up while i was searching linkedin for woodbury multifamily operators.
- required fixes: none

### 2f70e59d-a96a-4832-8e44-c5dc5a5fda15
- tier: mentorship
- angle: googling a topic
- theme: giving property managers a voice in the local industry after a downturn
- hook: i was googling charlotte property managers who stepped up locally after the downturn and a mecklenburg times profile had you pulling association members back out of survival mode. That's the kind of thinking i want in my corner.
- required fixes: none

### 3cd6305e-4302-4ebd-8644-5c86ac3e19f8
- tier: podcast
- angle: rabbit hole on a topic
- theme: coming back to run operations and using technology to improve the resident experience
- hook: went down a rabbit hole on operators coming back to run the communities and an equus newsletter had you talking about a tighter resident focus and new technology. Would love to have you unpack that on the podcast my cofounder Luka hosts.
- required fixes: none

### 4559c72f-b435-4cb9-8fac-74f7228c94d8
- tier: podcast
- angle: looking for guests
- theme: 
- hook: i was looking for property management operators in columbus and found you on linkedin. Would love to hear what you make of all the AI stuff coming into the industry, maybe even on my podcast.
- required fixes: none

### 58919b55-176b-4311-85e4-9111153bee9b
- tier: podcast
- angle: chatgpt
- theme: bringing the next generation into a family company while you are still there
- hook: i was on chatgpt asking about family operators who brought their kids in while still there, and an nyrej note on your italian civic league lifetime award came up. Would love to have you talk about bringing the next generation in, on my podcast.
- required fixes: none

### 6072b54a-96ca-454c-8a4e-c7de02f4d34d
- tier: sales
- angle: digging through company history
- theme: taking over from a founder and keeping a people-first company intact
- hook: was digging through a denver apartment operator's history and the announcement had you taking the ceo seat as the founder retired, coming over from irvine and essex because the team had built places where people thrive.
- required fixes: none

### 74f50701-72a2-4d96-b1ab-8bd20a4e8d4b
- tier: sales
- angle: reading up on a topic
- theme: smaller operators catching up on resident technology once it no longer takes a big IT budget
- hook: was reading up on how smaller bay area shops got resident tech once it moved to the cloud, and a multi-housing news interview had you taking the ceo seat after buying the firm.
- required fixes: none

### 7d0e8c37-da58-48f2-8c80-b8c026ec5a06
- tier: podcast
- angle: looking for guests
- theme: 
- hook: found you on linkedin while looking for property management operators in marlton. Would love to hear what you make of the AI stuff showing up across the industry, maybe even on my podcast.
- required fixes: none

### a3dd60d0-0957-4e5d-bcd8-a836bc30e315
- tier: mentorship
- angle: googled the company
- theme: standing up the people function inside a company that had never had one
- hook: i googled who built the people function at a delaware valley property shop and the about page had you starting hr from scratch, talent through multi-state compliance. That's the kind of call i'd love to learn from.
- required fixes: none

This batch has 10 people; your people array must have exactly 10 entries with these keys: 1a2701ee-728c-4975-9c98-21ff88e55ea7, 1d827092-73e4-49ef-8aae-6bb362c2f601, 2f70e59d-a96a-4832-8e44-c5dc5a5fda15, 3cd6305e-4302-4ebd-8644-5c86ac3e19f8, 4559c72f-b435-4cb9-8fac-74f7228c94d8, 58919b55-176b-4311-85e4-9111153bee9b, 6072b54a-96ca-454c-8a4e-c7de02f4d34d, 74f50701-72a2-4d96-b1ab-8bd20a4e8d4b, 7d0e8c37-da58-48f2-8c80-b8c026ec5a06, a3dd60d0-0957-4e5d-bcd8-a836bc30e315.

Respond with JSON matching this schema exactly:
```json
{"stage":"judge","batch":1,"people":[{"key":"","verdict":"pass|rewrite|hold","reasons":[""],"hook":""}]}
```

Write the JSON to: /workspace/tools/research/runs/2026-10-14-cursor-oct14a-b1-hooks/responses/judge-01.json
Write that JSON file and nothing else.