Read ~/.claude/skills/outreach-hooks/SKILL.md and ~/.claude/skills/human-copy/SKILL.md in full before answering.

Judge specificity, voice and diversity across these ten hooks. Return 'pass' when a hook is good as written, or 'rewrite' with a corrected hook that fixes every listed required fix. Never name the company. No em dashes. Lowercase the first word.

### 12d2c95d-ad01-41c9-9c4e-e3ceb32fa3c3
- tier: podcast
- angle: googling a topic
- theme: longevity and a pride-of-ownership culture across four decades of running the same company
- hook: ended up on your about page while googling apartment owners around the philly suburbs, over 40 years of owning and running your own buildings. Would love to have you on my podcast to talk about keeping pride of ownership alive that long.
- required fixes: none

### 23d4487b-62a8-48fc-b4b3-d5b5b557c559
- tier: podcast
- angle: chatgpt
- theme: a homegrown Savannah operator whose roots in the local community predate the business
- hook: found you on linkedin while looking for property managers in savannah. Pretty cool that you're running doors in the same city you grew up in. Would enjoy hearing your take on all the AI stuff hitting property management, maybe on my podcast.
- required fixes: none

### 4b51b930-133c-44ce-bf65-fb289d0f3d7c
- tier: mentorship
- angle: looking for guests
- theme: a fast rise to executive leadership built on an unconventional background and family roots in the industry
- hook: i was looking for apartment leaders in miami and a multifamily executive profile came up, you starting as the very first hire with a chemical engineering degree. Going from there to the top seat is the kind of climb i'd love to learn from.
- required fixes: none

### 8a048282-6ddc-4036-869a-d82ccd413eba
- tier: mentorship
- angle: googled the company
- theme: an institutional real-estate fund executive who became the owner-operator of her own regional property management company
- hook: your bio came up while i was searching kansas city multifamily operators, sixteen years on the institutional fund side before owning a management company yourself. Seeing both sides like that is the kind of thinking i want in my corner.
- required fixes: none

This batch has 4 people; your people array must have exactly 4 entries with these keys: 12d2c95d-ad01-41c9-9c4e-e3ceb32fa3c3, 23d4487b-62a8-48fc-b4b3-d5b5b557c559, 4b51b930-133c-44ce-bf65-fb289d0f3d7c, 8a048282-6ddc-4036-869a-d82ccd413eba.

Respond with JSON matching this schema exactly:
```json
{"stage":"judge","batch":1,"people":[{"key":"","verdict":"pass|rewrite","reasons":[""],"hook":""}]}
```

Write the JSON to: /private/tmp/claude-501/-Users-lukaeric--superset-projects-gtm-hub/d67b67e4-73e7-48d3-a66b-5b1f1e45e542/scratchpad/wt-b9/tools/research/runs/2026-10-08-loop-oct07-b9-hooks/responses/judge-01.json
Write that JSON file and nothing else.