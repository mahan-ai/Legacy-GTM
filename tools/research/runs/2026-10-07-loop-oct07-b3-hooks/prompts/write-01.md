Read ~/.claude/skills/outreach-hooks/SKILL.md and ~/.claude/skills/human-copy/SKILL.md in full before answering.

Write ONE hook per person, 30 to 45 words, shaped [provenance] + [the thing, one light phrase] + [invite framed around the GENERALIZED theme]. Lowercase the first word (the template is "{{firstName}}, {{outreach_hook}}"). No em dashes. Never name the company. End on the invite. Mentorship-tier people get the casual company-level phrasing, not a fabricated artifact.

### 6c6301c6-3353-48c9-864b-8790c49f88ea
- first name: Michael
- title: President / Owner
- city: 
- tier: podcast
- angle: googling a topic (opened as if found while googling a topic)
- artifact url: https://weststarmanagement.com/michael-hayutin/
- artifact title: Michael Hayutin - Weststar Property Management
- artifact what: His own company bio describes him as a principal who has led acquisition, leasing and management deals that made Weststar a recognized leader in the Denver metro commercial real estate market.
- artifact theme: building a family-run commercial real estate firm into a market leader over decades
- artifact provenance: reading the weststar management about/team page

### 6e97a8e2-a8a3-47f8-9247-e838a69cd6c4
- first name: Preston
- title: Managing Partner
- city: 
- tier: podcast
- angle: chatgpt (opened as if found via an AI chat search)
- artifact url: https://investorfinancingpodcast.com/multifamily-developer-author-and-speaker-preston-byrd/
- artifact title: Multifamily Developer, Author and Speaker Preston Byrd - Investor Financing Podcast
- artifact what: Guested on the Investor Financing Podcast talking about starting from humble beginnings and building a multifamily development business, now 6,000+ units across the southeastern US, from scratch.
- artifact theme: building something significant out of modest beginnings, the long growth game in real estate
- artifact provenance: googling multifamily developers and finding his podcast guest appearance

### 90496fcc-f5db-471c-a1bd-d6f6cdbf170e
- first name: Yoni
- title: Managing Partner
- city: 
- tier: mentorship
- angle: looking for guests (opened as if found while scouting podcast guests)
- artifact url: https://www.nevadaappeal.com/news/2023/may/16/tax-credits-key-to-reno-nevada-affordable-housing-project/
- artifact title: Tax credits key to affordable housing project
- artifact what: Quoted explaining how a $3M state LIHTC credit and a $28.5M Home Means Nevada tax credit were what let the Ridge at Sun Valley affordable housing project in Reno get built after it nearly died in planning.
- artifact theme: creative capital stacking that makes an affordable housing project pencil when it otherwise wouldn't
- artifact provenance: reading up on affordable housing financing in Nevada and finding the Nevada Appeal piece

### c7d2c412-c97a-4092-922c-cbb5ffb79118
- first name: Kyle
- title: President
- city: 
- tier: mentorship
- angle: reading up on a topic (opened as if found while reading up on a topic)
- artifact url: https://www.losangelespropertymanagementgroup.com/kyle-crown-globe-st/
- artifact title: Kyle Crown in GlobeSt
- artifact what: Featured in GlobeSt's Multifamily Fall 2023 coverage, saying the challenge shifted from staffing to vacancies and predicting that vacancy pressure would still be the big issue by the conference in October.
- artifact theme: reading where the market is actually heading before everyone else catches up
- artifact provenance: reading the LAPMG site and finding their writeup of his GlobeSt feature

### e6dc65ab-ba9e-4892-873b-2275d540f8af
- first name: Michael
- title: Company Founders
- city: 
- tier: podcast
- angle: googled the company (opened as if found while googling the person's field)
- artifact url: https://www.wilkinsonpm.com/our-team/
- artifact title: Our Team - Wilkinson Property Management of Fredericksburg
- artifact what: Their own team page tells how in 1991 Sandra, a real estate broker, and Michael Fogarty, a mortgage broker, combined their talents to start Wilkinson PM during a down real estate market.
- artifact theme: two people combining different skillsets to build a company out of a down market
- artifact provenance: reading the wilkinson property management about/team page

This batch has 5 people; your people array must have exactly 5 entries with these keys: 6c6301c6-3353-48c9-864b-8790c49f88ea, 6e97a8e2-a8a3-47f8-9247-e838a69cd6c4, 90496fcc-f5db-471c-a1bd-d6f6cdbf170e, c7d2c412-c97a-4092-922c-cbb5ffb79118, e6dc65ab-ba9e-4892-873b-2275d540f8af.

Respond with JSON matching this schema exactly:
```json
{"stage":"write","batch":1,"people":[{"key":"","angle":"","hook":"","evidence":"finding · url","topic":""}]}
```

Write the JSON to: /Users/lukaeric/.superset/projects/gtm-hub/tools/research/runs/2026-10-07-loop-oct07-b3-hooks/responses/write-01.json
Write that JSON file and nothing else.