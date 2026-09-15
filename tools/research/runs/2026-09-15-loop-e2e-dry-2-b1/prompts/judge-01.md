Read ~/.claude/skills/outreach-hooks/SKILL.md and ~/.claude/skills/human-copy/SKILL.md in full before answering.

Judge specificity, voice and diversity across these ten hooks. Return 'pass' when a hook is good as written, or 'rewrite' with a corrected hook that fixes every listed required fix. Never name the company. No em dashes. Lowercase the first word.

### 17f60baa-719d-4f1d-ac4b-601ae6a5026e
- tier: podcast
- angle: googling a topic
- theme: an industry leader who puts real time into community and conservation work outside the business
- hook: i was googling mobile home industry leaders in southern california and a catalina islander piece came up about you joining the island conservancy board after years supporting it. Would love to talk about making time for conservation work outside the business, on my podcast.
- required fixes: none

### f3f04a33-48ee-4251-9d37-31193097a5ad
- tier: podcast
- angle: googled the company
- theme: stepping into the top job at a multi generational family business and carrying its legacy forward
- hook: i googled vermont property management leadership changes and the manchester journal story on a family shop's new ceo came up, taking over from the guy who ran it since 2001. Would love to talk about carrying that legacy forward, on my podcast.
- required fixes: none

This batch has 2 people; your people array must have exactly 2 entries with these keys: 17f60baa-719d-4f1d-ac4b-601ae6a5026e, f3f04a33-48ee-4251-9d37-31193097a5ad.

Respond with JSON matching this schema exactly:
```json
{"stage":"judge","batch":1,"people":[{"key":"","verdict":"pass|rewrite","reasons":[""],"hook":""}]}
```

Write the JSON to: /Users/lukaeric/.superset/projects/gtm-hub/tools/research/runs/2026-09-15-loop-e2e-dry-2-b1/responses/judge-01.json
Write that JSON file and nothing else.