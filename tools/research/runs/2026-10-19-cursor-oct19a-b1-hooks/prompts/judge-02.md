Read .claude/skills/outreach-hooks/SKILL.md and .claude/skills/human-copy/SKILL.md (repo root) in full before answering.

Judge specificity, voice and diversity across these ten hooks. Return 'pass' when a hook is good as written, or 'rewrite' with a corrected hook that fixes every listed required fix. Never name the company. No em dashes. Lowercase the first word (a sales-tier hook starts with a capital instead, see the sales rules). Return 'hold' (reasons say why) when the person must get no email: the person left or is deceased, the listing is gone, not theirs, commercial or over 70 days, or the firm is outside the ICP. Never build a hook on religion, family (parents, children, a spouse, a family-business origin story), health, age, or ethnicity and heritage (pageants included): business-only sources (Luka 2026-10-10). A hook built on one gets the verdict rewrite, from a business source or the no-artifact form.

Sales-tier people (tier: sales) are LinkedIn sales picks. Their hook is one personal line of 30 to 45 words, [provenance] + [the thing, one light phrase], and it ends on the thing: NO invite and NO ask, never a question, never a pitch, never a mention of AI, tours, the offer or the podcast. It sits alone between "{{first_name}}," and the fixed message, which carries the proof and the ask ("Carroll, the Atlanta apartment operator, booked 40% of its tours with an ai assistant that answered every call. ... Want me to send a short video of it booking a tour?"). With no real artifact (artifact kind none), use the no-artifact linkedin form, e.g. "I was looking for property management operators in <city> and found you on linkedin." (it may be shorter than 30 words), worded differently for each person. Sender voice comes from the pick's campaign id: '-mahan-' sends from Mahan's LinkedIn, so the hook speaks as Mahan and never tells Luka's own story; '-luka-' speaks as Luka. The hook starts its own paragraph after "{{first_name}},", so its first word starts with a capital ("I was looking...", "Was digging into..."), unlike the podcast and mentorship hooks; lowercase proper nouns and a mid-sentence "i" stay as they are. Otherwise the same voice rules as every hook: no em or en dashes, never name their company, never a discovery verb, and business-only sources: never religion, family (parents, children, a family-business origin story), health, age, or ethnicity and heritage (pageants included).

### b23778a3-6a3a-41fa-b225-68e6a474464c
- tier: sales
- angle: googling a topic
- theme: keeping a housing company building after the market that fed it goes away
- hook: Was googling how a housing company keeps building after the foreclosure pipeline slowed, and a builders capital piece had you taking the shop from renovations into rental communities and construction.
- required fixes: none

### dfad8c35-73ad-4bf3-a5e9-c4f593989397
- tier: podcast
- angle: chatgpt
- theme: taking an owner's buildings only after the whole team has walked them, without locking the owner into a long contract
- hook: i was on chatgpt asking how houston managers take on a new owner's buildings and a client writeup came up, you walking every property with the whole staff before signing, no long contract. I would love for you to share that on my podcast.
- required fixes: none

This batch has 2 people; your people array must have exactly 2 entries with these keys: b23778a3-6a3a-41fa-b225-68e6a474464c, dfad8c35-73ad-4bf3-a5e9-c4f593989397.

Respond with JSON matching this schema exactly:
```json
{"stage":"judge","batch":2,"people":[{"key":"","verdict":"pass|rewrite|hold","reasons":[""],"hook":""}]}
```

Write the JSON to: /workspace/tools/research/runs/2026-10-19-cursor-oct19a-b1-hooks/responses/judge-02.json
Write that JSON file and nothing else.