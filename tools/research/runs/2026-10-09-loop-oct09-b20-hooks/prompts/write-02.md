Read ~/.claude/skills/outreach-hooks/SKILL.md and ~/.claude/skills/human-copy/SKILL.md in full before answering.

Write ONE hook per person, 30 to 45 words, shaped [provenance] + [the thing, one light phrase] + [invite framed around the GENERALIZED theme]. Lowercase the first word (the template is "{{firstName}}, {{outreach_hook}}"). No em dashes. Never name the company. End on the invite. Mentorship-tier people get the casual company-level phrasing, not a fabricated artifact.

Sales-tier people (tier: sales) are LinkedIn sales picks. Their hook is one personal line of 30 to 45 words, [provenance] + [the thing, one light phrase], and it ends on the thing: NO invite and NO ask, never a question, never a pitch, never a mention of AI, tours, the offer or the podcast. It sits alone between "{{first_name}}," and the fixed message, which carries the proof and the ask ("Carroll, the Atlanta apartment operator, booked 40% of its tours with an ai assistant that answered every call. ... Want me to send a short video of it booking a tour?"). With no real artifact (artifact kind none), use the no-artifact linkedin form, e.g. "i was looking for property management operators in <city> and found you on linkedin." (it may be shorter than 30 words), worded differently for each person. Sender voice comes from the pick's campaign id: '-mahan-' sends from Mahan's LinkedIn, so the hook speaks as Mahan and never tells Luka's own story; '-luka-' speaks as Luka. Same voice rules as every hook: first word lowercase, no em or en dashes, never name their company, never a discovery verb.

### d8c20d91-328f-466d-909b-709a2c8ad5bd
- first name: Melissa
- title: President
- city: 
- tier: podcast
- angle: looking for guests (opened as if found while scouting podcast guests)
- artifact url: https://www.bizjournals.com/dallas/news/2021/08/25/melissa-fisher-rise-residential-multifamily.html
- artifact title: 'We just need to build, build, build' affordable housing in North Texas, RISE Residential president says
- artifact what: Dallas Business Journal interview with Fisher about Dallas-Fort Worth's affordable-housing shortage and RISE Residential's push to build more of it.
- artifact theme: all in on solving a housing shortage by just building more of it
- artifact provenance: a Dallas Business Journal interview

### dfc21323-c164-40fc-a15f-fa58359949b6
- first name: Michael
- title: Owner
- city: 
- tier: mentorship
- angle: chatgpt (opened as if found via an AI chat search)
- artifact url: 
- artifact title: 
- artifact what: 
- artifact theme: 
- artifact provenance: 

### ee737b5a-f220-42b2-83f8-7ff23155e609
- first name: Chris
- title: President
- city: 
- tier: mentorship
- angle: googling a topic (opened as if found while googling a topic)
- artifact url: https://linkedin.com/in/chriskotarides
- artifact title: Chris Kotarides - President, Kotarides Enterprises
- artifact what: His own LinkedIn About/Experience text: after Kotarides Baking Company's Mary Jane brand, IP and sales operations were sold to Flowers Foods, he has managed the company's remaining real estate holdings as president since 2001, also consulting on sales and marketing for Flowers.
- artifact theme: turned the sale of the family's legacy bakery business into a real estate company
- artifact provenance: his own LinkedIn profile

### fe4d7648-83a9-46d4-b4be-738c2e436377
- first name: Troy
- title: Co-Founder & Principal
- city: 
- tier: sales
- angle: googled the company (opened as if found while googling the person's field)
- artifact url: https://www.realberry.com/our-story/
- artifact title: Our Story: Family Founded and Future Focused | Realberry
- artifact what: The company's own story page: Troy co-founded the business with his brother Chad in 1991, starting from a small berry stand, and has grown it into a Denver-based real estate investment, development and management firm with a portfolio valued at over $2 billion.
- artifact theme: turned a small roadside berry stand into a multibillion-dollar real estate company
- artifact provenance: the company's own 'Our Story' page

This batch has 4 people; your people array must have exactly 4 entries with these keys: d8c20d91-328f-466d-909b-709a2c8ad5bd, dfc21323-c164-40fc-a15f-fa58359949b6, ee737b5a-f220-42b2-83f8-7ff23155e609, fe4d7648-83a9-46d4-b4be-738c2e436377.

Respond with JSON matching this schema exactly:
```json
{"stage":"write","batch":2,"people":[{"key":"","angle":"","hook":"","evidence":"finding · url","topic":""}]}
```

Write the JSON to: /Users/lukaeric/.superset/projects/gtm-hub/tools/research/runs/2026-10-09-loop-oct09-b20-hooks/responses/write-02.json
Write that JSON file and nothing else.