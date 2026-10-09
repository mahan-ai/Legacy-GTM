Read ~/.claude/skills/outreach-hooks/SKILL.md and ~/.claude/skills/human-copy/SKILL.md in full before answering.

Judge specificity, voice and diversity across these ten hooks. Return 'pass' when a hook is good as written, or 'rewrite' with a corrected hook that fixes every listed required fix. Never name the company. No em dashes. Lowercase the first word. Return 'hold' (reasons say why) when the person must get no email: the person left or is deceased, the listing is gone, not theirs, commercial or over 70 days, or the firm is outside the ICP.

Sales-tier people (tier: sales) are LinkedIn sales picks. Their hook is one personal line of 30 to 45 words, [provenance] + [the thing, one light phrase], and it ends on the thing: NO invite and NO ask, never a question, never a pitch, never a mention of AI, tours, the offer or the podcast. It sits alone between "{{first_name}}," and the fixed message, which carries the proof and the ask ("Carroll, the Atlanta apartment operator, booked 40% of its tours with an ai assistant that answered every call. ... Want me to send a short video of it booking a tour?"). With no real artifact (artifact kind none), use the no-artifact linkedin form, e.g. "i was looking for property management operators in <city> and found you on linkedin." (it may be shorter than 30 words), worded differently for each person. Sender voice comes from the pick's campaign id: '-mahan-' sends from Mahan's LinkedIn, so the hook speaks as Mahan and never tells Luka's own story; '-luka-' speaks as Luka. Same voice rules as every hook: first word lowercase, no em or en dashes, never name their company, never a discovery verb.

### ee737b5a-f220-42b2-83f8-7ff23155e609
- tier: mentorship
- angle: googling a topic
- theme: turned the sale of the family's legacy bakery business into a real estate company
- hook: a search for norfolk apartment owners pulled up your linkedin and the story of the family bakery sale turning into a real estate company. Someone who's pulled off that kind of pivot is who i want in my corner.
- required fixes: none

### fe4d7648-83a9-46d4-b4be-738c2e436377
- tier: sales
- angle: googled the company
- theme: turned a small roadside berry stand into a multibillion-dollar real estate company
- hook: was digging into how colorado's big developers got their start and found out you and chad began with a little berry stand. Pretty wild going from that to entitling thousands of acres across the state.
- required fixes: none

This batch has 2 people; your people array must have exactly 2 entries with these keys: ee737b5a-f220-42b2-83f8-7ff23155e609, fe4d7648-83a9-46d4-b4be-738c2e436377.

Respond with JSON matching this schema exactly:
```json
{"stage":"judge","batch":2,"people":[{"key":"","verdict":"pass|rewrite|hold","reasons":[""],"hook":""}]}
```

Write the JSON to: /Users/lukaeric/.superset/projects/gtm-hub/tools/research/runs/2026-10-09-loop-oct09-b20-hooks/responses/judge-02.json
Write that JSON file and nothing else.