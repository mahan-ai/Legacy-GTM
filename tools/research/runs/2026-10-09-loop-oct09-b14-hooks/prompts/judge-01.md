Read ~/.claude/skills/outreach-hooks/SKILL.md and ~/.claude/skills/human-copy/SKILL.md in full before answering.

Judge specificity, voice and diversity across these ten hooks. Return 'pass' when a hook is good as written, or 'rewrite' with a corrected hook that fixes every listed required fix. Never name the company. No em dashes. Lowercase the first word. Return 'hold' (reasons say why) when the person must get no email: the person left or is deceased, the listing is gone, not theirs, commercial or over 70 days, or the firm is outside the ICP.

Sales-tier people (tier: sales) are LinkedIn sales picks. Their hook is one personal line of 30 to 45 words, [provenance] + [the thing, one light phrase], and it ends on the thing: NO invite and NO ask, never a question, never a pitch, never a mention of AI, tours, the offer or the podcast. It sits alone between "{{first_name}}," and the fixed message, which carries the proof and the ask ("Carroll, the Atlanta apartment operator, booked 40% of its tours with an ai assistant that answered every call. ... Want me to send a short video of it booking a tour?"). With no real artifact (artifact kind none), use the no-artifact linkedin form, e.g. "i was looking for property management operators in <city> and found you on linkedin." (it may be shorter than 30 words), worded differently for each person. Sender voice comes from the pick's campaign id: '-mahan-' sends from Mahan's LinkedIn, so the hook speaks as Mahan and never tells Luka's own story; '-luka-' speaks as Luka. Same voice rules as every hook: first word lowercase, no em or en dashes, never name their company, never a discovery verb.

### 2137b2f3-44c7-4f05-b97f-930d1cac1839
- tier: sales
- angle: googled the company
- theme: carrying a family's real estate legacy into the next generation
- hook: ended up on your real deal profile while googling chicago developers. Fourth generation in chicago real estate, and you still started at the bottom right out of college. Respect for earning it that way.
- required fixes: none

### 2799e711-9d0f-4b07-9e9c-969b09f51908
- tier: sales
- angle: reading up on a topic
- theme: stepping into the public-facing role of reviving a city's landmark downtown site
- hook: was reading up on the inner harbor and the baltimore fishbowl piece on you and harborplace came up. Taking on the job of reimagining a spot the whole city has an opinion on is a ballsy move.
- required fixes: none

### 39f0d596-c6af-4a52-9ee4-ddc262e63952
- tier: podcast
- angle: chatgpt
- theme: bringing an accountant's discipline about downside risk into real estate investing
- hook: i was on chatgpt asking how cincinnati multifamily owners think about downside risk and your video came up, the liquidity buys time line especially. Would love to have you on my podcast to talk about protecting the downside when deals get tight.
- required fixes: none

### 4271910a-071a-4612-a942-539a220a81c9
- tier: podcast
- angle: rabbit hole on a topic
- theme: fighting to revive a neighborhood held back by outdated infrastructure
- hook: went down a rabbit hole on the I-81 viaduct fight in syracuse and found you in an old syracuse.com story pushing for the boulevard. Would you talk about fighting for a neighborhood like that on my podcast?
- required fixes: none

### 446076a5-7f2c-4750-ae20-20c631d0e749
- tier: mentorship
- angle: digging through company history
- theme: a family development company expanding its footprint into a new community
- hook: digging through lynn's newer buildings, i found an itemlive piece with you cutting the ribbon alongside your family. Taking a family business into a new city is the kind of call i'd love to learn from.
- required fixes: none

### 67ee8145-4ada-4198-affb-a9243ce46bb9
- tier: mentorship
- angle: looking for guests
- theme: two decades spent building a company trusted to look after thousands of families
- hook: i was looking for st louis property management owners to learn from and found your post on 20 years in with your partner and 2,000 families under your care. That kind of staying power is what i want in my corner.
- required fixes: none

### 7338a23d-0f92-40b3-bf4c-a0d379b6ea67
- tier: sales
- angle: digging into a market
- theme: a business partnership that runs as deep as family, built over a decade
- hook: the kansas city jewish chronicle piece on you and paul came up while i was digging into the kc market. Partners in business and tied together through family and giving back too, that's a rare thing to build.
- required fixes: none

### b712ace1-feb5-486b-bc0e-7c0b9d5c728a
- tier: podcast
- angle: linkedin feed
- theme: learning what property ownership and maintenance really take, firsthand, through his own family's investment
- hook: your post about selling the wash park condo, one of your family's first investments, popped up while i was looking at denver property managers on linkedin. I'd love to dig into what owning one yourself teaches you about managing, on my podcast.
- required fixes: none

### b72b5175-a1f9-41dc-ad71-d58db1519eeb
- tier: sales
- angle: googling a topic
- theme: earning the field's top professional certification after years of hands-on community management work
- hook: i was googling property managers around olney and a post congratulating you on your PCAM came up. Getting the top designation in the field after years of hands on work is a big deal, congrats even if it's a bit late.
- required fixes: none

### ca723da4-37bb-4b64-afd9-9a7b884cf868
- tier: podcast
- angle: industry article by name
- theme: a rookie scare early in her career that taught her how much commercial property management actually has to guard against
- hook: found your article on restaurant tenants and grease while googling commercial property headaches, and that fire marshal letter you got as a rookie sounds terrifying. I would love for you to share what those early scares taught you on my podcast.
- required fixes: none

This batch has 10 people; your people array must have exactly 10 entries with these keys: 2137b2f3-44c7-4f05-b97f-930d1cac1839, 2799e711-9d0f-4b07-9e9c-969b09f51908, 39f0d596-c6af-4a52-9ee4-ddc262e63952, 4271910a-071a-4612-a942-539a220a81c9, 446076a5-7f2c-4750-ae20-20c631d0e749, 67ee8145-4ada-4198-affb-a9243ce46bb9, 7338a23d-0f92-40b3-bf4c-a0d379b6ea67, b712ace1-feb5-486b-bc0e-7c0b9d5c728a, b72b5175-a1f9-41dc-ad71-d58db1519eeb, ca723da4-37bb-4b64-afd9-9a7b884cf868.

Respond with JSON matching this schema exactly:
```json
{"stage":"judge","batch":1,"people":[{"key":"","verdict":"pass|rewrite|hold","reasons":[""],"hook":""}]}
```

Write the JSON to: /Users/lukaeric/.superset/projects/gtm-hub/tools/research/runs/2026-10-09-loop-oct09-b14-hooks/responses/judge-01.json
Write that JSON file and nothing else.