Read ~/.claude/skills/outreach-hooks/SKILL.md and ~/.claude/skills/human-copy/SKILL.md in full before answering.

Judge specificity, voice and diversity across these ten hooks. Return 'pass' when a hook is good as written, or 'rewrite' with a corrected hook that fixes every listed required fix. Never name the company. No em dashes. Lowercase the first word. Return 'hold' (reasons say why) when the person must get no email: the person left or is deceased, the listing is gone, not theirs, commercial or over 70 days, or the firm is outside the ICP.

Sales-tier people (tier: sales) are LinkedIn sales picks. Their hook is one personal line of 30 to 45 words, [provenance] + [the thing, one light phrase], and it ends on the thing: NO invite and NO ask, never a question, never a pitch, never a mention of AI, tours, the offer or the podcast. It sits alone between "{{first_name}}," and the fixed message, which carries the proof and the ask ("Carroll, the Atlanta apartment operator, booked 40% of its tours with an ai assistant that answered every call. ... Want me to send a short video of it booking a tour?"). With no real artifact (artifact kind none), use the no-artifact linkedin form, e.g. "i was looking for property management operators in <city> and found you on linkedin." (it may be shorter than 30 words), worded differently for each person. Sender voice comes from the pick's campaign id: '-mahan-' sends from Mahan's LinkedIn, so the hook speaks as Mahan and never tells Luka's own story; '-luka-' speaks as Luka. Same voice rules as every hook: first word lowercase, no em or en dashes, never name their company, never a discovery verb.

### 828602c4-7595-455d-acc4-ed27cbbe989f
- tier: podcast
- angle: looking for guests
- theme: turning overlooked, underused buildings into spaces a community actually uses
- hook: found your LIBN Q&A while looking for long island owners with a story, the syosset aerospace plant you turned into offices and shops in 1978. Would love to have you on my podcast to talk about giving underused buildings a second life.
- required fixes: none

### 94271f2b-3339-44e5-9b1d-a03b6077a3b1
- tier: sales
- angle: listened to a podcast
- theme: a 40-year run building a respected firm from its very first deal
- hook: i was listening to old interviews with boston builders and your real estate addicts episode was a good one, from the first deal in 1983 to four decades of building since.
- required fixes: none

### b61c46f1-30ed-4820-9b00-1fae5d8178b5
- tier: mentorship
- angle: chatgpt
- theme: 
- hook: i was hunting for property management owners around hampton to learn from, and found you on linkedin.
- required fixes: none

### ba881cc6-995b-435b-8922-9cbe815528b0
- tier: mentorship
- angle: googled the company
- theme: betting on tearing down an aging asset to build what the market actually wants next
- hook: a wtkr story on the virginia beach mall teardown came up while i was googling the local market, with you calling it the natural evolution of retail. That's the kind of long view i'd love to learn from.
- required fixes: none

### d1aadc35-b5ea-459e-b5e7-9d4a502d528a
- tier: sales
- angle: reading up on a topic
- theme: finding the next opportunity in markets everyone else has already priced past
- hook: your globest interview came up while i was reading up on southeast multifamily, the case for places like greenville and macon now that the big sunbelt metros price everyone else out.
- required fixes: none

This batch has 5 people; your people array must have exactly 5 entries with these keys: 828602c4-7595-455d-acc4-ed27cbbe989f, 94271f2b-3339-44e5-9b1d-a03b6077a3b1, b61c46f1-30ed-4820-9b00-1fae5d8178b5, ba881cc6-995b-435b-8922-9cbe815528b0, d1aadc35-b5ea-459e-b5e7-9d4a502d528a.

Respond with JSON matching this schema exactly:
```json
{"stage":"judge","batch":2,"people":[{"key":"","verdict":"pass|rewrite|hold","reasons":[""],"hook":""}]}
```

Write the JSON to: /Users/lukaeric/.superset/projects/gtm-hub/tools/research/runs/2026-10-09-loop-oct09-b13-hooks/responses/judge-02.json
Write that JSON file and nothing else.