Read ~/.claude/skills/outreach-hooks/SKILL.md and ~/.claude/skills/human-copy/SKILL.md in full before answering.

Judge specificity, voice and diversity across these ten hooks. Return 'pass' when a hook is good as written, or 'rewrite' with a corrected hook that fixes every listed required fix. Never name the company. No em dashes. Lowercase the first word. Return 'hold' (reasons say why) when the person must get no email: the person left or is deceased, the listing is gone, not theirs, commercial or over 70 days, or the firm is outside the ICP.

### 3ddfefa5-a2bd-434d-b415-ea94dbf75f6b
- tier: mentorship
- angle: chatgpt
- theme: using real operational data to make decisions instead of acting on gut feel, including catching skill gaps before they become problems
- hook: i was on chatgpt asking how operators actually use their data and your bite-sized breakthrough episode came up. Pretty cool how your teams lean on it to close skill gaps. That's the kind of thinking i'd love to learn from.
- required fixes: none

### 459b9f42-44eb-4d03-81f5-3160a003b58e
- tier: podcast
- angle: googling a topic
- theme: spotting where the next opportunities in real estate are emerging as the market shifts
- hook: your name came up on a panel about the future of real estate when i was googling what's happening in the cleveland market. Would love to have you on my podcast to talk about where you see the next big opportunities showing up.
- required fixes: none

This batch has 2 people; your people array must have exactly 2 entries with these keys: 3ddfefa5-a2bd-434d-b415-ea94dbf75f6b, 459b9f42-44eb-4d03-81f5-3160a003b58e.

Respond with JSON matching this schema exactly:
```json
{"stage":"judge","batch":1,"people":[{"key":"","verdict":"pass|rewrite|hold","reasons":[""],"hook":""}]}
```

Write the JSON to: /Users/lukaeric/.superset/projects/gtm-hub/tools/research/runs/2026-10-13-cursor-oct13r-b1-hooks/responses/judge-01.json
Write that JSON file and nothing else.