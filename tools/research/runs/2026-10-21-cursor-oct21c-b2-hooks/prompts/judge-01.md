Read .claude/skills/outreach-hooks/SKILL.md and .claude/skills/human-copy/SKILL.md (repo root) in full before answering.

Judge specificity, voice and diversity across these ten hooks. Return 'pass' when a hook is good as written, or 'rewrite' with a corrected hook that fixes every listed required fix. Never name the company. No em dashes. Lowercase the first word (a sales-tier hook starts with a capital instead, see the sales rules). Return 'hold' (reasons say why) when the person must get no email: the person left or is deceased, the listing is gone, not theirs, commercial or over 70 days, or the firm is outside the ICP. Never build a hook on religion, family (parents, children, a spouse, a family-business origin story), health, age, or ethnicity and heritage (pageants included): business-only sources (Luka 2026-10-10). A hook built on one gets the verdict rewrite, from a business source or the no-artifact form.

### 7b475bd1-c366-4680-ba1a-6be1d1f06209
- tier: mentorship
- angle: googling a topic
- theme: opening a management shop in a crash for owners who never meant to be landlords
- hook: i was googling phoenix managers who opened in the crash, and your about page had you building a shop for owners who never meant to be landlords. That's the kind of thinking i want in my corner.
- required fixes: none

### 918e95f9-6f19-4e44-b5f0-df531a5ab4e7
- tier: mentorship
- angle: googled the company
- theme: running rentals from a tax and accounting background
- hook: i googled framingham managers who came out of tax work, and your team page says you run the rentals from an accounting background. That's the kind of call i'd love to learn from.
- required fixes: none

### da8bfb3f-f95f-45ca-a100-9e4502a1ce7d
- tier: podcast
- angle: chatgpt
- theme: giving a condo or apartment community its own internet while you manage the property
- hook: i was on chatgpt asking which nashville operators also ran internet for their buildings, and your linkedin came up, wireless for the condos and apartments. Would love to have you unpack that mix on my podcast.
- required fixes: none

### e51c4126-8a0d-4388-be83-c087d4528011
- tier: podcast
- angle: looking for guests
- theme: making property management the business instead of a side desk next to sales
- hook: i was looking for owners running management as the whole business, and a doorgrow interview had you saying it only works if you take it seriously and stay with it. I would love for you to share that take on my podcast.
- required fixes: none

This batch has 4 people; your people array must have exactly 4 entries with these keys: 7b475bd1-c366-4680-ba1a-6be1d1f06209, 918e95f9-6f19-4e44-b5f0-df531a5ab4e7, da8bfb3f-f95f-45ca-a100-9e4502a1ce7d, e51c4126-8a0d-4388-be83-c087d4528011.

Respond with JSON matching this schema exactly:
```json
{"stage":"judge","batch":1,"people":[{"key":"","verdict":"pass|rewrite|hold","reasons":[""],"hook":""}]}
```

Write the JSON to: /workspace/tools/research/runs/2026-10-21-cursor-oct21c-b2-hooks/responses/judge-01.json
Write that JSON file and nothing else.