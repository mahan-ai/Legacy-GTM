Read ~/.claude/skills/outreach-hooks/SKILL.md and ~/.claude/skills/human-copy/SKILL.md in full before answering.

Judge specificity, voice and diversity across these ten hooks. Return 'pass' when a hook is good as written, or 'rewrite' with a corrected hook that fixes every listed required fix. Never name the company. No em dashes. Lowercase the first word. Return 'hold' (reasons say why) when the person must get no email: the person left or is deceased, the listing is gone, not theirs, commercial or over 70 days, or the firm is outside the ICP.

### d1948ea7-b52e-4810-addd-066a0071b182
- tier: podcast
- angle: googling a topic
- theme: turned deep regulatory expertise in affordable housing into her own company
- hook: i was searching for PM founders in san diego with a real story and your bio came up, years as an asset manager for an affordable housing developer and then your own firm. Would you talk about making that jump on my podcast?
- required fixes: none

### fa046abc-c4e9-47d2-9f30-6c2b7575c3c9
- tier: podcast
- angle: chatgpt
- theme: moved from running the systems to running the operations they support
- hook: found you on linkedin while looking for PM operators around indianapolis, going from running the systems to running internal ops. Would love to get your read on where AI actually fits in a PM shop, maybe on my podcast.
- required fixes: none

This batch has 2 people; your people array must have exactly 2 entries with these keys: d1948ea7-b52e-4810-addd-066a0071b182, fa046abc-c4e9-47d2-9f30-6c2b7575c3c9.

Respond with JSON matching this schema exactly:
```json
{"stage":"judge","batch":2,"people":[{"key":"","verdict":"pass|rewrite|hold","reasons":[""],"hook":""}]}
```

Write the JSON to: /Users/lukaeric/.superset/projects/gtm-hub/tools/research/runs/2026-10-09-loop-oct09-b18-hooks/responses/judge-02.json
Write that JSON file and nothing else.