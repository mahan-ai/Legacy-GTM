Read .claude/skills/outreach-hooks/SKILL.md and .claude/skills/human-copy/SKILL.md (repo root) in full before answering.

Judge specificity, voice and diversity across these ten hooks. Return 'pass' when a hook is good as written, or 'rewrite' with a corrected hook that fixes every listed required fix. Never name the company. No em dashes. Lowercase the first word (a sales-tier hook starts with a capital instead, see the sales rules). Return 'hold' (reasons say why) when the person must get no email: the person left or is deceased, the listing is gone, not theirs, commercial or over 70 days, or the firm is outside the ICP. Never build a hook on religion, family (parents, children, a spouse, a family-business origin story), health, age, or ethnicity and heritage (pageants included): business-only sources (Luka 2026-10-10). A hook built on one gets the verdict rewrite, from a business source or the no-artifact form.

### 490f92f8-6215-4eec-9dff-6d68d96addd9
- tier: podcast
- angle: looking for guests
- theme: 
- hook: i was looking for podcast guests who run property management shops in raleigh and found you on linkedin. Would love to hear what you make of all the AI stuff coming into the industry, maybe even on my podcast.
- required fixes: none

### 5f5e1742-e549-41b7-a35d-4a3143fd9332
- tier: mentorship
- angle: googled the company
- theme: leaving a bank seat to run the rental shop, then opening an association practice after sitting as president of your own HOA
- hook: i googled brokers who left a bank seat to run rentals, and your about page had you opening an hoa practice after sitting as president of your own association. That's the kind of thinking i want in my corner.
- required fixes: none

### 71acc61e-55fc-403f-a943-b8fe5d2bda49
- tier: podcast
- angle: googling a topic
- theme: putting an independent management firm inside a franchise so it could grow past word of mouth
- hook: was googling why independent managers around hampton roads join a franchise, and an 1851 franchise piece had you converting the shop so it could grow faster. I would love for you to share that story on my podcast.
- required fixes: none

### ca1d78d2-b6c5-4aae-918d-b6fd957e3edc
- tier: mentorship
- angle: chatgpt
- theme: bringing the cleaning and maintenance crews inside the company when outside contractors could not keep up
- hook: i was on chatgpt asking who in the black hills brings cleaning and maintenance inside when contractors fall behind, and your investor fuel interview had you building both crews. That's the kind of call i'd love to learn from.
- required fixes: none

This batch has 4 people; your people array must have exactly 4 entries with these keys: 490f92f8-6215-4eec-9dff-6d68d96addd9, 5f5e1742-e549-41b7-a35d-4a3143fd9332, 71acc61e-55fc-403f-a943-b8fe5d2bda49, ca1d78d2-b6c5-4aae-918d-b6fd957e3edc.

Respond with JSON matching this schema exactly:
```json
{"stage":"judge","batch":1,"people":[{"key":"","verdict":"pass|rewrite|hold","reasons":[""],"hook":""}]}
```

Write the JSON to: /workspace/tools/research/runs/2026-10-21-cursor-oct21b-b3-hooks/responses/judge-01.json
Write that JSON file and nothing else.