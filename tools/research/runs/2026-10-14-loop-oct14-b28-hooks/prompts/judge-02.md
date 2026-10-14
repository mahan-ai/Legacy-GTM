Read ~/.claude/skills/outreach-hooks/SKILL.md and ~/.claude/skills/human-copy/SKILL.md in full before answering.

Judge specificity, voice and diversity across these ten hooks. Return 'pass' when a hook is good as written, or 'rewrite' with a corrected hook that fixes every listed required fix. Never name the company. No em dashes. Lowercase the first word. Return 'hold' (reasons say why) when the person must get no email: the person left or is deceased, the listing is gone, not theirs, commercial or over 70 days, or the firm is outside the ICP.

### f7712f81-3e69-429f-9d7d-eaeb383306f7
- tier: podcast
- angle: chatgpt
- theme: building a multistate housing developer with your stepfather starting in your early 20s
- hook: i was on chatgpt asking about indy housing developers who started young and the IBJ forty under 40 piece on you came up, cofounding with your stepfather at 24. Would you talk about building a company with family on my podcast?
- required fixes: none

This batch has 1 people; your people array must have exactly 1 entries with these keys: f7712f81-3e69-429f-9d7d-eaeb383306f7.

Respond with JSON matching this schema exactly:
```json
{"stage":"judge","batch":2,"people":[{"key":"","verdict":"pass|rewrite|hold","reasons":[""],"hook":""}]}
```

Write the JSON to: /Users/lukaeric/.superset/projects/gtm-hub/tools/research/runs/2026-10-14-loop-oct14-b28-hooks/responses/judge-02.json
Write that JSON file and nothing else.