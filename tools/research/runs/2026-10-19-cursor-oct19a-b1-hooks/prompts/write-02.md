Read .claude/skills/outreach-hooks/SKILL.md and .claude/skills/human-copy/SKILL.md (repo root) in full before answering.

Write ONE hook per person, 30 to 45 words, shaped [provenance] + [the thing, one light phrase] + [invite framed around the GENERALIZED theme]. Lowercase the first word (the template is "{{firstName}}, {{outreach_hook}}"); sales-tier hooks are the exception, see the sales rules. No em dashes. Never name the company. End on the invite. Mentorship-tier people get the casual company-level phrasing, not a fabricated artifact. Never build a hook on religion, family (parents, children, a spouse, a family-business origin story), health, age, or ethnicity and heritage (pageants included): business-only sources (Luka 2026-10-10). A hook built on one gets the verdict rewrite, from a business source or the no-artifact form.

Sales-tier people (tier: sales) are LinkedIn sales picks. Their hook is one personal line of 30 to 45 words, [provenance] + [the thing, one light phrase], and it ends on the thing: NO invite and NO ask, never a question, never a pitch, never a mention of AI, tours, the offer or the podcast. It sits alone between "{{first_name}}," and the fixed message, which carries the proof and the ask ("Carroll, the Atlanta apartment operator, booked 40% of its tours with an ai assistant that answered every call. ... Want me to send a short video of it booking a tour?"). With no real artifact (artifact kind none), use the no-artifact linkedin form, e.g. "I was looking for property management operators in <city> and found you on linkedin." (it may be shorter than 30 words), worded differently for each person. Sender voice comes from the pick's campaign id: '-mahan-' sends from Mahan's LinkedIn, so the hook speaks as Mahan and never tells Luka's own story; '-luka-' speaks as Luka. The hook starts its own paragraph after "{{first_name}},", so its first word starts with a capital ("I was looking...", "Was digging into..."), unlike the podcast and mentorship hooks; lowercase proper nouns and a mid-sentence "i" stay as they are. Otherwise the same voice rules as every hook: no em or en dashes, never name their company, never a discovery verb, and business-only sources: never religion, family (parents, children, a family-business origin story), health, age, or ethnicity and heritage (pageants included).

### b23778a3-6a3a-41fa-b225-68e6a474464c
- first name: Rene
- title: CFO
- city: 
- tier: sales
- angle: googling a topic (opened as if found while googling a topic)
- artifact url: https://www.builderscapital.com/blog/inside-resicaps-approach-to-developing-and-building-through-market-cycles
- artifact title: Inside RESICAP's Approach to Developing and Building Through Market Cycles
- artifact what: A June 1, 2026 Builders Capital customer story says they sat down with Rene Dittrich, CFO of RESICAP. The piece says the company started in institutional single-family housing as a large renovation platform, moving thousands of homes a month, and that when COVID slowed the foreclosure pipeline the team stopped waiting for it to come back and moved into rental communities, institutional relationships, and construction. Development is now how the company operates, and the lending relationship grew from one project to several, more than $90.3 million funded. The piece does not quote him in his own words.
- artifact theme: keeping a housing company building after the market that fed it goes away
- artifact provenance: a Builders Capital piece where they sat down with Rene Dittrich

### dfad8c35-73ad-4bf3-a5e9-c4f593989397
- first name: Leon
- title: Chief Executive Officer, CPA, Broker
- city: 
- tier: podcast
- angle: chatgpt (opened as if found via an AI chat search)
- artifact url: https://www.greenresidential.com/testimonial/jeremy-h-houston-tx/
- artifact title: Jeremy H. - Nevada (100+ Units)
- artifact what: On June 10, 2020 a Green Residential client, Jeremy H., wrote that he had used many Houston managers over thirty years and had been running his own Inner Loop properties. He met with Leon Green and his staff. What stood out was no long-term contract. When they signed, Leon brought the whole staff and the contractors and walked every property, looking in units. The client said no other manager had done that, and the firm changed the leases to what he wanted.
- artifact theme: taking an owner's buildings only after the whole team has walked them, without locking the owner into a long contract
- artifact provenance: a client writeup on the Green Residential site

This batch has 2 people; your people array must have exactly 2 entries with these keys: b23778a3-6a3a-41fa-b225-68e6a474464c, dfad8c35-73ad-4bf3-a5e9-c4f593989397.

Respond with JSON matching this schema exactly:
```json
{"stage":"write","batch":2,"people":[{"key":"","angle":"","hook":"","evidence":"finding · url","topic":""}]}
```

Write the JSON to: /workspace/tools/research/runs/2026-10-19-cursor-oct19a-b1-hooks/responses/write-02.json
Write that JSON file and nothing else.