Read ~/.claude/skills/outreach-hooks/SKILL.md and ~/.claude/skills/human-copy/SKILL.md in full before answering.

Judge specificity, voice and diversity across these ten hooks. Return 'pass' when a hook is good as written, or 'rewrite' with a corrected hook that fixes every listed required fix. Never name the company. No em dashes. Lowercase the first word.

### 446fe7f9-a06d-45e3-9e31-1dd48080decd
- tier: mentorship
- angle: googled the company
- theme: choosing to stay small and personal on purpose instead of scaling into a bigger, more impersonal agency
- hook: ended up on your team page while poking around brookline real estate firms. Keeping things small in coolidge corner on purpose so clients get real attention is a call i'd love to learn from.
- required fixes: none

### 6e97297e-f7ca-42a2-873b-29f831e3f9ef
- tier: podcast
- angle: chatgpt
- theme: turning a side hustle, built around a day job, into a full-blown investment business
- hook: i was on chatgpt asking about investors who grew a portfolio while working a day job, and it pointed me to your old think multifamily episode. Would love to have you unpack how a side hustle turns into the real business, on my podcast.
- required fixes: none

### 8f1766ee-3e2e-45d8-b48e-aa023476dc31
- tier: mentorship
- angle: googling a topic
- theme: treating a downturn or crisis as a reason to keep building instead of pulling back
- hook: was googling how miami investors got through the pandemic, and an old capital analytics interview had you still betting on the market mid covid. That's the kind of nerve i want in my corner.
- required fixes: none

### c3a53de0-06d7-47d3-90ec-f296618f82a6
- tier: podcast
- angle: looking for guests
- theme: looking past one surface number to see what's actually going on financially
- hook: your habitat episode on why a building's bank balance can fool a board came up while i was looking for guests who know co-op finances. I would love for you to talk about looking past the surface numbers on my podcast.
- required fixes: none

### d7f3882b-260d-4c10-9f4a-fe399aa4ed94
- tier: mentorship
- angle: their about page
- theme: building a company to help people stuck on the wrong side of a housing downturn
- hook: the bio on your site says you went out on your own in 2007 to help owners who were underwater rent their homes and hang on. Building a business out of a downturn like that is exactly what i'd want advice on.
- required fixes:
  - judge:no_invite: no advisor invite phrase

This batch has 5 people; your people array must have exactly 5 entries with these keys: 446fe7f9-a06d-45e3-9e31-1dd48080decd, 6e97297e-f7ca-42a2-873b-29f831e3f9ef, 8f1766ee-3e2e-45d8-b48e-aa023476dc31, c3a53de0-06d7-47d3-90ec-f296618f82a6, d7f3882b-260d-4c10-9f4a-fe399aa4ed94.

Respond with JSON matching this schema exactly:
```json
{"stage":"judge","batch":1,"people":[{"key":"","verdict":"pass|rewrite","reasons":[""],"hook":""}]}
```

Write the JSON to: /private/tmp/claude-501/-Users-lukaeric--superset-projects-gtm-hub/1ef31844-8bd2-4da2-a0f2-35a208c3bf01/scratchpad/wt-b2/tools/research/runs/2026-10-07-loop-oct07-b4-hooks/responses/judge-01.json
Write that JSON file and nothing else.