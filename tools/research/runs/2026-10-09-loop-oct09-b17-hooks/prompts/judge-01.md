Read ~/.claude/skills/outreach-hooks/SKILL.md and ~/.claude/skills/human-copy/SKILL.md in full before answering.

Judge specificity, voice and diversity across these ten hooks. Return 'pass' when a hook is good as written, or 'rewrite' with a corrected hook that fixes every listed required fix. Never name the company. No em dashes. Lowercase the first word. Return 'hold' (reasons say why) when the person must get no email: the person left or is deceased, the listing is gone, not theirs, commercial or over 70 days, or the firm is outside the ICP.

Sales-tier people (tier: sales) are LinkedIn sales picks. Their hook is one personal line of 30 to 45 words, [provenance] + [the thing, one light phrase], and it ends on the thing: NO invite and NO ask, never a question, never a pitch, never a mention of AI, tours, the offer or the podcast. It sits alone between "{{first_name}}," and the fixed message, which carries the proof and the ask ("Carroll, the Atlanta apartment operator, booked 40% of its tours with an ai assistant that answered every call. ... Want me to send a short video of it booking a tour?"). With no real artifact (artifact kind none), use the no-artifact linkedin form, e.g. "i was looking for property management operators in <city> and found you on linkedin." (it may be shorter than 30 words), worded differently for each person. Sender voice comes from the pick's campaign id: '-mahan-' sends from Mahan's LinkedIn, so the hook speaks as Mahan and never tells Luka's own story; '-luka-' speaks as Luka. Same voice rules as every hook: first word lowercase, no em or en dashes, never name their company, never a discovery verb.

### 03482e56-5d1c-41bc-b0c6-a3634d794752
- tier: sales
- angle: reading up on a topic
- theme: stepping into a bigger leadership seat and bringing a team up with you
- hook: was catching up on milwaukee leasing news and got to the part about you taking over portfolio leasing last year, 30 plus years in and now mentoring the brokers in house too.
- required fixes: none

### 0c59d2da-10a9-4ef7-8733-43737fbe6ae6
- tier: sales
- angle: listened to a podcast
- theme: building an empire from a single idea, one venture at a time
- hook: i watched your full founder story video while looking into pennsylvania apartment operators, one idea turning into a whole stack of companies over four decades. Pretty cool hearing it told in your own words.
- required fixes: none

### 0ec0292c-744e-4107-afbd-f2c0d311bdb4
- tier: podcast
- angle: googling a topic
- theme: reshaping your strategy as the market underneath you changes
- hook: i was googling how the providence market went from corporate to residential and you were all over a PBN award piece about it. Would love to have you on my podcast to talk about rethinking leasing when the market shifts under you.
- required fixes: none

### 0f59abbd-4e7d-4d04-a697-689fc6dfbc9b
- tier: mentorship
- angle: googled the company
- theme: carrying a family business into its second generation
- hook: your firm's history page came up while i was googling new haven owners to learn from, with you taking over the day to day from your dad in 1996. That's the kind of experience i want in my corner.
- required fixes: none

### 115ecca7-f94b-4dd0-a42e-8b912764385a
- tier: sales
- angle: digging through company history
- theme: putting the company's name behind community and cultural events, not just deals
- hook: ended up on a news piece about the miss chinese usa pageant while digging into LA rental operators, and there you were speaking after your team sponsored the contestants' trip around town.
- required fixes: none

### 192d8a5d-03e7-4484-aed1-44ff13c7007b
- tier: podcast
- angle: their about page
- theme: two decades mastering one market by working inside its biggest buildings
- hook: i was reading about who leased the big dallas towers and your bio turned up, twenty years inside the biggest ones. I would love for you to talk about knowing one market that deeply on my podcast.
- required fixes: none

### 19c66040-2443-484f-be81-4913bde9847e
- tier: sales
- angle: linkedin feed
- theme: building a career long enough that it becomes a family legacy
- hook: a texas apartment association post about you popped up in my feed, 36 years in multifamily and now your daughter following you into it. Love seeing a career turn into a family thing.
- required fixes: none

### 1a31b036-df13-4c4e-b624-5246c7afa024
- tier: podcast
- angle: rabbit hole on a topic
- theme: leaving a big corporate platform to go build and own your own firm
- hook: went down a rabbit hole on st louis operators who left big REITs to start their own firms, and your jump from duke realty to running your own shop was right there. Want to go deeper on it on my podcast?
- required fixes: none

### 4a89397b-3ece-4254-b0de-7ccde205982c
- tier: podcast
- angle: chatgpt
- theme: 
- hook: i was looking for apartment operators in st paul and your name came up on linkedin. Curious what you make of all the AI stuff hitting the industry, maybe over a conversation on my podcast.
- required fixes: none

### 5bb21f9c-2573-48a1-afad-c538f89ed559
- tier: sales
- angle: googling a topic
- theme: starting with someone else's money and ending up owning the whole company
- hook: the hall of fame write up on you was one of the first hits when i was googling milwaukee developers, starting out in '83 on outside money and buying the firm out with your partners in '98.
- required fixes: none

This batch has 10 people; your people array must have exactly 10 entries with these keys: 03482e56-5d1c-41bc-b0c6-a3634d794752, 0c59d2da-10a9-4ef7-8733-43737fbe6ae6, 0ec0292c-744e-4107-afbd-f2c0d311bdb4, 0f59abbd-4e7d-4d04-a697-689fc6dfbc9b, 115ecca7-f94b-4dd0-a42e-8b912764385a, 192d8a5d-03e7-4484-aed1-44ff13c7007b, 19c66040-2443-484f-be81-4913bde9847e, 1a31b036-df13-4c4e-b624-5246c7afa024, 4a89397b-3ece-4254-b0de-7ccde205982c, 5bb21f9c-2573-48a1-afad-c538f89ed559.

Respond with JSON matching this schema exactly:
```json
{"stage":"judge","batch":1,"people":[{"key":"","verdict":"pass|rewrite|hold","reasons":[""],"hook":""}]}
```

Write the JSON to: /Users/lukaeric/.superset/projects/gtm-hub/tools/research/runs/2026-10-09-loop-oct09-b17-hooks/responses/judge-01.json
Write that JSON file and nothing else.