Read ~/.claude/skills/outreach-hooks/SKILL.md and ~/.claude/skills/human-copy/SKILL.md in full before answering.

Write ONE hook per person, 30 to 45 words, shaped [provenance] + [the thing, one light phrase] + [invite framed around the GENERALIZED theme]. Lowercase the first word (the template is "{{firstName}}, {{outreach_hook}}"). No em dashes. Never name the company. End on the invite. Mentorship-tier people get the casual company-level phrasing, not a fabricated artifact.

### 008cce61-ce43-470e-a4a8-b7a1c74a1d20
- first name: Joy
- title: President and CEO
- city: 
- tier: mentorship
- angle: looking for guests (opened as if found while scouting podcast guests)
- artifact url: https://www.houstonchronicle.com/news/houston-texas/housing/article/joy-horak-brown-new-hope-housing-profile-22210919.php
- artifact title: She helped change how Houston solves homelessness. Now she's stepping aside.
- artifact what: Houston Chronicle profile marking Horak-Brown's step back as New Hope Housing's founding President & CEO after growing the nonprofit from a 40-unit venture in the 1990s into more than 1,500 affordable apartments across 11 Houston communities, credited with pioneering the city's Housing First approach to homelessness.
- artifact theme: building an institution from a 40-unit start into a city's main answer to homelessness, then stepping aside after three decades
- artifact provenance: I was reading a Houston Chronicle piece on how Houston cut its homelessness, and it profiled you stepping aside after 30 years running New Hope Housing

### 49125787-c644-45a8-a17e-d68ad2448726
- first name: Scott
- title: Owner
- city: 
- tier: podcast
- angle: googling a topic (opened as if found while googling a topic)
- artifact url: https://www.manufacturedhomepronews.com/a-cup-of-coffee-withscott-roberts/
- artifact title: A Cup of Coffee with...Scott Roberts
- artifact what: MHProNews interview where Scott Roberts recounts his father R.C. Roberts founding the company 45 years earlier, and Scott and his siblings taking over management after their father passed away in 1998.
- artifact theme: taking over the family business after a parent's death and growing it into thousands of affordable homes
- artifact provenance: I was reading an old Manufactured Housing Industry News interview with you about taking over the company after your dad passed

### 58722c68-e803-462d-b5bb-ef83c2b1d554
- first name: Wayne
- title: Owner & President
- city: 
- tier: mentorship
- angle: googled the company (opened as if found while googling the person's field)
- artifact url: https://www.chesapeakepropmgmt.com/blog/how-chesapeake-property-management-came-to-be
- artifact title: How Chesapeake Property Management Came To Be
- artifact what: Chesapeake Property Management's own blog post on how Wayne and his wife Linda started the company in 1997, after both had spent years in Baltimore real estate (Wayne a homebuilder, Linda a corporate attorney).
- artifact theme: a husband and wife building a property management company together from a shared real estate background
- artifact provenance: I was reading the Chesapeake Property Management blog about how you and Linda started the company back in 1997

### a21358cf-9a0a-4bde-90fc-d28dd912048e
- first name: Laura
- title: Chief Executive Officer
- city: 
- tier: podcast
- angle: reading up on a topic (opened as if found while reading up on a topic)
- artifact url: https://www.westword.com/news/archway-and-laura-brudzynski-looking-to-become-major-housing-players-17816331/
- artifact title: Archway and Laura Brudzynski Looking to Become Major Housing Players
- artifact what: Denver Westword article on Laura Brudzynski leaving her 10-year role as the City of Denver's Chief Housing Officer to join nonprofit Archway Communities and help scale its affordable housing mission.
- artifact theme: leaving a decade in city government to scale affordable housing from the nonprofit side
- artifact provenance: I was reading a Denver Westword piece on you leaving the city's Chief Housing Officer role to join Archway Communities

### c7e0f008-258e-4e96-9e9a-229d39db9e4c
- first name: Lauri
- title: President
- city: 
- tier: mentorship
- angle: chatgpt (opened as if found via an AI chat search)
- artifact url: https://linkedin.com/in/lauri-gibson-16b9241b7
- artifact title: lauri gibson
- artifact what: Her linkedin profile shows she has been President of Centerstone Management Corp since April 1988, 38 years and 5 months, the whole life of the company.
- artifact theme: staying at the helm of the same company since the very start, decades of running one shop
- artifact provenance: looked her up on linkedin

This batch has 5 people; your people array must have exactly 5 entries with these keys: 008cce61-ce43-470e-a4a8-b7a1c74a1d20, 49125787-c644-45a8-a17e-d68ad2448726, 58722c68-e803-462d-b5bb-ef83c2b1d554, a21358cf-9a0a-4bde-90fc-d28dd912048e, c7e0f008-258e-4e96-9e9a-229d39db9e4c.

Respond with JSON matching this schema exactly:
```json
{"stage":"write","batch":1,"people":[{"key":"","angle":"","hook":"","evidence":"finding · url","topic":""}]}
```

Write the JSON to: /Users/lukaeric/.superset/projects/gtm-hub/tools/research/runs/2026-10-06-into-hooks/responses/write-01.json
Write that JSON file and nothing else.