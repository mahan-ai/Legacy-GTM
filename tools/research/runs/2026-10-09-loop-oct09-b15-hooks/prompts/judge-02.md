Read ~/.claude/skills/outreach-hooks/SKILL.md and ~/.claude/skills/human-copy/SKILL.md in full before answering.

Judge specificity, voice and diversity across these ten hooks. Return 'pass' when a hook is good as written, or 'rewrite' with a corrected hook that fixes every listed required fix. Never name the company. No em dashes. Lowercase the first word. Return 'hold' (reasons say why) when the person must get no email: the person left or is deceased, the listing is gone, not theirs, commercial or over 70 days, or the firm is outside the ICP.

Sales-tier people (tier: sales) are LinkedIn sales picks. Their hook is one personal line of 30 to 45 words, [provenance] + [the thing, one light phrase], and it ends on the thing: NO invite and NO ask, never a question, never a pitch, never a mention of AI, tours, the offer or the podcast. It sits alone between "{{first_name}}," and the fixed message, which carries the proof and the ask ("Carroll, the Atlanta apartment operator, booked 40% of its tours with an ai assistant that answered every call. ... Want me to send a short video of it booking a tour?"). With no real artifact (artifact kind none), use the no-artifact linkedin form, e.g. "i was looking for property management operators in <city> and found you on linkedin." (it may be shorter than 30 words), worded differently for each person. Sender voice comes from the pick's campaign id: '-mahan-' sends from Mahan's LinkedIn, so the hook speaks as Mahan and never tells Luka's own story; '-luka-' speaks as Luka. Same voice rules as every hook: first word lowercase, no em or en dashes, never name their company, never a discovery verb.

### c6417768-dd57-452c-99c1-97994ef668f2
- tier: podcast
- angle: reading up on a topic
- theme: earning a multi-state leadership role after two decades building up through property management
- hook: found an old multifamily press piece on you while reading up on charlotte apartment operators, the portfolio that ran from the carolinas to missouri. Want to go deeper on running communities that far apart on my podcast?
- required fixes: none

### dd4eeecd-f524-4190-982e-e29d7df729e5
- tier: podcast
- angle: looking for guests
- theme: a close-knit team with deep tenure in affordable housing management
- hook: i was hunting for affordable housing operators in north carolina and found you on linkedin. I'd love to get your take on all the AI stuff showing up in the industry, maybe on my podcast.
- required fixes: none

### e225121f-c4e3-4306-a626-fedc8884bee3
- tier: sales
- angle: googling a topic
- theme: 
- hook: linkedin brought me to you while i was mapping out who runs operations for the apartment owners around philly.
- required fixes: none

### e693857f-944d-4f71-998f-5946282f9dea
- tier: sales
- angle: googled the company
- theme: a family business leadership handoff forced by a health crisis
- hook: i was googling property management folks in wichita and your personal site came up, starting in the family business at 12, maintenance first, and ending up the one running the place.
- required fixes: none

### eddf9978-eb70-4aad-b983-9bc53a3160ac
- tier: sales
- angle: linkedin feed
- theme: climbing from entry-level leasing to a VP role over a 25+ year career
- hook: a linkedin post about your career turned up while i was looking at who runs apartments in wichita. Going from floating leasing consultant in 1998 all the way to VP is quite the climb.
- required fixes: none

This batch has 5 people; your people array must have exactly 5 entries with these keys: c6417768-dd57-452c-99c1-97994ef668f2, dd4eeecd-f524-4190-982e-e29d7df729e5, e225121f-c4e3-4306-a626-fedc8884bee3, e693857f-944d-4f71-998f-5946282f9dea, eddf9978-eb70-4aad-b983-9bc53a3160ac.

Respond with JSON matching this schema exactly:
```json
{"stage":"judge","batch":2,"people":[{"key":"","verdict":"pass|rewrite|hold","reasons":[""],"hook":""}]}
```

Write the JSON to: /Users/lukaeric/.superset/projects/gtm-hub/tools/research/runs/2026-10-09-loop-oct09-b15-hooks/responses/judge-02.json
Write that JSON file and nothing else.