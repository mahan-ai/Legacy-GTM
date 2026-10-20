Read .claude/skills/outreach-hooks/SKILL.md and .claude/skills/human-copy/SKILL.md (repo root) in full before answering.

Judge specificity, voice and diversity across these ten hooks. Return 'pass' when a hook is good as written, or 'rewrite' with a corrected hook that fixes every listed required fix. Never name the company. No em dashes. Lowercase the first word (a sales-tier hook starts with a capital instead, see the sales rules). Return 'hold' (reasons say why) when the person must get no email: the person left or is deceased, the listing is gone, not theirs, commercial or over 70 days, or the firm is outside the ICP. Never build a hook on religion, family (parents, children, a spouse, a family-business origin story), health, age, or ethnicity and heritage (pageants included): business-only sources (Luka 2026-10-10). A hook built on one gets the verdict rewrite, from a business source or the no-artifact form.

Sales-tier people (tier: sales) are LinkedIn sales picks. Their hook is one personal line of 30 to 45 words, [provenance] + [the thing, one light phrase], and it ends on the thing: NO invite and NO ask, never a question, never a pitch, never a mention of AI, tours, the offer or the podcast. It sits alone between "{{first_name}}," and the fixed message, which carries the proof and the ask ("Carroll, the Atlanta apartment operator, booked 40% of its tours with an ai assistant that answered every call. ... Want me to send a short video of it booking a tour?"). With no real artifact (artifact kind none), use the no-artifact linkedin form, e.g. "I was looking for property management operators in <city> and found you on linkedin." (it may be shorter than 30 words), worded differently for each person. Sender voice comes from the pick's campaign id: '-mahan-' sends from Mahan's LinkedIn, so the hook speaks as Mahan and never tells Luka's own story; '-filip-' sends from Filip's LinkedIn, so the hook speaks as Filip: never 'my podcast', never 'my cofounder', never Luka's or Mahan's story, and the provenance is always online (googling, linkedin, an article), never a local one like 'driving through' or 'here in <city>'; '-luka-' speaks as Luka. The hook starts its own paragraph after "{{first_name}},", so its first word starts with a capital ("I was looking...", "Was digging into..."), unlike the podcast and mentorship hooks; lowercase proper nouns and a mid-sentence "i" stay as they are. Otherwise the same voice rules as every hook: no em or en dashes, never name their company, never a discovery verb, and business-only sources: never religion, family (parents, children, a family-business origin story), health, age, or ethnicity and heritage (pageants included).

### e66cee0c-e196-4181-a339-23850b41cd1f
- tier: podcast
- angle: googling a topic
- theme: scaling a manufactured housing operator so fast that how you collect rent and report to owners has to change with it
- hook: was googling how manufactured housing operators collect rent once the portfolio gets big, and a rent manager story had you moving residents onto an online portal so managers stopped collecting in person. I would love for you to share that on our podcast.
- required fixes: none

### e7c78e99-66b1-4b01-be78-93172412cf5d
- tier: podcast
- angle: chatgpt
- theme: being recognized by peers who run affordable housing
- hook: asked chatgpt who peers in indiana affordable housing point to, and an association post came up on your excellence in the industry award. Would love to hear what that work looks like on our podcast.
- required fixes: none

### f8085d87-9980-48f1-b538-a68315c8889c
- tier: sales
- angle: googled the company
- theme: leaving a percentage management shop to charge owners one flat fee and still show the homes in person
- hook: I googled flat fee property managers around lexington and a lexington life profile had you leaving a percentage shop so owners pay one fee, while the team still shows the homes in person.
- required fixes: none

### ff4fbf7e-e0d5-403a-985b-62dcde58340d
- tier: sales
- angle: searching linkedin for a topic
- theme: 
- hook: Was on linkedin looking for property management operators in peoria and found you.
- required fixes: none

This batch has 4 people; your people array must have exactly 4 entries with these keys: e66cee0c-e196-4181-a339-23850b41cd1f, e7c78e99-66b1-4b01-be78-93172412cf5d, f8085d87-9980-48f1-b538-a68315c8889c, ff4fbf7e-e0d5-403a-985b-62dcde58340d.

Respond with JSON matching this schema exactly:
```json
{"stage":"judge","batch":2,"people":[{"key":"","verdict":"pass|rewrite|hold","reasons":[""],"hook":""}]}
```

Write the JSON to: /workspace/tools/research/runs/2026-10-20-cursor-oct20a-b1-hooks/responses/judge-02.json
Write that JSON file and nothing else.