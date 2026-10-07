Read ~/.claude/skills/outreach-hooks/SKILL.md and ~/.claude/skills/human-copy/SKILL.md in full before answering.

Write ONE hook per person, 30 to 45 words, shaped [provenance] + [the thing, one light phrase] + [invite framed around the GENERALIZED theme]. Lowercase the first word (the template is "{{firstName}}, {{outreach_hook}}"). No em dashes. Never name the company. End on the invite. Mentorship-tier people get the casual company-level phrasing, not a fabricated artifact.

### 2f27e9d7-b54b-47a0-a4bb-1cc79a489785
- first name: Kamyar
- title: Owner & CEO
- city: 
- tier: podcast
- angle: chatgpt (opened as if found via an AI chat search)
- artifact url: https://triumphpropertymanagement.com/about-us-property-management-company/
- artifact title: About Triumph Property Management Company - Las Vegas
- artifact what: Kami Zargari founded Triumph in 2006 after seeing the chaos in Las Vegas property management and set out to bring order and a personal touch to it, earning recognition from the Las Vegas Review Journal and Vegas Inc.
- artifact theme: building order and trust into a chaotic, impersonal industry
- artifact provenance: reading Triumph's own about page

### 4bd18a04-6cef-4868-9878-6474620af84f
- first name: Vick
- title: Owner
- city: 
- tier: mentorship
- angle: googling a topic (opened as if found while googling a topic)
- artifact url: https://www.standouttruck.com/stories/list-rent-and-manage-your-property-with-vick-and-property-management-inc
- artifact title: South Carolina Man Taking The Headache Out Of Listing, Renting And Managing Your Property
- artifact what: Victor (Vick) Sanchez got burned by a tenant subletting and building a kitchen inside his closet, discovered Property Management Inc. to handle his own rentals, and was impressed enough to buy a franchise himself, becoming the PMI Southern States owner.
- artifact theme: turning a bad personal landlord experience into becoming a property management business owner
- artifact provenance: a local business feature story (standouttruck.com)

### 739fb052-7c52-4461-94a8-8ba45b02cde5
- first name: Marlin
- title: President
- city: 
- tier: podcast
- angle: googled the company (opened as if found while googling the person's field)
- artifact url: https://archive.courierpress.com/business/evansville-real-estate-company-finds-success-with-father-two-sons-leading-the-way-ep-442892591-324545771.html
- artifact title: Evansville real-estate company finds success with father, two sons leading the way
- artifact what: Courier & Press feature on Goebel Commercial Realty, showing Marlin Goebel running the firm alongside his two sons as it grew into its new corporate offices.
- artifact theme: building a multi-generational family business together
- artifact provenance: a local Evansville newspaper feature

This batch has 3 people; your people array must have exactly 3 entries with these keys: 2f27e9d7-b54b-47a0-a4bb-1cc79a489785, 4bd18a04-6cef-4868-9878-6474620af84f, 739fb052-7c52-4461-94a8-8ba45b02cde5.

Respond with JSON matching this schema exactly:
```json
{"stage":"write","batch":1,"people":[{"key":"","angle":"","hook":"","evidence":"finding · url","topic":""}]}
```

Write the JSON to: /Users/lukaeric/.superset/projects/gtm-hub/tools/research/runs/2026-10-07-loop-oct07-b1-hooks/responses/write-01.json
Write that JSON file and nothing else.