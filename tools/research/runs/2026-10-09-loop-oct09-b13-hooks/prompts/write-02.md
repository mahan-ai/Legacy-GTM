Read ~/.claude/skills/outreach-hooks/SKILL.md and ~/.claude/skills/human-copy/SKILL.md in full before answering.

Write ONE hook per person, 30 to 45 words, shaped [provenance] + [the thing, one light phrase] + [invite framed around the GENERALIZED theme]. Lowercase the first word (the template is "{{firstName}}, {{outreach_hook}}"). No em dashes. Never name the company. End on the invite. Mentorship-tier people get the casual company-level phrasing, not a fabricated artifact.

Sales-tier people (tier: sales) are LinkedIn sales picks. Their hook is one personal line of 30 to 45 words, [provenance] + [the thing, one light phrase], and it ends on the thing: NO invite and NO ask, never a question, never a pitch, never a mention of AI, tours, the offer or the podcast. It sits alone between "{{first_name}}," and the fixed message, which carries the proof and the ask ("Carroll, the Atlanta apartment operator, booked 40% of its tours with an ai assistant that answered every call. ... Want me to send a short video of it booking a tour?"). With no real artifact (artifact kind none), use the no-artifact linkedin form, e.g. "i was looking for property management operators in <city> and found you on linkedin." (it may be shorter than 30 words), worded differently for each person. Sender voice comes from the pick's campaign id: '-mahan-' sends from Mahan's LinkedIn, so the hook speaks as Mahan and never tells Luka's own story; '-luka-' speaks as Luka. Same voice rules as every hook: first word lowercase, no em or en dashes, never name their company, never a discovery verb.

### 78f927bb-4460-4093-aa77-e527bb113609
- first name: Devin
- title: Director of Leasing
- city: 
- tier: podcast
- angle: googling a topic (opened as if found while googling a topic)
- artifact url: https://www.linkedin.com/posts/urban-coast-properties_urbancoastproperties-makingwaves-teamucp-activity-7491224803232845825-cdDG
- artifact title: Devin Fragoso | Celebrating 8 Years at Urban Coast Properties
- artifact what: Devin Fragoso joined Urban Coast Properties as a high school intern eight years ago and is now Director of Leasing, running leasing strategy, underwriting, and lease-up across the growing portfolio; he also met his wife there and they're now first-time parents.
- artifact theme: growing up inside one company, from an intern learning the ropes to running the department
- artifact provenance: Urban Coast Properties' own LinkedIn anniversary post about him

### 828602c4-7595-455d-acc4-ed27cbbe989f
- first name: Ed
- title: president
- city: 
- tier: podcast
- angle: looking for guests (opened as if found while scouting podcast guests)
- artifact url: https://libn.com/2014/12/23/qa-ed-blumenfeld-blumenfeld-development-group/
- artifact title: Q&A: Ed Blumenfeld, Blumenfeld Development Group - Long Island Business News
- artifact what: Known for a no-nonsense attitude, Ed Blumenfeld built his career converting underutilized real estate into vibrant spaces, starting in 1978 by transforming a former Syosset aerospace plant into a 300,000-square-foot office and retail complex.
- artifact theme: turning overlooked, underused buildings into spaces a community actually uses
- artifact provenance: a Long Island Business News Q&A found while researching Blumenfeld's background

### 94271f2b-3339-44e5-9b1d-a03b6077a3b1
- first name: Ted
- title: Co-founder and Director
- city: 
- tier: sales
- angle: listened to a podcast (opened as if found via another podcast appearance)
- artifact url: https://poddtoppen.se/podcast/1456305097/real-estate-addicts/20-ted-tye-managing-partner-co-founder-national-development
- artifact title: #20 Ted Tye, Managing Partner & Co-Founder, National Development - Real Estate Addicts
- artifact what: Ted Tye talks about National Development's first deal back in 1983, how he got started in real estate, and 40 years building the firm into one of New England's most respected development firms.
- artifact theme: a 40-year run building a respected firm from its very first deal
- artifact provenance: a real estate podcast episode found while researching National Development's leadership history

### b61c46f1-30ed-4820-9b00-1fae5d8178b5
- first name: Sharon
- title: Principal Broker
- city: 
- tier: mentorship
- angle: chatgpt (opened as if found via an AI chat search)
- artifact url: 
- artifact title: 
- artifact what: 
- artifact theme: 
- artifact provenance: 

### ba881cc6-995b-435b-8922-9cbe815528b0
- first name: Ramsay
- title: President and Principal Broker
- city: 
- tier: mentorship
- angle: googled the company (opened as if found while googling the person's field)
- artifact url: https://www.wtkr.com/news/pembroke-mall-to-undergo-200-million-dollar-renovation-interior-stores-left-scrambling-for-storefronts
- artifact title: Pembroke Mall to undergo $200 million renovation; interior stores left scrambling for storefronts
- artifact what: Ramsay Smith, president of Pembroke Realty, called the decision to demolish and redevelop the nearly 60-year-old Pembroke Mall 'the natural evolution of retail' as the firm reimagines the site as mixed-use space.
- artifact theme: betting on tearing down an aging asset to build what the market actually wants next
- artifact provenance: a local Virginia Beach news story found while researching Pembroke Realty's recent projects

### d1aadc35-b5ea-459e-b5e7-9d4a502d528a
- first name: Timothy
- title: Co-Chief Executive Officer and Partner
- city: 
- tier: sales
- angle: reading up on a topic (opened as if found while reading up on a topic)
- artifact url: https://www.linkedin.com/posts/monday-properties_in-the-news-monday-properties-co-ceo-and-activity-7456084262413307905-7d64
- artifact title: Southeast Multifamily Markets Gain Momentum | Monday Properties
- artifact what: Timothy Helmig told GlobeSt.com why secondary Southeast markets like Fayetteville, Greenville, and the Macon-Warner Robins corridor are emerging as multifamily's sweet spot, trading well below replacement cost as the largest Sunbelt metros price out.
- artifact theme: finding the next opportunity in markets everyone else has already priced past
- artifact provenance: a GlobeSt.com interview shared on Monday Properties' own LinkedIn page

This batch has 6 people; your people array must have exactly 6 entries with these keys: 78f927bb-4460-4093-aa77-e527bb113609, 828602c4-7595-455d-acc4-ed27cbbe989f, 94271f2b-3339-44e5-9b1d-a03b6077a3b1, b61c46f1-30ed-4820-9b00-1fae5d8178b5, ba881cc6-995b-435b-8922-9cbe815528b0, d1aadc35-b5ea-459e-b5e7-9d4a502d528a.

Respond with JSON matching this schema exactly:
```json
{"stage":"write","batch":2,"people":[{"key":"","angle":"","hook":"","evidence":"finding · url","topic":""}]}
```

Write the JSON to: /Users/lukaeric/.superset/projects/gtm-hub/tools/research/runs/2026-10-09-loop-oct09-b13-hooks/responses/write-02.json
Write that JSON file and nothing else.