Read ~/.claude/skills/outreach-hooks/SKILL.md and ~/.claude/skills/human-copy/SKILL.md in full before answering.

Judge specificity, voice and diversity across these ten hooks. Return 'pass' when a hook is good as written, or 'rewrite' with a corrected hook that fixes every listed required fix. Never name the company. No em dashes. Lowercase the first word.

### 2f27e9d7-b54b-47a0-a4bb-1cc79a489785
- tier: podcast
- angle: chatgpt
- theme: building order and trust into a chaotic, impersonal industry
- hook: i was on chatgpt asking about property managers in las vegas and your name came up, along with why you started the firm back in 2006. Would love to have you on my podcast to talk about bringing order to a pretty chaotic business.
- required fixes:
  - judge:company_named: vegas

### 4bd18a04-6cef-4868-9878-6474620af84f
- tier: mentorship
- angle: googling a topic
- theme: turning a bad personal landlord experience into becoming a property management business owner
- hook: i was googling how landlords end up running property management firms and found a greenville story on you, subletters building a kitchen in your closet and you buying into the franchise after. That's the kind of call i'd love to learn from.
- required fixes: none

### 739fb052-7c52-4461-94a8-8ba45b02cde5
- tier: podcast
- angle: googled the company
- theme: building a multi-generational family business together
- hook: an old courier press piece popped up when i was looking for property managers in evansville, the part about your sons working elsewhere before coming back in. I'd love to hear how you built a family business that lasts, on my podcast.
- required fixes: none

This batch has 3 people; your people array must have exactly 3 entries with these keys: 2f27e9d7-b54b-47a0-a4bb-1cc79a489785, 4bd18a04-6cef-4868-9878-6474620af84f, 739fb052-7c52-4461-94a8-8ba45b02cde5.

Respond with JSON matching this schema exactly:
```json
{"stage":"judge","batch":1,"people":[{"key":"","verdict":"pass|rewrite","reasons":[""],"hook":""}]}
```

Write the JSON to: /Users/lukaeric/.superset/projects/gtm-hub/tools/research/runs/2026-10-07-loop-oct07-b1-hooks/responses/judge-01.json
Write that JSON file and nothing else.