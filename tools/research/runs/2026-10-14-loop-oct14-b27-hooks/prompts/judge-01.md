Read ~/.claude/skills/outreach-hooks/SKILL.md and ~/.claude/skills/human-copy/SKILL.md in full before answering.

Judge specificity, voice and diversity across these ten hooks. Return 'pass' when a hook is good as written, or 'rewrite' with a corrected hook that fixes every listed required fix. Never name the company. No em dashes. Lowercase the first word. Return 'hold' (reasons say why) when the person must get no email: the person left or is deceased, the listing is gone, not theirs, commercial or over 70 days, or the firm is outside the ICP.

Sales-tier people (tier: sales) are LinkedIn sales picks. Their hook is one personal line of 30 to 45 words, [provenance] + [the thing, one light phrase], and it ends on the thing: NO invite and NO ask, never a question, never a pitch, never a mention of AI, tours, the offer or the podcast. It sits alone between "{{first_name}}," and the fixed message, which carries the proof and the ask ("Carroll, the Atlanta apartment operator, booked 40% of its tours with an ai assistant that answered every call. ... Want me to send a short video of it booking a tour?"). With no real artifact (artifact kind none), use the no-artifact linkedin form, e.g. "i was looking for property management operators in <city> and found you on linkedin." (it may be shorter than 30 words), worded differently for each person. Sender voice comes from the pick's campaign id: '-mahan-' sends from Mahan's LinkedIn, so the hook speaks as Mahan and never tells Luka's own story; '-luka-' speaks as Luka. Same voice rules as every hook: first word lowercase, no em or en dashes, never name their company, never a discovery verb.

### 16f70bcd-2639-4842-9586-463df35b5c04
- tier: podcast
- angle: looking for guests
- theme: 
- hook: i was looking for people who run field operations around new haven and found you on linkedin. Curious what you make of all the AI stuff coming into property management, maybe even on my podcast.
- required fixes: none

### 33d04ade-4ec3-4c76-8f4f-719aefc18df9
- tier: podcast
- angle: googling a topic
- theme: Starting your career in the worst possible market and turning operational care into the thing that actually builds a lasting business.
- hook: i was googling multifamily management in san diego and your post about starting out as an intern in 2008 came up. Would love to have you on my podcast to talk about what a downturn teaches you about running buildings.
- required fixes: none

### 465abf9c-26e0-4ca3-a4a5-016837aed83f
- tier: podcast
- angle: searching linkedin for a topic
- theme: 
- hook: searching linkedin for real estate founders in los angeles, your profile was near the top. Would enjoy digging into where AI fits into all of it with you on my podcast.
- required fixes: none

### 497dd1ff-c9f9-47e9-b48f-cfd7a6ad842d
- tier: mentorship
- angle: googled the company
- theme: Growing up third-generation in the family real estate business and turning that into a multi-billion-dollar multifamily and affordable-housing portfolio spanning market-rate and Section 8.
- hook: ended up reading about you while googling multifamily owners who do both market rate and section 8, third generation in the business too. Someone with that range is exactly who i'd want in my corner.
- required fixes: none

### 5de5b619-c4a2-4b46-bb1c-a7cffac3cb9a
- tier: sales
- angle: their about page
- theme: Joining a property management arm on day one and building it into a Class-A multifamily operation across an entire state.
- hook: your bio came up while i was looking into new jersey apartment operators. Pretty cool that you were there from day one in 2017 and now lead the team running class A communities all over the state.
- required fixes: none

### 6c782c19-ba4e-4d36-90d8-accfbdd48399
- tier: podcast
- angle: reading up on a topic
- theme: Betting on an overlooked block in a city you know well by buying up multifamily buildings there.
- hook: was reading up on boston apartment sales and the westland avenue deal had your name on it, two buildings in one go. Want to talk about how you decide what's worth buying, on my podcast?
- required fixes: none

### 6ea38aa4-f6f4-4cca-88e4-3b472c9a1231
- tier: mentorship
- angle: rabbit hole on a topic
- theme: Following the work across the country, state by state, before finally building your own management company around it.
- hook: went down a rabbit hole on northwest indiana apartment managers and landed on your story, industrial leasing in phoenix all the way to starting your own shop. Betting on yourself like that is the kind of call i'd love to learn from.
- required fixes: none

### 8c6427c8-dd1c-4e5a-8f8f-191ef6f4fe7c
- tier: sales
- angle: listened to a podcast
- theme: Betting everything young on a family business and growing it into one of the state's biggest players through a few gutsy pivots.
- hook: just listened to your episode with jon schultz, betting it all at 24 and then a surprise data center deal shaping the whole company. Ballsy way to build something that big.
- required fixes: none

### 91a89d3a-1b6c-45a6-94f0-0cfa47166963
- tier: podcast
- angle: looking for guests
- theme: 
- hook: linkedin pointed me to you while i was lining up leasing and marketing people around pasadena for my podcast. I'd love to hear where you think all this AI stuff fits into leasing, on the show if you're open to it.
- required fixes: none

### 9e09a622-c0d1-4d07-b103-3779ef263cd1
- tier: podcast
- angle: chatgpt
- theme: Turning a childhood apprenticeship in the family house-flipping business into leading a team of women in a male-dominated industry.
- hook: i was on chatgpt asking about charleston property managers and it brought up your REI club episode, learning the ropes on your parents' flips. I would love for you to share what growing up in this business taught you, on my podcast.
- required fixes: none

This batch has 10 people; your people array must have exactly 10 entries with these keys: 16f70bcd-2639-4842-9586-463df35b5c04, 33d04ade-4ec3-4c76-8f4f-719aefc18df9, 465abf9c-26e0-4ca3-a4a5-016837aed83f, 497dd1ff-c9f9-47e9-b48f-cfd7a6ad842d, 5de5b619-c4a2-4b46-bb1c-a7cffac3cb9a, 6c782c19-ba4e-4d36-90d8-accfbdd48399, 6ea38aa4-f6f4-4cca-88e4-3b472c9a1231, 8c6427c8-dd1c-4e5a-8f8f-191ef6f4fe7c, 91a89d3a-1b6c-45a6-94f0-0cfa47166963, 9e09a622-c0d1-4d07-b103-3779ef263cd1.

Respond with JSON matching this schema exactly:
```json
{"stage":"judge","batch":1,"people":[{"key":"","verdict":"pass|rewrite|hold","reasons":[""],"hook":""}]}
```

Write the JSON to: /Users/lukaeric/.superset/projects/gtm-hub/tools/research/runs/2026-10-14-loop-oct14-b27-hooks/responses/judge-01.json
Write that JSON file and nothing else.