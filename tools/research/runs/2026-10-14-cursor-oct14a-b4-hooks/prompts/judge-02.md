Read ~/.claude/skills/outreach-hooks/SKILL.md and ~/.claude/skills/human-copy/SKILL.md in full before answering.

Judge specificity, voice and diversity across these ten hooks. Return 'pass' when a hook is good as written, or 'rewrite' with a corrected hook that fixes every listed required fix. Never name the company. No em dashes. Lowercase the first word. Return 'hold' (reasons say why) when the person must get no email: the person left or is deceased, the listing is gone, not theirs, commercial or over 70 days, or the firm is outside the ICP.

### d6cf0ad7-56f0-4397-b20c-4fed63084490
- tier: podcast
- angle: chatgpt
- theme: operators who lead the local industry chapter, and the education work that comes with it, while they still run the buildings
- hook: i was on chatgpt asking who runs a local industry chapter while still running buildings and a boma utah post came up thanking you for a decade on the education side. Would love to have you unpack that double duty on my podcast.
- required fixes: none

### e6e8bab2-aa10-4266-9462-704e13065627
- tier: podcast
- angle: looking for guests
- theme: 
- hook: found you on linkedin while looking for property management operators in raleigh with a story worth hearing. Would enjoy digging into where AI fits into all that with you on my podcast.
- required fixes: none

This batch has 2 people; your people array must have exactly 2 entries with these keys: d6cf0ad7-56f0-4397-b20c-4fed63084490, e6e8bab2-aa10-4266-9462-704e13065627.

Respond with JSON matching this schema exactly:
```json
{"stage":"judge","batch":2,"people":[{"key":"","verdict":"pass|rewrite|hold","reasons":[""],"hook":""}]}
```

Write the JSON to: /workspace/tools/research/runs/2026-10-14-cursor-oct14a-b4-hooks/responses/judge-02.json
Write that JSON file and nothing else.