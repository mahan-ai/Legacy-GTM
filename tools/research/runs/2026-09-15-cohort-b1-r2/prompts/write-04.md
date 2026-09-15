Read ~/.claude/skills/outreach-hooks/SKILL.md and ~/.claude/skills/human-copy/SKILL.md in full before answering.

Write ONE hook per person, 30 to 45 words, shaped [provenance] + [the thing, one light phrase] + [invite framed around the GENERALIZED theme]. Lowercase the first word (the template is "{{firstName}}, {{outreach_hook}}"). No em dashes. Never name the company. End on the invite. Mentorship-tier people get the casual company-level phrasing, not a fabricated artifact.

### e06b123a-6b68-46b3-bdfc-9dd995ccef24
- first name: Laura
- title: President
- city: 
- tier: podcast
- angle: chatgpt (opened as if found via an AI chat search)
- artifact url: https://www.linkedin.com/posts/aion-management_we-are-pleased-to-announce-that-laura-dobslaw-heetland-activity-7434674142399848448-bDDK
- artifact title: AION Management's Post
- artifact what: AION Management announced Laura had joined as President, coming off years of region growth, underwriting and repositioning work at Greystar and Alliance Residential.
- artifact theme: stepping in to run a multifamily management company after years building other people's portfolios
- artifact provenance: came up scrolling AION's linkedin page for leadership news

### eae14858-5fce-4909-9491-e751defd67e6
- first name: Carl
- title: President/CEO
- city: 
- tier: podcast
- angle: googled the company (opened as if found while googling the person's field)
- artifact url: https://www.denvergazette.com/2024/04/17/son-to-take-over-70-year-old-denver-development-firm-b1c412a2-fd00-11ee-b2ab-abf90a7fe7cf/
- artifact title: Son to take over 70-year-old Denver development firm
- artifact what: Carl took over the family's 70 year old Denver development firm from his father Buz, after having helped launch the affordable housing platform alongside him back in 2010.
- artifact theme: taking over and growing a business your family started generations ago
- artifact provenance: was reading a denver gazette piece on denver development firms passing to the next generation

### f15cf409-d6f2-4dc7-a687-c97ebf0b3282
- first name: Laci
- title: Director of Operations
- city: 
- tier: podcast
- angle: googling a topic (opened as if found while googling a topic)
- artifact url: https://www.linkedin.com/posts/laci-nackord-93b04ab_appfolios-new-ai-platform-is-changing-property-activity-7483594621932060672--XsX
- artifact title: Artificial intelligence is no longer a future concept in multifamily housing—it's quickly becoming a competitive advantage.
- artifact what: She posted her own take on AI moving property managers beyond manual processes toward smarter, data driven operations.
- artifact theme: where AI actually changes the day to day work of running multifamily properties
- artifact provenance: was looking through linkedin posts about AI in property management and found her take on it

This batch has 3 people; your people array must have exactly 3 entries with these keys: e06b123a-6b68-46b3-bdfc-9dd995ccef24, eae14858-5fce-4909-9491-e751defd67e6, f15cf409-d6f2-4dc7-a687-c97ebf0b3282.

Respond with JSON matching this schema exactly:
```json
{"stage":"write","batch":4,"people":[{"key":"","angle":"","hook":"","evidence":"finding · url","topic":""}]}
```

Write the JSON to: /Users/lukaeric/.superset/projects/gtm-hub/tools/research/runs/2026-09-15-cohort-b1-r2/responses/write-04.json
Write that JSON file and nothing else.