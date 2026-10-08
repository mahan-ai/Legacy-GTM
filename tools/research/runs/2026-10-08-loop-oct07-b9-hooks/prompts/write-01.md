Read ~/.claude/skills/outreach-hooks/SKILL.md and ~/.claude/skills/human-copy/SKILL.md in full before answering.

Write ONE hook per person, 30 to 45 words, shaped [provenance] + [the thing, one light phrase] + [invite framed around the GENERALIZED theme]. Lowercase the first word (the template is "{{firstName}}, {{outreach_hook}}"). No em dashes. Never name the company. End on the invite. Mentorship-tier people get the casual company-level phrasing, not a fabricated artifact.

### 12d2c95d-ad01-41c9-9c4e-e3ceb32fa3c3
- first name: Scott
- title: CEO
- city: 
- tier: podcast
- angle: googling a topic (opened as if found while googling a topic)
- artifact url: https://www.yourmetropolitan.com/about-us/
- artifact title: About Metropolitan | Philadelphia Suburbs Multifamily Rentals
- artifact what: 43-year-old family multifamily operator built on pride of ownership and resident-focused management
- artifact theme: longevity and a pride-of-ownership culture across four decades of running the same company
- artifact provenance: found on the company's own about page

### 23d4487b-62a8-48fc-b4b3-d5b5b557c559
- first name: Les
- title: Owner
- city: 
- tier: podcast
- angle: chatgpt (opened as if found via an AI chat search)
- artifact url: https://www.linkedin.com/in/les-claxton-630032a8
- artifact title: Les Claxton - Owner at Palm Property Management - LinkedIn
- artifact what: Owner at Palm Property Management, a native of Savannah, Georgia, graduated from Benedictine Military School in 1998
- artifact theme: a homegrown Savannah operator whose roots in the local community predate the business
- artifact provenance: found his LinkedIn profile

### 4b51b930-133c-44ce-bf65-fb289d0f3d7c
- first name: Mariana
- title: Interim Chief Executive Officer
- city: 
- tier: mentorship
- angle: looking for guests (opened as if found while scouting podcast guests)
- artifact url: https://www.multifamilyexecutive.com/design-development/mfe-awards/eagle-property-capitals-mariana-robina-drives-growth_o
- artifact title: Eagle Property Capital's Mariana Robina Drives Growth
- artifact what: Joined Eagle Property Capital as its first employee in 2013 straight out of a chemical engineering degree and made VP within a year; grew up around real estate in Mexico through her family before moving into US multifamily investing
- artifact theme: a fast rise to executive leadership built on an unconventional background and family roots in the industry
- artifact provenance: an industry trade-press profile found while researching Vidalta/Eagle Property Capital leadership

### 8a048282-6ddc-4036-869a-d82ccd413eba
- first name: Whitney
- title: Chief Executive Officer and Owner
- city: 
- tier: mentorship
- angle: googled the company (opened as if found while googling the person's field)
- artifact url: https://www.cresmanagement.com/Employee-Directory/Whitney-Greaves?empId=2559
- artifact title: Our Team
- artifact what: Owner/CEO who spent sixteen years as Managing Director at Paladin Realty Partners overseeing joint-venture multifamily and hotel investments before joining CRES (via JTL Investments) in 2012
- artifact theme: an institutional real-estate fund executive who became the owner-operator of her own regional property management company
- artifact provenance: found on CRES Management's own employee-directory bio page

This batch has 4 people; your people array must have exactly 4 entries with these keys: 12d2c95d-ad01-41c9-9c4e-e3ceb32fa3c3, 23d4487b-62a8-48fc-b4b3-d5b5b557c559, 4b51b930-133c-44ce-bf65-fb289d0f3d7c, 8a048282-6ddc-4036-869a-d82ccd413eba.

Respond with JSON matching this schema exactly:
```json
{"stage":"write","batch":1,"people":[{"key":"","angle":"","hook":"","evidence":"finding · url","topic":""}]}
```

Write the JSON to: /private/tmp/claude-501/-Users-lukaeric--superset-projects-gtm-hub/d67b67e4-73e7-48d3-a66b-5b1f1e45e542/scratchpad/wt-b9/tools/research/runs/2026-10-08-loop-oct07-b9-hooks/responses/write-01.json
Write that JSON file and nothing else.