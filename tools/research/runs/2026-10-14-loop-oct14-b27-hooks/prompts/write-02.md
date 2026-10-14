Read ~/.claude/skills/outreach-hooks/SKILL.md and ~/.claude/skills/human-copy/SKILL.md in full before answering.

Write ONE hook per person, 30 to 45 words, shaped [provenance] + [the thing, one light phrase] + [invite framed around the GENERALIZED theme]. Lowercase the first word (the template is "{{firstName}}, {{outreach_hook}}"). No em dashes. Never name the company. End on the invite. Mentorship-tier people get the casual company-level phrasing, not a fabricated artifact.

### b269ea94-2e0b-4e95-ab17-5ba9cc08474d
- first name: Nikki
- title: President
- city: 
- tier: mentorship
- angle: chatgpt (opened as if found via an AI chat search)
- artifact url: https://commercialobserver.com/2025/01/lm-cfo-joe-curatolo/
- artifact title: L+M Names Joe Curatolo as CFO - Commercial Observer
- artifact what: After joining C+C Apartment Management in 2014 and rising through leasing, compliance and operations roles, she was named President of Property Management for L+M's subsidiary C+C Apartment Management (CCManagers) in January 2025.
- artifact theme: Rising through every operational layer of a property management platform over a decade to end up running it.
- artifact provenance: Found while googling L+M Development Partners leadership changes.

### c2c25248-89aa-410e-8551-beb1f39f8a38
- first name: JC
- title: Founder
- city: 
- tier: mentorship
- angle: googling a topic (opened as if found while googling a topic)
- artifact url: https://www.homeisjchart.com/blog/j.c.-hart-leadership-changes
- artifact title: J.C. Hart Leadership Changes
- artifact what: After 45 years at the helm he stepped down from day-to-day leadership, handing the CEO role to Charlie Kurtz and COO to Mark Juleen, but stayed on as Chairman specifically to keep working on new developments in the pipeline himself.
- artifact theme: Stepping back from running the company after decades, but staying hands-on with the one part of the work you still love.
- artifact provenance: Found while googling J.C. Hart Company leadership history.

This batch has 2 people; your people array must have exactly 2 entries with these keys: b269ea94-2e0b-4e95-ab17-5ba9cc08474d, c2c25248-89aa-410e-8551-beb1f39f8a38.

Respond with JSON matching this schema exactly:
```json
{"stage":"write","batch":2,"people":[{"key":"","angle":"","hook":"","evidence":"finding · url","topic":""}]}
```

Write the JSON to: /Users/lukaeric/.superset/projects/gtm-hub/tools/research/runs/2026-10-14-loop-oct14-b27-hooks/responses/write-02.json
Write that JSON file and nothing else.