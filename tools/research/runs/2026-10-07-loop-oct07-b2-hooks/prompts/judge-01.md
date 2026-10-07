Read ~/.claude/skills/outreach-hooks/SKILL.md and ~/.claude/skills/human-copy/SKILL.md in full before answering.

Judge specificity, voice and diversity across these ten hooks. Return 'pass' when a hook is good as written, or 'rewrite' with a corrected hook that fixes every listed required fix. Never name the company. No em dashes. Lowercase the first word.

### 3405bfee-ab52-4523-91a8-fc84a5dce32b
- tier: podcast
- angle: chatgpt
- theme: He builds trust with investors by teaching them himself, not just managing for them — the specific (his own named show, interviewing an eviction lawyer for his audience) selects; the general invites: a property manager who turns his expertise into direct owner education.
- hook: i asked chatgpt which property managers actually teach their owners and your show came up, the episode with the eviction attorney. Would love to have you on my podcast to talk about why you put so much into educating owners.
- required fixes: none

### 67098155-f9a1-4f6c-800c-e16495aa2bc6
- tier: mentorship
- angle: googling a topic
- theme: He doesn't just hold a title, he runs the operational backbone across six different markets at once — the specific (6.5M sq ft, 6 cities, three shared-services divisions) selects; the general invites: someone who scales consistent operations across many markets rather than babysitting one building.
- hook: your bio came up when i was googling who keeps charlotte's big commercial buildings running, and you're doing it across six cities at once. That's the kind of experience i want in my corner.
- required fixes: none

### e525ba0b-0efa-4712-b5d7-cc0e492af8d3
- tier: podcast
- angle: looking for guests
- theme: He scaled from one distressed, cheap property into a company-sized portfolio through hands-on problem-solving — the specific ($30K foreclosure, 4 units) selects; the general invites: someone who compounds a small, scrappy start into something much bigger by solving problems himself.
- hook: was looking for guests who started small and your episode with brian hamrick came up, the $30k four unit foreclosure. I would love for you to share how one cheap deal grew into a whole business, on my podcast.
- required fixes: none

This batch has 3 people; your people array must have exactly 3 entries with these keys: 3405bfee-ab52-4523-91a8-fc84a5dce32b, 67098155-f9a1-4f6c-800c-e16495aa2bc6, e525ba0b-0efa-4712-b5d7-cc0e492af8d3.

Respond with JSON matching this schema exactly:
```json
{"stage":"judge","batch":1,"people":[{"key":"","verdict":"pass|rewrite","reasons":[""],"hook":""}]}
```

Write the JSON to: /private/tmp/claude-501/-Users-lukaeric--superset-projects-gtm-hub/1ef31844-8bd2-4da2-a0f2-35a208c3bf01/scratchpad/wt-b2/tools/research/runs/2026-10-07-loop-oct07-b2-hooks/responses/judge-01.json
Write that JSON file and nothing else.