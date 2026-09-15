Read ~/.claude/skills/outreach-hooks/SKILL.md and ~/.claude/skills/human-copy/SKILL.md in full before answering.

Write ONE hook per person, 30 to 45 words, shaped [provenance] + [the thing, one light phrase] + [invite framed around the GENERALIZED theme]. Lowercase the first word (the template is "{{firstName}}, {{outreach_hook}}"). No em dashes. Never name the company. End on the invite. Mentorship-tier people get the casual company-level phrasing, not a fabricated artifact.

### 17f60baa-719d-4f1d-ac4b-601ae6a5026e
- first name: Mike
- title: Owner
- city: 
- tier: podcast
- angle: chatgpt (opened as if found via an AI chat search)
- artifact url: https://newportpacific.com/who-we-are/
- artifact title: Who We Are
- artifact what: Newport Pacific's own leadership page lists him as CEO and Principal alongside four other execs, no narrative beyond names and titles.
- artifact theme: long-tenured leadership at a family-run manufactured housing and property management company
- artifact provenance: his company's own leadership page

### 202d9039-0b73-45d5-809c-4059ebf10b90
- first name: Phil
- title: President,Owner
- city: 
- tier: podcast
- angle: googling a topic (opened as if found while googling a topic)
- artifact url: https://www.mapquest.com/us/massachusetts/boston-premier-properties-42961393
- artifact title: Boston Premier Properties, 664 Hancock St, Quincy, MA
- artifact what: Customer reviews on his business's map listing describe him personally getting a renter into an apartment during a serious time crunch, going the extra mile.
- artifact theme: the owner personally stepping in to solve a renter's problem under time pressure
- artifact provenance: customer reviews on his business's map listing

### f3f04a33-48ee-4251-9d37-31193097a5ad
- first name: Marek
- title: Chief Executive Officer
- city: 
- tier: podcast
- angle: googled the company (opened as if found while googling the person's field)
- artifact url: https://www.manchesterjournal.com/business/tpw-management-announces-marek-kovac-as-ceo/article_3ce4f682-6933-11ef-8555-f7f4f70c1ff5.html
- artifact title: TPW Management announces Marek Kovac as CEO
- artifact what: Promoted to CEO of TPW Management in 2024 after joining the company in 2007, succeeding Paul W. Carroccio who had led the multi-generational family-owned company since 2001.
- artifact theme: earning the top job after 17 years of building trust inside a family-run company
- artifact provenance: a Manchester Journal piece I found while reading about TPW Management

Respond with JSON matching this schema exactly:
```json
{"stage":"write","batch":1,"people":[{"key":"","angle":"","hook":"","evidence":"finding · url","topic":""}]}
```

Write the JSON to: /Users/lukaeric/.superset/projects/gtm-hub/tools/research/runs/2026-09-15-b1-rehearsal-2/responses/write-01.json
Write that JSON file and nothing else.