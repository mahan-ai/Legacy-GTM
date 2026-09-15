Read ~/.claude/skills/outreach-hooks/SKILL.md and ~/.claude/skills/human-copy/SKILL.md in full before answering.

Judge specificity, voice and diversity across these ten hooks. Return 'pass' when a hook is good as written, or 'rewrite' with a corrected hook that fixes every listed required fix. Never name the company. No em dashes. Lowercase the first word.

### dgellerman@thehawkeyegroup.com
- tier: podcast
- angle: chatgpt
- theme: a family firm carrying itself into the next generation by putting relationships ahead of transactions
- hook: was listening to the investing in iowa show and his episode on four generations putting relationships ahead of transactions came up. would love to have you unpack that on my podcast.
- required fixes: none

### eyal@dvoralife.com
- tier: podcast
- angle: rabbit hole on a topic
- theme: turning an apartment building into more than four walls with small, unexpected touches for residents
- hook: went down a rabbit hole on developers using art in their buildings and landed on the art house, small touches making a building feel like somewhere people actually want to stay. would love to hear more about that on my podcast.
- required fixes: none

### john@jdpropmgmt.com
- tier: podcast
- angle: googled the company
- theme: 
- hook: read through his bio on the firm's own about page, nothing flashy, just a straightforward operations background. would love to hear what you make of all the ai stuff coming into the industry, maybe even on my podcast.
- required fixes: none

### jon@anterra.com
- tier: podcast
- angle: googling a topic
- theme: operators trying to separate what AI actually helps with from what's just hype in day to day multifamily work
- hook: his linkedin post about the imn panel came up while i was reading up on what ai actually helps with in multifamily, sorting the real stuff from the hype floating around. want to dig into that split with you on my podcast?
- required fixes: none

### kit@mapleleafmgt.com
- tier: podcast
- angle: reading up on a topic
- theme: scaling a portfolio without growing headcount by handing routine work to trusted partners
- hook: found a case study on property managers scaling without adding staff and her playbook was the one in it, growing the portfolio by handing routine work off to trusted partners. would you talk about that model on my podcast?
- required fixes: none

### kyle.gamble@hubbellrealty.com
- tier: podcast
- angle: looking for guests
- theme: a new leader betting on the city's comeback and on technology bringing housing costs down
- hook: was scouting podcast guests with a good story and his iowa business episode came up, thirty days into the ceo seat and already betting on downtown's comeback and cheaper housing costs. would you tell that story on my podcast?
- required fixes: none

### laurie.lyons@ellironres.com
- tier: podcast
- angle: listened to a podcast
- theme: getting humbled early in a career and building a leadership style out of that lesson
- hook: your episode on the property playbook podcast came up while i was listening for stories about early career lessons, the misstep that ended up shaping how you lead now. would you share that story on my podcast?
- required fixes: none

### swolf@brigsllc.com
- tier: podcast
- angle: digging through company history
- theme: being the steady hand residents lean on when a building goes through a disaster
- hook: was reading about condo buildings that came back from major fires and a piece naming him turned up, guiding owners through the rebuild after nearly losing an entire building. if youre open to it id love to hear more about that on my podcast.
- required fixes: none

### tom@incityinc.com
- tier: podcast
- angle: their about page
- theme: bringing big company financial discipline into an industry usually run on gut feel
- hook: read his bio on the firm's own team page and it mentioned running finance at a big tech company before this, bringing that same discipline into an industry usually run on gut feel. would you dig into that on my podcast?
- required fixes:
  - judge:discovery_verb: read his bio on the firm's own team page

### twells@jstreetcompanies.com
- tier: podcast
- angle: digging into a market
- theme: choosing deliberate, strategic growth over chasing volume when the industry gets harder
- hook: was reading a bisnow piece on how third party managers balance growth with client service and his name came up, choosing steady growth over chasing volume as things get harder. want to go deeper on that on my podcast?
- required fixes: none

Respond with JSON matching this schema exactly:
```json
{"stage":"judge","batch":1,"people":[{"key":"","verdict":"pass|rewrite","reasons":[""],"hook":""}]}
```

Write the JSON to: /Users/lukaeric/.superset/projects/gtm-hub/tools/research/runs/2026-09-15-batch-4-acc/responses/judge-01.json
Write that JSON file and nothing else.