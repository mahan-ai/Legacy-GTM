Read .claude/skills/outreach-hooks/SKILL.md and .claude/skills/human-copy/SKILL.md (repo root) in full before answering.

Judge specificity, voice and diversity across these ten hooks. Return 'pass' when a hook is good as written, or 'rewrite' with a corrected hook that fixes every listed required fix. Never name the company. No em dashes. Lowercase the first word (a sales-tier hook starts with a capital instead, see the sales rules). Return 'hold' (reasons say why) when the person must get no email: the person left or is deceased, the listing is gone, not theirs, commercial or over 70 days, or the firm is outside the ICP. Never build a hook on religion, family (parents, children, a spouse, a family-business origin story), health, age, or ethnicity and heritage (pageants included): business-only sources (Luka 2026-10-10). A hook built on one gets the verdict rewrite, from a business source or the no-artifact form.

### eb1ff88e-8986-4aff-9ce2-1307d00111a3
- tier: podcast
- angle: googling a topic
- theme: one shop for someone investing in South Florida from somewhere else, so the purchase, the management, and the insurance sit together
- hook: south florida buys for out of town investors came up when i was googling that, and your broker page keeps the purchase and the management with the insurance. I would love for you to share that model on my podcast.
- required fixes: none

### f4fdce66-3506-4a6f-8bfc-6991d9448e2f
- tier: podcast
- angle: googled the company
- theme: a career spent pricing management risk, brought into how a property shop actually runs
- hook: i googled people who price management liability and your bio came up, an underwriting and brokerage background brought into how a property shop actually runs. Want to go deeper on that shift on my podcast?
- required fixes: none

### f57acaa7-4e47-482f-a7c3-f7083c3314c9
- tier: mentorship
- angle: chatgpt
- theme: getting compliance and paperwork off managers so they can be in the building
- hook: asked chatgpt how property managers get compliance off their plate and a sitecompli spotlight had you pulling that paperwork off managers so they could be in the building. That's the kind of thinking i want in my corner.
- required fixes: none

This batch has 3 people; your people array must have exactly 3 entries with these keys: eb1ff88e-8986-4aff-9ce2-1307d00111a3, f4fdce66-3506-4a6f-8bfc-6991d9448e2f, f57acaa7-4e47-482f-a7c3-f7083c3314c9.

Respond with JSON matching this schema exactly:
```json
{"stage":"judge","batch":2,"people":[{"key":"","verdict":"pass|rewrite|hold","reasons":[""],"hook":""}]}
```

Write the JSON to: /workspace/tools/research/runs/2026-10-24-cursor-oct23a-b2-hooks/responses/judge-02.json
Write that JSON file and nothing else.