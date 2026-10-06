Read ~/.claude/skills/outreach-hooks/SKILL.md and ~/.claude/skills/human-copy/SKILL.md in full before answering.

Write ONE hook per person, 30 to 45 words, shaped [provenance] + [the thing, one light phrase] + [invite framed around the GENERALIZED theme]. Lowercase the first word (the template is "{{firstName}}, {{outreach_hook}}"). No em dashes. Never name the company. End on the invite. Mentorship-tier people get the casual company-level phrasing, not a fabricated artifact.

### 0aaa1f46-4dd4-4708-9db9-00447f34966f
- first name: Greg
- title: COO
- city: 
- tier: podcast
- angle: googled the company (opened as if found while googling the person's field)
- artifact url: https://www.pmcpropertygroup.com/corporate/team-members/greg-webster
- artifact title: Greg Webster | PMC Property Group Apartments
- artifact what: Company bio: Greg Webster, COO of PMC Property Group (125+ properties, 13 cities, $3.5B+ aggregate value), spent 18 years in commercial real estate banking before joining PMC in 2000.
- artifact theme: Crossing over from financing buildings to actually running them.
- artifact provenance: Found on PMC Property Group's own team page (pmcpropertygroup.com).

### 2d65fcf5-21d6-438c-8d39-9e33ad244d43
- first name: Jonathan
- title: President
- city: 
- tier: podcast
- angle: chatgpt (opened as if found via an AI chat search)
- artifact url: https://linkedin.com/in/jonathanpdenton
- artifact title: jonathan d.
- artifact what: LinkedIn profile: President of TAM Residential (since Apr 2026), after Senior Vice President at Related Companies (2023-2026), Managing Director at Cortland (2017-2023), and Regional Vice President at PeakMade Real Estate (2013-2017).
- artifact theme: A career built running operations at some of the biggest multifamily operators in the country before taking the top job at your own shop.
- artifact provenance: His own LinkedIn profile.

### 2d7db72d-9526-4929-b4bd-dad25b9ce63d
- first name: Clint
- title: Principal, Regional Vice President, Asset Management
- city: 
- tier: mentorship
- angle: googling a topic (opened as if found while googling a topic)
- artifact url: https://linkedin.com/in/clint-thomas-1a2a2564
- artifact title: clint thomas
- artifact what: LinkedIn profile: 26+ years in property management, has held the role of 'National Portfolio Trouble Shooter' among others, with prior Regional VP roles at Capstone Real Estate Services, Berkshire Property Advisors (sold to CNC Investments), and Simpson Property Group before Portico PM (14+ years, since 2012).
- artifact theme: Being the fixer called in, firm after firm, whenever a portfolio is in trouble.
- artifact provenance: His own LinkedIn profile.

### 4a373773-b5f8-4be9-8230-48ee1761b2cc
- first name: Bernstein
- title: Owner
- city: 
- tier: mentorship
- angle: their about page (opened as if found on their own about page)
- artifact url: https://www.loopnet.com/company/lbpm/sherman-oaks-ca/km9qgb9l/
- artifact title: LBPM - Sherman Oaks, CA
- artifact what: Company history: LB Property Management was founded in 1989 by Robert Lopata (President) and Gregg Bernstein, CPA (CFO), starting with one client and a small group of apartment buildings, and has grown into one of the top management firms in Southern California.
- artifact theme: Starting with one client and a handful of buildings, and building it into one of the top firms in the region.
- artifact provenance: Company profile on LoopNet.

### 5afdec18-cead-4b91-af9c-f9dcb8d1f30d
- first name: S.
- title: Director of Operations
- city: 
- tier: podcast
- angle: rabbit hole on a topic (opened as if found deep in a research rabbit hole)
- artifact url: https://www.baymgmtgroup.com/property-management-company-in-arlington/
- artifact title: Property Management Company Arlington | Property Managers Arlington
- artifact what: Team bio: Shannon Rigney, Director of Operations at Bay Property Management Group of Northern Virginia, over 20 years in property management, with BMG since its 2020 acquisition of PPM, holds a Virginia Real Estate Salesperson License and a DC Property Management License.
- artifact theme: Twenty-plus years in the business, now running operations for a portfolio that grew through an acquisition.
- artifact provenance: Bay Property Management Group's own team bio page.

### b5e9efb2-baa1-4a05-85c2-9a5b40f48e88
- first name: Amanda
- title: President and Co-Owner
- city: 
- tier: podcast
- angle: digging through company history (opened as if found digging through history)
- artifact url: https://www.whereumatter.com/about-us
- artifact title: ABOUT US | Renewing Management: Restoring Hope in Indiana
- artifact what: On-the-record quote from Amanda Warren, President and co-owner: she has worked in nearly every facet of the apartment industry since 1997, and describes the housing they provide as 'a sacred space for our residents.'
- artifact theme: Having worked nearly every job in the business before leading it, and still treating the housing itself as something sacred, not just inventory.
- artifact provenance: Renewing Management's own about page.

This batch has 6 people; your people array must have exactly 6 entries with these keys: 0aaa1f46-4dd4-4708-9db9-00447f34966f, 2d65fcf5-21d6-438c-8d39-9e33ad244d43, 2d7db72d-9526-4929-b4bd-dad25b9ce63d, 4a373773-b5f8-4be9-8230-48ee1761b2cc, 5afdec18-cead-4b91-af9c-f9dcb8d1f30d, b5e9efb2-baa1-4a05-85c2-9a5b40f48e88.

Respond with JSON matching this schema exactly:
```json
{"stage":"write","batch":1,"people":[{"key":"","angle":"","hook":"","evidence":"finding · url","topic":""}]}
```

Write the JSON to: /Users/lukaeric/.superset/projects/gtm-hub/tools/research/runs/2026-10-06-e2e-0915-hooks/responses/write-01.json
Write that JSON file and nothing else.