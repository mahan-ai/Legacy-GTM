Read ~/.claude/skills/outreach-hooks/SKILL.md and ~/.claude/skills/human-copy/SKILL.md in full before answering.

Judge specificity, voice and diversity across these ten hooks. Return 'pass' when a hook is good as written, or 'rewrite' with a corrected hook that fixes every listed required fix. Never name the company. No em dashes. Lowercase the first word.

### 4ab63016-1f3e-4b53-9c7a-4f3766543772
- tier: mentorship
- angle: googling a topic
- theme: the person deepest inside an industry's fine print becomes the translator who makes those rules survivable for the person encountering them for the first time
- hook: i was googling advice for first time renters in chicago and an old yochicago interview with you popped up, walking newcomers through the fine print. That knack for making the rules simple is something i'd love to learn from.
- required fixes: none

### 67cc7f0d-9432-42ac-9ebd-3eb7402ec65b
- tier: podcast
- angle: chatgpt
- theme: 
- hook: your name came up on linkedin while i was searching for property management owners in fort collins. I'd love to hear what you make of all the AI stuff coming into the industry, maybe even on my podcast.
- required fixes: none

### 91138201-955a-4428-800d-84f06bfac0f0
- tier: podcast
- angle: googled the company
- theme: a company's scale today is the compounded result of one founder's persistence from a deliberately humble start
- hook: ended up on your site while reading up on houston property managers, and that line about building it from humble beginnings in the 80s got me. I'd love to have you on my podcast to talk about playing the long game.
- required fixes: none

### ffc137a5-b2a3-43e7-88a1-6b4450a2658d
- tier: mentorship
- angle: looking for guests
- theme: the credibility to teach an industry its lessons is earned by having scaled from nothing yourself
- hook: i was looking for PM owners in gilbert to learn from and found your real talk rentals intro, the part about going from a home attic to over a billion in property. Someone who's made that climb is who i want in my corner.
- required fixes: none

This batch has 4 people; your people array must have exactly 4 entries with these keys: 4ab63016-1f3e-4b53-9c7a-4f3766543772, 67cc7f0d-9432-42ac-9ebd-3eb7402ec65b, 91138201-955a-4428-800d-84f06bfac0f0, ffc137a5-b2a3-43e7-88a1-6b4450a2658d.

Respond with JSON matching this schema exactly:
```json
{"stage":"judge","batch":1,"people":[{"key":"","verdict":"pass|rewrite","reasons":[""],"hook":""}]}
```

Write the JSON to: /Users/lukaeric/.superset/projects/gtm-hub/tools/research/runs/2026-10-08-loop-oct08-rc1-hooks/responses/judge-01.json
Write that JSON file and nothing else.