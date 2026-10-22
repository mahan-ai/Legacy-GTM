Read .claude/skills/outreach-hooks/SKILL.md and .claude/skills/human-copy/SKILL.md (repo root) in full before answering.

Judge specificity, voice and diversity across these ten hooks. Return 'pass' when a hook is good as written, or 'rewrite' with a corrected hook that fixes every listed required fix. Never name the company. No em dashes. Lowercase the first word (a sales-tier hook starts with a capital instead, see the sales rules). Return 'hold' (reasons say why) when the person must get no email: the person left or is deceased, the listing is gone, not theirs, commercial or over 70 days, or the firm is outside the ICP. Never build a hook on religion, family (parents, children, a spouse, a family-business origin story), health, age, or ethnicity and heritage (pageants included): business-only sources (Luka 2026-10-10). A hook built on one gets the verdict rewrite, from a business source or the no-artifact form.

Sales-tier people (tier: sales) are LinkedIn sales picks. Their hook is one personal line of 30 to 45 words, [provenance] + [the thing, one light phrase], and it ends on the thing: NO invite and NO ask, never a question, never a pitch, never a mention of AI, tours, the offer or the podcast. It sits alone between "{{first_name}}," and the fixed message, which carries the proof and the ask ("Carroll, the Atlanta apartment operator, booked 40% of its tours with an ai assistant that answered every call. ... Want me to send a short video of it booking a tour?"). With no real artifact (artifact kind none), use the no-artifact linkedin form, e.g. "I was looking for property management operators in <city> and found you on linkedin." (it may be shorter than 30 words), worded differently for each person. Sender voice comes from the pick's campaign id: '-mahan-' sends from Mahan's LinkedIn, so the hook speaks as Mahan and never tells Luka's own story; '-filip-' sends from Filip's LinkedIn, so the hook speaks as Filip: never 'my podcast', never 'my cofounder', never Luka's or Mahan's story, and the provenance is always online (googling, linkedin, an article), never a local one like 'driving through' or 'here in <city>'; '-luka-' speaks as Luka. The hook starts its own paragraph after "{{first_name}},", so its first word starts with a capital ("I was looking...", "Was digging into..."), unlike the podcast and mentorship hooks; lowercase proper nouns and a mid-sentence "i" stay as they are. Otherwise the same voice rules as every hook: no em or en dashes, never name their company, never a discovery verb, and business-only sources: never religion, family (parents, children, a family-business origin story), health, age, or ethnicity and heritage (pageants included).

### 1ce808a4-3252-4bae-b4d1-1b1edc3394c0
- tier: podcast
- angle: chatgpt
- theme: raising money to fix vacant houses in working-class neighborhoods and leave residents a way to buy
- hook: i was on chatgpt asking about raising money to fix vacant houses around dallas, and your post on the north texas workforce housing fund came up. Would love to have you talk about leaving residents a way to buy, on our podcast.
- required fixes: none

### 274d6a82-c016-46b4-8ec0-0ef4a213cdc5
- tier: sales
- angle: googling a topic
- theme: keeping each owner's money in its own account and passing maintenance through at cost
- hook: I was googling how madison managers keep an owner's money out of a shared pot, and your linkedin had each client in their own account, with maintenance contracted out and passed through at cost.
- required fixes: none

### 59c5ef3c-c388-4ef9-9adb-97800c80a640
- tier: sales
- angle: listened to a podcast
- theme: starting in leasing with nothing left, then paying to finish a build the client never paid for
- hook: Was listening to your pick up the phone episode on the east end in houston, starting in leasing with $36 left and then covering a build the client never paid for.
- required fixes: none

### 63072c7f-724b-4c9c-be5e-bcfd50fce330
- tier: mentorship
- angle: searching linkedin for a topic
- theme: 
- hook: i was searching linkedin for property management owners in culver city to learn from, and found you there.
- required fixes: none

### 825fb0e1-ff39-4b51-8f27-7a1dbef1e26d
- tier: sales
- angle: watched a video
- theme: running the C-class buildings other managers skip, without security deposits, and keeping the maintenance in house
- hook: A property management success episode came up while i was looking at operators who take the C class buildings other managers skip, on chicago's south side, and keep the turns in house.
- required fixes: none

### 9386cf45-2412-417f-bf61-5a1c520191a6
- tier: podcast
- angle: looking for guests
- theme: 
- hook: i was looking for podcast guests who run property management shops in nashville and found you on linkedin. Would love to hear what you make of all the AI stuff coming into the industry, maybe even on my podcast.
- required fixes: none

### cb59ce81-2a1f-4092-8cd0-a9305c54b1a6
- tier: mentorship
- angle: googled the company
- theme: leaving a large institutional operator to run a boutique firm for owners
- hook: i googled san diego managers who left a large operator, and your about page had you running class A communities before opening a smaller shop so owners would not carry the daily work. That's the kind of thinking i want in my corner.
- required fixes: none

### ff841c9d-d4aa-4c3a-9678-e1638ea971b1
- tier: sales
- angle: linkedin feed
- theme: leaving a brokerage marketing desk to own a property management company
- hook: Your linkedin post on the last day at coldwell banker advantage popped up in the feed, almost 11 years on that marketing desk and then owning a property management shop in the triangle.
- required fixes: none

This batch has 8 people; your people array must have exactly 8 entries with these keys: 1ce808a4-3252-4bae-b4d1-1b1edc3394c0, 274d6a82-c016-46b4-8ec0-0ef4a213cdc5, 59c5ef3c-c388-4ef9-9adb-97800c80a640, 63072c7f-724b-4c9c-be5e-bcfd50fce330, 825fb0e1-ff39-4b51-8f27-7a1dbef1e26d, 9386cf45-2412-417f-bf61-5a1c520191a6, cb59ce81-2a1f-4092-8cd0-a9305c54b1a6, ff841c9d-d4aa-4c3a-9678-e1638ea971b1.

Respond with JSON matching this schema exactly:
```json
{"stage":"judge","batch":1,"people":[{"key":"","verdict":"pass|rewrite|hold","reasons":[""],"hook":""}]}
```

Write the JSON to: /workspace/tools/research/runs/2026-10-22-cursor-oct22a-b1-hooks/responses/judge-01.json
Write that JSON file and nothing else.