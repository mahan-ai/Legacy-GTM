Read ~/.claude/skills/outreach-hooks/SKILL.md and ~/.claude/skills/human-copy/SKILL.md in full before answering.

Judge specificity, voice and diversity across these ten hooks. Return 'pass' when a hook is good as written, or 'rewrite' with a corrected hook that fixes every listed required fix. Never name the company. No em dashes. Lowercase the first word. Return 'hold' (reasons say why) when the person must get no email: the person left or is deceased, the listing is gone, not theirs, commercial or over 70 days, or the firm is outside the ICP.

### cea4b2bc-e2dc-43ba-9688-28d0669f06a8
- tier: podcast
- angle: chatgpt
- theme: staying engaged with how old industrial buildings get turned into new housing, beyond her own portfolio
- hook: i was asking chatgpt who in indiana pays attention to old factories becoming apartments and your post on the pillsbury plant came up. Would love to have you on my podcast to talk about bringing dead buildings back as housing.
- required fixes: none

This batch has 1 people; your people array must have exactly 1 entries with these keys: cea4b2bc-e2dc-43ba-9688-28d0669f06a8.

Respond with JSON matching this schema exactly:
```json
{"stage":"judge","batch":2,"people":[{"key":"","verdict":"pass|rewrite|hold","reasons":[""],"hook":""}]}
```

Write the JSON to: /home/box/src/gtm-hub/tools/research/runs/2026-10-12-loop-oct12-b25-hooks/responses/judge-02.json
Write that JSON file and nothing else.