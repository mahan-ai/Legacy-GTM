Read ~/.claude/skills/outreach-hooks/SKILL.md and ~/.claude/skills/human-copy/SKILL.md in full before answering.

Write ONE hook per person, 30 to 45 words, shaped [provenance] + [the thing, one light phrase] + [invite framed around the GENERALIZED theme]. Lowercase the first word (the template is "{{firstName}}, {{outreach_hook}}"). No em dashes. Never name the company. End on the invite. Mentorship-tier people get the casual company-level phrasing, not a fabricated artifact.

### 02c0812a-ccc8-400d-968e-fb1dda52c561
- first name: Richard
- title: CEO
- city: 
- tier: mentorship
- angle: googled the company (opened as if found while googling the person's field)
- artifact url: https://www.rosettiproperties.com/about/
- artifact title: About Rosetti Properties | Capital Region NY
- artifact what: Richard Rosetti founded Rosetti Electric with his wife Joan, providing electrical contracting to homebuilders, then expanded the business into real estate development and property management, building what is now Rosetti Properties.
- artifact theme: a trade skill becomes the foundation for building something much bigger
- artifact provenance: Rosetti Properties' own about page, which tells the company's founding story in Richard's words/family history

### 20ab26ef-0bca-4266-9400-9d9adac18ecf
- first name: Heidi
- title: Director of Intangible Assets / Principal
- city: 
- tier: mentorship
- angle: chatgpt (opened as if found via an AI chat search)
- artifact url: https://happy.co/media/ep3-mastering-maintenance-centralization
- artifact title: Ep3 | Mastering Maintenance Centralization
- artifact what: Heidi Turner, Director of Intangible Assets and Principal at Blanton Turner, discusses how her team hit a 5.7-day average make-ready turn time (best month 2.7 days across 693 make-readies) by centralizing maintenance and fixing resident communication/scheduling first.
- artifact theme: fixing the human workflow first is what makes an operational turnaround stick
- artifact provenance: happy.co's maintenance-centralization podcast series, an interview episode with Heidi Turner

### 3ab98621-02c8-4781-981c-642c290ffe50
- first name: Carl
- title: Managing Partner
- city: 
- tier: podcast
- angle: googling a topic (opened as if found while googling a topic)
- artifact url: https://www.linkedin.com/posts/carl-s-zekaria-0850a323_hiring-hrdirector-realestatejobs-activity-7303086402357878786-zKjA
- artifact title: We're Hiring: Human Resources Director – Join Our Growing Real Estate Firm!
- artifact what: Carl S. Zekaria personally posted that Shamco Management Corp. is hiring an HR Director to support the firm's continued growth, directing candidates to apply via the company's own careers inbox.
- artifact theme: growing fast enough that people-operations becomes its own hire, not an afterthought
- artifact provenance: Carl S. Zekaria's own LinkedIn post, written in his voice as Managing Partner

### 44079509-4278-4627-8426-e21b84e945c5
- first name: Ben
- title: President
- city: 
- tier: podcast
- angle: reading up on a topic (opened as if found while reading up on a topic)
- artifact url: https://hollandchristian.org/stories/vanderwoude-family/
- artifact title: VanderWoude Family | Holland Christian Schools
- artifact what: Ben VanderWoude got his Residential Builders license his senior year of high school, bought his first rental property that same year, then earned his Real Estate Salesperson and Broker licenses right after graduation — building the foundation for what became BVW Property Management.
- artifact theme: starting the real thing years before anyone would call you qualified
- artifact provenance: a feature profile from his former high school (Holland Christian Schools), covering his early start in real estate

### 6aa0ecce-3a1e-44f4-9a4d-0a379bcf9438
- first name: Alex
- title: Owner
- city: 
- tier: podcast
- angle: their about page (opened as if found on their own about page)
- artifact url: https://www.thebpconference.com/team-1/alex-lewis
- artifact title: Alex Lewis - The Blueprint Conference
- artifact what: Alex Lewis has worked in property management his entire life, growing up in the family business; he spent 30 years actively running Patrician Management and affiliates before becoming Chairman, and is a conference speaker on "Top Issues Impacting Developers."
- artifact theme: a lifetime spent inside one family trade, not just a career passing through it
- artifact provenance: a speaker bio from the Blueprint Conference, where Alex Lewis is listed as a featured speaker

### a58ab943-5140-48fc-a18f-e3e84c4565dc
- first name: Cameron
- title: President
- city: 
- tier: mentorship
- angle: looking for guests (opened as if found while scouting podcast guests)
- artifact url: https://www.linkedin.com/posts/cameron-orlean-98636222_i-am-very-proud-to-announce-my-promotion-activity-7091810554847113217-J3yM
- artifact title: I am very proud to announce my promotion to President of ABC Management.
- artifact what: Cameron Orlean announced his promotion to President of ABC Management, noting the company was started in 1957 by his grandfather Arthur Orlean and now manages 5,000 units in four states, 66 years after it began.
- artifact theme: stepping up to run what a grandparent built from nothing
- artifact provenance: Cameron Orlean's own LinkedIn announcement, written in his voice

### f837ac6c-4952-45d8-8660-73dbc87030a9
- first name: James
- title: Chairman/Founder
- city: 
- tier: podcast
- angle: rabbit hole on a topic (opened as if found deep in a research rabbit hole)
- artifact url: https://realestatedaily-news.com/oro-valley-marketplace-sells-to-town-west-realty-for-45-15-million/
- artifact title: Oro Valley Marketplace Sells to Town West Realty for $45.15 Million
- artifact what: James Horvath's Town West Realty bought the 517,516-square-foot Oro Valley Marketplace shopping center and roughly 20 acres of excess land for $45.15 million, with plans to develop the extra land into housing and a hotel.
- artifact theme: buying the whole property, not just the storefront, because the land itself is the real opportunity
- artifact provenance: Real Estate Daily News coverage of the acquisition, naming James Horvath as Town West's manager

This batch has 7 people; your people array must have exactly 7 entries with these keys: 02c0812a-ccc8-400d-968e-fb1dda52c561, 20ab26ef-0bca-4266-9400-9d9adac18ecf, 3ab98621-02c8-4781-981c-642c290ffe50, 44079509-4278-4627-8426-e21b84e945c5, 6aa0ecce-3a1e-44f4-9a4d-0a379bcf9438, a58ab943-5140-48fc-a18f-e3e84c4565dc, f837ac6c-4952-45d8-8660-73dbc87030a9.

Respond with JSON matching this schema exactly:
```json
{"stage":"write","batch":1,"people":[{"key":"","angle":"","hook":"","evidence":"finding · url","topic":""}]}
```

Write the JSON to: /Users/lukaeric/.superset/projects/gtm-hub/tools/research/runs/2026-10-08-loop-oct08-b12-hooks/responses/write-01.json
Write that JSON file and nothing else.