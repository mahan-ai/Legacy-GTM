Read ~/.claude/skills/outreach-hooks/SKILL.md and ~/.claude/skills/human-copy/SKILL.md in full before answering.

Write ONE hook per person, 30 to 45 words, shaped [provenance] + [the thing, one light phrase] + [invite framed around the GENERALIZED theme]. Lowercase the first word (the template is "{{firstName}}, {{outreach_hook}}"). No em dashes. Never name the company. End on the invite. Mentorship-tier people get the casual company-level phrasing, not a fabricated artifact.

### 04afb94c-9ffd-4e6e-9538-a19a7a21f2fc
- first name: Wolf
- title: President
- city: 
- tier: podcast
- angle: googling a topic (opened as if found while googling a topic)
- artifact url: https://voyagela.com/interview/meet-wolf-baschung-mw-real-estate-group/
- artifact title: Meet Wolf Baschung of MW Real Estate Group - Voyage LA
- artifact what: Personal Voyage LA interview where Wolf describes his unconventional path into the business: NYU film school, working as a union cinematographer in LA, then becoming a multifamily broker after a mentor broker friend brought him into the industry, eventually founding MW Real Estate Group.
- artifact theme: an unconventional career pivot into real estate, learning the business from an unexpected mentor
- artifact provenance: found a Voyage LA feature on him while looking for LA multifamily operators with a real personal story

### 23ecbf95-fd29-43a4-98ce-81b7da8bbcf8
- first name: Michelle
- title: Owner
- city: 
- tier: podcast
- angle: looking for guests (opened as if found while scouting podcast guests)
- artifact url: https://sbj.net/stories/business-spotlight-strong-foundation,100205
- artifact title: Business Spotlight: Strong Foundation | Springfield Business Journal
- artifact what: Springfield Business Journal profile on Michelle Gipson and co-founder Trent Jackson building At Home Real Estate Services since 2007, framed around leading with values to navigate market fluctuations in property management and leasing.
- artifact theme: building a property management company on a values-first foundation that holds up through market swings
- artifact provenance: found a Springfield Business Journal spotlight piece while looking into Springfield PM owners with a real story

### 5e4cb859-fa9a-4d1f-958e-565d48ca7ca5
- first name: Gloria
- title: Executive DIrector
- city: 
- tier: mentorship
- angle: googled the company (opened as if found while googling the person's field)
- artifact url: https://puhc.org/team/
- artifact title: Team - Pico Union Housing
- artifact what: PUHC's own team page bio: Gloria Farias has served as Executive Director since 1993, developing over $74.3 million and more than 1,000 units of affordable housing in the Pico-Union neighborhood, plus a daycare and computer center.
- artifact theme: three decades of hands-on community development, turning affordable-housing financing into real units for one neighborhood
- artifact provenance: found on PUHC's own about/team page while looking up Pico-Union Housing's leadership

### c4f5c001-c17c-4594-bcad-6b289a1d0e60
- first name: John
- title: CEO
- city: 
- tier: mentorship
- angle: chatgpt (opened as if found via an AI chat search)
- artifact url: https://linkedin.com/in/john-ferron-b6620942
- artifact title: John Ferron
- artifact what: LinkedIn profile: John Ferron has been CEO and Board Member at FYVE since January 2020, a multi-state leasing/residential property and community management company headquartered in Fort Lauderdale.
- artifact theme: leading a property management company's multi-state growth
- artifact provenance: found his LinkedIn profile while researching FYVE's leadership

This batch has 4 people; your people array must have exactly 4 entries with these keys: 04afb94c-9ffd-4e6e-9538-a19a7a21f2fc, 23ecbf95-fd29-43a4-98ce-81b7da8bbcf8, 5e4cb859-fa9a-4d1f-958e-565d48ca7ca5, c4f5c001-c17c-4594-bcad-6b289a1d0e60.

Respond with JSON matching this schema exactly:
```json
{"stage":"write","batch":1,"people":[{"key":"","angle":"","hook":"","evidence":"finding · url","topic":""}]}
```

Write the JSON to: /Users/lukaeric/.superset/projects/gtm-hub/tools/research/runs/2026-10-08-loop-oct08-rc2-hooks/responses/write-01.json
Write that JSON file and nothing else.