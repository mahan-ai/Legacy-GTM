Read ~/.claude/skills/outreach-hooks/SKILL.md and ~/.claude/skills/human-copy/SKILL.md in full before answering.

Judge specificity, voice and diversity across these ten hooks. Return 'pass' when a hook is good as written, or 'rewrite' with a corrected hook that fixes every listed required fix. Never name the company. No em dashes. Lowercase the first word. Return 'hold' (reasons say why) when the person must get no email: the person left or is deceased, the listing is gone, not theirs, commercial or over 70 days, or the firm is outside the ICP.

### 0a0441e4-1644-4eee-b540-c46d04dc968d
- tier: podcast
- angle: looking for guests
- theme: 
- hook: i was looking for property management operators in dallas and found you on linkedin. Would love to hear what you make of all the AI stuff coming into the industry, maybe even on my podcast.
- required fixes: none

### 181b289d-d8a4-42b7-aa30-66df4e68e2e7
- tier: mentorship
- angle: googled the company
- theme: building a management company from the bottom with your father, and staying small enough to do the work
- hook: i googled new york co-op managers and a habitat magazine profile had you starting as a doorman and porter, then building the shop with your dad and still turning work down. That's the kind of call i'd love to learn from.
- required fixes: none

### 43970dce-34a7-448a-a042-4ab116d87b35
- tier: podcast
- angle: rabbit hole on a topic
- theme: betting on downtown living before a city believes in it
- hook: went down a rabbit hole on downtown housing and a milwaukee business journal profile had you leaving law to bet on east pointe commons. Would love to have you talk about betting on downtown living early, on my podcast.
- required fixes: none

### 5b5cc6b3-c4c8-4e09-b962-14a86ee68a78
- tier: podcast
- angle: searching linkedin for a topic
- theme: 
- hook: searching linkedin for operations directors at long island property firms turned you up in syosset. Would enjoy digging into where AI fits into that work with you on my podcast.
- required fixes: none

### 654779fa-57ad-4bb4-8337-0dd83559e7df
- tier: podcast
- angle: chatgpt
- theme: leaving homebuilding after a downturn to build places around transit
- hook: i was on chatgpt asking how dc builders handled the downturn and your icons of dc area real estate episode came up, leaving homebuilding to build places around transit. I would love for you to share that story on my podcast.
- required fixes: none

### 66378400-a266-43a7-9d80-7a44651f75f1
- tier: podcast
- angle: looking for guests
- theme: 
- hook: ended up on your linkedin while scouting operations directors in new york. Would love to hear what you make of AI showing up in the day to day, maybe even on my podcast.
- required fixes: none

### 7fd5867e-d5e2-4d8e-a2b4-344214f121d6
- tier: podcast
- angle: reading up on a topic
- theme: building the software yourself when the tools are what caps the management company
- hook: i was reading up on how association firms outgrow their software and a wilmingtonbiz profile had you deciding the tools did not exist and building them yourself. Would love to hear that story on my podcast.
- required fixes: none

### a68fa437-a081-4477-99d5-1a393bbc0e42
- tier: podcast
- angle: their about page
- theme: crossing from healthcare administration into property management and growing into the operations seat
- hook: your about page says you came out of healthcare administration in mississippi and grew into running operations after a decade in eastern north carolina. Would love to have you talk about crossing into property management on my podcast.
- required fixes: none

### a9d9dcf0-ea0c-41ae-807b-2df707b95a15
- tier: podcast
- angle: googling a topic
- theme: learning operations from the property up, then growing the people who still run the buildings
- hook: i was googling operations leads who came up from the property around dc and your linkedin had you climbing to the vp seat by growing the people who still run the buildings. Would you want to expand on it on my podcast?
- required fixes: none

This batch has 9 people; your people array must have exactly 9 entries with these keys: 0a0441e4-1644-4eee-b540-c46d04dc968d, 181b289d-d8a4-42b7-aa30-66df4e68e2e7, 43970dce-34a7-448a-a042-4ab116d87b35, 5b5cc6b3-c4c8-4e09-b962-14a86ee68a78, 654779fa-57ad-4bb4-8337-0dd83559e7df, 66378400-a266-43a7-9d80-7a44651f75f1, 7fd5867e-d5e2-4d8e-a2b4-344214f121d6, a68fa437-a081-4477-99d5-1a393bbc0e42, a9d9dcf0-ea0c-41ae-807b-2df707b95a15.

Respond with JSON matching this schema exactly:
```json
{"stage":"judge","batch":1,"people":[{"key":"","verdict":"pass|rewrite|hold","reasons":[""],"hook":""}]}
```

Write the JSON to: /workspace/tools/research/runs/2026-10-14-cursor-oct14a-b2-hooks/responses/judge-01.json
Write that JSON file and nothing else.