Read ~/.claude/skills/outreach-hooks/SKILL.md and ~/.claude/skills/human-copy/SKILL.md in full before answering.

Write ONE hook per person, 30 to 45 words, shaped [provenance] + [the thing, one light phrase] + [invite framed around the GENERALIZED theme]. Lowercase the first word (the template is "{{firstName}}, {{outreach_hook}}"). No em dashes. Never name the company. End on the invite. Mentorship-tier people get the casual company-level phrasing, not a fabricated artifact.

Sales-tier people (tier: sales) are LinkedIn sales picks. Their hook is one personal line of 30 to 45 words, [provenance] + [the thing, one light phrase], and it ends on the thing: NO invite and NO ask, never a question, never a pitch, never a mention of AI, tours, the offer or the podcast. It sits alone between "{{first_name}}," and the fixed message, which carries the proof and the ask ("Carroll, the Atlanta apartment operator, booked 40% of its tours with an ai assistant that answered every call. ... Want me to send a short video of it booking a tour?"). With no real artifact (artifact kind none), use the no-artifact linkedin form, e.g. "i was looking for property management operators in <city> and found you on linkedin." (it may be shorter than 30 words), worded differently for each person. Sender voice comes from the pick's campaign id: '-mahan-' sends from Mahan's LinkedIn, so the hook speaks as Mahan and never tells Luka's own story; '-luka-' speaks as Luka. Same voice rules as every hook: first word lowercase, no em or en dashes, never name their company, never a discovery verb.

### c077107c-8d5b-4fb9-9230-6a737e36b49f
- first name: Tina
- title: Principal and President
- city: 
- tier: podcast
- angle: chatgpt (opened as if found via an AI chat search)
- artifact url: https://palladiumres.com/the-palladium-team/tina-christiansen/
- artifact title: Tina Christiansen | Palladium Real Estate Services
- artifact what: Palladium's team bio says Tina Christiansen started as a leasing consultant, became a vice president at Pinnacle running about 8,000 units in Washington, and is now president and managing partner, focused on growing the next group of managers.
- artifact theme: coming up from the leasing desk and then growing the next managers
- artifact provenance: her bio on the Palladium team page

### ee4f6481-a3cb-439c-8108-298b424dfbd1
- first name: Madison
- title: Director of Commercial Leasing
- city: 
- tier: sales
- angle: googling a topic (opened as if found while googling a topic)
- artifact url: https://www.showcase.com/p/madison-rogers/4885003/
- artifact title: Madison Rogers - Commercial Real Estate Listings
- artifact what: Madison Rogers's Showcase bio says his priority is the best-fit retail tenants, that he leases centers from Wilmington to Rehoboth and into Maryland, and that he started a Developers Networking Group in 2015.
- artifact theme: tenant mix as the long game of a retail portfolio
- artifact provenance: his Showcase broker bio

### f4bc6e6e-86d2-41f7-9603-da753dae8308
- first name: Mark
- title: Executive Vice President Leasing and Development
- city: 
- tier: podcast
- angle: looking for guests (opened as if found while scouting podcast guests)
- artifact url: https://www.columbusjewishnews.com/differencemakers/2025_difference_makers/mark-s-ungar/article_f690e0df-e0ac-4d40-be6b-ec1a4b785869.html
- artifact title: Mark S. Ungar | 2025 Difference Makers
- artifact what: An October 2025 Columbus Jewish News profile of Mark Ungar, then immediate past president of the Jewish Community Center of Greater Columbus, quotes him on leading an $11 million campaign for a pickleball facility and pool, and on why the volunteer work matters when a eulogy mentions the center. It lists him as executive vice president of Schottenstein Property Group.
- artifact theme: why an operator still takes on a community capital campaign
- artifact provenance: a Columbus Jewish News Difference Makers profile

This batch has 3 people; your people array must have exactly 3 entries with these keys: c077107c-8d5b-4fb9-9230-6a737e36b49f, ee4f6481-a3cb-439c-8108-298b424dfbd1, f4bc6e6e-86d2-41f7-9603-da753dae8308.

Respond with JSON matching this schema exactly:
```json
{"stage":"write","batch":2,"people":[{"key":"","angle":"","hook":"","evidence":"finding · url","topic":""}]}
```

Write the JSON to: /workspace/tools/research/runs/2026-10-14-cursor-oct14a-b1-hooks/responses/write-02.json
Write that JSON file and nothing else.