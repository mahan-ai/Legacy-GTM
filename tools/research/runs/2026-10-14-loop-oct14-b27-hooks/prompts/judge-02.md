Read ~/.claude/skills/outreach-hooks/SKILL.md and ~/.claude/skills/human-copy/SKILL.md in full before answering.

Judge specificity, voice and diversity across these ten hooks. Return 'pass' when a hook is good as written, or 'rewrite' with a corrected hook that fixes every listed required fix. Never name the company. No em dashes. Lowercase the first word. Return 'hold' (reasons say why) when the person must get no email: the person left or is deceased, the listing is gone, not theirs, commercial or over 70 days, or the firm is outside the ICP.

### b269ea94-2e0b-4e95-ab17-5ba9cc08474d
- tier: mentorship
- angle: chatgpt
- theme: Rising through every operational layer of a property management platform over a decade to end up running it.
- hook: i asked chatgpt who's running affordable housing management in new york and it sent me to the commercial observer note on your promotion. Having done the leasing and the operations before the top seat, you're who i'd want to learn from.
- required fixes: none

### c2c25248-89aa-410e-8551-beb1f39f8a38
- tier: mentorship
- angle: googling a topic
- theme: Stepping back from running the company after decades, but staying hands-on with the one part of the work you still love.
- hook: googling indianapolis apartment builders, i hit the note about you stepping back after 45 years and staying on the new developments. Knowing when to hand off the reins is something i'd love to learn from you.
- required fixes: none

This batch has 2 people; your people array must have exactly 2 entries with these keys: b269ea94-2e0b-4e95-ab17-5ba9cc08474d, c2c25248-89aa-410e-8551-beb1f39f8a38.

Respond with JSON matching this schema exactly:
```json
{"stage":"judge","batch":2,"people":[{"key":"","verdict":"pass|rewrite|hold","reasons":[""],"hook":""}]}
```

Write the JSON to: /Users/lukaeric/.superset/projects/gtm-hub/tools/research/runs/2026-10-14-loop-oct14-b27-hooks/responses/judge-02.json
Write that JSON file and nothing else.