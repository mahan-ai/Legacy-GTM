Read .claude/skills/outreach-hooks/SKILL.md and .claude/skills/human-copy/SKILL.md (repo root) in full before answering.

Judge specificity, voice and diversity across these ten hooks. Return 'pass' when a hook is good as written, or 'rewrite' with a corrected hook that fixes every listed required fix. Never name the company. No em dashes. Lowercase the first word. Return 'hold' (reasons say why) when the person must get no email: the person left or is deceased, the listing is gone, not theirs, commercial or over 70 days, or the firm is outside the ICP.

Sales-tier people (tier: sales) are LinkedIn sales picks. Their hook is one personal line of 30 to 45 words, [provenance] + [the thing, one light phrase], and it ends on the thing: NO invite and NO ask, never a question, never a pitch, never a mention of AI, tours, the offer or the podcast. It sits alone between "{{first_name}}," and the fixed message, which carries the proof and the ask ("Carroll, the Atlanta apartment operator, booked 40% of its tours with an ai assistant that answered every call. ... Want me to send a short video of it booking a tour?"). With no real artifact (artifact kind none), use the no-artifact linkedin form, e.g. "i was looking for property management operators in <city> and found you on linkedin." (it may be shorter than 30 words), worded differently for each person. Sender voice comes from the pick's campaign id: '-mahan-' sends from Mahan's LinkedIn, so the hook speaks as Mahan and never tells Luka's own story; '-luka-' speaks as Luka. Same voice rules as every hook: first word lowercase, no em or en dashes, never name their company, never a discovery verb.

### 29802d87-43fc-4f70-a037-653688cf0710
- tier: sales
- angle: linkedin feed
- theme: a confident multi-year plan meeting an unexpected reality the moment you actually take over the asset
- hook: your post on the austell sale popped up while i was scrolling linkedin, a five year hold that sold in about two once the early renovations beat the numbers. That's a quick turn.
- required fixes: none

### 398b7fc1-73e7-41b8-adb4-25fe9accc93a
- tier: sales
- angle: googling a topic
- theme: a whole portfolio's staff getting recognized at once, not just one standout property
- hook: i was googling the chicagoland apartment awards and the CAMME results came up, people from four of your properties winning this year. Pretty cool that you call that night a capstone for the whole firm.
- required fixes: none

### 4faf624d-c562-4e7d-8ee9-6d7c261b5622
- tier: podcast
- angle: looking for guests
- theme: building a company's performance on an explicit, named set of values instead of on metrics alone
- hook: i was hunting for guests and your unreasonable hospitality episode on the property playbook came up, where you walk through your seven core values. I would love for you to talk about building a team on values like that on my podcast.
- required fixes: none

### 65350080-5a79-4388-948d-269020d0d3a0
- tier: sales
- angle: searching linkedin for a topic
- theme: growing the team as a sign of a long-running company still expanding
- hook: i was searching linkedin for twin cities property management folks and your post about the team growing came up. Good to see a firm that's been around 30 plus years still adding people.
- required fixes: none

### ad365598-26f9-49e7-9516-6b4df0fa17d8
- tier: sales
- angle: reading up on a topic
- theme: leaving policy work removed from real homes to come back and run the family mission on the ground
- hook: i was reading up on affordable housing and your greater memphis chamber profile came up, going from national housing policy in DC to running the homes on the ground. Big jump from the policy side.
- required fixes: none

### b138244b-c456-48d3-84aa-5523c00b5356
- tier: mentorship
- angle: googled the company
- theme: two siblings turning what they grew up watching their father do into their own complementary business
- hook: ended up on your firm's page while digging into land use and property management in miami beach, eight years on the planning board plus running the properties. That's the kind of thinking i want in my corner.
- required fixes: none

### b9912b85-50df-47f7-8750-011c828a2631
- tier: podcast
- angle: their about page
- theme: bringing a decade of military discipline from combat operations into building a real estate portfolio
- hook: your leadership bio says you spent ten years as a marine infantry officer before going after multifamily development. Would love to have you on my podcast to talk about what leading marines taught you about building in real estate.
- required fixes: none

### e98d7033-5d62-45f1-a12f-7c87e9c99d24
- tier: mentorship
- angle: rabbit hole on a topic
- theme: building a lasting local business before the tools everyone now relies on existed
- hook: i went down a rabbit hole on bristol lettings and your story came up, going lettings only back in 2004 when many agents treated it as an add on to sales. That's the kind of call i'd love to learn from.
- required fixes:
  - judge:company_named: bristol

### eb4f2fde-8266-475f-8c78-30ac62ea9e8a
- tier: podcast
- angle: chatgpt
- theme: a founder who has run the same company, continuously, for over three decades
- hook: i was on chatgpt asking about long running property management firms in connecticut and your name came up, same shop since 1990. If you're open to it i'd love to hear what it takes to build something that lasts, on my podcast.
- required fixes: none

### f5590105-fc22-4a09-ab9e-7d1745f3eb14
- tier: sales
- angle: googling a topic
- theme: the operating numbers improving alongside a community-care program running underneath them
- hook: found an old mid year post of yours while googling how PM firms run community programs, strong rent collections and occupancy climbing right alongside the community care work. Love seeing those two move together.
- required fixes: none

This batch has 10 people; your people array must have exactly 10 entries with these keys: 29802d87-43fc-4f70-a037-653688cf0710, 398b7fc1-73e7-41b8-adb4-25fe9accc93a, 4faf624d-c562-4e7d-8ee9-6d7c261b5622, 65350080-5a79-4388-948d-269020d0d3a0, ad365598-26f9-49e7-9516-6b4df0fa17d8, b138244b-c456-48d3-84aa-5523c00b5356, b9912b85-50df-47f7-8750-011c828a2631, e98d7033-5d62-45f1-a12f-7c87e9c99d24, eb4f2fde-8266-475f-8c78-30ac62ea9e8a, f5590105-fc22-4a09-ab9e-7d1745f3eb14.

Respond with JSON matching this schema exactly:
```json
{"stage":"judge","batch":1,"people":[{"key":"","verdict":"pass|rewrite|hold","reasons":[""],"hook":""}]}
```

Write the JSON to: /Users/lukaeric/.superset/projects/gtm-hub/tools/research/runs/2026-10-16-loop-oct16-b32-hooks/responses/judge-01.json
Write that JSON file and nothing else.