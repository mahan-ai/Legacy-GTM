Read .claude/skills/outreach-hooks/SKILL.md and .claude/skills/human-copy/SKILL.md (repo root) in full before answering.

Judge specificity, voice and diversity across these ten hooks. Return 'pass' when a hook is good as written, or 'rewrite' with a corrected hook that fixes every listed required fix. Never name the company. No em dashes. Lowercase the first word. Return 'hold' (reasons say why) when the person must get no email: the person left or is deceased, the listing is gone, not theirs, commercial or over 70 days, or the firm is outside the ICP.

### 98b957b6-ea77-4501-a85b-d4d351528a03
- tier: podcast
- angle: googling a topic
- theme: building a rental portfolio by buying new houses straight from the builders
- hook: i was googling how rental funds buy new houses from the builders and an altswire story had you closing a fund on arizona and florida homes, then lining up the next. I would love for you to share how that model works on my podcast.
- required fixes: none

### c1b8101b-42e9-439f-a290-1ff00a73a822
- tier: podcast
- angle: chatgpt
- theme: coming up from the books to running operations inside the same company
- hook: i was on chatgpt looking for operators who came up from the books inside the same shop and your linkedin had you going from bookkeeper to running operations in denver. Would love to have you unpack that path on my podcast.
- required fixes: none

This batch has 2 people; your people array must have exactly 2 entries with these keys: 98b957b6-ea77-4501-a85b-d4d351528a03, c1b8101b-42e9-439f-a290-1ff00a73a822.

Respond with JSON matching this schema exactly:
```json
{"stage":"judge","batch":2,"people":[{"key":"","verdict":"pass|rewrite|hold","reasons":[""],"hook":""}]}
```

Write the JSON to: /workspace/tools/research/runs/2026-10-16-cursor-oct16b-b1-hooks/responses/judge-02.json
Write that JSON file and nothing else.