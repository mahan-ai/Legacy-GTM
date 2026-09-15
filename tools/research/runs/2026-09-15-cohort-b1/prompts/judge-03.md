Read ~/.claude/skills/outreach-hooks/SKILL.md and ~/.claude/skills/human-copy/SKILL.md in full before answering.

Judge specificity, voice and diversity across these ten hooks. Return 'pass' when a hook is good as written, or 'rewrite' with a corrected hook that fixes every listed required fix. Never name the company. No em dashes. Lowercase the first word.

### acafd43a-b543-4d65-a18e-bccfbb004278
- tier: mentorship
- angle: googling a topic
- theme: a longtime industry exec being recognized by his alma mater
- hook: was reading up on real estate execs tied to Duke University and found the note about your Charles A. Dukes Award. Would love to grab time sometime to hear about the career that got you there.
- required fixes:
  - judge:no_invite: no "podcast" mention

### adc5e7fc-d160-4623-9984-d0d1f409f87a
- tier: podcast
- angle: reading up on a topic
- theme: seeing a shot at new life in a building everyone else had written off
- hook: found your uptown conversion story while reading up on Chicago apartment deals in the real deal, turning an old SRO everyone had written off into new apartments. Would you tell that story on my podcast?
- required fixes: none

### b618c30b-a0ee-4c0f-9a8a-4c79d6856bd9
- tier: podcast
- angle: looking for guests
- theme: building a firm on one relationship of trust instead of chasing scale
- hook: i was looking for podcast guests with real stories and found your post about landing your first client by promising to treat every property like it mattered most. Would love to have you unpack building a firm on trust, on my podcast.
- required fixes: none

### c2743e90-1e63-4db3-b779-59508a3ac45a
- tier: podcast
- angle: linkedin feed
- theme: growing into leadership by staying and building at one company
- hook: your linkedin popped up while i was looking for finance leaders at Denver property management firms, eleven years climbing from staff accountant to VP at the same company. Would love to hear that story on my podcast.
- required fixes: none

### c4fac85e-a801-47c0-8fb6-87e1c05dbe32
- tier: mentorship
- angle: searching linkedin for a topic
- theme: an operator teaching himself to code so he can build his own valuation tools instead of waiting on off the shelf software
- hook: ended up on your linkedin post about teaching yourself python over 100 days while searching for real estate operators who build their own tools. Would love to pick your brain on going from spreadsheets to writing your own valuation models.
- required fixes:
  - judge:no_invite: no "podcast" mention

This batch has 5 people; your people array must have exactly 5 entries with these keys: acafd43a-b543-4d65-a18e-bccfbb004278, adc5e7fc-d160-4623-9984-d0d1f409f87a, b618c30b-a0ee-4c0f-9a8a-4c79d6856bd9, c2743e90-1e63-4db3-b779-59508a3ac45a, c4fac85e-a801-47c0-8fb6-87e1c05dbe32.

Respond with JSON matching this schema exactly:
```json
{"stage":"judge","batch":3,"people":[{"key":"","verdict":"pass|rewrite","reasons":[""],"hook":""}]}
```

Write the JSON to: /Users/lukaeric/.superset/projects/gtm-hub/tools/research/runs/2026-09-15-cohort-b1/responses/judge-03.json
Write that JSON file and nothing else.