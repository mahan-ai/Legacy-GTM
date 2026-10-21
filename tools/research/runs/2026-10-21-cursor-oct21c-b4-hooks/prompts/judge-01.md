Read .claude/skills/outreach-hooks/SKILL.md and .claude/skills/human-copy/SKILL.md (repo root) in full before answering.

Judge specificity, voice and diversity across these ten hooks. Return 'pass' when a hook is good as written, or 'rewrite' with a corrected hook that fixes every listed required fix. Never name the company. No em dashes. Lowercase the first word (a sales-tier hook starts with a capital instead, see the sales rules). Return 'hold' (reasons say why) when the person must get no email: the person left or is deceased, the listing is gone, not theirs, commercial or over 70 days, or the firm is outside the ICP. Never build a hook on religion, family (parents, children, a spouse, a family-business origin story), health, age, or ethnicity and heritage (pageants included): business-only sources (Luka 2026-10-10). A hook built on one gets the verdict rewrite, from a business source or the no-artifact form.

### 5915aeb7-dd9f-4607-b065-93dc7d16da51
- tier: podcast
- angle: looking for guests
- theme: 
- hook: i was looking for podcast guests who run property management shops in whittier and found you on linkedin. Would love to hear what you make of all the AI stuff coming into the industry, maybe even on my podcast.
- required fixes: none

### 64e96ff0-6a23-4460-a9b3-ea09826ef156
- tier: mentorship
- angle: chatgpt
- theme: buying the company you joined as a leasing agent
- hook: i was on chatgpt asking for austin owners who went from leasing agent to buying the shop, and your about page came up. That's the kind of call i'd love to learn from.
- required fixes: none

### 9ed85b52-82da-4aea-96a2-f5a4a562903e
- tier: mentorship
- angle: googling a topic
- theme: running operations on a large multifamily portfolio before the firm you head now
- hook: i was googling san diego operators who ran a large multifamily book, and your team page had the years you spent running operations at BRE before heading your own shop. That's the kind of thinking i want in my corner.
- required fixes: none

### cb718b1b-1189-4c13-ac5d-43c0f36fea41
- tier: podcast
- angle: googled the company
- theme: selling the other company so the rental business could be the whole job
- hook: i googled property managers around carrollton and the about page had you selling the insulation business so the rentals could be the whole job. I would love for you to talk about going all in on one business, on my podcast.
- required fixes: none

This batch has 4 people; your people array must have exactly 4 entries with these keys: 5915aeb7-dd9f-4607-b065-93dc7d16da51, 64e96ff0-6a23-4460-a9b3-ea09826ef156, 9ed85b52-82da-4aea-96a2-f5a4a562903e, cb718b1b-1189-4c13-ac5d-43c0f36fea41.

Respond with JSON matching this schema exactly:
```json
{"stage":"judge","batch":1,"people":[{"key":"","verdict":"pass|rewrite|hold","reasons":[""],"hook":""}]}
```

Write the JSON to: /workspace/tools/research/runs/2026-10-21-cursor-oct21c-b4-hooks/responses/judge-01.json
Write that JSON file and nothing else.