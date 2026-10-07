Read ~/.claude/skills/outreach-hooks/SKILL.md and ~/.claude/skills/human-copy/SKILL.md in full before answering.

Judge specificity, voice and diversity across these ten hooks. Return 'pass' when a hook is good as written, or 'rewrite' with a corrected hook that fixes every listed required fix. Never name the company. No em dashes. Lowercase the first word.

### 6c6301c6-3353-48c9-864b-8790c49f88ea
- tier: podcast
- angle: googling a topic
- theme: building a family-run commercial real estate firm into a market leader over decades
- hook: your name came up when i was googling denver commercial property managers who've been at it for decades, all those shopping centers and office buildings. I'd love to hear what it takes to last that long in this business, on my podcast.
- required fixes: none

### 6e97a8e2-a8a3-47f8-9247-e838a69cd6c4
- tier: podcast
- angle: chatgpt
- theme: building something significant out of modest beginnings, the long growth game in real estate
- hook: i was on chatgpt asking about multifamily developers in the southeast and your investor financing podcast episode came up, the one about starting from humble beginnings. Would love to have you on my podcast to talk about building from scratch.
- required fixes: none

### 90496fcc-f5db-471c-a1bd-d6f6cdbf170e
- tier: mentorship
- angle: looking for guests
- theme: creative capital stacking that makes an affordable housing project pencil when it otherwise wouldn't
- hook: ended up on a nevada appeal piece while reading about affordable housing in reno, how the ridge at sun valley nearly died in planning before the tax credits came through. That's the kind of dealmaker i want in my corner.
- required fixes: none

### c7d2c412-c97a-4092-922c-cbb5ffb79118
- tier: mentorship
- angle: reading up on a topic
- theme: reading where the market is actually heading before everyone else catches up
- hook: i was reading up on what LA apartment owners were bracing for and landed on your globest take, the big challenge moving from staffing to vacancies. I'd love to learn from how you read where the market's heading.
- required fixes: none

### e6dc65ab-ba9e-4892-873b-2275d540f8af
- tier: podcast
- angle: googled the company
- theme: two people combining different skillsets to build a company out of a down market
- hook: was digging into how northern virginia property managers got through the 90s slump and found your founding story, you and sandra managing clients' homes until they could sell. I'd love to hear about starting a company in a downturn on my podcast.
- required fixes: none

This batch has 5 people; your people array must have exactly 5 entries with these keys: 6c6301c6-3353-48c9-864b-8790c49f88ea, 6e97a8e2-a8a3-47f8-9247-e838a69cd6c4, 90496fcc-f5db-471c-a1bd-d6f6cdbf170e, c7d2c412-c97a-4092-922c-cbb5ffb79118, e6dc65ab-ba9e-4892-873b-2275d540f8af.

Respond with JSON matching this schema exactly:
```json
{"stage":"judge","batch":1,"people":[{"key":"","verdict":"pass|rewrite","reasons":[""],"hook":""}]}
```

Write the JSON to: /Users/lukaeric/.superset/projects/gtm-hub/tools/research/runs/2026-10-07-loop-oct07-b3-hooks/responses/judge-01.json
Write that JSON file and nothing else.