Read ~/.claude/skills/outreach-hooks/SKILL.md and ~/.claude/skills/human-copy/SKILL.md in full before answering.

Write ONE hook per person, 30 to 45 words, shaped [provenance] + [the thing, one light phrase] + [invite framed around the GENERALIZED theme]. Lowercase the first word (the template is "{{firstName}}, {{outreach_hook}}"). No em dashes. Never name the company. End on the invite. Mentorship-tier people get the casual company-level phrasing, not a fabricated artifact.

### d1948ea7-b52e-4810-addd-066a0071b182
- first name: Martha
- title: President
- city: 
- tier: podcast
- angle: googling a topic (opened as if found while googling a topic)
- artifact url: https://www.loganpm.com/bios/martha-enriquez/
- artifact title: Martha Enriquez | Logan Property Management
- artifact what: Logan Property Management's own bio page describes Martha Enriquez founding the firm after years as an asset manager for an affordable-housing developer, becoming deeply versed in LIHTC/HUD compliance.
- artifact theme: turned deep regulatory expertise in affordable housing into her own company
- artifact provenance: found on Logan Property Management's own bios page

### fa046abc-c4e9-47d2-9f30-6c2b7575c3c9
- first name: Stephanie
- title: Vice President of Internal Operations
- city: 
- tier: podcast
- angle: chatgpt (opened as if found via an AI chat search)
- artifact url: https://linkedin.com/in/stephanie-payson-53931186
- artifact title: Stephanie Payson — Vice President of Internal Operations, Herron Property Management
- artifact what: Her LinkedIn profile and a Rocketreach org-chart listing both confirm she moved from Director of Information Systems into VP of Internal Operations at Herron Property Management.
- artifact theme: moved from running the systems to running the operations they support
- artifact provenance: found on her LinkedIn profile

This batch has 2 people; your people array must have exactly 2 entries with these keys: d1948ea7-b52e-4810-addd-066a0071b182, fa046abc-c4e9-47d2-9f30-6c2b7575c3c9.

Respond with JSON matching this schema exactly:
```json
{"stage":"write","batch":2,"people":[{"key":"","angle":"","hook":"","evidence":"finding · url","topic":""}]}
```

Write the JSON to: /Users/lukaeric/.superset/projects/gtm-hub/tools/research/runs/2026-10-09-loop-oct09-b18-hooks/responses/write-02.json
Write that JSON file and nothing else.