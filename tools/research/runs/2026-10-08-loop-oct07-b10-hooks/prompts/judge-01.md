Read ~/.claude/skills/outreach-hooks/SKILL.md and ~/.claude/skills/human-copy/SKILL.md in full before answering.

Judge specificity, voice and diversity across these ten hooks. Return 'pass' when a hook is good as written, or 'rewrite' with a corrected hook that fixes every listed required fix. Never name the company. No em dashes. Lowercase the first word.

### 2b00d99b-e4a2-4bef-9c5f-ddd42fb6c297
- tier: podcast
- angle: chatgpt
- theme: the hometown broker whose decades of local expertise get picked up by local and national media
- hook: i was on chatgpt asking about orlando brokers who grew up there, and your name came up along with the house hunters feature. I'd love to have you on my podcast to talk about selling homes in your hometown for thirty years.
- required fixes: none

### 2c6c3f7c-d69f-4668-aca2-1ebebcf4502d
- tier: mentorship
- angle: googling a topic
- theme: the owner-operator who's run the same shop, hands-on, for over two decades
- hook: a google search for apartment owners in the twin cities pulled up your linkedin, managing buildings from st paul out to st cloud since 2003. Running the same shop hands on that long is experience i'd love to learn from.
- required fixes:
  - judge:company_named: apartment

### 31a068bf-b451-44e6-b5b5-d5ff0ed194d2
- tier: podcast
- angle: looking for guests
- theme: a long-tenured exec who still carries the founder's original values forward
- hook: i was looking for guests who've spent decades at one company, and a linkedin post came up about the values you found in the founder back when you interviewed. I would love for you to talk about carrying a culture forward on my podcast.
- required fixes: none

### 93b8d672-7d33-47ec-bb67-0580c4e895c3
- tier: podcast
- angle: linkedin feed
- theme: an ops leader from big logistics who builds process discipline into a small-business property management shop
- hook: your linkedin popped up while i was looking at property managers around metrowest. Amazon robotics to owning a PM shop is quite a jump. I'd love to hear how you run a small business with that kind of ops background, on my podcast.
- required fixes: none

### 9b231605-3477-47df-baca-35df0d4d0c0b
- tier: mentorship
- angle: googled the company
- theme: someone who learned the business in the family firm, then spent three decades building her own
- hook: found your showcase bio while searching for real estate owners around ocala, learning the trade at your family's firm in bartow. Stepping out to build your own in 1992 is the kind of call i'd want advice on.
- required fixes:
  - judge:no_invite: no advisor invite phrase

### fd6f033f-7ec8-4a9a-a3d0-98a1d05a4d9e
- tier: mentorship
- angle: searching linkedin for a topic
- theme: a family-run shop built around personal values, not just transactions
- hook: searching linkedin for property management owners in san diego led me to your profile and its line about running your firm on the midwest values you grew up with. That's the kind of owner i'd want in my corner.
- required fixes: none

This batch has 6 people; your people array must have exactly 6 entries with these keys: 2b00d99b-e4a2-4bef-9c5f-ddd42fb6c297, 2c6c3f7c-d69f-4668-aca2-1ebebcf4502d, 31a068bf-b451-44e6-b5b5-d5ff0ed194d2, 93b8d672-7d33-47ec-bb67-0580c4e895c3, 9b231605-3477-47df-baca-35df0d4d0c0b, fd6f033f-7ec8-4a9a-a3d0-98a1d05a4d9e.

Respond with JSON matching this schema exactly:
```json
{"stage":"judge","batch":1,"people":[{"key":"","verdict":"pass|rewrite","reasons":[""],"hook":""}]}
```

Write the JSON to: /private/tmp/claude-501/-Users-lukaeric--superset-projects-gtm-hub/1ef31844-8bd2-4da2-a0f2-35a208c3bf01/scratchpad/wt-b2/tools/research/runs/2026-10-08-loop-oct07-b10-hooks/responses/judge-01.json
Write that JSON file and nothing else.