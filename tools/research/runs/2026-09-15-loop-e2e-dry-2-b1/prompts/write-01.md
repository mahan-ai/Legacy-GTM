Read ~/.claude/skills/outreach-hooks/SKILL.md and ~/.claude/skills/human-copy/SKILL.md in full before answering.

Write ONE hook per person, 30 to 45 words, shaped [provenance] + [the thing, one light phrase] + [invite framed around the GENERALIZED theme]. Lowercase the first word (the template is "{{firstName}}, {{outreach_hook}}"). No em dashes. Never name the company. End on the invite. Mentorship-tier people get the casual company-level phrasing, not a fabricated artifact.

### 17f60baa-719d-4f1d-ac4b-601ae6a5026e
- first name: Mike
- title: Owner
- city: 
- tier: podcast
- angle: googling a topic (opened as if found while googling a topic)
- artifact url: https://thecatalinaislander.com/sullivan-joins-catalina-island-conservancy-board-of-directors/
- artifact title: Sullivan joins Catalina Island Conservancy Board of Directors
- artifact what: A local paper reported Sullivan, a long time supporter of the Catalina Island Conservancy and described as a leader in the mobile home industry, joined its board. He was also the inaugural president of the Conservancy's Aero Club, a pilots support group.
- artifact theme: an industry leader who puts real time into community and conservation work outside the business
- artifact provenance: would realistically surface by googling manufactured home or mobile home industry leaders in southern california, or by searching Catalina Island Conservancy board members. Found via a local paper, the Catalina Islander.

### 202d9039-0b73-45d5-809c-4059ebf10b90
- first name: Phil
- title: President,Owner
- city: 
- tier: podcast
- angle: chatgpt (opened as if found via an AI chat search)
- artifact url: 
- artifact title: 
- artifact what: 
- artifact theme: 
- artifact provenance: 

### f3f04a33-48ee-4251-9d37-31193097a5ad
- first name: Marek
- title: Chief Executive Officer
- city: 
- tier: podcast
- angle: googled the company (opened as if found while googling the person's field)
- artifact url: https://www.manchesterjournal.com/business/tpw-management-announces-marek-kovac-as-ceo/article_3ce4f682-6933-11ef-8555-f7f4f70c1ff5.html
- artifact title: TPW Management announces Marek Kovac as CEO
- artifact what: Vermont News and Media reported Kovac, who joined TPW Management (a family owned Manchester, VT property management company) in 2007, was named CEO, taking over from Paul Carroccio, who had led the company since 2001.
- artifact theme: stepping into the top job at a multi generational family business and carrying its legacy forward
- artifact provenance: would realistically surface by googling vermont property management company leadership changes, or searching TPW Management's history. Found via the Manchester Journal.

This batch has 3 people; your people array must have exactly 3 entries with these keys: 17f60baa-719d-4f1d-ac4b-601ae6a5026e, 202d9039-0b73-45d5-809c-4059ebf10b90, f3f04a33-48ee-4251-9d37-31193097a5ad.

Respond with JSON matching this schema exactly:
```json
{"stage":"write","batch":1,"people":[{"key":"","angle":"","hook":"","evidence":"finding · url","topic":""}]}
```

Write the JSON to: /Users/lukaeric/.superset/projects/gtm-hub/tools/research/runs/2026-09-15-loop-e2e-dry-2-b1/responses/write-01.json
Write that JSON file and nothing else.