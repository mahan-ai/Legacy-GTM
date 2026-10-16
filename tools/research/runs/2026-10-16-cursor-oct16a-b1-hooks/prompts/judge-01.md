Read .claude/skills/outreach-hooks/SKILL.md and .claude/skills/human-copy/SKILL.md (repo root) in full before answering.

Judge specificity, voice and diversity across these ten hooks. Return 'pass' when a hook is good as written, or 'rewrite' with a corrected hook that fixes every listed required fix. Never name the company. No em dashes. Lowercase the first word. Return 'hold' (reasons say why) when the person must get no email: the person left or is deceased, the listing is gone, not theirs, commercial or over 70 days, or the firm is outside the ICP.

Sales-tier people (tier: sales) are LinkedIn sales picks. Their hook is one personal line of 30 to 45 words, [provenance] + [the thing, one light phrase], and it ends on the thing: NO invite and NO ask, never a question, never a pitch, never a mention of AI, tours, the offer or the podcast. It sits alone between "{{first_name}}," and the fixed message, which carries the proof and the ask ("Carroll, the Atlanta apartment operator, booked 40% of its tours with an ai assistant that answered every call. ... Want me to send a short video of it booking a tour?"). With no real artifact (artifact kind none), use the no-artifact linkedin form, e.g. "i was looking for property management operators in <city> and found you on linkedin." (it may be shorter than 30 words), worded differently for each person. Sender voice comes from the pick's campaign id: '-mahan-' sends from Mahan's LinkedIn, so the hook speaks as Mahan and never tells Luka's own story; '-luka-' speaks as Luka. Same voice rules as every hook: first word lowercase, no em or en dashes, never name their company, never a discovery verb.

### 06f37509-ca72-4762-b76e-19fbec145f1d
- tier: sales
- angle: searching linkedin for a topic
- theme: 
- hook: found you on linkedin while searching for property management operators in west chester.
- required fixes: none

### 24c3fcb7-1c66-480f-b9c1-61c31da0c18a
- tier: mentorship
- angle: chatgpt
- theme: finding the value still sitting in a building that already looks like it is performing
- hook: i was on chatgpt asking how san francisco operators pull leftover value out of a building that already looks full, and a post in your name came up on the octavia street reposition. That's the kind of call i'd love to learn from.
- required fixes: none

### 31b1e1b7-b4e5-44c2-b495-00f61bce738c
- tier: sales
- angle: rabbit hole on a topic
- theme: growing up inside one development shop until the new projects are yours to run
- hook: went down a rabbit hole on brush park and a dbusiness piece had you carrying the investment side and the new projects, the scott included, until the shop was yours to run.
- required fixes: none

### 34e3acae-2da9-4ca1-ac27-fcaca0d6c3ff
- tier: podcast
- angle: googled the company
- theme: stabilizing a building a court has handed you until it can run again
- hook: i was googling who runs court appointed multifamily and your team page came up, the ones that need life safety work and a rebuilt set of books. Would love to talk about stabilizing a building a court hands you, on my podcast.
- required fixes: none

### 3726161c-9b27-48d2-b81a-ecd61bd58909
- tier: podcast
- angle: listened to a podcast
- theme: taking over a family company the founder would not let go of, and deciding what it should be next
- hook: i was googling farm parcels in north san jose and your team page had you taking one through a rezoning and over to microsoft. I would love to have you talk about turning land into an operating business on my podcast.
- required fixes: none

### 516052dd-a755-4b0e-a9ab-9142c393667e
- tier: podcast
- angle: looking for guests
- theme: 
- hook: i was looking for property management owners around preston to have on the show, and found you on linkedin. Would love to hear what you make of all the AI stuff coming into the industry, maybe even on my podcast.
- required fixes: none

### 54052ab5-e657-4a7b-9f45-ecfb2bccb5eb
- tier: mentorship
- angle: their about page
- theme: coming from a homebuilding expansion into running regulated affordable housing at a wider scale
- hook: your leadership page says you came out of a multi market homebuilding expansion and now you're scaling regulated affordable housing across the west. That's the kind of thinking i want in my corner.
- required fixes: none

### 54dca2cf-0fdc-4799-83c7-a50e0d999772
- tier: sales
- angle: reading up on a topic
- theme: starting a preservation company ahead of a foreclosure wave and being more than the grass-cutting vendor
- hook: was reading an rei ink profile on property preservation and it had you opening a shop ahead of the foreclosure wave, then coming back after a sale because cutting the grass was never the real job.
- required fixes: none

### 579611e0-1df3-43a1-9e10-fdaede0efdc8
- tier: sales
- angle: googling a topic
- theme: keeping a special-needs community standing long enough that the property itself wins the national award
- hook: i was googling national awards for communities that operators kept standing, and a post came up on mullen manor in sicklerville, the one you held together from a township land gift.
- required fixes: none

### 5e199d67-3001-4eef-add0-39b4238add4f
- tier: podcast
- angle: watched a video
- theme: entering a new city by partnering with the local operator instead of starting over
- hook: i watched the greg and dan interview where you and brad stegall talked through teaming up in peoria instead of opening that city from scratch. Would love to have you unpack that kind of partnership on my podcast.
- required fixes: none

This batch has 10 people; your people array must have exactly 10 entries with these keys: 06f37509-ca72-4762-b76e-19fbec145f1d, 24c3fcb7-1c66-480f-b9c1-61c31da0c18a, 31b1e1b7-b4e5-44c2-b495-00f61bce738c, 34e3acae-2da9-4ca1-ac27-fcaca0d6c3ff, 3726161c-9b27-48d2-b81a-ecd61bd58909, 516052dd-a755-4b0e-a9ab-9142c393667e, 54052ab5-e657-4a7b-9f45-ecfb2bccb5eb, 54dca2cf-0fdc-4799-83c7-a50e0d999772, 579611e0-1df3-43a1-9e10-fdaede0efdc8, 5e199d67-3001-4eef-add0-39b4238add4f.

Respond with JSON matching this schema exactly:
```json
{"stage":"judge","batch":1,"people":[{"key":"","verdict":"pass|rewrite|hold","reasons":[""],"hook":""}]}
```

Write the JSON to: /workspace/tools/research/runs/2026-10-16-cursor-oct16a-b1-hooks/responses/judge-01.json
Write that JSON file and nothing else.