Read ~/.claude/skills/outreach-hooks/SKILL.md and ~/.claude/skills/human-copy/SKILL.md in full before answering.

Write ONE hook per person, 30 to 45 words, shaped [provenance] + [the thing, one light phrase] + [invite framed around the GENERALIZED theme]. Lowercase the first word (the template is "{{firstName}}, {{outreach_hook}}"). No em dashes. Never name the company. End on the invite. Mentorship-tier people get the casual company-level phrasing, not a fabricated artifact.

### 06ef4ccf-94df-464e-aeba-0cd61f2534c4
- first name: Steve
- title: Managing Partner, Broker-in-Charge
- city: 
- tier: podcast
- angle: looking for guests (opened as if found while scouting podcast guests)
- artifact url: https://www.thecolumbiastar.com/articles/real-estate-38/
- artifact title: The Wolfe Company and Preferred Properties announce merger
- artifact what: A Columbia Star piece says Dana and Jack Wolfe of the Wolfe Company and Steve Taylor of Preferred Properties merged into Wolfe and Taylor, with Taylor taking property management while the Wolfes kept sales. Taylor and Dana Wolfe were Spring Valley classmates and later college roommates.
- artifact theme: merging two long-running local shops and taking the property management side of the new firm
- artifact provenance: googling Wolfe and Taylor in Columbia and finding an old Columbia Star piece on the merger

### 19cb6201-7fc8-4e44-991a-72bf6fe8de4b
- first name: Devon
- title: President, SureWay PA / Director of Business Development & Marketing
- city: 
- tier: mentorship
- angle: googled the company (opened as if found while googling the person's field)
- artifact url: https://delcolocal.com/local-businesses/real-estate-construction/sureway-property-management/
- artifact title: SureWay Property Management - Delco Local
- artifact what: A Delco Local profile says Devon Eckman, President of SureWay PA and Director of Business Development, has worked in real estate and property management since 2006, joined SureWay in 2017, and oversees suburban Philadelphia including the Main Line. It says that lets her relate to the agent, the owner and tenant, and the property manager.
- artifact theme: seeing property management from every seat, the agent, the owner, and the manager
- artifact provenance: reading a Delco Local profile of property managers in Media and Delaware County

### 36d07c9c-b064-4c29-bf31-c99aac7de70d
- first name: Joel
- title: Chief Executive Officer
- city: 
- tier: podcast
- angle: reading up on a topic (opened as if found while reading up on a topic)
- artifact url: https://therealdeal.com/people/kestenbaums/
- artifact title: Louis and Joel Kestenbaum - The Real Deal
- artifact what: The Real Deal profiles Louis and Joel Kestenbaum as the father-son team behind Fortis, chairman and president and CEO, from a Class A office portfolio into Brooklyn waterfront condos, including the troubled Seaport tower and Olympia Dumbo as the crown jewel.
- artifact theme: a father and son building a development firm over two decades, from offices into ambitious condos
- artifact provenance: reading The Real Deal profile of the Kestenbaums while looking up Brooklyn developers

### a33e0fd5-4dcb-4af4-b88c-07cd03cb1c6b
- first name: Mike
- title: Co-Owner
- city: 
- tier: podcast
- angle: rabbit hole on a topic (opened as if found deep in a research rabbit hole)
- artifact url: https://businessden.com/project-at-edge-of-rino-set-to-mix-for-sale-townhomes-apartment-building/
- artifact title: Project at edge of RiNo set to mix for-sale townhomes, apartment building
- artifact what: In a BusinessDen story, Mike Zakhem of Zakhem Real Estate Group says a RiNo project with for-sale live-work townhomes in front of an apartment building is a fusion of the townhomes and apartment buildings he and his brother John had been building separately.
- artifact theme: putting for-sale homes and rental apartments on the same site
- artifact provenance: reading a BusinessDen story on a RiNo project and finding Mike Zakhem quoted

### d66cc850-0315-4c09-ae37-27c6288a281b
- first name: Jim
- title: Principal
- city: 
- tier: mentorship
- angle: googling a topic (opened as if found while googling a topic)
- artifact url: https://www.lumapm.com/team/jim-mattingly
- artifact title: Jim Mattingly, Principal | LUMA Residential
- artifact what: LUMA's team bio says Jim Mattingly founded the firm in 1984 after nine years in Colorado and Texas, having worked up through maintenance, leasing, on-site management, marketing, finance, construction, renovation, and brokerage.
- artifact theme: learning every job in an apartment community before starting the company
- artifact provenance: reading LUMA Residential's team bio for Jim Mattingly

### dc7bc169-765d-437c-904d-1abed48392ed
- first name: Jason
- title: President & Co-Founder
- city: 
- tier: mentorship
- angle: chatgpt (opened as if found via an AI chat search)
- artifact url: https://the-entrepreneurial-journey.zencast.website/episodes/from-broker-to-builder-the-entrepreneurial-journey
- artifact title: From Broker to Builder | The Entrepreneurial Journey
- artifact what: On The Entrepreneurial Journey, Dave Wescott interviews Jason Kono, co-founder of Pilot Capital, about going from a 9-unit Seattle apartment deal in his 20s, funded by friends and family, to a portfolio past 1,300 units and a conservative, investor-first approach.
- artifact theme: the long game from a first small friends-and-family deal to a real portfolio
- artifact provenance: listening to his episode of The Entrepreneurial Journey with Dave Wescott

This batch has 6 people; your people array must have exactly 6 entries with these keys: 06ef4ccf-94df-464e-aeba-0cd61f2534c4, 19cb6201-7fc8-4e44-991a-72bf6fe8de4b, 36d07c9c-b064-4c29-bf31-c99aac7de70d, a33e0fd5-4dcb-4af4-b88c-07cd03cb1c6b, d66cc850-0315-4c09-ae37-27c6288a281b, dc7bc169-765d-437c-904d-1abed48392ed.

Respond with JSON matching this schema exactly:
```json
{"stage":"write","batch":1,"people":[{"key":"","angle":"","hook":"","evidence":"finding · url","topic":""}]}
```

Write the JSON to: /workspace/tools/research/runs/2026-10-13-cursor-oct13-b1-hooks/responses/write-01.json
Write that JSON file and nothing else.