Read ~/.claude/skills/outreach-hooks/SKILL.md and ~/.claude/skills/human-copy/SKILL.md in full before answering.

Write ONE hook per person, 30 to 45 words, shaped [provenance] + [the thing, one light phrase] + [invite framed around the GENERALIZED theme]. Lowercase the first word (the template is "{{firstName}}, {{outreach_hook}}"). No em dashes. Never name the company. End on the invite. Mentorship-tier people get the casual company-level phrasing, not a fabricated artifact.

### caf441e9-f034-4cbb-84d6-2c52bc601fe6
- first name: Mark
- title: Senior Vice President - Development and Leasing
- city: 
- tier: podcast
- angle: googling a topic (opened as if found while googling a topic)
- artifact url: https://wolfmediausa.com/2022/06/07/companies-people-ventas-veteran-shares-his-vision-for-new-venture/
- artifact title: Companies & People: Ventas veteran shares his vision for new venture
- artifact what: News piece on the May 2022 launch of MCB Science + Health, the healthcare real estate platform of MCB Real Estate, naming Furlan (alongside Damian Donati) as joining 16-year Ventas veteran Will Germain at the brand-new venture.
- artifact theme: joining a brand-new venture at launch, built by a veteran leaving a major REIT to start something of his own
- artifact provenance: googling MCB Real Estate healthcare platform launch, found the wolfmediausa piece

### cb6c7b39-6730-4b78-b64d-82751e83efd1
- first name: Mike
- title: President of Corcoran Jennison Companies
- city: 
- tier: mentorship
- angle: chatgpt (opened as if found via an AI chat search)
- artifact url: https://corcoranjennison.com/corcoran-jennison-companies/
- artifact title: President of Corcoran Jennison Companies
- artifact what: Official company bio: Corcoran began his real estate career in 1986, took the helm as President in 2012, and has since grown Corcoran Jennison into a full-service real estate firm with roughly $4 billion in assets across acquisition, development, and asset management.
- artifact theme: taking over a firm and multiplying its scale from the ground up over a multi-decade career
- artifact provenance: googling Corcoran Jennison Companies Boston, found their own site's leadership bio

This batch has 2 people; your people array must have exactly 2 entries with these keys: caf441e9-f034-4cbb-84d6-2c52bc601fe6, cb6c7b39-6730-4b78-b64d-82751e83efd1.

Respond with JSON matching this schema exactly:
```json
{"stage":"write","batch":2,"people":[{"key":"","angle":"","hook":"","evidence":"finding · url","topic":""}]}
```

Write the JSON to: /Users/lukaeric/.superset/projects/gtm-hub/tools/research/runs/2026-10-09-loop-oct09-b14-hooks/responses/write-02.json
Write that JSON file and nothing else.