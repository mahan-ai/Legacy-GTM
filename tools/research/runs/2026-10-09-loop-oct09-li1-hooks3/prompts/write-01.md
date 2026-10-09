Read ~/.claude/skills/outreach-hooks/SKILL.md and ~/.claude/skills/human-copy/SKILL.md in full before answering.

Write ONE hook per person, 30 to 45 words, shaped [provenance] + [the thing, one light phrase] + [invite framed around the GENERALIZED theme]. Lowercase the first word (the template is "{{firstName}}, {{outreach_hook}}"). No em dashes. Never name the company. End on the invite. Mentorship-tier people get the casual company-level phrasing, not a fabricated artifact.

### 3aaa1d62-6f61-48e9-9071-e2a1b4c691b7
- first name: Gabriel
- title: Partner - BODE Development
- city: 
- tier: podcast
- angle: googled the company (opened as if found while googling the person's field)
- artifact url: https://washingtonian.com/2015/07/15/washingtonians-top-real-estate-agents-gabriel-deukmaji/
- artifact title: Washingtonian's Top Real Estate Agents: Gabriel Deukmaji
- artifact what: Washingtonian named Gabriel one of the area's top real estate agents, crediting his finance background (Magna Cum Laude, Virginia Tech, Finance-Investment Risk Management) and his instinct for using the right renovations to get clients the best value on a home.
- artifact theme: Using a finance lens on real estate decisions to pull more value out of a property than a straight sale would.
- artifact provenance: Named by a third-party publication (Washingtonian), not self-reported; his LinkedIn confirms the current Partner - BODE Development role at BODE LLC in Arlington, VA, matching the target company and title exactly.

### 78a80b03-4f45-480d-9f7f-cc8e5fced626
- first name: Joseph
- title: Co-founder, General Partner
- city: 
- tier: podcast
- angle: chatgpt (opened as if found via an AI chat search)
- artifact url: https://technest.transistor.fm/episodes/its-all-about-the-people-in-property-management-with-joe-polverari-co-founder-of-pure-property-management
- artifact title: Tech Nest: The Proptech Podcast - It's All About the People in Property Management with Joe Polverari, Co-founder of PURE Property Management
- artifact what: Joe went on Tech Nest as co-founder of PURE Property Management to talk about building the company and why an accomplished fintech entrepreneur chose to bring tech discipline into an old-school industry like property management.
- artifact theme: Betting that an outsider's operating discipline (fintech, data, process) can transform an industry that technology has historically underserved.
- artifact provenance: Direct podcast guest appearance naming him as co-founder of PURE Property Management - exact title and company match; corroborated by his own LinkedIn post describing launching PURE with Mike Catalano five years earlier.

### 7ddfdf57-b204-44ba-8155-5caffa74dc1c
- first name: Laura
- title: Regional Director of Operations
- city: 
- tier: podcast
- angle: googling a topic (opened as if found while googling a topic)
- artifact url: https://linkedin.com/in/laurarealtorschulte
- artifact title: Laura Schulte - Regional Director of Operations at PURE HomeRiver
- artifact what: Her own LinkedIn profile describes 14+ years transforming property management, a seat on the NARPM Minnesota board, and leading PURE's Twin Cities office with a focus on operational excellence for owners and residents.
- artifact theme: Treating operational discipline, not just deal volume, as the lever that scales a property management business.
- artifact provenance: Self-authored LinkedIn profile; title and company match target exactly, and theorg.com independently corroborates the Regional Director of Operations role at PURE since October 2023.

### adc843a5-f6b6-4cf4-acea-3b76e45ee572
- first name: James
- title: Stevens Realty Owner
- city: 
- tier: podcast
- angle: looking for guests (opened as if found while scouting podcast guests)
- artifact url: https://www.linkedin.com/posts/james-stevens-39921168_handyman-vendor-joinourteam-activity-7386925404756029441-hKIL
- artifact title: Join the Stevens Realty Team as a Vendor!
- artifact what: James posted that Stevens Realty was expanding and recruiting subcontractors, maintenance pros, and cleaners to support a portfolio that had grown past 2,500 rental properties across Middle Tennessee and Lawton, Oklahoma.
- artifact theme: Growing the vendor bench ahead of the portfolio, so maintenance capacity never becomes the bottleneck on growth.
- artifact provenance: Self-authored LinkedIn post naming Stevens Realty directly and a specific portfolio count (2,500 properties); his LinkedIn profile independently confirms Owner at Stevens Realty in Cookeville, TN, matching the target exactly.

This batch has 4 people; your people array must have exactly 4 entries with these keys: 3aaa1d62-6f61-48e9-9071-e2a1b4c691b7, 78a80b03-4f45-480d-9f7f-cc8e5fced626, 7ddfdf57-b204-44ba-8155-5caffa74dc1c, adc843a5-f6b6-4cf4-acea-3b76e45ee572.

Respond with JSON matching this schema exactly:
```json
{"stage":"write","batch":1,"people":[{"key":"","angle":"","hook":"","evidence":"finding · url","topic":""}]}
```

Write the JSON to: /Users/lukaeric/.superset/projects/gtm-hub/tools/research/runs/2026-10-09-loop-oct09-li1-hooks3/responses/write-01.json
Write that JSON file and nothing else.