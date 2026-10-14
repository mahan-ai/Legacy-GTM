Read ~/.claude/skills/outreach-hooks/SKILL.md and ~/.claude/skills/human-copy/SKILL.md in full before answering.

Judge specificity, voice and diversity across these ten hooks. Return 'pass' when a hook is good as written, or 'rewrite' with a corrected hook that fixes every listed required fix. Never name the company. No em dashes. Lowercase the first word. Return 'hold' (reasons say why) when the person must get no email: the person left or is deceased, the listing is gone, not theirs, commercial or over 70 days, or the firm is outside the ICP.

Sales-tier people (tier: sales) are LinkedIn sales picks. Their hook is one personal line of 30 to 45 words, [provenance] + [the thing, one light phrase], and it ends on the thing: NO invite and NO ask, never a question, never a pitch, never a mention of AI, tours, the offer or the podcast. It sits alone between "{{first_name}}," and the fixed message, which carries the proof and the ask ("Carroll, the Atlanta apartment operator, booked 40% of its tours with an ai assistant that answered every call. ... Want me to send a short video of it booking a tour?"). With no real artifact (artifact kind none), use the no-artifact linkedin form, e.g. "i was looking for property management operators in <city> and found you on linkedin." (it may be shorter than 30 words), worded differently for each person. Sender voice comes from the pick's campaign id: '-mahan-' sends from Mahan's LinkedIn, so the hook speaks as Mahan and never tells Luka's own story; '-luka-' speaks as Luka. Same voice rules as every hook: first word lowercase, no em or en dashes, never name their company, never a discovery verb.

### c077107c-8d5b-4fb9-9230-6a737e36b49f
- tier: podcast
- angle: chatgpt
- theme: coming up from the leasing desk and then growing the next managers
- hook: your team bio came up on chatgpt while i was asking for operators who came up from the leasing desk, the stretch from leasing consultant to growing the next managers. Would love to have you unpack that path on my podcast.
- required fixes: none

### ee4f6481-a3cb-439c-8108-298b424dfbd1
- tier: sales
- angle: googling a topic
- theme: tenant mix as the long game of a retail portfolio
- hook: i was googling who handles retail leasing from wilmington down through rehoboth and on into maryland, and your showcase bio had picking the right tenant mix as the long game.
- required fixes: none

### f4bc6e6e-86d2-41f7-9603-da753dae8308
- tier: podcast
- angle: looking for guests
- theme: why an operator still takes on a community capital campaign
- hook: was scouting operators with a story past the buildings and a columbus jewish news profile had you leading a community campaign for a pool and pickleball courts. I would love for you to talk about why that work still matters, on my podcast.
- required fixes: none

This batch has 3 people; your people array must have exactly 3 entries with these keys: c077107c-8d5b-4fb9-9230-6a737e36b49f, ee4f6481-a3cb-439c-8108-298b424dfbd1, f4bc6e6e-86d2-41f7-9603-da753dae8308.

Respond with JSON matching this schema exactly:
```json
{"stage":"judge","batch":2,"people":[{"key":"","verdict":"pass|rewrite|hold","reasons":[""],"hook":""}]}
```

Write the JSON to: /workspace/tools/research/runs/2026-10-14-cursor-oct14a-b1-hooks/responses/judge-02.json
Write that JSON file and nothing else.