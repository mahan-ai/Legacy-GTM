Read ~/.claude/skills/outreach-hooks/SKILL.md and ~/.claude/skills/human-copy/SKILL.md in full before answering.

Judge specificity, voice and diversity across these ten hooks. Return 'pass' when a hook is good as written, or 'rewrite' with a corrected hook that fixes every listed required fix. Never name the company. No em dashes. Lowercase the first word.

### 01fe1c38-3b62-4ce3-8a28-bdd285ab1657
- tier: podcast
- angle: googled the company
- theme: working every rung of the business, from part time in college to owner, before taking over
- hook: i was googling affordable housing property managers in maryland and found your bio, part time in college straight through to owner. Climbing every rung before taking over the top job, would you tell that story on my podcast?
- required fixes: none

### 038430df-6138-4265-af43-0c3fcf27135b
- tier: mentorship
- angle: looking for guests
- theme: four decades building a family real estate company that reshaped a small town
- hook: found your linkedin about section while looking for pm owners with real stories for a podcast, four decades building homes across three states and reshaping a small town. That staying power is rare, would you be open to advising on what i'm building?
- required fixes: none

### 0aaa1f46-4dd4-4708-9db9-00447f34966f
- tier: podcast
- angle: their about page
- theme: crossing over from financing real estate to actually running it, then scaling it into the billions
- hook: your bio page says you spent eighteen years in commercial banking before crossing over to run real estate yourself, now overseeing well over a hundred properties. That jump from financing buildings to actually running them is rare, would you tell that story on my podcast?
- required fixes: none

### 2d7db72d-9526-4929-b4bd-dad25b9ce63d
- tier: mentorship
- angle: linkedin feed
- theme: working every job in property management himself before running asset strategy for the company
- hook: your profile popped up in my feed while i was looking through property management leadership on linkedin, every job worked on the way up before running asset strategy. Would you be open to advising on what i'm building?
- required fixes:
  - judge:no_invite: no "podcast" mention

### 31d81af8-4158-4eb3-b1f4-5ef551f748a0
- tier: podcast
- angle: rabbit hole on a topic
- theme: earning a partnership at a legacy real estate firm after building up its corporate services practice
- hook: went down a rabbit hole googling little rock real estate news and found a writeup naming you partner at a firm building there since 1982. Earning ownership at a place with that history is a big deal, would you tell that story on my podcast?
- required fixes: none

### 4a373773-b5f8-4be9-8230-48ee1761b2cc
- tier: mentorship
- angle: searching linkedin for a topic
- theme: 
- hook: was searching linkedin for property managers in the san fernando valley when your profile came up, thirty plus years running the same shop out there. Not many stick around that long, would you be open to advising on what i'm building?
- required fixes:
  - judge:no_invite: no "podcast" mention

### 53793d95-2efb-48b6-b812-002efd0bdb4c
- tier: podcast
- angle: googling a topic
- theme: a real estate CEO putting in real hours helping people rebuild stability, not just running the business
- hook: a post about your stepup ministry volunteer award turned up while i was googling raleigh real estate leaders in local nonprofits, years of work helping people rebuild stability. That's rare for a ceo, would you talk about that on my podcast?
- required fixes: none

### 566f1e55-e09a-4516-af0b-1630a1099f8a
- tier: podcast
- angle: reading up on a topic
- theme: taking the long way around the world before coming home to run the family business
- hook: i was reading up on twin cities real estate ceos and a profile had you spending your twenties overseas before coming home to learn the family business from scratch. Taking the long way home before running it, would you tell it on my podcast?
- required fixes: none

### 5ac386eb-a08c-4ee0-9f2a-2c0d8e3911c9
- tier: podcast
- angle: googled the company
- theme: building thousands of homes for families and individuals coming out of homelessness
- hook: i was googling florida affordable housing leaders and her bio on the florida housing coalition site came up. the community she's helped build has housed over ten thousand people coming out of homelessness. would you share how that got built on my podcast?
- required fixes:
  - judge:company_named: housing

### 5df5eb0d-3af2-48e1-bf79-95d170c4c384
- tier: podcast
- angle: looking for guests
- theme: why battle-tested operators, not capital, are positioned to lead retail's next chapter
- hook: was looking for retail operators with real stories for the podcast when i found him live from icsc vegas on cbre's weekly take, arguing battle tested operators are what leads retail's next chapter. want to unpack that on my podcast?
- required fixes: none

This batch has 10 people; your people array must have exactly 10 entries with these keys: 01fe1c38-3b62-4ce3-8a28-bdd285ab1657, 038430df-6138-4265-af43-0c3fcf27135b, 0aaa1f46-4dd4-4708-9db9-00447f34966f, 2d7db72d-9526-4929-b4bd-dad25b9ce63d, 31d81af8-4158-4eb3-b1f4-5ef551f748a0, 4a373773-b5f8-4be9-8230-48ee1761b2cc, 53793d95-2efb-48b6-b812-002efd0bdb4c, 566f1e55-e09a-4516-af0b-1630a1099f8a, 5ac386eb-a08c-4ee0-9f2a-2c0d8e3911c9, 5df5eb0d-3af2-48e1-bf79-95d170c4c384.

Respond with JSON matching this schema exactly:
```json
{"stage":"judge","batch":1,"people":[{"key":"","verdict":"pass|rewrite","reasons":[""],"hook":""}]}
```

Write the JSON to: /Users/lukaeric/.superset/projects/gtm-hub/tools/research/runs/2026-09-15-cohort-b1/responses/judge-01.json
Write that JSON file and nothing else.