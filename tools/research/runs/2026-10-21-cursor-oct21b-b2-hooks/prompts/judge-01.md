Read .claude/skills/outreach-hooks/SKILL.md and .claude/skills/human-copy/SKILL.md (repo root) in full before answering.

Judge specificity, voice and diversity across these ten hooks. Return 'pass' when a hook is good as written, or 'rewrite' with a corrected hook that fixes every listed required fix. Never name the company. No em dashes. Lowercase the first word (a sales-tier hook starts with a capital instead, see the sales rules). Return 'hold' (reasons say why) when the person must get no email: the person left or is deceased, the listing is gone, not theirs, commercial or over 70 days, or the firm is outside the ICP. Never build a hook on religion, family (parents, children, a spouse, a family-business origin story), health, age, or ethnicity and heritage (pageants included): business-only sources (Luka 2026-10-10). A hook built on one gets the verdict rewrite, from a business source or the no-artifact form.

### 1f23c307-5cbb-4385-bfb3-e45857b773e0
- tier: podcast
- angle: googling a topic
- theme: putting the sale, the loan, and the management in one local shop so owners are not passed between companies
- hook: i was googling property managers in santa clarita and your about page came up, covering the sale, the management, and the association work so owners stop getting passed around. Would love to talk about one shop for the whole deal, on my podcast.
- required fixes: none

### 24322c73-6071-4e67-a94d-c870ba6f763a
- tier: mentorship
- angle: googled the company
- theme: building a management company from no doors, then helping shape how Texas property managers work
- hook: i googled houston property managers who built a shop from nothing, and your biggerpockets page had you starting in 2004, then working with the texas committees. That's the kind of call i'd love to learn from.
- required fixes: none

### 7db6d44b-4639-47af-ac45-02286f9df435
- tier: podcast
- angle: chatgpt
- theme: opening your own shop to handle military moves and VA buyers around a big base
- hook: i was on chatgpt asking who handles military moves around olympia and your linkedin came up, the shop you opened for those relocations. I would love for you to talk about building a brokerage around a big base on my podcast.
- required fixes: none

This batch has 3 people; your people array must have exactly 3 entries with these keys: 1f23c307-5cbb-4385-bfb3-e45857b773e0, 24322c73-6071-4e67-a94d-c870ba6f763a, 7db6d44b-4639-47af-ac45-02286f9df435.

Respond with JSON matching this schema exactly:
```json
{"stage":"judge","batch":1,"people":[{"key":"","verdict":"pass|rewrite|hold","reasons":[""],"hook":""}]}
```

Write the JSON to: /workspace/tools/research/runs/2026-10-21-cursor-oct21b-b2-hooks/responses/judge-01.json
Write that JSON file and nothing else.