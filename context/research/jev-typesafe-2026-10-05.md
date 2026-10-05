# Jev (TypeSafe AI): what it is, what the evidence says, and where it fits our outbound loop

Researched 2026-10-05 for Luka's question: should Jev handle the persona distribution (Share % per campaign) so strategy changes stop needing code changes, with the Claude Code operator calling Jev as a tool?

## Verdict

- **Not for the distribution itself.** The split (50/20/20/10 per persona, max people per account, one person per campaign per firm) is exact arithmetic over a whole batch. Jev answers one closed question about one piece of text, each call independent, with no memory of the other people in the batch, so it cannot hold a quota. Independent tests also show it is weakest exactly where business rules live inside the question (an unseen priority rule: 44.7% accuracy). The thing that makes strategy changes code-free is configuration: the `Share %` column (added 2026-10-05) plus a few rule cells, read by a small deterministic allocator. Changing strategy then means editing numbers in the sheet.
- **Yes for the per-person judgments around it.** Short text, a closed set of answers, high volume, a human-review fallback: that is Jev's measured sweet spot. Our best first use is persona classification (title plus company context to C-suite, head of leasing, leasing manager, leasing agent, operations, maintenance, other) and "does this property manager also do leasing?", because people supply, not the holds, caps our batches (2026-10-04 what-if: 168 of 256 people excluded as operations, 16 with no team or level, about 1,000 titles left unclassified by the finder on 2026-09-15).
- **Pilot first, on our own labelled data**, before anything acts on an answer. The independent evidence is consistent: accuracy depends on how the question is split and on the data, and the probabilities need a per-question recalibration.

## What Jev is (primary sources)

- TypeSafe AI, San Francisco; founders Diogo Almeida (ex-OpenAI, InstructGPT/RLHF), Erik Gafni, Sasha Sheng; out of stealth 2026-09-15 with a $40M seed led by DCVC. Model `jev-1.13.0`. https://typesafe.ai/blog/introducing-system-one-models-and-jev
- A "System One" model: state (text or JSON) plus named typed questions in, one answer per question out, with probabilities. Three question types: `choice` (up to 255 options), `score` (2 to 10 ordered levels), `noul` (yes/no probability). It writes no text and does not explain itself.
- One endpoint, `POST https://api.typesafe.ai/v1/systemone`; SDKs `typesafe-sdk` (Python, `TypeSafeClient.system_one`) and `@typesafe-ai/sdk`. 64k context, text only, English first, no fine-tuning, 1,200 requests a minute. Price $0.042 per million input tokens, output free; TypeSafe says it cannot yet prove the price is not subsidised. https://genaibrief.com/news/typesafe-ai-launches-jev/ , https://learnjev.com/reference
- Also on Vercel AI Gateway (`typesafe-ai/jev`, zero data retention per request), OpenRouter and Cloudflare. https://vercel.com/changelog/typesafe-ai-jev-now-available-on-ai-gateway
- Agent access: an official Claude Code skill (`claude plugin marketplace add typesafe-ai/skills`) and several MCP servers (`uvx jev-mcp-server install claude-code`; Composio has a Jev toolkit). https://libraries.io/pypi/jev-mcp-server , https://composio.dev/toolkits/jev/framework/claude-code

## What independent tests found (not TypeSafe's numbers)

