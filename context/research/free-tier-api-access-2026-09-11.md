# Free-tier API access audit (2026-09-11)

Bar for YES: the vendor's own pricing table or sentence says the free plan includes API access. LinkFinder AI, Prospeo and Findymail moved to yes per the finder's notes.

## Explicit yes

Sorted by free volume.

| Vendor | Quote | Free volume | Card | Inputs | URL |
|---|---|---|---|---|---|
| Verifox AI | "$0 forever, 1,000 free verifications... Full API and bulk CSV, No card required" | 1,000 (2,500 work email), never expire | No | domain search | https://verifox.ai/pricing |
| Verifalia | "Access to our API is included for free with all of our plans, including the Free plan!" | 25/day | No | domain search | https://verifalia.com/email-verification-api |
| Reoon | "Live API Email Validation... Verify up to 600 emails per month." | ~600/mo | No | domain search | https://www.reoon.com/email-verifier/ |
| Bytemine | "500 free credits/month. Full API access. $0 to start." | 500/mo, 12 months | Not stated | domain search | https://www.bytemine.ai/developer-suite |
| Emailable | "Create a free account for 250 verifications at no cost... drop our API into your app" | 250 one-time | No | domain search | https://emailable.com/faq/ |
| Huntr | "$5 in free credits, 185 standard research requests. No card needed." | ~185 one-time | No | domain search | https://tryhuntr.com/dashboard |
| Prospeo | "Yes, the Free plan includes limited API access" | 100/mo | Not stated | not recorded | https://help.prospeo.io/en/article/how-to-create-an-account-on-prospeo-for-free-5inxir/ |
| People Data Labs | "Free \| $0/mo \| Up to 100 monthly records" | 100/mo | Not stated | domain search, verification | https://docs.peopledatalabs.com/docs/create-an-account |
| ZeroBounce | "100 free monthly email verification credits and 10 Email Finder queries. Get your API key" | 100 + 10 finder/mo | No | domain search | https://www.zerobounce.net/apis/email-validation-api |
| Explorium | "sign up to Explorium's free platform trial you'll be assigned your unique API key" | 100, 90 days | No | not recorded | https://explorium-api.readme.io/docs/getting-your-api-key |
| MillionVerifier | "Email Verification API... 100 free credits · No credit card needed" | 100 one-time | No | domain search | https://www.millionverifier.com/services/email-verifier-api/ |
| Datagma | "Free $0 forever... 90 emails/month... API access" | ~90 emails + 3 phones/mo | No | not recorded | https://datagma.com/pricing |
| Hunter.io | "50 credits/month... API access" | 50/mo | No | not recorded | https://help.hunter.io/en/articles/11060999-what-s-included-in-hunter-s-free-plan |
| GetProspect | "All our plans (including the Free plan) provide equal access to all our features" | 50 emails, 100 verifications, 5 phones/mo | No | domain search, name+domain, verification, bulk CSV | https://getprospect.com/help-center/billing-subscriptions/our-pricing-plans-and-their-components |
| Kendo Email | "retrieve your API key... Every new account includes 50 free credits" | 50/mo | No | not recorded | https://kendoemailapp.com/home/api5 |
| Voila Norbert | "You can quickly get started with a free API key." | 50 one-time | Not stated | name+domain, verification | https://www.voilanorbert.com/ |
| Lusha | "Every user gets their own API key by default, on every plan including Free" | 40/mo | Not stated | not recorded | https://docs.lusha.com/user-guide/lushas-api/all-there-is-to-know-about-lushas-api |
| LinkFinder AI | "full access to every feature, API... No credit card required." | 25 one-time | No | domain search | https://linkfinderai.com/pricing |
| GetEmail.io | "Free $0/month - 10 Credits... API" | 10/mo | No | not recorded | https://getemail.io/pricing/ |
| NeverBounce | "10 credits for free. These credits can be used... through the API." | 10 one-time | No | domain search | https://www.neverbounce.com/help/how-does-pricing-and-billing-work |
| Findymail | "Free API access on all plans." | 10 + 10, one-time trial | No | not recorded | https://www.findymail.com/pricing/ |

Caveat: Kendo's pricing table lists API only under Enterprise; the yes is from a separate vendor page.

## Explicit no

- Anymailfinder: "verify your card... 100 free credits... valid for 14 days".
- Snov.io: "API & webhooks access and export are not available in Trial."
- Skrapp: "API Integration: Free: —, Professional: —, Enterprise: ✓".
- Enrich Layer: "Trial credits expire 30 days from your account creation date."
- Coresignal: "7 day free trial... Trial credits expire at the end of the 7-day period."
- Reverse Contact: "We don't offer a free trial".
- ScrapIn: "ScrapIn doesn't offer a free plan."
- Apollo: "We also offer API Access on our Custom plans".
- ContactOut: "We are only able to offer API at the Enterprise level."
- SignalHire: API access checked only under paid tiers.
- Tomba: 25/mo Free tier in docs, no free column on pricing table.
- Wiza: "API access is restricted to Wiza's paid plans".
- Kaspr: "Basic API access is available from our Starter plan onwards".
- Cognism: "no free tier, no trial and no self-serve signup".
- UpLead: "Quick Search API is available on the Professional, Elite, and Enterprise plans only."
- Enrichley: "API keys are generated automatically for paid accounts".

## Not stated

- YepAPI: $5 one-time credit, no plan table.
- emailfinder.dev: only paid tiers from €19/mo.
- emailapi.ai: 25 credits/mo at $0, API not called out.
- FindThatLead: free plan list never mentions API.
- AeroLeads: no sentence ties API to the free account.
- Crustdata: no free column on pricing page.
- Lix: 50 credits/mo tier, API checkmark unclear. Needs visual check.
- Nimbler: vendor pricing page failed to fetch.
- RocketReach: 5 free lookups, API not tied to free tier.
- Bouncer: signup credits not tied to API.
- Scrubby: 200 one-time credits, "API access" only in paid lists.

## Test order


1. Hunter.io: `HUNTER_API_KEY`.
2. GetProspect: `GETPROSPECT_API_KEY`.
3. Prospeo: `PROSPEO_API_KEY`.
4. Datagma: `DATAGMA_API_KEY`.
5. Voila Norbert: `VOILANORBERT_API_KEY`.
6. Kendo Email: `KENDO_API_KEY`.
7. Lusha: `LUSHA_API_KEY`.
8. People Data Labs: `PDL_API_KEY`.
9. Bytemine: `BYTEMINE_API_KEY`.
10. Huntr: `HUNTR_API_KEY`.
11. Explorium: `EXPLORIUM_API_KEY`.
12. ZeroBounce: `ZEROBOUNCE_API_KEY`.
13. LinkFinder AI: `LINKFINDER_API_KEY`.
14. GetEmail.io: `GETEMAIL_API_KEY`.
15. Findymail: `FINDYMAIL_API_KEY`.
16. Verifiers: `VERIFOX_API_KEY`, `VERIFALIA_API_KEY`, `REOON_API_KEY`, `EMAILABLE_API_KEY`, `MILLIONVERIFIER_API_KEY`, `NEVERBOUNCE_API_KEY`.
