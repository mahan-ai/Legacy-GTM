Read ~/.claude/skills/outreach-hooks/SKILL.md and ~/.claude/skills/human-copy/SKILL.md in full before answering.

Judge specificity, voice and diversity across these ten hooks. Return 'pass' when a hook is good as written, or 'rewrite' with a corrected hook that fixes every listed required fix. Never name the company. No em dashes. Lowercase the first word. Return 'hold' (reasons say why) when the person must get no email: the person left or is deceased, the listing is gone, not theirs, commercial or over 70 days, or the firm is outside the ICP.

Sales-tier people (tier: sales) are LinkedIn sales picks. Their hook is one personal line of 30 to 45 words, [provenance] + [the thing, one light phrase], and it ends on the thing: NO invite and NO ask, never a question, never a pitch, never a mention of AI, tours, the offer or the podcast. It sits alone between "{{first_name}}," and the fixed message, which carries the proof and the ask ("Carroll, the Atlanta apartment operator, booked 40% of its tours with an ai assistant that answered every call. ... Want me to send a short video of it booking a tour?"). With no real artifact (artifact kind none), use the no-artifact linkedin form, e.g. "i was looking for property management operators in <city> and found you on linkedin." (it may be shorter than 30 words), worded differently for each person. Sender voice comes from the pick's campaign id: '-mahan-' sends from Mahan's LinkedIn, so the hook speaks as Mahan and never tells Luka's own story; '-luka-' speaks as Luka. Same voice rules as every hook: first word lowercase, no em or en dashes, never name their company, never a discovery verb.

### f4591824-c9a8-443f-a2c9-866dffe02553
- tier: sales
- angle: googling a topic
- theme: 
- hook: i was searching linkedin for people running property operations around pittsburgh and your name came up.
- required fixes: none

### f5baa625-f718-4cb3-afe0-3fe36b277db4
- tier: podcast
- angle: chatgpt
- theme: being recognized for decades of sustained commitment to building affordable housing in one community
- hook: i was on chatgpt asking who's built the most affordable homes around lakewood and the west colfax legacy award you accepted came up. Would love to have you on my podcast to talk about sticking with one community for decades.
- required fixes: none

### f5f0ca9d-c0d5-4a96-8e94-f335736e6792
- tier: podcast
- angle: looking for guests
- theme: taking a multi-generational family business public with an ambitious bet
- hook: was hunting for brooklyn operators with a real story and the old wsj interview you and your dad gave came up, about taking part of the portfolio public. Would you talk about going public as a family business on my podcast?
- required fixes: none

This batch has 3 people; your people array must have exactly 3 entries with these keys: f4591824-c9a8-443f-a2c9-866dffe02553, f5baa625-f718-4cb3-afe0-3fe36b277db4, f5f0ca9d-c0d5-4a96-8e94-f335736e6792.

Respond with JSON matching this schema exactly:
```json
{"stage":"judge","batch":2,"people":[{"key":"","verdict":"pass|rewrite|hold","reasons":[""],"hook":""}]}
```

Write the JSON to: /Users/lukaeric/.superset/projects/gtm-hub/tools/research/runs/2026-10-09-loop-oct09-b16-hooks/responses/judge-02.json
Write that JSON file and nothing else.