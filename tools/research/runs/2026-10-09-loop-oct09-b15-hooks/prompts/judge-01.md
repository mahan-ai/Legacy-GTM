Read ~/.claude/skills/outreach-hooks/SKILL.md and ~/.claude/skills/human-copy/SKILL.md in full before answering.

Judge specificity, voice and diversity across these ten hooks. Return 'pass' when a hook is good as written, or 'rewrite' with a corrected hook that fixes every listed required fix. Never name the company. No em dashes. Lowercase the first word. Return 'hold' (reasons say why) when the person must get no email: the person left or is deceased, the listing is gone, not theirs, commercial or over 70 days, or the firm is outside the ICP.

Sales-tier people (tier: sales) are LinkedIn sales picks. Their hook is one personal line of 30 to 45 words, [provenance] + [the thing, one light phrase], and it ends on the thing: NO invite and NO ask, never a question, never a pitch, never a mention of AI, tours, the offer or the podcast. It sits alone between "{{first_name}}," and the fixed message, which carries the proof and the ask ("Carroll, the Atlanta apartment operator, booked 40% of its tours with an ai assistant that answered every call. ... Want me to send a short video of it booking a tour?"). With no real artifact (artifact kind none), use the no-artifact linkedin form, e.g. "i was looking for property management operators in <city> and found you on linkedin." (it may be shorter than 30 words), worded differently for each person. Sender voice comes from the pick's campaign id: '-mahan-' sends from Mahan's LinkedIn, so the hook speaks as Mahan and never tells Luka's own story; '-luka-' speaks as Luka. Same voice rules as every hook: first word lowercase, no em or en dashes, never name their company, never a discovery verb.

### 07588a97-b292-4126-b33a-d5e452532801
- tier: podcast
- angle: looking for guests
- theme: leading an ops team with vision and a positive culture after decades in the field
- hook: i was looking for multifamily ops people around phoenix for my podcast, and the about on your linkedin has a line on vision and a positive culture i liked. Would love to have you on to talk about building a team like that.
- required fixes: none

### 16d42c60-3784-4594-9332-bd79c63de449
- tier: podcast
- angle: chatgpt
- theme: adapting operating systems quickly to stay ahead during a disruption
- hook: i was on chatgpt asking how pittsburgh property managers got through covid and your gqueues video came up. Would you come on my podcast to talk about changing how a team works when everything shifts overnight?
- required fixes: none

### 288bb5e2-db80-4e2b-b52e-3099b461ab10
- tier: mentorship
- angle: rabbit hole on a topic
- theme: turning around a troubled housing authority portfolio
- hook: went down a rabbit hole on connecticut housing authorities and ended up on an old record journal piece about your team stepping in to run 317 units in wallingford. Taking over midstream like that is the kind of call i'd love to learn from.
- required fixes: none

### 49abc5b0-dc13-498d-a678-167381b877d1
- tier: sales
- angle: linkedin feed
- theme: building out leasing operations for a fast-growing build-to-rent platform
- hook: your post from february came up when i was looking into build to rent around dallas on linkedin, hiring leasing pros for the new homes in denton and the lease up in lewisville.
- required fixes: none

### 578e8b1c-0b6b-4429-ad25-e13683ceb029
- tier: podcast
- angle: googling a topic
- theme: being recognized by her industry as a top state leader in affordable housing management
- hook: googling affordable housing leaders in north carolina pulled up an old SAHMA state director of the year award with your name on it. I would love for you to share what it takes to run affordable housing well on my podcast.
- required fixes: none

### 66d408c2-2ed0-48d6-818e-50a056d9dbf3
- tier: sales
- angle: searching linkedin for a topic
- theme: building out leadership for a growing affordable housing portfolio
- hook: a linkedin search for who runs affordable housing in georgia turned up your post from august, hiring regional managers to lead the tax credit portfolios around both atlanta and savannah.
- required fixes: none

### 6ae8568e-95ec-47b5-9d07-71d20f053a5d
- tier: sales
- angle: googled the company
- theme: scaling brand and marketing leadership across billions in real estate
- hook: i was trying to figure out who's behind the marketing on chicago's luxury high rises and found your bio, marketing on nearly 2 billion dollars of real estate. That's a lot of buildings.
- required fixes: none

### ad080f12-1c3a-480c-bdd4-d57d5e6cc260
- tier: sales
- angle: reading up on a topic
- theme: using data to get ahead of deal flow in a century-old real estate business
- hook: reading about real estate owners that use data well, i landed on your blueprint interview, a hundred year old firm building its own analytics so it isn't waiting on deals to come in.
- required fixes: none

### b1b30761-c1a3-4e62-8dd9-fb532796340b
- tier: podcast
- angle: digging through company history
- theme: winning community buy-in for adaptive reuse and new development in a historic neighborhood
- hook: was digging through old madison development stories and a cap times piece had the neighborhood giving your williamson street plans a thumbs up. Would love to have you on my podcast to talk about building new in an old neighborhood.
- required fixes: none

### c0da57d0-69f8-49ef-bbcd-ef0465c22782
- tier: mentorship
- angle: chatgpt
- theme: 
- hook: i've been looking for people on the finance side of bay area real estate to learn from, and found you on linkedin.
- required fixes: none

This batch has 10 people; your people array must have exactly 10 entries with these keys: 07588a97-b292-4126-b33a-d5e452532801, 16d42c60-3784-4594-9332-bd79c63de449, 288bb5e2-db80-4e2b-b52e-3099b461ab10, 49abc5b0-dc13-498d-a678-167381b877d1, 578e8b1c-0b6b-4429-ad25-e13683ceb029, 66d408c2-2ed0-48d6-818e-50a056d9dbf3, 6ae8568e-95ec-47b5-9d07-71d20f053a5d, ad080f12-1c3a-480c-bdd4-d57d5e6cc260, b1b30761-c1a3-4e62-8dd9-fb532796340b, c0da57d0-69f8-49ef-bbcd-ef0465c22782.

Respond with JSON matching this schema exactly:
```json
{"stage":"judge","batch":1,"people":[{"key":"","verdict":"pass|rewrite|hold","reasons":[""],"hook":""}]}
```

Write the JSON to: /Users/lukaeric/.superset/projects/gtm-hub/tools/research/runs/2026-10-09-loop-oct09-b15-hooks/responses/judge-01.json
Write that JSON file and nothing else.