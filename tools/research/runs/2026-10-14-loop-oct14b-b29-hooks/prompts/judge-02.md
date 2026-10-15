Read ~/.claude/skills/outreach-hooks/SKILL.md and ~/.claude/skills/human-copy/SKILL.md in full before answering.

Judge specificity, voice and diversity across these ten hooks. Return 'pass' when a hook is good as written, or 'rewrite' with a corrected hook that fixes every listed required fix. Never name the company. No em dashes. Lowercase the first word. Return 'hold' (reasons say why) when the person must get no email: the person left or is deceased, the listing is gone, not theirs, commercial or over 70 days, or the firm is outside the ICP.

### a995de48-a2a9-4297-bd57-25f97ae90dd3
- tier: mentorship
- angle: chatgpt
- theme: She didn't start a company from nothing -- she turned a family real estate legacy into a company built in her own name.
- hook: asked chatgpt about leasing pros from real estate families and your multifamily streamlined episode came up, you turning that family legacy into something of your own. That's the kind of thinking i want in my corner.
- required fixes: none

### c80c0cff-98c6-4307-9977-701f21e0e13f
- tier: podcast
- angle: googling a topic
- theme: He personally shows up to the housing authority board meetings, not just the deal memos, to keep affordable housing projects moving.
- hook: i was googling affordable housing work around daytona beach and your name came up with the housing authority there. Would enjoy hearing where you think AI fits in affordable housing, on my podcast.
- required fixes: none

This batch has 2 people; your people array must have exactly 2 entries with these keys: a995de48-a2a9-4297-bd57-25f97ae90dd3, c80c0cff-98c6-4307-9977-701f21e0e13f.

Respond with JSON matching this schema exactly:
```json
{"stage":"judge","batch":2,"people":[{"key":"","verdict":"pass|rewrite|hold","reasons":[""],"hook":""}]}
```

Write the JSON to: /Users/lukaeric/.superset/projects/gtm-hub/tools/research/runs/2026-10-14-loop-oct14b-b29-hooks/responses/judge-02.json
Write that JSON file and nothing else.