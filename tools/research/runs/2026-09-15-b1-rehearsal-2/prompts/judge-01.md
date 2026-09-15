Read ~/.claude/skills/outreach-hooks/SKILL.md and ~/.claude/skills/human-copy/SKILL.md in full before answering.

Judge specificity, voice and diversity across these ten hooks. Return 'pass' when a hook is good as written, or 'rewrite' with a corrected hook that fixes every listed required fix. Never name the company. No em dashes. Lowercase the first word.

### 17f60baa-719d-4f1d-ac4b-601ae6a5026e
- tier: podcast
- angle: chatgpt
- theme: long-tenured leadership at a family-run manufactured housing and property management company
- hook: i asked chatgpt for family run manufactured housing operators with real staying power and your own team page came up, the same five names running things after decades. would love to hear how you all kept it together that long, on my podcast.
- required fixes: none

### 202d9039-0b73-45d5-809c-4059ebf10b90
- tier: podcast
- angle: googling a topic
- theme: the owner personally stepping in to solve a renter's problem under time pressure
- hook: was googling landlords who show up for tenants during a housing crunch and found reviews on your map listing about personally getting someone into an apartment. would love to hear about being the kind of owner who steps in himself, on my podcast.
- required fixes: none

### f3f04a33-48ee-4251-9d37-31193097a5ad
- tier: podcast
- angle: googled the company
- theme: earning the top job after 17 years of building trust inside a family-run company
- hook: i googled family run property firms that promote from within and a manchester journal piece came up on you stepping into the ceo role after seventeen years there. would love to hear about earning that kind of trust over decades, on my podcast.
- required fixes: none

Respond with JSON matching this schema exactly:
```json
{"stage":"judge","batch":1,"people":[{"key":"","verdict":"pass|rewrite","reasons":[""],"hook":""}]}
```

Write the JSON to: /Users/lukaeric/.superset/projects/gtm-hub/tools/research/runs/2026-09-15-b1-rehearsal-2/responses/judge-01.json
Write that JSON file and nothing else.