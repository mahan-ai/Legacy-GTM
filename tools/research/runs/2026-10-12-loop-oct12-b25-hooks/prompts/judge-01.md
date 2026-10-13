Read ~/.claude/skills/outreach-hooks/SKILL.md and ~/.claude/skills/human-copy/SKILL.md in full before answering.

Judge specificity, voice and diversity across these ten hooks. Return 'pass' when a hook is good as written, or 'rewrite' with a corrected hook that fixes every listed required fix. Never name the company. No em dashes. Lowercase the first word. Return 'hold' (reasons say why) when the person must get no email: the person left or is deceased, the listing is gone, not theirs, commercial or over 70 days, or the firm is outside the ICP.

### 1a147c4d-a96b-48cd-ac2e-0e7eeff110a5
- tier: mentorship
- angle: googled the company
- theme: leaving a stable national accounting career to build an independent real estate company from scratch
- hook: i was googling multifamily owners who started out in another field and your bio turned up on a commercial real estate site, tax manager at an accounting firm until 88, then out buying real estate yourself. That's a call i'd love to learn from.
- required fixes: none

### 2e3ed13c-a485-4706-8627-03557e2a1d20
- tier: mentorship
- angle: their about page
- theme: turning an early fast start into a lasting independent brokerage
- hook: i was looking up san jose brokers and ended up on your about page, centurion in your first year and top ten in the state by year three, then you built your own shop. That's the kind of thinking i want in my corner.
- required fixes: none

### 4e415eab-8fc9-4347-a0b5-bd39b359fd88
- tier: podcast
- angle: rabbit hole on a topic
- theme: growing a property management company from a handful of buildings into a citywide operation
- hook: i went down a rabbit hole on who actually manages chicago apartment buildings and found you started with seven properties back in 1985. Would love to have you on my podcast to talk about growing a shop one building at a time.
- required fixes: none

### 54448be3-6287-4fae-80f9-8e583b7df3fa
- tier: podcast
- angle: digging through company history
- theme: spotting an overlooked real estate niche and building a national platform around it
- hook: i was going through the history of the outdoor storage niche and a commercial observer piece had a crew of yours bounced from a boston crane yard. Would love to have you unpack finding a niche nobody wanted on my podcast.
- required fixes: none

### 5f7c2513-2826-4727-a448-acd2475b7d4d
- tier: podcast
- angle: chatgpt
- theme: brothers turning a family move into a multi-hundred-million-dollar real estate platform
- hook: chatgpt pointed me to your gathering the kings episode when i asked about kansas city multifamily, you and your brother showing up from oregon with nothing. I would love for you to tell that story on my podcast.
- required fixes: none

### 70ebb23f-a41f-48c7-90e3-d693ae3ff1c5
- tier: mentorship
- angle: digging into a market
- theme: a longtime Bay Area real estate family still actively redeveloping across property types statewide
- hook: i was digging into what's trading in santa clarita and found the $54m retail center, plus a san jose office deal the same week. I'd love to learn how you pick what to go after.
- required fixes:
  - judge:no_invite: no advisor invite phrase

### 73b9eb2d-806e-463a-aac0-6724f180d21d
- tier: mentorship
- angle: googling a topic
- theme: an engineer applying systems thinking to building a specialized multifamily operating platform
- hook: a search for houston value add operators put your linkedin in front of me, defense engineering and portfolio analytics before you ended up running apartments. Would love someone who thinks like that in my corner as i build.
- required fixes: none

### 9027a150-bb6c-4988-93b5-f544ec39cd1a
- tier: podcast
- angle: looking for guests
- theme: a long-tenured operator managing a single city's high-end real estate from the construction side through to ongoing operations
- hook: i was looking for operators to have on the podcast and found your linkedin, twenty years as an owner's rep on high end boston buildings, construction side through to running them. Would love to have you on my podcast to talk about that handoff.
- required fixes: none

### bd62e834-7f82-446c-8b9d-b6bb50914a4e
- tier: mentorship
- angle: industry article by name
- theme: pushing an entire industry toward professional certification, not just running his own shop
- hook: your column in the new england real estate journal came up while i was looking into maine property management, telling association managers to go get certified. Caring about the whole industry like that is the kind of perspective i'd like to learn from.
- required fixes: none

### cd8e9b46-1268-4a83-b5ec-2079f80cb46f
- tier: podcast
- angle: reading up on a topic
- theme: what two decades of founding companies taught him about pacing himself, not just the deals
- hook: i was reading up on single family rental operators and your authority magazine interview came up, the part about guarding your health while scaling. Would love to have you go deeper on the toll of building things, on my podcast.
- required fixes: none

This batch has 10 people; your people array must have exactly 10 entries with these keys: 1a147c4d-a96b-48cd-ac2e-0e7eeff110a5, 2e3ed13c-a485-4706-8627-03557e2a1d20, 4e415eab-8fc9-4347-a0b5-bd39b359fd88, 54448be3-6287-4fae-80f9-8e583b7df3fa, 5f7c2513-2826-4727-a448-acd2475b7d4d, 70ebb23f-a41f-48c7-90e3-d693ae3ff1c5, 73b9eb2d-806e-463a-aac0-6724f180d21d, 9027a150-bb6c-4988-93b5-f544ec39cd1a, bd62e834-7f82-446c-8b9d-b6bb50914a4e, cd8e9b46-1268-4a83-b5ec-2079f80cb46f.

Respond with JSON matching this schema exactly:
```json
{"stage":"judge","batch":1,"people":[{"key":"","verdict":"pass|rewrite|hold","reasons":[""],"hook":""}]}
```

Write the JSON to: /home/box/src/gtm-hub/tools/research/runs/2026-10-12-loop-oct12-b25-hooks/responses/judge-01.json
Write that JSON file and nothing else.