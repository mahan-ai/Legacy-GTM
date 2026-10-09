Read ~/.claude/skills/outreach-hooks/SKILL.md and ~/.claude/skills/human-copy/SKILL.md in full before answering.

Judge specificity, voice and diversity across these ten hooks. Return 'pass' when a hook is good as written, or 'rewrite' with a corrected hook that fixes every listed required fix. Never name the company. No em dashes. Lowercase the first word.

### 02c0812a-ccc8-400d-968e-fb1dda52c561
- tier: mentorship
- angle: googled the company
- theme: a trade skill becomes the foundation for building something much bigger
- hook: i was googling property management founders around albany and learned you started out doing electrical work for homebuilders, then went on to build and run your own rentals. That's a jump i'd love your advice on.
- required fixes:
  - judge:no_invite: no advisor invite phrase

### 20ab26ef-0bca-4266-9400-9d9adac18ecf
- tier: mentorship
- angle: chatgpt
- theme: fixing the human workflow first is what makes an operational turnaround stick
- hook: i was on chatgpt asking which operators really got make ready times down and your happy.co episode came up. Fixing resident communication first so the team could turn units faster is the kind of thinking i want in my corner.
- required fixes: none

### 3ab98621-02c8-4781-981c-642c290ffe50
- tier: podcast
- angle: googling a topic
- theme: growing fast enough that people-operations becomes its own hire, not an afterthought
- hook: ended up on your post about hiring an HR director while scrolling through nyc property managers on linkedin. I'd love to hear how you think about building a team with all the AI stuff coming in, maybe on my podcast.
- required fixes: none

### 44079509-4278-4627-8426-e21b84e945c5
- tier: podcast
- angle: reading up on a topic
- theme: starting the real thing years before anyone would call you qualified
- hook: i was reading up on landlords who started young and a holland christian story had you buying your first rental as a high school senior. Would love to have you on my podcast to talk about getting in before anyone thinks you're ready.
- required fixes: none

### 6aa0ecce-3a1e-44f4-9a4d-0a379bcf9438
- tier: podcast
- angle: their about page
- theme: a lifetime spent inside one family trade, not just a career passing through it
- hook: was going through the blueprint conference speaker list and your bio says you grew up in the family business and never left, fifty plus years now. I would love for you to talk about a lifetime in property management on my podcast.
- required fixes: none

### a58ab943-5140-48fc-a18f-e3e84c4565dc
- tier: mentorship
- angle: looking for guests
- theme: stepping up to run what a grandparent built from nothing
- hook: i was looking for property management owners around cleveland and found your post about stepping up to run what your grandfather started in 1957. How you've handled that third generation handoff is something i'd love to learn from.
- required fixes: none

### f837ac6c-4952-45d8-8660-73dbc87030a9
- tier: podcast
- angle: rabbit hole on a topic
- theme: buying the whole property, not just the storefront, because the land itself is the real opportunity
- hook: went down a rabbit hole on the oro valley marketplace sale and found you in a real estate daily news piece, taking the extra 20 acres too. Would you come on my podcast and talk about the long game on land?
- required fixes: none

This batch has 7 people; your people array must have exactly 7 entries with these keys: 02c0812a-ccc8-400d-968e-fb1dda52c561, 20ab26ef-0bca-4266-9400-9d9adac18ecf, 3ab98621-02c8-4781-981c-642c290ffe50, 44079509-4278-4627-8426-e21b84e945c5, 6aa0ecce-3a1e-44f4-9a4d-0a379bcf9438, a58ab943-5140-48fc-a18f-e3e84c4565dc, f837ac6c-4952-45d8-8660-73dbc87030a9.

Respond with JSON matching this schema exactly:
```json
{"stage":"judge","batch":1,"people":[{"key":"","verdict":"pass|rewrite","reasons":[""],"hook":""}]}
```

Write the JSON to: /Users/lukaeric/.superset/projects/gtm-hub/tools/research/runs/2026-10-08-loop-oct08-b12-hooks/responses/judge-01.json
Write that JSON file and nothing else.