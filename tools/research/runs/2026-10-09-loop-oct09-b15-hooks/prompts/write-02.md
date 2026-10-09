Read ~/.claude/skills/outreach-hooks/SKILL.md and ~/.claude/skills/human-copy/SKILL.md in full before answering.

Write ONE hook per person, 30 to 45 words, shaped [provenance] + [the thing, one light phrase] + [invite framed around the GENERALIZED theme]. Lowercase the first word (the template is "{{firstName}}, {{outreach_hook}}"). No em dashes. Never name the company. End on the invite. Mentorship-tier people get the casual company-level phrasing, not a fabricated artifact.

Sales-tier people (tier: sales) are LinkedIn sales picks. Their hook is one personal line of 30 to 45 words, [provenance] + [the thing, one light phrase], and it ends on the thing: NO invite and NO ask, never a question, never a pitch, never a mention of AI, tours, the offer or the podcast. It sits alone between "{{first_name}}," and the fixed message, which carries the proof and the ask ("Carroll, the Atlanta apartment operator, booked 40% of its tours with an ai assistant that answered every call. ... Want me to send a short video of it booking a tour?"). With no real artifact (artifact kind none), use the no-artifact linkedin form, e.g. "i was looking for property management operators in <city> and found you on linkedin." (it may be shorter than 30 words), worded differently for each person. Sender voice comes from the pick's campaign id: '-mahan-' sends from Mahan's LinkedIn, so the hook speaks as Mahan and never tells Luka's own story; '-luka-' speaks as Luka. Same voice rules as every hook: first word lowercase, no em or en dashes, never name their company, never a discovery verb.

### c0da57d0-69f8-49ef-bbcd-ef0465c22782
- first name: Richard
- title: Eecutive Vice President/CFO
- city: 
- tier: mentorship
- angle: chatgpt (opened as if found via an AI chat search)
- artifact url: 
- artifact title: 
- artifact what: 
- artifact theme: 
- artifact provenance: 

### c6417768-dd57-452c-99c1-97994ef668f2
- first name: John
- title: Director of Operations
- city: 
- tier: podcast
- angle: reading up on a topic (opened as if found while reading up on a topic)
- artifact url: https://www.multifamilypress.com/categories/new-hires-promotions/rkw-residential-promotes-john-demario-to-regional-vice-president
- artifact title: RKW RESIDENTIAL Promotes John DeMario to Regional Vice President
- artifact what: Press release announcing DeMario's promotion to Regional Vice President at his prior firm, RKW Residential, overseeing a portfolio across the Carolinas and Missouri after 17 years in property management.
- artifact theme: earning a multi-state leadership role after two decades building up through property management
- artifact provenance: found an industry press release on multifamilypress.com while researching his career history

### dd4eeecd-f524-4190-982e-e29d7df729e5
- first name: Ron
- title: Senior Vice President Operations
- city: 
- tier: podcast
- angle: looking for guests (opened as if found while scouting podcast guests)
- artifact url: https://www.linkedin.com/posts/stacy-bodette_today-was-merry-bright-with-westminster-activity-7265088235108712449-uhUX
- artifact title: Today was Merry & Bright with Westminster Company in Fayetteville, NC!
- artifact what: A LinkedIn post about a Westminster Company holiday gathering in Fayetteville, NC celebrating staff tenure from 5 to 38 years, tagging Ron Cagno among the team.
- artifact theme: a close-knit team with deep tenure in affordable housing management
- artifact provenance: found a LinkedIn post about a Westminster Company team event while researching their leadership

### e225121f-c4e3-4306-a626-fedc8884bee3
- first name: Richard
- title: Senior Vice President, Head of Operations
- city: 
- tier: sales
- angle: googling a topic (opened as if found while googling a topic)
- artifact url: 
- artifact title: 
- artifact what: 
- artifact theme: 
- artifact provenance: 

### e693857f-944d-4f71-998f-5946282f9dea
- first name: Craig
- title: Principal, CEO & President
- city: 
- tier: sales
- angle: googled the company (opened as if found while googling the person's field)
- artifact url: https://craigdhanson.com/about/
- artifact title: Craig D. Hanson: Entrepreneur & Faith-Based Business Leader
- artifact what: Craig's personal bio describing how he took over the family's property management business (founded 1976) as a teenager working maintenance, earned his CPM and RPA credentials, and assumed full leadership when his father's health forced him to step back.
- artifact theme: a family business leadership handoff forced by a health crisis
- artifact provenance: found his personal bio site while researching Weigand-Omega's leadership

### eddf9978-eb70-4aad-b983-9bc53a3160ac
- first name: Leah
- title: Vice President of Residential Operations
- city: 
- tier: sales
- angle: linkedin feed (opened as if the post surfaced in a linkedin feed)
- artifact url: https://www.linkedin.com/posts/omegamanagementgroup_leah-thibault-has-worked-in-the-property-activity-7477468560361967616-YzCJ
- artifact title: Leah Thibault has worked in the property management business since 1998
- artifact what: A company LinkedIn feature describing how Thibault started as a floating leasing consultant in 1998 and worked her way up through Property Manager, Area Manager, and Regional Manager to her current VP role at Omega Management Group.
- artifact theme: climbing from entry-level leasing to a VP role over a 25+ year career
- artifact provenance: found an Omega Management Group LinkedIn post about her career while researching Weigand-Omega's leadership

This batch has 6 people; your people array must have exactly 6 entries with these keys: c0da57d0-69f8-49ef-bbcd-ef0465c22782, c6417768-dd57-452c-99c1-97994ef668f2, dd4eeecd-f524-4190-982e-e29d7df729e5, e225121f-c4e3-4306-a626-fedc8884bee3, e693857f-944d-4f71-998f-5946282f9dea, eddf9978-eb70-4aad-b983-9bc53a3160ac.

Respond with JSON matching this schema exactly:
```json
{"stage":"write","batch":2,"people":[{"key":"","angle":"","hook":"","evidence":"finding · url","topic":""}]}
```

Write the JSON to: /Users/lukaeric/.superset/projects/gtm-hub/tools/research/runs/2026-10-09-loop-oct09-b15-hooks/responses/write-02.json
Write that JSON file and nothing else.