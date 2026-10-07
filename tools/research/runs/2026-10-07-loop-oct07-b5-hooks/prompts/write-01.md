Read ~/.claude/skills/outreach-hooks/SKILL.md and ~/.claude/skills/human-copy/SKILL.md in full before answering.

Write ONE hook per person, 30 to 45 words, shaped [provenance] + [the thing, one light phrase] + [invite framed around the GENERALIZED theme]. Lowercase the first word (the template is "{{firstName}}, {{outreach_hook}}"). No em dashes. Never name the company. End on the invite. Mentorship-tier people get the casual company-level phrasing, not a fabricated artifact.

### 25e1840a-da0e-4505-8e16-e0ed7c1a5841
- first name: Ben
- title: PRINCIPAL, DALLAS OFFICE
- city: 
- tier: mentorship
- angle: googled the company (opened as if found while googling the person's field)
- artifact url: https://www.urbanswcapital.com/
- artifact title: Urban Southwest Capital - Who we are
- artifact what: Ben Weil co-founded Urban Southwest Capital in 2007 with Julian Blum after the two were partners at Americo Real Estate, a firm that redeveloped multi-tenant industrial property across Dallas-Ft Worth; USW pivoted that redevelopment background into buying value-add multifamily at discounts to replacement cost across Sunbelt markets.
- artifact theme: pivoting a redevelopment career into a value-add multifamily investing firm
- artifact provenance: found on the Urban Southwest Capital about page while looking up the company

### 4fcd282f-f719-4fde-a062-41aeb2488000
- first name: Erol
- title: President
- city: 
- tier: podcast
- angle: looking for guests (opened as if found while scouting podcast guests)
- artifact url: https://gotpi.org/press-release-tpi-management-announces-the-promotion-of-erol-ugljanin-to-president/
- artifact title: Press Release - TPI Management Announces the Promotion of Erol Ugljanin to President
- artifact what: TPI Management, an affordable-housing property manager in Riviera Beach FL, promoted Erol Ugljanin to President in 2023 after he built a 20+ year property management career, to lead day-to-day operations.
- artifact theme: a long operator career earning the top operating seat at an affordable-housing property manager
- artifact provenance: found TPI Management's own press release announcing the promotion

### 77ad3090-45c1-44fa-87f5-f8fd0d30e380
- first name: Melvin
- title: owner
- city: 
- tier: podcast
- angle: their about page (opened as if found on their own about page)
- artifact url: https://platform.reverecre.com/user/melvin.plutsky
- artifact title: Melvin Plutsky - Owner - KLS Financial | Revere
- artifact what: Melvin Plutsky, raised in LA from age 10, built a CPA and real estate broker background and has invested in and managed apartment buildings since the 1970s, forming KLS Financial in 1986 as a family-owned manager that still runs on a long-term hold philosophy.
- artifact theme: a half-century owner-operator who never sold the long-term-hold philosophy for a quick flip
- artifact provenance: found his bio on the Revere CRE investor platform

### 86d4673c-e423-4de5-a112-de3d6a1b58d4
- first name: Mark
- title: Broker - Owner
- city: 
- tier: mentorship
- angle: chatgpt (opened as if found via an AI chat search)
- artifact url: https://managevegas.com/smart-founder-mark-hall-recognized-as-featured-top-property-manager-at-top-agent-magazine/
- artifact title: SMART Founder Mark Hall Recognized as Featured Top Property Manager at Top Agent Magazine
- artifact what: Mark Hall, who opened Southwestern Management And Realty Team (SMART) in Las Vegas in 2008 after moving from Dallas, was featured as one of the industry's top property managers in Top Agent Magazine's March 2017 issue.
- artifact theme: getting recognized industry-wide for a property management shop built from scratch in a new city
- artifact provenance: found the press writeup on SMART's own site

### fe40460a-e79c-4bd1-b64f-73b6e1243e70
- first name: Timothy
- title: CEO
- city: 
- tier: podcast
- angle: googling a topic (opened as if found while googling a topic)
- artifact url: https://linkedin.com/in/timothy-a-pikey-p-e-6043b1a5
- artifact title: Timothy A. Pikey, P.E. - Founder & CEO at ParkNation
- artifact what: Timothy Pikey, a civil engineer by training, founded ParkNation in 2014 in Houston to help owners and investors run mobile home and RV communities, and has been building out the team as the company grows.
- artifact theme: an engineer turning hands-on park operations know-how into a repeatable management system for other owners
- artifact provenance: found his LinkedIn profile while researching ParkNation

This batch has 5 people; your people array must have exactly 5 entries with these keys: 25e1840a-da0e-4505-8e16-e0ed7c1a5841, 4fcd282f-f719-4fde-a062-41aeb2488000, 77ad3090-45c1-44fa-87f5-f8fd0d30e380, 86d4673c-e423-4de5-a112-de3d6a1b58d4, fe40460a-e79c-4bd1-b64f-73b6e1243e70.

Respond with JSON matching this schema exactly:
```json
{"stage":"write","batch":1,"people":[{"key":"","angle":"","hook":"","evidence":"finding · url","topic":""}]}
```

Write the JSON to: /Users/lukaeric/.superset/projects/gtm-hub/tools/research/runs/2026-10-07-loop-oct07-b5-hooks/responses/write-01.json
Write that JSON file and nothing else.