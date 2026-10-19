Read .claude/skills/outreach-hooks/SKILL.md and .claude/skills/human-copy/SKILL.md (repo root) in full before answering.

Judge specificity, voice and diversity across these ten hooks. Return 'pass' when a hook is good as written, or 'rewrite' with a corrected hook that fixes every listed required fix. Never name the company. No em dashes. Lowercase the first word (a sales-tier hook starts with a capital instead, see the sales rules). Return 'hold' (reasons say why) when the person must get no email: the person left or is deceased, the listing is gone, not theirs, commercial or over 70 days, or the firm is outside the ICP. Never build a hook on religion, family (parents, children, a spouse, a family-business origin story), health, age, or ethnicity and heritage (pageants included): business-only sources (Luka 2026-10-10). A hook built on one gets the verdict rewrite, from a business source or the no-artifact form.

Sales-tier people (tier: sales) are LinkedIn sales picks. Their hook is one personal line of 30 to 45 words, [provenance] + [the thing, one light phrase], and it ends on the thing: NO invite and NO ask, never a question, never a pitch, never a mention of AI, tours, the offer or the podcast. It sits alone between "{{first_name}}," and the fixed message, which carries the proof and the ask ("Carroll, the Atlanta apartment operator, booked 40% of its tours with an ai assistant that answered every call. ... Want me to send a short video of it booking a tour?"). With no real artifact (artifact kind none), use the no-artifact linkedin form, e.g. "I was looking for property management operators in <city> and found you on linkedin." (it may be shorter than 30 words), worded differently for each person. Sender voice comes from the pick's campaign id: '-mahan-' sends from Mahan's LinkedIn, so the hook speaks as Mahan and never tells Luka's own story; '-luka-' speaks as Luka. The hook starts its own paragraph after "{{first_name}},", so its first word starts with a capital ("I was looking...", "Was digging into..."), unlike the podcast and mentorship hooks; lowercase proper nouns and a mid-sentence "i" stay as they are. Otherwise the same voice rules as every hook: no em or en dashes, never name their company, never a discovery verb, and business-only sources: never religion, family (parents, children, a family-business origin story), health, age, or ethnicity and heritage (pageants included).

### 000d9cf4-7ede-4522-be77-9019879cc344
- tier: sales
- angle: searching linkedin for a topic
- theme: 
- hook: I was searching linkedin for operations directors at multifamily shops in boston and found you.
- required fixes: none

### 16e6540b-b4e4-4856-b11c-15f4c794ec84
- tier: podcast
- angle: reading up on a topic
- theme: what residents are owed when the owner of a manufactured-home park puts the parks up for sale
- hook: i was reading up on roaring fork mobile home parks and an aspen daily news piece had you listing two of them for sale. I would love for you to talk about what a park sale means for the people living there, on my podcast.
- required fixes: none

### 3910770f-1c56-4c8b-9e8d-75d6d2cf0f1d
- tier: sales
- angle: searching linkedin for a topic
- theme: 
- hook: Found you on linkedin while searching for technical operations leads in atlanta.
- required fixes: none

### 6820f587-2e89-432d-8a4c-a12e522609b5
- tier: mentorship
- angle: rabbit hole on a topic
- theme: taking on leasing, tenants, and the money across a commercial portfolio
- hook: went down a rabbit hole on asset management around bingham farms and an rejournals piece had you covering leasing, tenants, and the money across the portfolio. That is the kind of call i would love to learn from.
- required fixes: none

### 75bee16a-54ef-4442-802f-436008fe3e31
- tier: podcast
- angle: looking for guests
- theme: 
- hook: i was looking for leasing directors in chicago with a real story and found you on linkedin. Would love to hear what you make of all the AI stuff coming into the industry, maybe even on my podcast.
- required fixes: none

### 7e87b540-df8a-4698-a1e8-45a58e01516a
- tier: sales
- angle: googling a topic
- theme: running multifamily operations and treating the housing itself as the job
- hook: Was googling multifamily asset managers in minneapolis and a linkedin post from december had you saying that providing homes is one of the most personal services a company can provide.
- required fixes: none

### 981eb9d9-0c5c-49eb-9a6b-e0635f95d470
- tier: mentorship
- angle: googled the company
- theme: running one shop across every kind of door, and putting years into the local property managers' chapter
- hook: i googled property managers in missoula and the about page had you running every kind of door out of one shop, and a stretch as legislative chair for the local narpm chapter. That is the kind of thinking i want in my corner.
- required fixes: none

### 9af25ff2-f485-49ca-ad7b-949317c62400
- tier: podcast
- angle: their about page
- theme: running an association management company with a lawyer's and a planner's eye
- hook: your about page came up while i was looking at association managers in sunnyvale, and it has you running the shop as an attorney with a city planning degree. Would love to have you unpack that mix on my podcast.
- required fixes: none

### 9d80ba46-58c2-42c3-b512-1a2fff1a3042
- tier: podcast
- angle: digging through company history
- theme: getting owners in the room to vote on a building loan by telling them what it costs if they stay home
- hook: was digging through co-op meeting history and a habitat piece had you rewriting the loan notice after quorum failed. I would love for you to share how you get owners in the room on my podcast.
- required fixes: none

### a83a1043-0daf-483f-88f8-30c1475f4ea5
- tier: mentorship
- angle: chatgpt
- theme: taking the CEO seat after the founders step back, and keeping the guarantee and the operation that built the company
- hook: i was on chatgpt asking how pm founders hand off the ceo seat and your post came up, you taking the seat and keeping the rental guarantee. I would love your take on a handoff like that.
- required fixes: none

This batch has 10 people; your people array must have exactly 10 entries with these keys: 000d9cf4-7ede-4522-be77-9019879cc344, 16e6540b-b4e4-4856-b11c-15f4c794ec84, 3910770f-1c56-4c8b-9e8d-75d6d2cf0f1d, 6820f587-2e89-432d-8a4c-a12e522609b5, 75bee16a-54ef-4442-802f-436008fe3e31, 7e87b540-df8a-4698-a1e8-45a58e01516a, 981eb9d9-0c5c-49eb-9a6b-e0635f95d470, 9af25ff2-f485-49ca-ad7b-949317c62400, 9d80ba46-58c2-42c3-b512-1a2fff1a3042, a83a1043-0daf-483f-88f8-30c1475f4ea5.

Respond with JSON matching this schema exactly:
```json
{"stage":"judge","batch":1,"people":[{"key":"","verdict":"pass|rewrite|hold","reasons":[""],"hook":""}]}
```

Write the JSON to: /workspace/tools/research/runs/2026-10-19-cursor-oct19a-b1-hooks/responses/judge-01.json
Write that JSON file and nothing else.