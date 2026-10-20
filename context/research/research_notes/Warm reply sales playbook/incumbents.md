# Incumbent after-hours + "AI" solutions at a US PM like Pure Real Estate Management, and where they fall short

Researched 2026-10-19. Vendor claims are flagged "(vendor claim)". Competitor-authored comparison pages are flagged "(competitor source)", because they have a reason to make the incumbent look weak.

## What Pure Real Estate Management itself appears to use (website, listings, phone)

### Takeaway
The public evidence points to this stack: **AppFolio** as the PM software, **ShowMojo** for tour scheduling and self-showing, a **BetterBot** AI chat widget on at least two community sites, and one shared leasing number (616-631-7769) for an office open 9–5 on weekdays and closed on weekends. Their "AI service" is most likely BetterBot, ShowMojo's AI Virtual Agent, or AppFolio Realm-X. Their "after-hours service" is most likely a maintenance on-call line, ShowMojo Live Answer, or a third-party answering service. None of these is confirmed. It has to be asked.

### Cited Findings
- **Size.** Apartments.com lists Pure at 11 communities, 628 units and 4 cities. Townhome rents run about $2,145–$2,795 — [Apartments.com PMC page](https://www.apartments.com/pmc/pure-real-estate/vvw9q5g/)
- **Team.** The about page lists one "Leasing Specialist" (Brittany Pokorzynski), two Property Managers, one Commercial Property Manager (Gail Lopez) and a President (Anne Ficeli, CPM). They are an IREM AMO firm — [Pure About page](https://purerealestatemanagement.com/about/). LinkedIn shows about 10 employees — [LinkedIn](https://linkedin.com/company/pure-real-estate-management)
- **One phone line and one inbox for everything.** Every community site lists the same leasing@pure-rem.com and 616-631-7769: Village East of Ada, Meadowood, Michigan Meadows and Evergreen — [villageeastofada.com](https://villageeastofada.com), [meadowoodgr.com](https://meadowoodgr.com/), [michiganmeadowsgr.com](https://michiganmeadowsgr.com/), [evergreentownhomesgr.com](https://evergreentownhomesgr.com/)
- **Office hours.** The listing shows Mon–Fri 9 AM–5 PM, closed Sat/Sun, 4.1★ from 36 reviews — [Exa place listing (Google data)](https://exa.ai/library/place/b662r32q8qc)
- **Their 24/7 promise is about maintenance, not leasing.** "Our staff is available 24/7 to help with any needs related to your property" — [Pure apartments page](https://purerealestatemanagement.com/pure-living-apartments-for-rent/). "24-hour maintenance team always ready" — [Meadowood](https://meadowoodgr.com/). "24-hour on-call staff" — [Village East](https://villageeastofada.com)
- **PM software is AppFolio.** The "Tenant Portal" button on the main site and the community sites links to `purerealestate.appfolio.com/connect` (seen in page HTML fetched 2026-10-19) — [purerealestatemanagement.com](https://purerealestatemanagement.com/)
- **Touring runs on ShowMojo.** The "Tour Your Way" button links to `showmojo.com/e5687d705d/l`, a ShowMojo listing page with live units. One example: Wilson Crossings 2BR at $2,195, min. 670 credit, income 3x rent — [ShowMojo listing page](https://showmojo.com/e5687d705d/l)
- **BetterBot chat is installed.** A BetterBot script (`evergreent.engine.betterbot.com/loader.js`) loads on meadowoodgr.com and evergreentownhomesgr.com. It was not seen on Village East, Michigan Meadows, Wilson Crossings or the corporate site (page HTML fetched 2026-10-19) — [meadowoodgr.com](https://meadowoodgr.com/), [evergreentownhomesgr.com](https://evergreentownhomesgr.com/)
- **Facebook chat.** The corporate site loads a Facebook Customer Chat plugin (`fb-customerchat` / `xfbml.customerchat.js`) — [purerealestatemanagement.com](https://purerealestatemanagement.com/)
- **What ShowMojo can add on top.** ShowMojo PHONE can answer listing calls with automation. "Live Answer" is a human call center, part of the Ultra plan at $2.70/unit/yr-plan or on-demand per call, using "US-based and off-shore agents". The "AI Virtual Agent" add-on works by web chat and text — [ShowMojo pricing](https://hello.showmojo.com/pricing/), [Live Answer KB](https://knowledgebase.showmojo.com/live-answer-24/7-on-demand-feature-overview). ShowMojo also sells an outbound AI voice agent at $1.25/lead. It calls back leads who didn't self-schedule: 5 min after drop-off, then +1 day, then +2 days. It is outbound only — [ShowMojo AI Outbound](https://hello.showmojo.com/solutions/ai-outbound-agent/)

### Inferences
- **The leasing line is unstaffed for a large share of the week.** One leasing specialist covers 628 units across 11 sites, and the office is closed nights and weekends. Even during business hours, calls go unanswered while she is on a tour.
- **Their after-hours coverage is probably built around maintenance.** All their 24/7 language is maintenance and on-call. Their "after-hours service" is likely a maintenance answering or on-call service. Those services take leasing messages; they don't book tours.
- **Their "AI service" is probably chat and text.** The likeliest candidates are BetterBot (chat; voice was only launched 2026-09-17) or ShowMojo's AI Virtual Agent (chat and SMS). The other possibility is AppFolio Realm-X Leasing Performer. It got voice in June 2026, but it is a paid add-on.
- **BetterBot's subdomain hints at an Evergreen-first install.** It is named "evergreent" and appears on only 2 of the community sites. It may have started as a pilot at Evergreen/Meadowood and never been rolled out across the portfolio.

### Gaps
- No public evidence names Pure's after-hours vendor. Calling 616-631-7769 at night or on a weekend is the only way to know. Nobody placed a test call for this research.
- We can't tell from outside whether Pure has AppFolio's Leasing Performer (voice or text) or BetterBot's voice tier switched on.
- No Pure job posts mentioning software were found.
- `secure.link5view.com` loads on the corporate site. It looks like a visitor-tracking pixel. The vendor was not identified.

## Q1: Which AI leasing tools are most common at SMB/mid-market PMs, and are they voice, text or chat?

### Takeaway
Until 2026 most tools an SMB/mid-market PM would own were **text, email and web chat**. Those include ShowMojo's and Tenant Turner's AI Virtual Agents, BetterBot's chat and older AppFolio Realm-X. Voice is newly added in 2026 to AppFolio (June) and BetterBot (September), and it sits behind add-ons. The enterprise voice-capable tools (EliseAI, Zuma, Funnel, RealPage) are priced and integrated for 500+ units on Yardi, Entrata or RealPage, not for an AppFolio shop with 628 units.

### Cited Findings
- **AppFolio Realm-X Leasing Performer.** It answers email and text 24/7 "within minutes", books showings and updates guest cards — [AppFolio marketing & leasing](https://www.appfolio.com/property-manager/marketing-leasing). Voice was added in June 2026: "picks up every phone call", multilingual, and Newbury Living got from first call to booked tour in 2.5 min (vendor claim) — [AppFolio blog, 2026-06-24](https://www.appfolio.com/blog/leasing-performer)
- **The Leasing Performer costs extra.** Performers are a paid add-on on Core ($1.49/unit), Plus ($3.20) and Max ($5.00), with no published price. The Leasing CRM it is built into is included only on Max — [MessageAgent read of AppFolio pricing JSON-LD, 2026-09-21 (competitor source)](https://messageagent.ai/appfolio-pricing), [AppFolio pricing](https://www.appfolio.com/pricing)
- **AppFolio adoption.** AppFolio says 96% of customers used at least one AI feature in 2025. That counts all Realm-X features, not the Leasing Performer — [AppFolio Q2 2025 earnings call](https://stockanalysis.com/stocks/appf/transcripts/338356-q2-2025/)
- **BetterBot is chat-first and added voice in September 2026.** The press release says voice AI "answers, qualifies, and routes phone calls", and claims "auto-resolves 98% of conversations" (vendor claim) — [PR Newswire 2026-09-17](https://www.prnewswire.com/news-releases/betterbot-closes-the-after-hours-leasing-gap-with-crm-and-voice-ai-302881794.html). An older BetterBot page said "Voice is coming soon" and claimed "62% of prospect interactions after hours" (vendor claim) — [BetterBot AI platform](https://www.betterbot.com/ai-platform). Reported pricing is $1.50–3/unit/mo (unconfirmed) — [LeaseUp Bulldog pricing roundup (competitor source)](https://www.leaseupbulldog.com/best/ai-leasing-assistant-pricing)
- **ShowMojo and Tenant Turner AI Virtual Agents are chat and SMS only.** Both pages say "Chat, text, convert… Starts on the web, continues over SMS." Tenant Turner's terms describe a web chatbot plus an SMS agent, white-labeled from TenantText — [ShowMojo AI Virtual Agent](https://hello.showmojo.com/solutions/ai-virtual-agent/), [Tenant Turner AI Virtual Agent](https://tenantturner.com/ai-virtual-agent/), [ShowMojo/Tenant Turner AI terms](https://hello.showmojo.com/ai-leasing-agent-additional-terms-and-conditions/)
- **EliseAI covers voice, SMS, email and chat, but is priced for large operators.** It is quote-only. Reported pricing is $3–6/unit/mo with about a $25K/yr minimum, from one competitor source. The common read is that it suits 500+ units — [AI Tools Bakery review](https://aitoolsbakery.com/blog/eliseai-review/), [GoShoal](https://goshoal.com/tools/property-management/eliseai)
- **Zuma (Kelsey).** Phone, SMS, email and webchat, with voice included. It integrates with Yardi, Entrata and Knock, with 30-day terms and a 30-day free pilot. Venn acquired Zuma on 2026-09-22 — [Zuma pricing](https://www.getzuma.com/pricing), [LeaseUp Bulldog](https://www.leaseupbulldog.com/best/ai-leasing-assistant-pricing)
- **Funnel.** Voice VLA has existed since September 2023 — [Funnel PR](https://funnelleasing.com/funnel-ai-solution-now-taking-renter-phone-calls/). There is a 2,000-unit minimum, with an archived list price of $2.05–$3.70/unit — [LeaseUp Bulldog](https://www.leaseupbulldog.com/best/ai-leasing-assistant-pricing)
- **RealPage AI Leasing Agent (Lumina).** Chat, text, voice and email, embedded in Knock and RealPage — [RealPage](https://www.realpage.com/apartment-marketing/crm/ai-leasing-agent/)
- **Buildium.** Its AI page doesn't name the Leasing Agent's channels. The pricing table lists "Prospect Voice & Chat" — [LeaseOwl comparison (competitor source)](https://leaseowl.app/ca/compare/built-in-pms-ai/)
- **Rentvine** has chat, email and text, but no calling — [LaunchEngine phone-systems guide](https://launchengine.com/guides/property-management-phone-systems)

### Inferences
- For an AppFolio + ShowMojo + BetterBot shop, the most likely current state is that **AI handles typed leads (chat, SMS, ILS email) while the phone still goes to a person, voicemail or a call center**. Our clean wedge is the phone channel and the moment of booking.
- If they have the AppFolio Leasing Performer with Voice, voice alone stops being the wedge. The angle moves to cost and minimums, to setup and accuracy, and to how much Pure would have to configure and watch over it.

### Gaps
- No neutral market-share data on AI leasing tools at SMB/mid-market PMs.
- No published adoption rate for the AppFolio Leasing Performer, voice or otherwise.

## Q2: What do after-hours answering services do (and not do) for leasing vs maintenance emergencies?

### Takeaway
Answering services are built for **maintenance triage**: is there water, is there heat, is someone locked out, then page the on-call tech. On leasing calls they mostly **take a message**. The operator doesn't know rent, availability or policies, and usually can't book against the leasing calendar. Pricing runs about **$1.09–$1.54/min** at the published rates found, so a 4-minute leasing call costs about $5–6 and produces a note, not a tour.

### Cited Findings
- **Two published rate cards (August 2026).** Specialty Answering Service: $44/mo + $1.54/min, down to $1.09 at 10K min. MAP Communications: $49 + $1.37/min. "Either way a four minute leasing call runs about $5 to $6" — [LetHub answering-service cost post (competitor source)](https://www.lethub.co/blog/property-management-answering-service)
- **Why they work for maintenance but not leasing.** "Emergency triage is the part these services do well… An after-hours maintenance call has a short, testable script… A leasing call does not." "The operator does not know your rent, your pet policy, your income requirement, or whether unit 4B is still open tonight. A prospect calling at 8pm gets a polite message taken" — [LetHub (competitor source)](https://www.lethub.co/blog/property-management-answering-service)
- **AnswerNet's standard flow.** Emergencies go to on-call staff, routine requests are logged as work orders, and "capture rental inquiries" is the default for small firms. Tour booking is listed as a capability, billed per minute, with $50–100 setup — [AnswerNet](https://answernet.com/industries/property-management-solutions/)
- **ShowMojo Live Answer.** Human agents (US and off-shore) answer listing questions and schedule showings. They ask only the first 3 screening questions on the phone, and anything they can't answer is "captured and forwarded as a question to you" — [ShowMojo Live Answer KB](https://knowledgebase.showmojo.com/live-answer-24/7-on-demand-feature-overview)
- **A PM's complaint about call-center reps.** A Multifamily Insiders user said reps "never specify to the callers that they are NOT onsite… the rep is not aware of their property and the info requested" — [Multifamily Insiders thread](https://www.multifamilyinsiders.com/apartment-ideas/the-front-lines/12790-looking-for-recommendations-for-after-hours-answering-service-for-leasing)
- **A PM on why she used a human rollover.** She routed calls to the office for 3 rings, then to a live answering service where prospects could get information or set an appointment. "It wasn't perfect but it prevented the generic AI responses" — [LinkedIn thread, Amy Mark CAM, 2026-04-22](https://www.linkedin.com/posts/dowmike_help-me-out-the-leasing-office-is-not-picking-activity-7452724765582086147-vsji)
- **5,081 communities called after hours since 2021.** 39.59% used plain voicemail. 10.41% were completely inoperable: disconnected, full voicemail, or calls that never forwarded. 14.33% had an unbranded or misbranded greeting. 7.95% took 30+ seconds to forward — [Courtesy Connection](https://www.courtesyconnection.com/Resources/Post/173448777056/what-we-learned-calling-5081-apartment-communities)
- **The AI phone layer is now cheap.** Retell's PM page lists $0.07–$0.31/min and says a traditional service "takes a message and relays it… the next morning" (competitor source) — [Retell](https://www.retellai.com/ai-answering-service/property-management-answering-service). Flowyte is $0.11/min (competitor source) — [Flowyte](https://www.flowyte.com/after-hours-answering-service/property-management)

### Inferences
- The clean frame is that **their after-hours service handles emergencies and we handle leasing**. We sit next to it, not instead of it. Only leasing calls get routed to us, and maintenance keeps going to their existing service.
- The per-minute meter means the answering service is paid more for long leasing chats that end in a message. We are measured by tours booked.

### Gaps
- No neutral study of how often human answering services actually book a tour versus take a message. The only number found is Entrata's 2013 Dominium pilot, a vendor case study: 2,312 interactions became 792 guest cards, about 400 appointments, and 21 leases in 90 days — [CaseStudies.com / Entrata](https://www.casestudies.com/company/entrata/case-study/dominium-converts-missed-calls-to-new-leases)
- Pricing for the PM-specific services named in the brief was not verified (PMAnswer, Ruby, AnswerConnect, "Property Management Answering Service").

## Q3: Published data on missed leasing calls, the share of leads after hours, and voicemail abandonment

### Takeaway
Most sources are vendors, but they agree on the direction. **About 40–60% of leasing calls go unanswered.** The after-hours share runs from **14% to 57%** depending on how "after hours" is defined. Most callers don't leave a voicemail: cited figures range from **72% to 87%**, and most of those are uncited.

### Cited Findings
- **Nurture Boss: 52.93% unanswered.** Measured across 20,506 rated calls nationwide. The answer rate is 5% at Monday 7am and 12% at Saturday 9am, with 0.80 calls/unit/month. A 250-unit property loses an estimated 4.7 leases/month (vendor data) — [Nurture Boss Revenue Gap Report 2026](https://info.nurtureboss.io/hubfs/The%20Multifamily%20Revenue%20Gap%202026%20%E2%80%94%20Nurture%20Boss.pdf)
- **The same report on AI coverage.** 40–47% of AI conversations happen after hours, and the average human response time is 36 hours, from a Flair x Nurture Boss secret shop (vendor data) — [Nurture Boss report](https://info.nurtureboss.io/hubfs/The%20Multifamily%20Revenue%20Gap%202026%20%E2%80%94%20Nurture%20Boss.pdf)
- **Fiona: 60.8% unanswered** across 170,825 calls in one quarter. Misses spike on weekday mornings and weekends (vendor data, reported by Digible) — [Digible, 2024-11-26](https://digible.com/our-thoughts/why-missed-calls-are-costing-you-leases-data-driven-insights-and-solutions-for-multifamily-operators/)
- **LeaseHawk 2018: 43% missed** out of 11.2M inbound calls tracked (vendor data) — [LeaseHawk](https://www.leasehawk.com/post/a-year-in-multifamily-2018-in-review-and-look-ahead)
- **Funnel 2023:** "40-49% of multifamily phone calls go unanswered" (vendor claim) — [Funnel PR](https://funnelleasing.com/funnel-ai-solution-now-taking-renter-phone-calls/)
- **NAA (2021 session recap):** "almost half of calls placed to leasing offices are missed, and 87% of prospective residents do not leave a voicemail". Also "40% of contact forms coming into a leasing office after hours" — [NAA](https://naahq.org/evolution-and-adaptation-leasing-agents)
- **The after-hours share depends on the cutoff.** NAA printed 14% of calls (2019), 40% of web forms (2021) and 35% of customers (2021). A January 2025 platform analysis of scattered-site portfolios found 56.8% of inquiries after hours, with weekends alone at 22.5% — [LetHub analysis (competitor source)](https://www.lethub.co/blog/after-hours-rental-inquiry-share-data)
- **More vendor after-hours claims.** Tenant Turner: "~61% of demand is after-hours" (vendor claim) — [Tenant Turner](https://tenantturner.com/ai-virtual-agent/). BetterBot: "62% of prospect interactions after hours" (vendor claim) — [BetterBot](https://www.betterbot.com/ai-platform)
- **Older consultant view.** Phones are answered 40–60% of the time during office hours and sent to voicemail after hours, when about 10–15% of calls arrive. A 2009 40-community test showed call-center properties got 32% more guest cards and 150 bps better revenue — [Multifamily Executive, Donald Davidoff, 2016](https://www.multifamilyexecutive.com/business-finance/commentary/from-leads-to-leases-how-to-maximize-your-results_o)
- **LiveVoice 2016 test calls.** After-hours test calls to 100 PM companies went to voicemail 87% of the time, and about half of those messages were never returned (answering-service vendor) — [LiveVoice](https://livevoice.com/property-management-companies-struggle-manage-phone/), [LiveVoice follow-up](https://livevoice.com/dont-people-return-phone-calls/)
- **A small landlord's own experience.** Of dozens of calls from a rent sign, "only roughly 10% left messages" — [BiggerPockets thread](https://www.biggerpockets.com/forums/52/topics/521402-return-missed-calls-when-they-dont-leave-a-voicemail)
- **AI tours booked after hours.** Funnel says 72% of AI-scheduled tours are booked after hours (vendor claim) — [LeadSixty summary of Funnel page](https://www.leadsixty.com/blog/ai-leasing-assistant/)

### Inferences
- The safest stats to quote are the 50–60% unanswered figures, citing Nurture Boss or Fiona and labelling them as vendor data. Pair them with NAA's "87% don't leave a voicemail". Avoid the uncited "72%" (CallHippo via MrLandlord).
- Pure's case is calls missed **during** business hours as well as after. Nurture Boss's Monday-morning and Saturday-morning answer rates fit an office with one leasing specialist out on tours.

### Gaps
- There is no neutral, peer-reviewed number for missed calls or voicemail abandonment. Every figure comes from a vendor or a consultant.
- No SFR- or townhome-specific call data separate from multifamily.

## Q4: Reviews and complaints about these incumbents

### Takeaway
The complaints repeat across sources:
- Prospects hang up on AI voice, or ask for a person.
- The AI gives wrong information unless someone keeps the knowledge base current.
- It books or cancels tours without telling the team.
- It only works well with a desk-bound team watching it.
- Enterprise tools carry minimums and lock-in.

On answering services, the complaints are that operators don't know the property and only take messages.

### Cited Findings
- **EliseAI on Multifamily Insiders (Aug 2026).** A 66-unit manager: "If I wasn't there constantly updating the information… she would give out the wrong info. It was infuriating." A 110-unit manager: the bot told people "we offered 24 month leases and we only offer 12." A 96-unit manager: "I hate how it schedules things for you without telling you… makes for twice the work." Another: "Voice can get frustrating for callers" — [Multifamily Insiders thread](https://www.multifamilyinsiders.com/apartment-ideas/the-front-lines/27577-does-anyone-use-eliseai)
- **EliseAI on r/PropertyManagement (quoted second-hand).** "you can't 'set it and forget it'… most people will ask for a representative once they get through the basics." Another: callers "knew it was a 'robot' and would just hang up". A scattered-site operator: "Out in the field with many sites, utterly frustrating and limited" — [Reallyo (competitor source)](https://www.reallyo.com/blog/eliseai-alternatives), [Housing AI Trends](https://housingaitrends.com/blog/best-ai-leasing-assistant-property-management/)
- **EliseAI on G2:** "issues with the AI bot scheduling appointments that were not requested or cancelling appointments when they should not be". Others call onboarding "time-consuming and a little cumbersome" — [Reallyo (competitor source)](https://www.reallyo.com/blog/eliseai-alternatives)
- **EliseAI data lock-in.** Conversation history and training don't transfer if you leave — [GoShoal](https://goshoal.com/tools/property-management/eliseai)
- **Leasing office leaning on AI (LinkedIn, April 2026).** A PM said: "The leasing office is not picking up the phone due to having AI." A commenter tells her team to "answer before the rollover… my live team will ALWAYS beat AI and call center" — [LinkedIn, Mike Dow](https://www.linkedin.com/posts/dowmike_help-me-out-the-leasing-office-is-not-picking-activity-7452724765582086147-vsji)
- **Call-center reps don't know the property** — [Multifamily Insiders 2018 thread](https://www.multifamilyinsiders.com/apartment-ideas/the-front-lines/12790-looking-for-recommendations-for-after-hours-answering-service-for-leasing)
- **Answering services just take messages.** "Answering services cost $200-$800/month, but agents have no property context… they only take messages" (competitor source) — [Gnosari](https://gnosari.com/blog/how-to-stop-losing-rental-leads-after-hours)
- **Communication failures in PM reviews.** In 7,556 one- and two-star Google reviews of 261 PM companies, a model tagged 61.1% "communication failure" and 30.6% "leasing and application". The labels are model-assigned, not verified events — [EIN Presswire / Sales Roadmap study, 2026-10-09](https://www.einnews.com/pr_news/948471773/7-556-negative-property-management-reviews-a-model-classified-82-6-of-7-554-as-mainly-about-how-the-company-is-run)

### Inferences
- Pure has one leasing specialist and works in the field across 11 sites. That is the profile where users say EliseAI-style tools are "utterly frustrating", because nobody is at a desk tending the AI. The pilot should show low maintenance: setup in about an hour, then it runs.
- **The handoff is where we win.** We need to hand back cleanly what we can't answer, never invent a tour, and keep the team informed.

### Gaps
- No specific reviews found for BetterBot or the ShowMojo AI Virtual Agent. BetterBot's G2 page was cited only second-hand.
- Couldn't reach Reddit threads directly. The quotes come via third-party roundups, and some of those are competitors.
- Facebook PM group sentiment was not searched in this pass.

## Q5: Questions that expose the gap without bashing the incumbent

### Takeaway
Ask questions that make the prospect check their own setup against specific moments: a Sunday 7pm call, the hour the leasing specialist is out on a tour, and the morning after. Each one is honest whatever they currently use.

### Cited Findings (what each question is built on)
- **"When someone calls about a townhome at 7pm on a Sunday, what happens: does it book the tour onto Brittany's calendar, or take a message for Monday?"** Answering services usually take messages for leasing — [LetHub (competitor source)](https://www.lethub.co/blog/property-management-answering-service). The office is closed weekends — [listing](https://exa.ai/library/place/b662r32q8qc)
- **"Is your AI on the phone line too, or mainly chat and text?"** BetterBot was chat-first until September 2026, and ShowMojo's and Tenant Turner's AI is chat and SMS — [BetterBot PR](https://www.prnewswire.com/news-releases/betterbot-closes-the-after-hours-leasing-gap-with-crm-and-voice-ai-302881794.html), [ShowMojo AI](https://hello.showmojo.com/solutions/ai-virtual-agent/)
- **"While your leasing specialist is out on a showing at 2pm on a Tuesday, who picks up 616-631-7769?"** The miss rate during business hours is 50%+, and worst on Monday and Saturday mornings — [Nurture Boss](https://info.nurtureboss.io/hubfs/The%20Multifamily%20Revenue%20Gap%202026%20%E2%80%94%20Nurture%20Boss.pdf)
- **"Is your after-hours service set up mostly for maintenance emergencies, or does it handle leasing questions like pricing, pets, and the 670 credit minimum?"** — [LetHub](https://www.lethub.co/blog/property-management-answering-service), [ShowMojo listing criteria](https://showmojo.com/e5687d705d/l)
- **"Do you know how many leasing calls last month ended in voicemail with no message left?"** 87% don't leave one — [NAA](https://naahq.org/evolution-and-adaptation-leasing-agents)
- **"If the AI doesn't know an answer, how does that land with your team, and how often does someone have to update it?"** Users say accuracy depends on someone constantly updating it — [Multifamily Insiders](https://www.multifamilyinsiders.com/apartment-ideas/the-front-lines/27577-does-anyone-use-eliseai)
- **"Is the AI live on every community's site and number, or just a couple?"** BetterBot was seen only on Meadowood and Evergreen.

### Inferences
- **Framing.** We plug into what they have and take only the leasing calls their people and their after-hours service miss. Maintenance stays with their current service.
- **A 30-day pilot on unanswered and after-hours leasing calls is easy to justify.** It doesn't touch their AppFolio, ShowMojo or BetterBot setup, and their own call logs give the before-and-after numbers.

### Gaps
- Whether each question lands depends on what they actually run. One test call to their line at night or on a weekend would replace most of this guesswork.
