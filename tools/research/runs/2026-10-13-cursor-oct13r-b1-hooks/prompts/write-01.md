Read ~/.claude/skills/outreach-hooks/SKILL.md and ~/.claude/skills/human-copy/SKILL.md in full before answering.

Write ONE hook per person, 30 to 45 words, shaped [provenance] + [the thing, one light phrase] + [invite framed around the GENERALIZED theme]. Lowercase the first word (the template is "{{firstName}}, {{outreach_hook}}"). No em dashes. Never name the company. End on the invite. Mentorship-tier people get the casual company-level phrasing, not a fabricated artifact.

### 3ddfefa5-a2bd-434d-b415-ea94dbf75f6b
- first name: Justin
- title: Chief Operating Officer
- city: 
- tier: mentorship
- angle: chatgpt (opened as if found via an AI chat search)
- artifact url: https://www.linkedin.com/posts/kendallpretzer_gracehill-multifamilyinnovation-proptech-activity-7406347320075808768-JhnJ
- artifact title: Bite-Sized Breakthrough episode featuring Justin Seger, COO of HILLS Properties
- artifact what: Justin Seger, COO of HILLS Properties, is the guest on a Bite-Sized Breakthrough episode discussing how his teams use data in PerformanceHQ to drive real operational decisions, including closing skill gaps and acting on resident data.
- artifact theme: using real operational data to make decisions instead of acting on gut feel, including catching skill gaps before they become problems
- artifact provenance: found via a LinkedIn post from Kendall Pretzer (Chief Strategy Officer at Grace Hill) sharing the episode

### 459b9f42-44eb-4d03-81f5-3160a003b58e
- first name: Jordan
- title: Chief Executive Officer
- city: 
- tier: podcast
- angle: googling a topic (opened as if found while googling a topic)
- artifact url: https://www.linkedin.com/posts/jewish-federation-of-cleveland_what-does-the-future-of-real-estate-look-activity-7472994971315408898-eNR8
- artifact title: Real Estate Today: Different Paths, Different Perspectives (Jewish Federation of Cleveland Real Estate Affinity Group panel)
- artifact what: Jordan Goldberg (GCI Residential / Goldberg Companies) is named as a panelist in a Cleveland Jewish Federation Real Estate Affinity Group event exploring where the real estate industry's biggest opportunities are emerging.
- artifact theme: spotting where the next opportunities in real estate are emerging as the market shifts
- artifact provenance: found via a LinkedIn event post from Jewish Federation of Cleveland

This batch has 2 people; your people array must have exactly 2 entries with these keys: 3ddfefa5-a2bd-434d-b415-ea94dbf75f6b, 459b9f42-44eb-4d03-81f5-3160a003b58e.

Respond with JSON matching this schema exactly:
```json
{"stage":"write","batch":1,"people":[{"key":"","angle":"","hook":"","evidence":"finding · url","topic":""}]}
```

Write the JSON to: /Users/lukaeric/.superset/projects/gtm-hub/tools/research/runs/2026-10-13-cursor-oct13r-b1-hooks/responses/write-01.json
Write that JSON file and nothing else.