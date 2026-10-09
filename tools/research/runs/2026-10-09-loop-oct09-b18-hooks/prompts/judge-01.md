Read ~/.claude/skills/outreach-hooks/SKILL.md and ~/.claude/skills/human-copy/SKILL.md in full before answering.

Judge specificity, voice and diversity across these ten hooks. Return 'pass' when a hook is good as written, or 'rewrite' with a corrected hook that fixes every listed required fix. Never name the company. No em dashes. Lowercase the first word. Return 'hold' (reasons say why) when the person must get no email: the person left or is deceased, the listing is gone, not theirs, commercial or over 70 days, or the firm is outside the ICP.

Sales-tier people (tier: sales) are LinkedIn sales picks. Their hook is one personal line of 30 to 45 words, [provenance] + [the thing, one light phrase], and it ends on the thing: NO invite and NO ask, never a question, never a pitch, never a mention of AI, tours, the offer or the podcast. It sits alone between "{{first_name}}," and the fixed message, which carries the proof and the ask ("Carroll, the Atlanta apartment operator, booked 40% of its tours with an ai assistant that answered every call. ... Want me to send a short video of it booking a tour?"). With no real artifact (artifact kind none), use the no-artifact linkedin form, e.g. "i was looking for property management operators in <city> and found you on linkedin." (it may be shorter than 30 words), worded differently for each person. Sender voice comes from the pick's campaign id: '-mahan-' sends from Mahan's LinkedIn, so the hook speaks as Mahan and never tells Luka's own story; '-luka-' speaks as Luka. Same voice rules as every hook: first word lowercase, no em or en dashes, never name their company, never a discovery verb.

### 07cd8188-7dda-4715-a7bb-0a1e056e95e9
- tier: podcast
- angle: reading up on a topic
- theme: a founder reflecting on the full arc of a multi-decade career in the same business
- hook: i was reading up on how new england apartment developers got their start and an old NEREJ interview had you starting out of a basement in quincy. I would love for you to share that story on my podcast.
- required fixes: none

### 14da5b77-a0b4-48a7-a5ec-90350407f522
- tier: podcast
- angle: googled the company
- theme: a veteran in an overlooked trade working to recruit the next generation into it
- hook: i was googling why so few young people go into property management and a crain's piece came up, you pushing back on PMs being a dying breed. Would love to have you on my podcast to talk about pulling the next generation in.
- required fixes: none

### 1a0ce890-1a72-488b-8a03-c64421b41922
- tier: mentorship
- angle: chatgpt
- theme: a property manager whose help for the community goes beyond the day job
- hook: was hunting for property management leaders around hartford and your linkedin came up, over fifteen years running the rental side before taking over as president. That's the kind of path i'd love to learn from.
- required fixes: none

### 1ba92a39-d6e3-4b5a-9e22-25a7e9866165
- tier: sales
- angle: googling a topic
- theme: a leader shaping how capital thinks about the future of office real estate
- hook: was googling where office investing in atlanta heads next and a recap of your bisnow panel came up on linkedin, especially the part on keeping office buildings leased and performing.
- required fixes: none

### 38f8bcd4-5fd6-4a6f-9c2c-c60337bcd46b
- tier: mentorship
- angle: looking for guests
- theme: steward of a family-run property management business that has outlasted decades of change
- hook: i'm trying to learn from property management owners who've been at it a long time, and your linkedin came up while i was looking around metro detroit.
- required fixes: none

### 407dcee5-a208-47ae-a16a-20a68b84896c
- tier: sales
- angle: digging into a market
- theme: a CEO who stepped into the top job mid-transition and is now shaping the outlook for a whole market
- hook: your may fireside chat at the YM/WREA luncheon came up when i was looking at how new york landlords read the next few years, especially where you think the city's real estate goes from here.
- required fixes: none

### 7a5a0a33-9c4f-43ff-b83a-609c088bde92
- tier: podcast
- angle: rabbit hole on a topic
- theme: took the hardest version of a job — building something massive from scratch — before moving on to lead a boutique real estate firm
- hook: went down a rabbit hole on hospitality people who moved into apartment management, and an old washington business journal piece had you building MGM national harbor from scratch. Would love to have you on my podcast to talk about what carried over.
- required fixes: none

### a70eeac6-ce25-4351-9215-1256602ad7e1
- tier: sales
- angle: linkedin feed
- theme: builds a team culture people genuinely want to be part of, not just a function that runs on paper
- hook: i was going through multifamily ops leaders around vancouver on linkedin and your post on the heritage park lease-up came up, the whole team pulling together to get it full.
- required fixes: none

### cae171de-c428-4402-ba35-2c5d995b3cb4
- tier: podcast
- angle: searching linkedin for a topic
- theme: a leader who earns loyalty by giving people real ownership of their own work
- hook: i was looking for people leading PM firms with real history behind them and your profile came up, ten years running one that goes back to 1969. Would love to dig into where AI fits for a firm like that on my podcast.
- required fixes: none

### ccc65c26-b158-47f8-9b97-d6ab3cfd47de
- tier: sales
- angle: their about page
- theme: built a named, repeatable method out of two decades of bridging very different stakeholders
- hook: the mirrored engagement model you built after twenty years in public affairs came up on your about page when i was looking at who actually connects developers, communities and local government.
- required fixes: none

This batch has 10 people; your people array must have exactly 10 entries with these keys: 07cd8188-7dda-4715-a7bb-0a1e056e95e9, 14da5b77-a0b4-48a7-a5ec-90350407f522, 1a0ce890-1a72-488b-8a03-c64421b41922, 1ba92a39-d6e3-4b5a-9e22-25a7e9866165, 38f8bcd4-5fd6-4a6f-9c2c-c60337bcd46b, 407dcee5-a208-47ae-a16a-20a68b84896c, 7a5a0a33-9c4f-43ff-b83a-609c088bde92, a70eeac6-ce25-4351-9215-1256602ad7e1, cae171de-c428-4402-ba35-2c5d995b3cb4, ccc65c26-b158-47f8-9b97-d6ab3cfd47de.

Respond with JSON matching this schema exactly:
```json
{"stage":"judge","batch":1,"people":[{"key":"","verdict":"pass|rewrite|hold","reasons":[""],"hook":""}]}
```

Write the JSON to: /Users/lukaeric/.superset/projects/gtm-hub/tools/research/runs/2026-10-09-loop-oct09-b18-hooks/responses/judge-01.json
Write that JSON file and nothing else.