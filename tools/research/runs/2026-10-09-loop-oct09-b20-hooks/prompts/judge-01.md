Read ~/.claude/skills/outreach-hooks/SKILL.md and ~/.claude/skills/human-copy/SKILL.md in full before answering.

Judge specificity, voice and diversity across these ten hooks. Return 'pass' when a hook is good as written, or 'rewrite' with a corrected hook that fixes every listed required fix. Never name the company. No em dashes. Lowercase the first word. Return 'hold' (reasons say why) when the person must get no email: the person left or is deceased, the listing is gone, not theirs, commercial or over 70 days, or the firm is outside the ICP.

Sales-tier people (tier: sales) are LinkedIn sales picks. Their hook is one personal line of 30 to 45 words, [provenance] + [the thing, one light phrase], and it ends on the thing: NO invite and NO ask, never a question, never a pitch, never a mention of AI, tours, the offer or the podcast. It sits alone between "{{first_name}}," and the fixed message, which carries the proof and the ask ("Carroll, the Atlanta apartment operator, booked 40% of its tours with an ai assistant that answered every call. ... Want me to send a short video of it booking a tour?"). With no real artifact (artifact kind none), use the no-artifact linkedin form, e.g. "i was looking for property management operators in <city> and found you on linkedin." (it may be shorter than 30 words), worded differently for each person. Sender voice comes from the pick's campaign id: '-mahan-' sends from Mahan's LinkedIn, so the hook speaks as Mahan and never tells Luka's own story; '-luka-' speaks as Luka. Same voice rules as every hook: first word lowercase, no em or en dashes, never name their company, never a discovery verb.

### 1c2190d7-0c5a-405d-bda5-7cc9537ac64b
- tier: mentorship
- angle: reading up on a topic
- theme: being early to an overlooked highway corridor that later became a major industrial market
- hook: i was reading up on how the lehigh valley became an industrial hub and an LVB profile had you betting on the route 78 corridor before it took off. Getting in that early is the kind of call i'd love to learn from.
- required fixes: none

### 2a7fcc02-b98f-4387-a70e-ba46b5ff0358
- tier: sales
- angle: linkedin feed
- theme: staying disciplined through a market cycle instead of chasing the hype in either direction
- hook: this post of yours about investors flooding into retail over multifamily popped up in my feed. That line about making your money on the buy is so true. Plenty of groups that bought apartments in 2021 are learning it the hard way.
- required fixes: none

### 2b57e0f7-b68c-47b9-8965-24f4043f3ecd
- tier: sales
- angle: searching linkedin for a topic
- theme: making the team's wins the thing worth bragging about, not his own
- hook: i was searching linkedin for multifamily ops people around columbus and your post with the quarterly award winners came up. Nice to see a whole group get the spotlight for performance and passion.
- required fixes: none

### 35d3295b-77d3-4a3b-817f-c03c3cf07b5f
- tier: podcast
- angle: chatgpt
- theme: 
- hook: found you on linkedin while looking for multifamily operators around atlanta. Would be great to hear how all the AI stuff coming into the industry looks from the finance seat, maybe even on my podcast.
- required fixes: none

### 419ac376-9aa9-4b92-a479-91acc67c3e5a
- tier: podcast
- angle: googling a topic
- theme: two decades at one company, the kind of institutional knowledge that doesn't show up on an org chart
- hook: i was googling affordable housing operators in tulsa and a post about your 19 years with the firm came up. That's rare. Would love to have you on my podcast to talk about what staying with one place that long teaches you.
- required fixes: none

### 503e0210-23e1-4c07-bc9d-e14f0c666d4e
- tier: sales
- angle: googled the company
- theme: the one person tying operations, tech and risk together so growth doesn't outrun the systems underneath it
- hook: ended up on your bio while looking into portland commercial real estate. Going from the accounting side to running risk and IT on top of corporate operations is a lot of hats for one seat.
- required fixes: none

### 8fcd059d-2fe5-47da-894e-3ff504ec14b1
- tier: podcast
- angle: rabbit hole on a topic
- theme: built his own firm first, then brought that founder's eye to lead a bigger platform's growth
- hook: went down a rabbit hole on seattle real estate and the news of your CIO move came up, after years running a firm you co-founded. Want to talk about going from founder to a bigger platform on my podcast?
- required fixes: none

### d149e756-1290-44b3-8a4e-edcabe81f877
- tier: podcast
- angle: looking for guests
- theme: quietly running dozens of affordable housing properties for over a decade, the kind of scale that doesn't show from outside
- hook: was looking for podcast guests who run affordable housing day to day, and your linkedin came up, 88 LIHTC properties under your watch. I would love for you to come on my podcast and talk about keeping that many communities running.
- required fixes: none

### d8c20d91-328f-466d-909b-709a2c8ad5bd
- tier: podcast
- angle: looking for guests
- theme: all in on solving a housing shortage by just building more of it
- hook: your dallas business journal interview came up when i was looking for people actually building affordable housing in texas. Build, build, build is about as clear as it gets. Would you talk about tackling the shortage that way on my podcast?
- required fixes: none

### dfc21323-c164-40fc-a15f-fa58359949b6
- tier: mentorship
- angle: chatgpt
- theme: 
- hook: i've been trying to find property management owners in lafayette to learn from, and found you on linkedin.
- required fixes: none

This batch has 10 people; your people array must have exactly 10 entries with these keys: 1c2190d7-0c5a-405d-bda5-7cc9537ac64b, 2a7fcc02-b98f-4387-a70e-ba46b5ff0358, 2b57e0f7-b68c-47b9-8965-24f4043f3ecd, 35d3295b-77d3-4a3b-817f-c03c3cf07b5f, 419ac376-9aa9-4b92-a479-91acc67c3e5a, 503e0210-23e1-4c07-bc9d-e14f0c666d4e, 8fcd059d-2fe5-47da-894e-3ff504ec14b1, d149e756-1290-44b3-8a4e-edcabe81f877, d8c20d91-328f-466d-909b-709a2c8ad5bd, dfc21323-c164-40fc-a15f-fa58359949b6.

Respond with JSON matching this schema exactly:
```json
{"stage":"judge","batch":1,"people":[{"key":"","verdict":"pass|rewrite|hold","reasons":[""],"hook":""}]}
```

Write the JSON to: /Users/lukaeric/.superset/projects/gtm-hub/tools/research/runs/2026-10-09-loop-oct09-b20-hooks/responses/judge-01.json
Write that JSON file and nothing else.