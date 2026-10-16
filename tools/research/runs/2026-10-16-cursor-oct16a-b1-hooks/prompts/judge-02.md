Read .claude/skills/outreach-hooks/SKILL.md and .claude/skills/human-copy/SKILL.md (repo root) in full before answering.

Judge specificity, voice and diversity across these ten hooks. Return 'pass' when a hook is good as written, or 'rewrite' with a corrected hook that fixes every listed required fix. Never name the company. No em dashes. Lowercase the first word. Return 'hold' (reasons say why) when the person must get no email: the person left or is deceased, the listing is gone, not theirs, commercial or over 70 days, or the firm is outside the ICP.

### 992552c0-f87d-4aaa-8ec0-4b29ce6bf995
- tier: mentorship
- angle: searching linkedin for a topic
- theme: 
- hook: i went looking on linkedin for property management owners in charlotte to learn from, and found you.
- required fixes: none

### c815ecab-42f3-4d19-b1e0-1d26e70f651a
- tier: podcast
- angle: googling a topic
- theme: rising inside one company from the front office to running operations
- hook: i was googling operators who came up through the front office, and a promotion note had you starting as an office assistant and later running operations. I would love for you to share that path on my podcast.
- required fixes: none

### e8f1c97d-d329-41ec-8c37-1220d2a51e0e
- tier: podcast
- angle: chatgpt
- theme: turning a compliance chase into something that pays the buildings back
- hook: i asked chatgpt how operators stop chasing renters insurance proof, and a foxen spotlight had you getting everyone compliant on day one with that money going back into the buildings. Want to go deeper on it on my podcast?
- required fixes: none

This batch has 3 people; your people array must have exactly 3 entries with these keys: 992552c0-f87d-4aaa-8ec0-4b29ce6bf995, c815ecab-42f3-4d19-b1e0-1d26e70f651a, e8f1c97d-d329-41ec-8c37-1220d2a51e0e.

Respond with JSON matching this schema exactly:
```json
{"stage":"judge","batch":2,"people":[{"key":"","verdict":"pass|rewrite|hold","reasons":[""],"hook":""}]}
```

Write the JSON to: /workspace/tools/research/runs/2026-10-16-cursor-oct16a-b1-hooks/responses/judge-02.json
Write that JSON file and nothing else.