Read .claude/skills/outreach-hooks/SKILL.md and .claude/skills/human-copy/SKILL.md (repo root) in full before answering.

Judge specificity, voice and diversity across these ten hooks. Return 'pass' when a hook is good as written, or 'rewrite' with a corrected hook that fixes every listed required fix. Never name the company. No em dashes. Lowercase the first word (a sales-tier hook starts with a capital instead, see the sales rules). Return 'hold' (reasons say why) when the person must get no email: the person left or is deceased, the listing is gone, not theirs, commercial or over 70 days, or the firm is outside the ICP. Never build a hook on religion, family (parents, children, a spouse, a family-business origin story), health, age, or ethnicity and heritage (pageants included): business-only sources (Luka 2026-10-10). A hook built on one gets the verdict rewrite, from a business source or the no-artifact form.

### 237a07b4-a5de-454e-af55-9ed525976719
- tier: podcast
- angle: googled the company
- theme: keeping local business owners out of a lease that costs them
- hook: i was googling how beverly owners get stuck in a lease, and a beverly planning piece had you warning them about the traps before they sign. I would love for you to share how you keep owners out of a costly lease, on my podcast.
- required fixes: none

### 64fe2c16-7bbb-425f-894a-fb4f64a4ed8e
- tier: mentorship
- angle: chatgpt
- theme: building a brokerage as a school for agents after delegating before people were ready
- hook: i was on chatgpt asking how a brokerage becomes a school for its agents, and your post came up, the part where you delegated before people were ready. That's the kind of thinking i want in my corner.
- required fixes: none

### 7387ed02-ae00-4cfd-95d9-f70ab73494a1
- tier: podcast
- angle: looking for guests
- theme: the owner who built every process having to get out of the way, and deciding whether AI pulls him back in
- hook: i was looking for owners stuck in systems they built, and your peter lohmann episode came up, where an employee told you to let go of the vine. Would love to hear whether AI pulls you back in, on my podcast.
- required fixes: none

### ccf75fc3-f40c-47e5-aea1-e2ae673cd08d
- tier: mentorship
- angle: googling a topic
- theme: a broker-owner keeping management simple for San Diego owners who are not on site
- hook: your staff page came up when i was googling san diego managers, and you offer simple management for owners throughout the county. That's the kind of call i'd love to learn from.
- required fixes: none

This batch has 4 people; your people array must have exactly 4 entries with these keys: 237a07b4-a5de-454e-af55-9ed525976719, 64fe2c16-7bbb-425f-894a-fb4f64a4ed8e, 7387ed02-ae00-4cfd-95d9-f70ab73494a1, ccf75fc3-f40c-47e5-aea1-e2ae673cd08d.

Respond with JSON matching this schema exactly:
```json
{"stage":"judge","batch":1,"people":[{"key":"","verdict":"pass|rewrite|hold","reasons":[""],"hook":""}]}
```

Write the JSON to: /workspace/tools/research/runs/2026-10-22-cursor-oct22a-b2-hooks/responses/judge-01.json
Write that JSON file and nothing else.