- **Accuracy:** level with mid-price LLMs, 6.5 to 11.5 points behind the frontier in the cleanest comparison. https://dev.to/aws-builders/jev-after-eight-days-of-independent-tests-level-with-mid-price-llms-behind-the-frontier-1c60
- **Best on short input with crisp labels;** accuracy and confidence fall together as input grows, labels blur, or the question carries business logic. Confident answers were right 90 to 100% of the time; the middle is a coin flip. About 16,000 calls. https://amankumar.ai/blogs/jev-measured
- **Question design decides accuracy:** a phishing check went from 62.6% (one question) to 95.0% (five narrow questions, weights fitted on 1,000 labelled examples). Probabilities came out overconfident on some question types and underconfident on others. https://www.beri.net/article/typesafe-jev-typed-decision-model-calibration-decomposition-shadow-eval
- **Calibration audit (3,244 questions):** the same reviews asked as yes/no were several times worse calibrated than asked as a two-option choice (ECE 0.091 vs 0.020); on a 4-way task, answers stated at about 75% were right 61% of the time. https://lsmeng.github.io/blog-jev-confidence.html
- **Unseen business rule:** on 900 synthetic tickets with a priority rule it had never seen, 44.7% accuracy, ECE 0.325. https://www.jevdirectory.org/resources/jev-ood-calibration
- **As a rubric judge** it matched flash-tier LLM judges in most comparisons at 16 to 325 times lower cost; ahead on binary checklist criteria, behind on ordinal ones. https://arxiv.org/html/2609.29769v1
- **"Can't hallucinate" means the format only;** a well-formed answer can still be wrong. Recommended practice everywhere: a shadow test on your own past cases first (an afternoon, a few cents). https://agentmelt.com/blog/is-jev-accurate/ , https://tsukumo.ch/blog/jev-bounded-probability-benchmark
- **Cost claim holds; speed and calibration claims only partly.** https://medium.com/@pravvich/typesafes-jev-beyond-the-hype-an-independent-benchmark-8bdc1c99d000

## How builders use it (X and LinkedIn, September 2026)

- The common rule: if the step creates text, it stays with the LLM; if it picks from a list, scores, or answers yes/no, it goes to Jev; an exact rule stays in code. (@simplifyinAI, "JEV 101") https://threadnavigator.com/thread/2101615737756684455/
- Router in front of agents: an 8-way support router cut routing latency 53% and cost 97% vs a Claude Sonnet router; model-tier routing on 8 SWE-Bench tasks kept 8/8 at about half the cost, 335 decisions with no errors. https://www.linkedin.com/posts/fernandocirone_replacing-the-llm-router-with-jev-in-a-activity-7506848569224572928-sb8u , https://www.linkedin.com/feed/update/urn:li:activity:7507822284003504130
- High-volume classification: 10,000 tweets for $0.28, 83.5% agreement with blind labels, 93% when confidence was 0.9 or higher. https://twitter-api.hashnode.dev/classify-10-000-tweets-with-jev-and-the-x-api-real-costs
- Verifier/guardrail layer behind generative agents: tool-call gating, grounding checks, stop checks, memory-write filters. https://threadnavigator.com/thread/2100754364545761643/

## Where it would fit our loop, ranked by value

1. **Persona classification at the finder** (title plus company context to persona; "does this PM also lease?"). The biggest lever on supply. Confident answers act; the middle goes to review or to the bench.
2. **Opener check before stamping** (narrow yes/no questions: does it ask for a call, does it mention the podcast, does it name the company, does it fit this campaign). Would have caught the 2026-10-05 finding that 4 C-suite sales picks carry openers written for podcast or mentorship.
3. **Reply triage** (interested, not interested, out of office, referral, unsubscribe) into Attio tasks.
4. **Firm-level classification** (residential vs commercial, operator model) from website text.
5. **Listing still available?** (yes/no from the listing page text), once Luka defines the listing process.

Not a fit: the per-persona split, account caps, campaign-per-firm rules, demand and batch sizing. Those stay as sheet configuration and a few lines of deterministic code.

## Risks

- Three weeks old, closed weights, no technical paper, no fine-tuning, one model version; pricing possibly subsidised; very loud launch hype (40M X views, $10B approach reports).
- Calibration is not trustworthy out of the box on our data; it needs a per-question check on 50 to a few hundred of our own labelled examples.
- Data: names and job titles leave our systems; use zero data retention (Vercel AI Gateway per request, or TypeSafe enterprise).

## Pilot shape (if Luka approves)

Shadow test only, nothing acts on answers: about 300 people already in Attio, labelled once by a human with the persona taxonomy; ask Jev the persona question (a choice, never a yes/no, per the calibration audit) plus "also does leasing?"; compare against the labels and against the finder's current classifier; report accuracy, accuracy when confidence is at least 0.9, and the share that would go to review. Cost: cents. Decision gate set by Luka before the run.
