Read ~/.claude/skills/outreach-hooks/SKILL.md and ~/.claude/skills/human-copy/SKILL.md in full before answering.

Judge specificity, voice and diversity across these ten hooks. Return 'pass' when a hook is good as written, or 'rewrite' with a corrected hook that fixes every listed required fix. Never name the company. No em dashes. Lowercase the first word.

### 008cce61-ce43-470e-a4a8-b7a1c74a1d20
- tier: mentorship
- angle: looking for guests
- theme: building an institution from a 40-unit start into a city's main answer to homelessness, then stepping aside after three decades
- hook: i was looking for people with interesting housing stories and a houston chronicle piece came up on you stepping aside after three decades building the city's main answer to homelessness. would love to pick your brain, you open to a quick call?
- required fixes:
  - judge:company_named: housing

### 49125787-c644-45a8-a17e-d68ad2448726
- tier: podcast
- angle: googling a topic
- theme: taking over the family business after a parent's death and growing it into thousands of affordable homes
- hook: i was googling old interviews with manufactured housing owners and found one with you about taking over the business after your dad passed and building it into thousands of affordable homes since. would you tell that story on my podcast?
- required fixes: none

### 58722c68-e803-462d-b5bb-ef83c2b1d554
- tier: mentorship
- angle: googled the company
- theme: a husband and wife building a property management company together from a shared real estate background
- hook: your company blog came up when i was googling how husband and wife teams get into property management, how you and linda started it in 1997 out of baltimore real estate. would love to get your take on building that together, got a quick call?
- required fixes: none

### a21358cf-9a0a-4bde-90fc-d28dd912048e
- tier: podcast
- angle: reading up on a topic
- theme: leaving a decade in city government to scale affordable housing from the nonprofit side
- hook: i was reading up on city housing officials who left government to go nonprofit, and a denver westword piece on you leaving your decade long run as chief housing officer came up. would you talk about that move on my podcast?
- required fixes: none

### c7e0f008-258e-4e96-9e9a-229d39db9e4c
- tier: mentorship
- angle: chatgpt
- theme: staying at the helm of the same company since the very start, decades of running one shop
- hook: i was on chatgpt asking about pm leaders who've run the same shop since day one and your name came up, 38 years in the same seat is rare. would love to pick your brain on keeping something going that long, got 20 minutes?
- required fixes: none

This batch has 5 people; your people array must have exactly 5 entries with these keys: 008cce61-ce43-470e-a4a8-b7a1c74a1d20, 49125787-c644-45a8-a17e-d68ad2448726, 58722c68-e803-462d-b5bb-ef83c2b1d554, a21358cf-9a0a-4bde-90fc-d28dd912048e, c7e0f008-258e-4e96-9e9a-229d39db9e4c.

Respond with JSON matching this schema exactly:
```json
{"stage":"judge","batch":1,"people":[{"key":"","verdict":"pass|rewrite","reasons":[""],"hook":""}]}
```

Write the JSON to: /Users/lukaeric/.superset/projects/gtm-hub/tools/research/runs/2026-10-06-into-hooks/responses/judge-01.json
Write that JSON file and nothing else.