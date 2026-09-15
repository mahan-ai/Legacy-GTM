Read ~/.claude/skills/outreach-hooks/SKILL.md and ~/.claude/skills/human-copy/SKILL.md in full before answering.

Judge specificity, voice and diversity across these ten hooks. Return 'pass' when a hook is good as written, or 'rewrite' with a corrected hook that fixes every listed required fix. Never name the company. No em dashes. Lowercase the first word.

### adc5e7fc-d160-4623-9984-d0d1f409f87a
- tier: podcast
- angle: rabbit hole on a topic
- theme: betting on a rundown building in a neighborhood before it turns around
- hook: ended up on a real deal piece about an old hotel you bought in uptown chicago while reading up on neighborhoods before they turn around. Betting on a rundown building nobody wanted yet takes guts. Would you tell that story on my podcast?
- required fixes: none

### b5e9efb2-baa1-4a05-85c2-9a5b40f48e88
- tier: podcast
- angle: their about page
- theme: building a mission-driven property company out of one small bet
- hook: i was reading your about page, a home equity loan in 2003 for one trailer that grew into a statewide portfolio. Building something mission driven out of a bet that small is wild. Would love to have you share that story on my podcast.
- required fixes: none

### b618c30b-a0ee-4c0f-9a8a-4c79d6856bd9
- tier: podcast
- angle: looking for guests
- theme: earning a client's trust for the long haul instead of pitching scale or technology
- hook: i was looking for pm owners with a real story and found your post about landing one client and keeping them sixteen years by treating every property like it mattered most. Would you talk about earning trust like that on my podcast?
- required fixes: none

### c2743e90-1e63-4db3-b779-59508a3ac45a
- tier: podcast
- angle: linkedin feed
- theme: Working your way up inside one property management company over a decade rather than jumping around.
- hook: your linkedin came up when i was looking into who runs accounting at a denver pm franchise, staff accountant to vp over eleven years. Staying put that long instead of jumping around is rare. Would love to have you unpack that one on my podcast.
- required fixes: none

### c4fac85e-a801-47c0-8fb6-87e1c05dbe32
- tier: mentorship
- angle: searching linkedin for a topic
- theme: A finance and acquisitions leader picking up hands on coding skills to build his own valuation tools instead of relying on off the shelf models.
- hook: i was searching for real estate execs who taught themselves to code and found your post, a hundred days of python ending in a model that values assets in fifteen minutes. Would love to grab 20 minutes and hear how you think about it.
- required fixes: none

### e06b123a-6b68-46b3-bdfc-9dd995ccef24
- tier: podcast
- angle: chatgpt
- theme: stepping in to run a multifamily management company after years building other people's portfolios
- hook: i was on chatgpt asking about multifamily leadership moves this year and it turned up the announcement about you stepping in as president after years growing other people's portfolios. Would love to hear that story on my podcast.
- required fixes: none

### eae14858-5fce-4909-9491-e751defd67e6
- tier: podcast
- angle: googled the company
- theme: taking over and growing a business your family started generations ago
- hook: i was searching for family run development firms passing down to the next generation and a denver gazette piece on you came up, stepping in after helping your dad launch the affordable housing side. Would love to have you unpack that on my podcast.
- required fixes:
  - judge:duplicate_opener: i was searching for

### f15cf409-d6f2-4dc7-a687-c97ebf0b3282
- tier: podcast
- angle: googling a topic
- theme: where AI actually changes the day to day work of running multifamily properties
- hook: i was googling how ai is actually changing the day to day work of running multifamily properties and your take on it came up. Want to go deeper on it on my podcast?
- required fixes: none

This batch has 8 people; your people array must have exactly 8 entries with these keys: adc5e7fc-d160-4623-9984-d0d1f409f87a, b5e9efb2-baa1-4a05-85c2-9a5b40f48e88, b618c30b-a0ee-4c0f-9a8a-4c79d6856bd9, c2743e90-1e63-4db3-b779-59508a3ac45a, c4fac85e-a801-47c0-8fb6-87e1c05dbe32, e06b123a-6b68-46b3-bdfc-9dd995ccef24, eae14858-5fce-4909-9491-e751defd67e6, f15cf409-d6f2-4dc7-a687-c97ebf0b3282.

Respond with JSON matching this schema exactly:
```json
{"stage":"judge","batch":3,"people":[{"key":"","verdict":"pass|rewrite","reasons":[""],"hook":""}]}
```

Write the JSON to: /Users/lukaeric/.superset/projects/gtm-hub/tools/research/runs/2026-09-15-cohort-b1-r2/responses/judge-03.json
Write that JSON file and nothing else.