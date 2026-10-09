Read ~/.claude/skills/outreach-hooks/SKILL.md and ~/.claude/skills/human-copy/SKILL.md in full before answering.

Judge specificity, voice and diversity across these ten hooks. Return 'pass' when a hook is good as written, or 'rewrite' with a corrected hook that fixes every listed required fix. Never name the company. No em dashes. Lowercase the first word. Return 'hold' (reasons say why) when the person must get no email: the person left or is deceased, the listing is gone, not theirs, commercial or over 70 days, or the firm is outside the ICP.

### 3aaa1d62-6f61-48e9-9071-e2a1b4c691b7
- tier: podcast
- angle: googled the company
- theme: Using a finance lens on real estate decisions to pull more value out of a property than a straight sale would.
- hook: an old washingtonian piece came up when i was searching for real estate investors around arlington, the one about your finance background and picking renovations that pay off. Would love to have you on our podcast to talk about spotting value in a property.
- required fixes: none

### 78a80b03-4f45-480d-9f7f-cc8e5fced626
- tier: podcast
- angle: chatgpt
- theme: Betting that an outsider's operating discipline (fintech, data, process) can transform an industry that technology has historically underserved.
- hook: i was on chatgpt asking about fintech founders who moved into property management and your tech nest episode popped up, the one saying it's all about the people. Would love to have you on my podcast to talk about bringing tech into an old industry.
- required fixes: none

### 7ddfdf57-b204-44ba-8155-5caffa74dc1c
- tier: podcast
- angle: googling a topic
- theme: Treating operational discipline, not just deal volume, as the lever that scales a property management business.
- hook: i was googling who runs single family rentals around minneapolis and found you on linkedin. Since you're on the local NARPM board, I'd love your take on all the AI showing up in property management, maybe even on my podcast.
- required fixes: none

### adc843a5-f6b6-4cf4-acea-3b76e45ee572
- tier: podcast
- angle: looking for guests
- theme: Growing the vendor bench ahead of the portfolio, so maintenance capacity never becomes the bottleneck on growth.
- hook: found your post asking for more vendors across middle tennessee and lawton while looking for PM owners to interview. Would love to have you on my podcast to talk about keeping maintenance up while the portfolio grows.
- required fixes: none

This batch has 4 people; your people array must have exactly 4 entries with these keys: 3aaa1d62-6f61-48e9-9071-e2a1b4c691b7, 78a80b03-4f45-480d-9f7f-cc8e5fced626, 7ddfdf57-b204-44ba-8155-5caffa74dc1c, adc843a5-f6b6-4cf4-acea-3b76e45ee572.

Respond with JSON matching this schema exactly:
```json
{"stage":"judge","batch":1,"people":[{"key":"","verdict":"pass|rewrite|hold","reasons":[""],"hook":""}]}
```

Write the JSON to: /Users/lukaeric/.superset/projects/gtm-hub/tools/research/runs/2026-10-09-loop-oct09-li1-hooks3/responses/judge-01.json
Write that JSON file and nothing else.