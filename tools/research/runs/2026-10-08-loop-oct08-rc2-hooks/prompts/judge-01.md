Read ~/.claude/skills/outreach-hooks/SKILL.md and ~/.claude/skills/human-copy/SKILL.md in full before answering.

Judge specificity, voice and diversity across these ten hooks. Return 'pass' when a hook is good as written, or 'rewrite' with a corrected hook that fixes every listed required fix. Never name the company. No em dashes. Lowercase the first word.

### 04afb94c-9ffd-4e6e-9538-a19a7a21f2fc
- tier: podcast
- angle: googling a topic
- theme: an unconventional career pivot into real estate, learning the business from an unexpected mentor
- hook: i was googling LA multifamily operators and an old voyage LA interview came up, union cinematographer until a broker friend pulled you into apartments. Would love to have you on my podcast to talk about coming into real estate sideways.
- required fixes: none

### 23ecbf95-fd29-43a4-98ce-81b7da8bbcf8
- tier: podcast
- angle: looking for guests
- theme: building a property management company on a values-first foundation that holds up through market swings
- hook: the springfield business journal spotlight on you and trent came up when i was looking for PM owners with a real story. I would love for you to talk about leading with values through market swings on my podcast.
- required fixes: none

### 5e4cb859-fa9a-4d1f-958e-565d48ca7ca5
- tier: mentorship
- angle: googled the company
- theme: three decades of hands-on community development, turning affordable-housing financing into real units for one neighborhood
- hook: ended up on your bio while reading up on affordable development in LA, more than thirty years building in one neighborhood. That's the kind of staying power i want in my corner.
- required fixes: none

### c4f5c001-c17c-4594-bcad-6b289a1d0e60
- tier: mentorship
- angle: chatgpt
- theme: leading a property management company's multi-state growth
- hook: i was searching for property management owners in the bay area to learn from, and found you on linkedin.
- required fixes: none

This batch has 4 people; your people array must have exactly 4 entries with these keys: 04afb94c-9ffd-4e6e-9538-a19a7a21f2fc, 23ecbf95-fd29-43a4-98ce-81b7da8bbcf8, 5e4cb859-fa9a-4d1f-958e-565d48ca7ca5, c4f5c001-c17c-4594-bcad-6b289a1d0e60.

Respond with JSON matching this schema exactly:
```json
{"stage":"judge","batch":1,"people":[{"key":"","verdict":"pass|rewrite","reasons":[""],"hook":""}]}
```

Write the JSON to: /Users/lukaeric/.superset/projects/gtm-hub/tools/research/runs/2026-10-08-loop-oct08-rc2-hooks/responses/judge-01.json
Write that JSON file and nothing else.