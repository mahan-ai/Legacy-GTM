Read ~/.claude/skills/outreach-hooks/SKILL.md and ~/.claude/skills/human-copy/SKILL.md in full before answering.

Write ONE hook per person, 30 to 45 words, shaped [provenance] + [the thing, one light phrase] + [invite framed around the GENERALIZED theme]. Lowercase the first word (the template is "{{firstName}}, {{outreach_hook}}"). No em dashes. Never name the company. End on the invite. Mentorship-tier people get the casual company-level phrasing, not a fabricated artifact.

### 1578cff2-da99-44cf-b4b7-0788eca6f82b
- first name: Ross
- title: Vice President, Dallas Industrial
- city: 
- tier: podcast
- angle: chatgpt (opened as if found via an AI chat search)
- artifact url: https://linkedin.com/in/ross-hoefler-25b76915
- artifact title: ross hoefler
- artifact what: His own LinkedIn profile describes him managing commercial real estate portfolios across the US and holding CPM, CCIM and RPA designations; no story-bearing artifact (interview, news, award) was found.
- artifact theme: 
- artifact provenance: Found his LinkedIn profile while looking up Dallas industrial property managers.

### 42f4ffce-e1d8-4470-8cc2-d601e6fcad98
- first name: Jim
- title: President and Principal Broker
- city: 
- tier: mentorship
- angle: googling a topic (opened as if found while googling a topic)
- artifact url: https://www.apexventuresinc.com/blog/faces-of-leadership-at-apex/
- artifact title: The Faces of Leadership at Apex Ventures
- artifact what: Apex Ventures' own blog profiles Jim Hodge, Owner and Principal Broker, saying his career spans real estate, property management and public service, with long-standing leadership in CAI, NARPM and REALTOR organizations; the nashvillehoamanagement.com team bio adds he's a second-generation Realtor and a retired Army Lt. Colonel who has filled every officer position in the local NARPM chapter and serves as a city councilman.
- artifact theme: turning decades of military and public service into leadership of the local real estate industry
- artifact provenance: Found the Apex Ventures blog's Faces of Leadership feature on Jim while reading about Nashville property management advocacy.

### 6721224d-2bdc-431d-bef2-1cfd770b3ff9
- first name: Nelson
- title: Founder
- city: 
- tier: podcast
- angle: googled the company (opened as if found while googling the person's field)
- artifact url: https://archive.seattletimes.com/archive/20050515/pacificpnwl15/a-family-a-history-honored-a-much-used-victorian-is-remade-for-the-21st-century
- artifact title: A Family, A History Honored: A much-used Victorian is remade for the 21st century
- artifact what: A Seattle Times piece on a preserved 1890s Queen Anne Victorian says Nelson Nakata's family moved to Seattle from Hawaii in 1967, he was raised in the home, and the family held onto it for decades rather than part with it, before later moving to Mercer Island.
- artifact theme: holding onto what your family built in a city, generation after generation
- artifact provenance: Was reading an old Seattle Times piece on a preserved Victorian home in Queen Anne and it mentioned Nelson Nakata's family refusing to give up their 1890s house after moving from Hawaii in 1967.

This batch has 3 people; your people array must have exactly 3 entries with these keys: 1578cff2-da99-44cf-b4b7-0788eca6f82b, 42f4ffce-e1d8-4470-8cc2-d601e6fcad98, 6721224d-2bdc-431d-bef2-1cfd770b3ff9.

Respond with JSON matching this schema exactly:
```json
{"stage":"write","batch":1,"people":[{"key":"","angle":"","hook":"","evidence":"finding · url","topic":""}]}
```

Write the JSON to: /Users/lukaeric/.superset/projects/gtm-hub/tools/research/runs/2026-10-06-e2e-proof-hooks/responses/write-01.json
Write that JSON file and nothing else.