Read .claude/skills/outreach-hooks/SKILL.md and .claude/skills/human-copy/SKILL.md (repo root) in full before answering.

Write ONE hook per person, 30 to 45 words, shaped [provenance] + [the thing, one light phrase] + [invite framed around the GENERALIZED theme]. Lowercase the first word (the template is "{{firstName}}, {{outreach_hook}}"). No em dashes. Never name the company. End on the invite. Mentorship-tier people get the casual company-level phrasing, not a fabricated artifact.

### 98b957b6-ea77-4501-a85b-d4d351528a03
- first name: Chris
- title: CEO & Founder
- city: 
- tier: podcast
- angle: googling a topic (opened as if found while googling a topic)
- artifact url: https://altswire.com/reszi-announces-closing-of-fund-vi-with-35-4m-equity-and-launch-of-fund-vii/
- artifact title: Reszi Announces Closing of Fund VI With $35.4M Equity and Launch of Fund VII
- artifact what: A December 29, 2025 AltsWire story says Chris Mitchell, founder and chief executive of Reszi, closed Fund VI with $35.49 million in equity. The fund bought newly built single-family homes from national and regional builders in Arizona and Florida. He said the close is a foundation for what is ahead, and the firm is launching Fund VII to raise $50 million and go deeper in key markets. The piece says they buy new homes in bulk from homebuilders.
- artifact theme: building a rental portfolio by buying new houses straight from the builders
- artifact provenance: an AltsWire story on Reszi closing Fund VI

### c1b8101b-42e9-439f-a290-1ff00a73a822
- first name: Laurie
- title: Director of Operations
- city: 
- tier: podcast
- angle: chatgpt (opened as if found via an AI chat search)
- artifact url: https://www.linkedin.com/in/laurie-hodges-94613124
- artifact title: Laurie Hodges
- artifact what: Her LinkedIn, refreshed September 7, 2026, says she is CFO and Operations Manager at The Sherman Agency in Denver, in that seat since March 2019, and that she came up inside the same company from bookkeeper to lead senior accountant. The experience block also lists her as an accountant there since September 2002.
- artifact theme: coming up from the books to running operations inside the same company
- artifact provenance: her LinkedIn profile

This batch has 2 people; your people array must have exactly 2 entries with these keys: 98b957b6-ea77-4501-a85b-d4d351528a03, c1b8101b-42e9-439f-a290-1ff00a73a822.

Respond with JSON matching this schema exactly:
```json
{"stage":"write","batch":2,"people":[{"key":"","angle":"","hook":"","evidence":"finding · url","topic":""}]}
```

Write the JSON to: /workspace/tools/research/runs/2026-10-16-cursor-oct16b-b1-hooks/responses/write-02.json
Write that JSON file and nothing else.