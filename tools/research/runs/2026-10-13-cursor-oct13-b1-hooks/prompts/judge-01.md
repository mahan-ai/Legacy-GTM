Read ~/.claude/skills/outreach-hooks/SKILL.md and ~/.claude/skills/human-copy/SKILL.md in full before answering.

Judge specificity, voice and diversity across these ten hooks. Return 'pass' when a hook is good as written, or 'rewrite' with a corrected hook that fixes every listed required fix. Never name the company. No em dashes. Lowercase the first word. Return 'hold' (reasons say why) when the person must get no email: the person left or is deceased, the listing is gone, not theirs, commercial or over 70 days, or the firm is outside the ICP.

### 06ef4ccf-94df-464e-aeba-0cd61f2534c4
- tier: podcast
- angle: looking for guests
- theme: merging two long-running local shops and taking the property management side of the new firm
- hook: i was looking for columbia owners with a good story and a columbia star piece came up, two shops merging between college roommates, with you taking the management side. I would love for you to share how a merger like that works on my podcast.
- required fixes: none

### 19cb6201-7fc8-4e44-991a-72bf6fe8de4b
- tier: mentorship
- angle: googled the company
- theme: seeing property management from every seat, the agent, the owner, and the manager
- hook: i googled property managers around media and delaware county and a delco local profile had you relating to the agent, the owner, and the manager all at once. That's the kind of thinking i want in my corner.
- required fixes: none

### 36d07c9c-b064-4c29-bf31-c99aac7de70d
- tier: podcast
- angle: reading up on a topic
- theme: a father and son building a development firm over two decades, from offices into ambitious condos
- hook: i was reading up on brooklyn developers and the real deal profile of you and your dad came up, an office shop turning into waterfront condos. Would love to have you unpack a father and son build on my podcast.
- required fixes: none

### a33e0fd5-4dcb-4af4-b88c-07cd03cb1c6b
- tier: podcast
- angle: rabbit hole on a topic
- theme: putting for-sale homes and rental apartments on the same site
- hook: went down a rabbit hole on rino projects and a businessden story had you and your brother john putting townhomes and apartments on the same site. Would you want to expand on mixing the two on my podcast?
- required fixes: none

### d66cc850-0315-4c09-ae37-27c6288a281b
- tier: mentorship
- angle: googling a topic
- theme: learning every job in an apartment community before starting the company
- hook: i was googling operators who learned every job on site before they owned a firm, and your bio had you working maintenance through brokerage before you started yours. A path like that is what i'd love to learn from.
- required fixes: none

### dc7bc169-765d-437c-904d-1abed48392ed
- tier: mentorship
- angle: chatgpt
- theme: the long game from a first small friends-and-family deal to a real portfolio
- hook: i was on chatgpt asking about seattle operators who started small and your entrepreneurial journey episode with dave wescott came up, a friends and family deal in your 20s that turned into a real portfolio. That's the long game i'd love to learn from.
- required fixes: none

This batch has 6 people; your people array must have exactly 6 entries with these keys: 06ef4ccf-94df-464e-aeba-0cd61f2534c4, 19cb6201-7fc8-4e44-991a-72bf6fe8de4b, 36d07c9c-b064-4c29-bf31-c99aac7de70d, a33e0fd5-4dcb-4af4-b88c-07cd03cb1c6b, d66cc850-0315-4c09-ae37-27c6288a281b, dc7bc169-765d-437c-904d-1abed48392ed.

Respond with JSON matching this schema exactly:
```json
{"stage":"judge","batch":1,"people":[{"key":"","verdict":"pass|rewrite|hold","reasons":[""],"hook":""}]}
```

Write the JSON to: /workspace/tools/research/runs/2026-10-13-cursor-oct13-b1-hooks/responses/judge-01.json
Write that JSON file and nothing else.