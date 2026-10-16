Read .claude/skills/outreach-hooks/SKILL.md and .claude/skills/human-copy/SKILL.md (repo root) in full before answering.

Judge specificity, voice and diversity across these ten hooks. Return 'pass' when a hook is good as written, or 'rewrite' with a corrected hook that fixes every listed required fix. Never name the company. No em dashes. Lowercase the first word. Return 'hold' (reasons say why) when the person must get no email: the person left or is deceased, the listing is gone, not theirs, commercial or over 70 days, or the firm is outside the ICP.

Sales-tier people (tier: sales) are LinkedIn sales picks. Their hook is one personal line of 30 to 45 words, [provenance] + [the thing, one light phrase], and it ends on the thing: NO invite and NO ask, never a question, never a pitch, never a mention of AI, tours, the offer or the podcast. It sits alone between "{{first_name}}," and the fixed message, which carries the proof and the ask ("Carroll, the Atlanta apartment operator, booked 40% of its tours with an ai assistant that answered every call. ... Want me to send a short video of it booking a tour?"). With no real artifact (artifact kind none), use the no-artifact linkedin form, e.g. "i was looking for property management operators in <city> and found you on linkedin." (it may be shorter than 30 words), worded differently for each person. Sender voice comes from the pick's campaign id: '-mahan-' sends from Mahan's LinkedIn, so the hook speaks as Mahan and never tells Luka's own story; '-luka-' speaks as Luka. Same voice rules as every hook: first word lowercase, no em or en dashes, never name their company, never a discovery verb.

### 08614f43-2e79-45af-8d44-985cf302505b
- tier: mentorship
- angle: reading up on a topic
- theme: getting out of the way so a team can beat a weak market
- hook: i was reading up on filling apartments in a weak tucson market and an inside tucson business piece had you, the biggest skeptic, getting out of the way so the team could fill every unit. That's the kind of call i'd love to learn from.
- required fixes: none

### 1f12e234-a706-4b3a-93b8-578b9eb7b845
- tier: podcast
- angle: chatgpt
- theme: hiring for how someone will actually work, not for the resume
- hook: i was on chatgpt asking how pm shops hire and a resman sit-down from the naa conference had you saying a polished resume doesn't tell you who will do the job. Want to go deeper on hiring for the work on my podcast?
- required fixes: none

### 29869ad0-253f-4b43-a8c5-c0519b61c1c9
- tier: podcast
- angle: looking for guests
- theme: 
- hook: i was looking for property management operators in fort collins to have on the show, and found you on linkedin. Would love to hear what you make of all the AI stuff coming into the industry, maybe even on my podcast.
- required fixes: none

### 46c8f404-11e4-47e0-b0ba-ecc8e87df2b9
- tier: podcast
- angle: listened to a podcast
- theme: keeping roles and the numbers clear enough that a small shop can grow past the owners doing every job
- hook: was listening to a property management business episode where you walked through defined roles and one point of contact so a bay area shop could grow past the owners doing every job. I would love for you to share that on my podcast.
- required fixes: none

### 47096414-b1fe-449d-919d-908c77b2cde9
- tier: mentorship
- angle: rabbit hole on a topic
- theme: moving a whole affordable portfolio onto one system, including the property type the software was not built for yet
- hook: went down a rabbit hole on moving affordable portfolios onto one system and a writeup had you onboarding hud, then rural development properties the software wasn't built for yet. That's the kind of thinking i want in my corner.
- required fixes: none

### 56929e74-d89c-4615-a6c5-d09cd4424532
- tier: mentorship
- angle: searching linkedin for a topic
- theme: 
- hook: i was searching for property management owners in buffalo to learn from, and found you on linkedin.
- required fixes: none

### 6162e966-3f8c-4be4-a0a7-bf8bf9ca68e9
- tier: mentorship
- angle: digging through company history
- theme: what happens to older rental buildings when rent caps take away the reason to reinvest
- hook: digging through the firm's history, a long beach business journal piece had you saying rent caps leave no reason to reinvest in older buildings. I would love to learn from how you see that.
- required fixes: none

### 6d4f68de-ebfb-41bb-8beb-02c6f072d9dc
- tier: sales
- angle: digging into a market
- theme: outgrowing the headquarters you just built, and pulling a merged operation under one roof
- hook: was digging into the cleveland market and a crain's piece had you buying the tavern next door in lyndhurst. The headquarters you thought would last ten years was already full by year four.
- required fixes: none

### 7a497a81-df5d-4d21-94c4-ac21dca23d4c
- tier: podcast
- angle: googled the company
- theme: taking a community from acquisition through a renovation and into stable operations
- hook: i was googling who takes a community from acquisition through a renovation and your team bio had you doing it, conventional through student housing. Would love to have you unpack that on my podcast.
- required fixes: none

### 840d4e61-eab0-4750-955b-6dc02ed74fa5
- tier: podcast
- angle: googling a topic
- theme: getting a new community's lease-up ready before the first residents move in
- hook: i was googling new community lease-ups in wilmington and a linkedin post had you planning starway village for the people about to move in. Would you talk about getting a lease-up ready on my podcast?
- required fixes: none

This batch has 10 people; your people array must have exactly 10 entries with these keys: 08614f43-2e79-45af-8d44-985cf302505b, 1f12e234-a706-4b3a-93b8-578b9eb7b845, 29869ad0-253f-4b43-a8c5-c0519b61c1c9, 46c8f404-11e4-47e0-b0ba-ecc8e87df2b9, 47096414-b1fe-449d-919d-908c77b2cde9, 56929e74-d89c-4615-a6c5-d09cd4424532, 6162e966-3f8c-4be4-a0a7-bf8bf9ca68e9, 6d4f68de-ebfb-41bb-8beb-02c6f072d9dc, 7a497a81-df5d-4d21-94c4-ac21dca23d4c, 840d4e61-eab0-4750-955b-6dc02ed74fa5.

Respond with JSON matching this schema exactly:
```json
{"stage":"judge","batch":1,"people":[{"key":"","verdict":"pass|rewrite|hold","reasons":[""],"hook":""}]}
```

Write the JSON to: /workspace/tools/research/runs/2026-10-16-cursor-oct16b-b1-hooks/responses/judge-01.json
Write that JSON file and nothing else.