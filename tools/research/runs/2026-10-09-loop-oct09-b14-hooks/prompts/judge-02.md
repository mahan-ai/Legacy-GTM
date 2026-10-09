Read ~/.claude/skills/outreach-hooks/SKILL.md and ~/.claude/skills/human-copy/SKILL.md in full before answering.

Judge specificity, voice and diversity across these ten hooks. Return 'pass' when a hook is good as written, or 'rewrite' with a corrected hook that fixes every listed required fix. Never name the company. No em dashes. Lowercase the first word. Return 'hold' (reasons say why) when the person must get no email: the person left or is deceased, the listing is gone, not theirs, commercial or over 70 days, or the firm is outside the ICP.

### caf441e9-f034-4cbb-84d6-2c52bc601fe6
- tier: podcast
- angle: googling a topic
- theme: joining a brand-new venture at launch, built by a veteran leaving a major REIT to start something of his own
- hook: i was searching for healthcare real estate news in baltimore and an old piece had you joining will germain on day one of a new platform. If you're open to it, i'd love to hear what building from zero is like on my podcast.
- required fixes: none

### cb6c7b39-6730-4b78-b64d-82751e83efd1
- tier: mentorship
- angle: chatgpt
- theme: taking over a firm and multiplying its scale from the ground up over a multi-decade career
- hook: asked chatgpt who's built something real in boston housing over the long haul and your name came up, in the business since 1986 and running the whole firm since 2012. That kind of long game is what i'd love to learn from.
- required fixes: none

This batch has 2 people; your people array must have exactly 2 entries with these keys: caf441e9-f034-4cbb-84d6-2c52bc601fe6, cb6c7b39-6730-4b78-b64d-82751e83efd1.

Respond with JSON matching this schema exactly:
```json
{"stage":"judge","batch":2,"people":[{"key":"","verdict":"pass|rewrite|hold","reasons":[""],"hook":""}]}
```

Write the JSON to: /Users/lukaeric/.superset/projects/gtm-hub/tools/research/runs/2026-10-09-loop-oct09-b14-hooks/responses/judge-02.json
Write that JSON file and nothing else.