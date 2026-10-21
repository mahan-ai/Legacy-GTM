Read .claude/skills/outreach-hooks/SKILL.md and .claude/skills/human-copy/SKILL.md (repo root) in full before answering.

Judge specificity, voice and diversity across these ten hooks. Return 'pass' when a hook is good as written, or 'rewrite' with a corrected hook that fixes every listed required fix. Never name the company. No em dashes. Lowercase the first word (a sales-tier hook starts with a capital instead, see the sales rules). Return 'hold' (reasons say why) when the person must get no email: the person left or is deceased, the listing is gone, not theirs, commercial or over 70 days, or the firm is outside the ICP. Never build a hook on religion, family (parents, children, a spouse, a family-business origin story), health, age, or ethnicity and heritage (pageants included): business-only sources (Luka 2026-10-10). A hook built on one gets the verdict rewrite, from a business source or the no-artifact form.

Sales-tier people (tier: sales) are LinkedIn sales picks. Their hook is one personal line of 30 to 45 words, [provenance] + [the thing, one light phrase], and it ends on the thing: NO invite and NO ask, never a question, never a pitch, never a mention of AI, tours, the offer or the podcast. It sits alone between "{{first_name}}," and the fixed message, which carries the proof and the ask ("Carroll, the Atlanta apartment operator, booked 40% of its tours with an ai assistant that answered every call. ... Want me to send a short video of it booking a tour?"). With no real artifact (artifact kind none), use the no-artifact linkedin form, e.g. "I was looking for property management operators in <city> and found you on linkedin." (it may be shorter than 30 words), worded differently for each person. Sender voice comes from the pick's campaign id: '-mahan-' sends from Mahan's LinkedIn, so the hook speaks as Mahan and never tells Luka's own story; '-filip-' sends from Filip's LinkedIn, so the hook speaks as Filip: never 'my podcast', never 'my cofounder', never Luka's or Mahan's story, and the provenance is always online (googling, linkedin, an article), never a local one like 'driving through' or 'here in <city>'; '-luka-' speaks as Luka. The hook starts its own paragraph after "{{first_name}},", so its first word starts with a capital ("I was looking...", "Was digging into..."), unlike the podcast and mentorship hooks; lowercase proper nouns and a mid-sentence "i" stay as they are. Otherwise the same voice rules as every hook: no em or en dashes, never name their company, never a discovery verb, and business-only sources: never religion, family (parents, children, a family-business origin story), health, age, or ethnicity and heritage (pageants included).

### 16cb76bd-7a4a-4f02-a9e9-ebb3f93928f6
- tier: mentorship
- angle: chatgpt
- theme: running the rental management shop and putting multifamily deals together at the same time
- hook: i was on chatgpt asking for owners who run a rental shop and structure multifamily deals at the same time, and your profile came up doing both. Someone running both sides like that is who i'd want in my corner.
- required fixes: none

### 233a33ea-a3e1-4404-872f-c61f0de776b1
- tier: sales
- angle: googling a topic
- theme: getting the community-association credential and sitting on an HOA board while you manage them
- hook: I was googling how community managers pick up the international credential and a smyrna post had you holding the CMCA and sitting on your own HOA board while you run the buildings.
- required fixes: none

### 5bf855a6-64b2-4697-837a-16a56cbef09c
- tier: podcast
- angle: googled the company
- theme: leaving a manager seat at a big brokerage to open your own shop
- hook: a nexthome release came up when i googled brokerage owners around ewing. You left a manager seat to open your own shop. Would love to have you on my podcast to talk about making that jump.
- required fixes: none

### 66014bb2-3ee2-4368-b289-4255c4ee811e
- tier: sales
- angle: linkedin feed
- theme: taking a management book out of a long-time brokerage and standing it up as its own company
- hook: Your linkedin about popped up while i was looking through phoenix operators, the part where you took a management book out of a long time brokerage and stood it up as its own shop.
- required fixes: none

### f5041663-2811-401a-99ad-0e81053aa56c
- tier: podcast
- angle: looking for guests
- theme: opening a sales desk and a management desk so investors who live elsewhere can buy in Miami and still have someone running the building
- hook: i was looking for podcast guests and a may piece on your blog had you and florencia opening a sales desk and a management desk for investors living outside miami. Would love to have you unpack that on our podcast.
- required fixes: none

### f53fd163-7154-4ff5-ac46-f6567d7d30c1
- tier: sales
- angle: reading up on a topic
- theme: how operators are handling fraud, insurance, and bad debt, and whether flex rent, deposit products, and centralizing the operation actually help
- hook: Was reading up on fraud and bad debt in multifamily and the colorado real estate journal agenda had you on the emerging trends panel in denver. That session also listed flex rent and centralizing.
- required fixes: none

This batch has 6 people; your people array must have exactly 6 entries with these keys: 16cb76bd-7a4a-4f02-a9e9-ebb3f93928f6, 233a33ea-a3e1-4404-872f-c61f0de776b1, 5bf855a6-64b2-4697-837a-16a56cbef09c, 66014bb2-3ee2-4368-b289-4255c4ee811e, f5041663-2811-401a-99ad-0e81053aa56c, f53fd163-7154-4ff5-ac46-f6567d7d30c1.

Respond with JSON matching this schema exactly:
```json
{"stage":"judge","batch":1,"people":[{"key":"","verdict":"pass|rewrite|hold","reasons":[""],"hook":""}]}
```

Write the JSON to: /workspace/tools/research/runs/2026-10-21-cursor-oct21b-b1-hooks/responses/judge-01.json
Write that JSON file and nothing else.