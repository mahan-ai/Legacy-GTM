Read ~/.claude/skills/outreach-hooks/SKILL.md and ~/.claude/skills/human-copy/SKILL.md in full before answering.

Write ONE hook per person, 30 to 45 words, shaped [provenance] + [the thing, one light phrase] + [invite framed around the GENERALIZED theme]. Lowercase the first word (the template is "{{firstName}}, {{outreach_hook}}"). No em dashes. Never name the company. End on the invite. Mentorship-tier people get the casual company-level phrasing, not a fabricated artifact.

Sales-tier people (tier: sales) are LinkedIn sales picks. Their hook is one personal line of 30 to 45 words, [provenance] + [the thing, one light phrase], and it ends on the thing: NO invite and NO ask, never a question, never a pitch, never a mention of AI, tours, the offer or the podcast. It sits alone between "{{first_name}}," and the fixed message, which carries the proof and the ask ("Carroll, the Atlanta apartment operator, booked 40% of its tours with an ai assistant that answered every call. ... Want me to send a short video of it booking a tour?"). With no real artifact (artifact kind none), use the no-artifact linkedin form, e.g. "i was looking for property management operators in <city> and found you on linkedin." (it may be shorter than 30 words), worded differently for each person. Sender voice comes from the pick's campaign id: '-mahan-' sends from Mahan's LinkedIn, so the hook speaks as Mahan and never tells Luka's own story; '-luka-' speaks as Luka. Same voice rules as every hook: first word lowercase, no em or en dashes, never name their company, never a discovery verb.

### f4591824-c9a8-443f-a2c9-866dffe02553
- first name: Kaitlyn
- title: Director of Commercial Operations
- city: 
- tier: sales
- angle: googling a topic (opened as if found while googling a topic)
- artifact url: 
- artifact title: 
- artifact what: 
- artifact theme: 
- artifact provenance: 

### f5baa625-f718-4cb3-afe0-3fe36b277db4
- first name: Tami
- title: CEO/Executive Director
- city: 
- tier: podcast
- angle: chatgpt (opened as if found via an AI chat search)
- artifact url: https://ccm-perf-debug-may28.newspackstaging.com/2023/11/03/metro-west-housing-solutions-awarded-for-49-years-of-service-to-the-lakewood-community/
- artifact title: Metro West Housing Solutions awarded for 49 years of service to the Lakewood community
- artifact what: Jeffco Transcript reported that Tami Fischer, CEO of Metro West Housing Solutions, accepted the Legacy Award at the West Colfax Lately luncheon, recognizing the organization's 49 years and 19 total affordable housing developments built in Lakewood under her leadership.
- artifact theme: being recognized for decades of sustained commitment to building affordable housing in one community
- artifact provenance: googling Lakewood Colorado affordable housing awards

### f5f0ca9d-c0d5-4a96-8e94-f335736e6792
- first name: JJ
- title: Chief Operating Officer
- city: 
- tier: podcast
- angle: looking for guests (opened as if found while scouting podcast guests)
- artifact url: https://vinnews.com/2015/10/12/brooklyn-ny-orthodox-jewish-real-estate-magnate-plans-to-go-public-with-some-of-his-properties/
- artifact title: Brooklyn, NY – Orthodox Jewish Real Estate Magnate Plans To Go Public With Some Of His Properties
- artifact what: JJ Bistricer and his father David revealed in a Wall Street Journal interview their plans to take part of Clipper Equity's family-owned real estate portfolio public via IPO, aiming to raise $144 million.
- artifact theme: taking a multi-generational family business public with an ambitious bet
- artifact provenance: googling Clipper Equity IPO news

This batch has 3 people; your people array must have exactly 3 entries with these keys: f4591824-c9a8-443f-a2c9-866dffe02553, f5baa625-f718-4cb3-afe0-3fe36b277db4, f5f0ca9d-c0d5-4a96-8e94-f335736e6792.

Respond with JSON matching this schema exactly:
```json
{"stage":"write","batch":2,"people":[{"key":"","angle":"","hook":"","evidence":"finding · url","topic":""}]}
```

Write the JSON to: /Users/lukaeric/.superset/projects/gtm-hub/tools/research/runs/2026-10-09-loop-oct09-b16-hooks/responses/write-02.json
Write that JSON file and nothing else.