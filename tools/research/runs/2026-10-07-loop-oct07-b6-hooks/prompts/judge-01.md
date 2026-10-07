Read ~/.claude/skills/outreach-hooks/SKILL.md and ~/.claude/skills/human-copy/SKILL.md in full before answering.

Judge specificity, voice and diversity across these ten hooks. Return 'pass' when a hook is good as written, or 'rewrite' with a corrected hook that fixes every listed required fix. Never name the company. No em dashes. Lowercase the first word.

### 4229a89f-c00a-4b77-8f81-e19d8c64663c
- tier: podcast
- angle: googled the company
- theme: A veteran broker distills a messy, emotional decision (whether to sell your home) into a short, repeatable checklist for clients.
- hook: an old gambit piece came up when i was googling new orleans property managers, where you walked people through whether to stay or sell. Would love to have you on my podcast to talk about fifty years of helping families make that call.
- required fixes: none

### 45dee06c-7165-484f-a17c-b6db7021bc68
- tier: podcast
- angle: chatgpt
- theme: An owner-operator who became successful enough running her own brokerage that other agents now learn the trade from her directly.
- hook: i was on chatgpt asking who trains new agents around charlotte and your canopy instructor page came up. Pretty cool you still teach after 25 years as an owner. I would love to talk about bringing new people into the business on my podcast.
- required fixes: none

### 4f83e904-5336-4007-9854-6597c582f278
- tier: mentorship
- angle: googling a topic
- theme: Started on the finance/marketing side of real estate, worked his way up through property management operating roles, and used that operating experience as the foundation for ownership.
- hook: i was googling property managers in raleigh and your bio came up, starting out in PM and working up to director at a 20,000 unit company before going into ownership. I'd love to learn from someone who made that climb.
- required fixes: none

### 5c6524dd-6786-460f-89d4-38d03a3a9da7
- tier: mentorship
- angle: looking for guests
- theme: A multi-generational family business builder passing an operating philosophy, not just a company, down to the next generation.
- hook: i was reading up on family run real estate firms in new york and found your LEADERS interview with Kathryn on a hundred years and four generations. That's the kind of long view i want in my corner.
- required fixes: none

This batch has 4 people; your people array must have exactly 4 entries with these keys: 4229a89f-c00a-4b77-8f81-e19d8c64663c, 45dee06c-7165-484f-a17c-b6db7021bc68, 4f83e904-5336-4007-9854-6597c582f278, 5c6524dd-6786-460f-89d4-38d03a3a9da7.

Respond with JSON matching this schema exactly:
```json
{"stage":"judge","batch":1,"people":[{"key":"","verdict":"pass|rewrite","reasons":[""],"hook":""}]}
```

Write the JSON to: /private/tmp/claude-501/-Users-lukaeric--superset-projects-gtm-hub/1ef31844-8bd2-4da2-a0f2-35a208c3bf01/scratchpad/wt-b2/tools/research/runs/2026-10-07-loop-oct07-b6-hooks/responses/judge-01.json
Write that JSON file and nothing else.