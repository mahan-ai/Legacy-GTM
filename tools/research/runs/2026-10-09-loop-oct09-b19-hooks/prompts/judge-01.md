Read ~/.claude/skills/outreach-hooks/SKILL.md and ~/.claude/skills/human-copy/SKILL.md in full before answering.

Judge specificity, voice and diversity across these ten hooks. Return 'pass' when a hook is good as written, or 'rewrite' with a corrected hook that fixes every listed required fix. Never name the company. No em dashes. Lowercase the first word. Return 'hold' (reasons say why) when the person must get no email: the person left or is deceased, the listing is gone, not theirs, commercial or over 70 days, or the firm is outside the ICP.

Sales-tier people (tier: sales) are LinkedIn sales picks. Their hook is one personal line of 30 to 45 words, [provenance] + [the thing, one light phrase], and it ends on the thing: NO invite and NO ask, never a question, never a pitch, never a mention of AI, tours, the offer or the podcast. It sits alone between "{{first_name}}," and the fixed message, which carries the proof and the ask ("Carroll, the Atlanta apartment operator, booked 40% of its tours with an ai assistant that answered every call. ... Want me to send a short video of it booking a tour?"). With no real artifact (artifact kind none), use the no-artifact linkedin form, e.g. "i was looking for property management operators in <city> and found you on linkedin." (it may be shorter than 30 words), worded differently for each person. Sender voice comes from the pick's campaign id: '-mahan-' sends from Mahan's LinkedIn, so the hook speaks as Mahan and never tells Luka's own story; '-luka-' speaks as Luka. Same voice rules as every hook: first word lowercase, no em or en dashes, never name their company, never a discovery verb.

### 0b6d14fc-30aa-4423-b744-41ea77fc880d
- tier: sales
- angle: googling a topic
- theme: Growth doesn't stop at a title or a degree — the best operators keep treating the job itself as the classroom.
- hook: googling chicago apartment operators brought up your post on the job teaching you what school never did. Still treating it like a classroom after thirty plus years in the business is rare.
- required fixes: none

### 15a4b83d-af31-4f89-b687-8dadd40be763
- tier: sales
- angle: listened to a podcast
- theme: A disciplined habit picked up as a teenager (reading, studying the business) compounded into founding and scaling an entire company from scratch.
- hook: was listening to your perpetual growth episode, the part where your dad's business magazines got you hooked as a teen and you bought your first apartment building at 19. Wild how early that started.
- required fixes: none

### 29512368-4240-4270-87fb-a6400242e064
- tier: sales
- angle: googled the company
- theme: Stepping into the top seat at a company after over a decade building credibility at a close industry peer.
- hook: a puget sound business journal piece came up while i was reading about seattle multifamily, you taking the president seat after 15 years at touchstone. Takes guts to move after that long in one place.
- required fixes: none

### 3347eb8a-6618-4084-90e9-9cb0f451e31f
- tier: podcast
- angle: chatgpt
- theme: 
- hook: found you on linkedin while looking for property management leaders around dallas. Would enjoy hearing how you see all the AI stuff showing up in the business, maybe even on my podcast.
- required fixes: none

### 57b3044a-37a2-48b8-82ae-c06c53b762f5
- tier: mentorship
- angle: looking for guests
- theme: Decades of steady, hands-on leadership in one niche eventually earns you the mantle to represent the whole industry.
- hook: i went looking for greenville operators to learn from and your spotlight interview came up, decades running one firm and then chairing the national apartment association. That's the kind of person i'd want in my corner.
- required fixes: none

### 609f78d8-39e9-4b88-a6d8-5027f686f17b
- tier: mentorship
- angle: reading up on a topic
- theme: The person running the whole operation today once mopped the floors of the same buildings — credibility built from the ground up, literally.
- hook: ended up on a rejournals piece while reading up on how chicago apartment management has changed, and it mentioned you started out doing custodial work at the firm in high school. Going from that to running operations is a path i'd love to learn from.
- required fixes: none

### 636d2c14-d514-46fe-af19-d1407e5ae37c
- tier: podcast
- angle: linkedin feed
- theme: Leadership measured less by title and more by how many people you helped find a place on the team.
- hook: your post about how proud you are of your HR team showed up in my linkedin feed. Would love to have you on my podcast to talk about building the team behind the buildings.
- required fixes: none

### 796d5657-11be-410d-a868-c7f5876e4dda
- tier: sales
- angle: searching linkedin for a topic
- theme: A career spent entirely in one mission (affordable housing) eventually brings you back to where it clicks completely.
- hook: i was searching linkedin for people in affordable housing and your post about the new role came up, 27 years in and calling it full circle. Nice to see a move land like that.
- required fixes: none

### 7ca64127-29c1-406a-a851-52719e7350d0
- tier: sales
- angle: watched a video
- theme: The person who knows a local market cold is also the one willing to hand that knowledge over for free, on a podcast, to anyone who'll listen.
- hook: had your curious wire episode on while i was digging into the seattle market. Pretty generous of you to share that much of an inside read, plus how you lead a team.
- required fixes: none

### 917592e3-153b-45e8-b4df-b80751d10f2c
- tier: podcast
- angle: reading up on a topic
- theme: A business built around family isn't just a tagline when the company's very name is literally spelled out from your kids' initials.
- hook: was reading up on family run property firms in chicago and the story of you naming the company with your three daughters' initials came up. If you're open to it i'd love to talk about building a business around family on my podcast.
- required fixes: none

This batch has 10 people; your people array must have exactly 10 entries with these keys: 0b6d14fc-30aa-4423-b744-41ea77fc880d, 15a4b83d-af31-4f89-b687-8dadd40be763, 29512368-4240-4270-87fb-a6400242e064, 3347eb8a-6618-4084-90e9-9cb0f451e31f, 57b3044a-37a2-48b8-82ae-c06c53b762f5, 609f78d8-39e9-4b88-a6d8-5027f686f17b, 636d2c14-d514-46fe-af19-d1407e5ae37c, 796d5657-11be-410d-a868-c7f5876e4dda, 7ca64127-29c1-406a-a851-52719e7350d0, 917592e3-153b-45e8-b4df-b80751d10f2c.

Respond with JSON matching this schema exactly:
```json
{"stage":"judge","batch":1,"people":[{"key":"","verdict":"pass|rewrite|hold","reasons":[""],"hook":""}]}
```

Write the JSON to: /Users/lukaeric/.superset/projects/gtm-hub/tools/research/runs/2026-10-09-loop-oct09-b19-hooks/responses/judge-01.json
Write that JSON file and nothing else.