# Unipile prior art: has someone already built the sequencer we would build? (2026-09-17)

Companion to `unipile-reliability-2026-09-17.md`, which answered "is the vendor credible" and priced the
build at 15 to 22 engineering days. That file deliberately did not ask the next question: **how much of
those 22 days has somebody else already written down, and where do the numbers in our pacing governor come
from?** This file answers exactly that and nothing else.

Method: GitHub's repository, code and contents APIs (authenticated, so code search is available), the npm
registry and its download API, PyPI, the GitLab projects API, Unipile's own documentation via the `.md`
version of every ReadMe page and both `llms.txt` indexes, and Exa web search and fetch for everything else.
Every fact carries a URL and the date it was read. **"Not found" means we looked and did not find it.**
Nothing here required an account, a trial or a form. Facts already established in
`unipile-reliability-2026-09-17.md` (the v1 vs v2 split, webhook retries, the proxy model, the checkpoint
model, the accept-detection lag, the company record) are **not repeated**; this file only adds what is new.

---

## (a) The one-screen answer

**Yes. Most of it. Two MIT-licensed repositories between them contain roughly the governor and roughly the
state machine we costed at 22 days, and a third contains the counting model we had not thought of.**

The build in `unipile-reliability-2026-09-17.md` section 6 has eleven work packages. Public, permissively
licensed prior art covers packages 2, 3, 4, 5 and 6 in recognisable form. What it does not cover is
packages 1, 7, 8 and 10, which are the parts specific to us: our campaign store, our inbox, our Attio
mirror and our `SendingProvider` adapter. That is the honest split.

**The three most reusable sources, in order.**

1. **`CassiaResearch/openclaw-unipile`, MIT, TypeScript, last push 2026-05-09.** This is our pacer and our
   governor, already written and already tested. Per-category rolling daily, weekly and monthly quotas; a
   working-hours gate with a real IANA timezone and a weekday set; a 90-second minimum spacing between
   invitations; 400 to 1500 ms jitter before every call that reaches LinkedIn; a 4-hour cooldown per
   polling tool; a mutex that serialises writes but deliberately not reads; 429 and 500 responses charged
   at **5x cost** against the bucket; usage persisted as plain JSON that splits real calls from penalty
   inflation; and an error-code to recovery map in which `timeout` means *indeterminate, verify before you
   retry*. Its defaults are Unipile's published numbers, transcribed. Nine source files, eleven test files.
   Read `src/rateLimit/categories.ts`, `src/rateLimit/pacing.ts`, `src/configSchema.ts` and
   `skills/unipile-linkedin/references/error-codes.md` before writing a line of our own governor.
2. **`Othmane-Khadri/YALC-the-GTM-operating-system`, MIT, TypeScript, 304 stars, last push 2026-08-20.**
   The closest public thing to the exact build we are contemplating: a multi-tenant LinkedIn campaign engine
   on Unipile with a real sequence state machine (`Connect_Sent` to `Connected` to `DM1_Pending` to
   `DM1_Sent` to `DM2_Pending` to `DM2_Sent` to `Expired` or `No_Reply`), business-day delays, a
   timezone-aware send window, a SQLite token bucket, and a reply blocklist checked before every single
   send. **Its most important decision for us: it detects accepts by polling `listRelations(500)` and
   diffing, and it does not use the `relation.new` webhook at all.** It also ships a HeyReach importer,
   which tells you what it thinks HeyReach is for.
3. **`mvanhorn/printing-press-library`, `library/social-and-messaging/unipile`, Apache-2.0, Go, last push
   2026-09-17.** One file matters: `internal/cli/budget.go`. It computes invitation headroom on a rolling
   24-hour and rolling 7-day window, and it counts from **Unipile's synced invitation history, not from its
   own send log**, so invitations Luka or Mahan send by hand from the LinkedIn app count against the
   budget. Our design has two humans sharing the seats with the machine. We did not have this idea and we
   need it.

**The three things prior art is unanimous about, which should change our design.**

- **Plan on the weekly ceiling, not the daily one.** Unipile publishes 80 to 100 invitations a day and
  about 200 a week for a paid account. Those do not multiply: five days at 80 is 400. Every serious
  implementation treats the daily figure as a burst ceiling it never uses and paces to the weekly number.
- **Poll, do not trust the webhook.** The most-starred open-source Unipile campaign engine reconciles
  accepts entirely by polling relations. Unipile's own v1 limits page says the relation list should be read
  *"only a few times a day with randomly spaced intervals of several hours"*, and its v2 page puts a
  ceiling of roughly **4 relation calls an hour** with the warning that more *"may result in disconnection
  for some accounts"*. A 4-hour cooldown per poll, as openclaw enforces, satisfies both.
- **Randomise the cap, not only the gap.** InstaPy's quota supervisor (18,244 stars, GPL-3.0) has run
  hostile-platform pacing for nine years and does two things nobody in the Unipile ecosystem does:
  `stochastic_flow` randomises the peak values themselves each hour and each day, and `sleepyhead` wakes up
  a random amount of time *after* the window boundary rather than exactly on it. A governor that sends
  exactly 40 a day and resumes at exactly 09:00 is a pattern.

**The two findings that should change a number we already run.**

- **Our 40 invites per seat per day is at the very top of the market and should not survive a move to
  Unipile.** Section (e) sources every knob. Unipile's docs bless 80 to 100 a day, and **no practitioner
  anywhere in the public record reported running above about 40**. The vendors who actually carry the
  support cost of a restricted account cluster at **15 to 25**: HeyReach defaults to 25 and auto-freezes
  near 100 a week, lemlist caps at 20, Salesflow enforces 15. The one team publicly running production
  Unipile settled on **15 a day** and reported their soft warnings *"stopped completely"*. Forty a day is
  200 a week, which is HeyReach's absolute ceiling and twice the number HeyReach itself freezes at. **Worth
  raising against the HeyReach configuration today, regardless of vendor.**
- **The cheapest safety rule in the file is a hard stop, not a lower cap.** Every credible source, LinkedIn
  included, says the same thing: a checkpoint, a CAPTCHA, an "unusual activity" banner, a `422
  cannot_resend_yet` or a repeated 429 must halt that seat's lane and page a human, with **no automatic
  retry ever**. As one operator put it, *"retrying through them is what converts a soft warning into a hard
  restriction."* LinkedIn's own instruction on an automation suspension is to disable the tool and wait, and
  *"repeated suspensions may result in permanent restriction."* This costs two lines of code.

**Somebody has already built and shipped this product, and sells it for $19 a month.** Ampliflow
(ampliflow.in) is a first-party-confirmed multi-step LinkedIn sequencer running *"server-side on the Unipile
API"* with an If/Else builder, a unified inbox, auto-pause on reply and a published safety feature list. It
is proof the build is feasible for a tiny team, and it is a warning about the economics: **if price were the
only reason to leave HeyReach, Ampliflow at $19 beats both HeyReach at $158 and a 22-day build at any rate
we value our time at. The reason to build is control, not cost.**

**What is genuinely missing from the public record, and which we would therefore have to invent.** Nobody
has published a **pending-invitation withdrawal policy** (every withdrawal project found is a browser DOM
clicker that withdraws everything, with no age rule), nobody has published a **ramp schedule for a
reactivated account** on Unipile (the only numeric ramp in their entire documentation is for **Facebook**),
**Unipile publishes no sample code for a drip sequence at all**, and **nobody has ever published a measured
`relation.new` lag**. The 8-hour figure is Unipile's own stated ceiling with no observed p50 behind it, and
it is the largest unknown in the build.

**The blunt read on the build cost.** Prior art does not make the 22 days into 5. It makes the *risky* days
cheaper: the pacer, the error taxonomy, the reconciler shape and the budget accounting are the parts we
would have got wrong, and all four are readable in public, permissively licensed code today. Call it a 3 to
5 day reduction and, more importantly, a large reduction in the odds of shipping a governor with a bug that
costs a LinkedIn seat.

---

## (b) Open-source projects built on Unipile

Metadata from the GitHub API and the npm registry, read 2026-09-17. "Borrow?" is a judgement about whether
the pacing or state logic is worth reading before we write ours.

| Project | Lic | Stars | Last push | What it actually implements | Borrow? |
|---|---|---|---|---|---|
| **CassiaResearch/openclaw-unipile** | **MIT** | 3 | 2026-05-09 | Full rate governor: per-category rolling day/week/month quotas, working-hours gate (IANA tz + weekday set), 90 s min spacing between invitations, 400 to 1500 ms jitter, 4 h per-tool polling cooldown, writes-only mutex, 429/500 charged 5x, JSON usage store splitting `calls` from `penalty`, heartbeat during spacing waits, 17-row errorCode to recovery map, 11 test files | **Yes. The single most reusable artifact found** |
| **Othmane-Khadri/YALC-the-GTM-operating-system** | **MIT** | 304 | 2026-08-20 | Multi-tenant campaign engine: `campaign/tracker.ts` (1,018 lines) sequence state machine, `campaign/schedule.ts` timezone send window + business-day delays, `rate-limiter/index.ts` SQLite token bucket with atomic decrement, `campaign/blocklist.ts` reply suppression, A/B significance, HeyReach importer, `UPSTREAM-UNIPILE-BUG-REPORT.md` | **Yes. The closest public analogue of our build** |
| **mvanhorn/printing-press-library** (`library/social-and-messaging/unipile`) | **Apache-2.0** | 2,020 (repo) | 2026-09-17 | Go CLI over the whole v1 surface plus a local SQLite mirror; `internal/cli/budget.go` computes rolling 24 h / 7 d invitation headroom **from synced invitation history, so hand-sent invites count** | **Yes, for the counting model** |
| **Qandaba/qandaba-unipile** | **none** | 0 | 2026-07-31 | `normalize.ts` (total, never throws, returns `{ok:false,reason}`), `verify.ts` (constant-time `X-Unipile-Auth` compare), `backfill.ts` (REST history mapped to the **same** canonical event with the **same** `externalId` of `chatId:messageId`, so live and backfilled messages dedupe against each other), host-adapter seam, 8 test files | **Read only.** No licence, so ideas not code. The shared-externalId dedupe is the idea |
| **techiemaya-admin/lad-feature-campaigns** (and `-apollo-leads`) | none | 0 | 2026-02-24 | `UnipileOutreachSequenceService.js`, 795 lines: Unipile's published limits as constants, `generateSendingSlots()` skips weekends and spreads the daily quota across 09:00 to 18:00 at even intervals with plus or minus 15 min jitter, slots persisted with `pending`/`sent`/`failed`, 2 to 5 s delay between sends | **Read only.** It is Unipile's own guide, literally implemented |
| **Kazemkhani/outbound-intelligence-engine** | Apache-2.0 | 1 | 2026-09-14 | Not code but policy: `.claude/skills/channel-limits/SKILL.md` states LinkedIn off by default, mandatory human approval queue, `DRY_RUN` defaults true, quiet hours everywhere, stop on reply, and *"roughly ~100 connection requests per account per week"* as the 2026 ceiling | Policy posture only |
| DaInfernalCoder/prospectr | none | 2 | 2025-11-02 | `lib/invitation-service.js`: a tight `for` loop over recipients with a profile fetch then an invite, **no daily cap, no jitter, no working hours, no spacing** | **No. Useful as the worked example of what not to ship** |
| itsAR-VR/seeding-tool | none | 0 | 2026-09-16 | `apps/web/lib/unipile/dms.ts`: a single hard invariant, `const DAILY_DM_LIMIT = 20`, checked against today's send count | Data point only |
| Diiiploy/audienceos-command-center, growthpigs/bravo-revos | none | 2, 0 | 2026-05-01 | `lib/unipile-client.ts`: REST wrapper with a mock mode and explicit 429 handling (`RATE_LIMIT_EXCEEDED: LinkedIn daily DM limit reached`) | No |
| Sundeepg98/mcp-server-unipile | MIT | 4 | 2026-02-26 | MCP server, 95 tools over the Unipile API. No pacing | No |
| honeybluesky/mcp-unipile | MIT | 16 | 2025-01-07 | Most-starred third-party Unipile repo. MCP wrapper, no pacing, untouched since Jan 2025 | No |
| bhaktatejas922/unipile-linkedin-mcp, vzbaggio/unipile-linkedin-mcp, `@klutometis/linkedin-mcp`, `@closiqode/mcp-server-unipile` | MIT | 2, 1, n/a, n/a | 2026-01 to 2026-06 | MCP wrappers | No |
| `n8n-nodes-unipile-api` (salmannn4321) | MIT | n/a | npm 1.0.6, 2026-03-31 | n8n community node: list accounts, get profile and provider id, send invite with or without note, send DM, send InMail, **withdraw a pending invite**, list conversations. 56 downloads in the 30 days to 2026-09-11 | Endpoint map only |
| `n8n-nodes-unipile` (HeartwinJ) | MIT | 1 | npm 1.1.0, 2026-04-23 | Broader n8n node: accounts create/delete/reconnect/restart/resync, **solve-checkpoint and resend-checkpoint**, hosted link. 50 downloads/month | Checkpoint surface is the interesting part |
| `unipile-node-sdk` (official v1) | MIT | 48 | npm 1.9.3, 2025-05-21 | Official v1 SDK. **222,138 downloads** in the 30 days to 2026-09-11 despite being 16 months stale | Reference |
| `@unipile/sdk` (official v2), repo `unipile/unipile-node` | **none on the repo** | 5 | npm 2.48.0, 2026-09-16 | Official v2 SDK, actively shipped. 12,336 downloads/month | Reference |
| `unipile/unipile-python` | none | 0 | 2026-09-15 | Official Python SDK, v2-beta only, OpenAPI-generated. **`pypi.org/pypi/unipile` returns 404**, confirmed 2026-09-17 | No |
| Nardjo/unipile-cli | MIT | 0 | **2026-09-17** | Agent-ready v1 CLI built with api2cli, created the same day as this file: accounts, users, relations, invitations (list/send/cancel), search, chats, raw escape hatch | Fresh, thin, no pacing |
| fuushyn/unipile-cli, eannchen/unipile-connector, CakeCrusher/unipile-python, iturdikulov/i-unipile-sdk, DevByAli/unipile-python-community | MIT / MIT / none / NOASSERTION / MIT | 0 to 1 | 2025-05 to 2026-08 | Thin wrappers and hosted-auth demos | No |

**Ecosystem totals, read 2026-09-17.** GitHub returns **81 repositories** matching "unipile"; npm returns
**24 packages**; **GitLab returns 0 projects** (`gitlab.com/api/v4/projects?search=unipile`, empty array);
PyPI has **no `unipile` package** (404). A **community-built Make app exists** at
`apps.make.com/unipile-5dpj96`, listed as `unipile-community` with Make's own disclaimer *"Make does not
maintain or support this integration"* (read 2026-09-17). **No Zapier app listing was found**
(`zapier.com/apps/search?q=unipile` returned a page containing zero occurrences of the string, and
Unipile's own Zapier page documents webhooks plus generic HTTP calls rather than an app), and no official
n8n integration exists, consistent with the reliability file.

### Transferable pacing logic from projects NOT on Unipile

| Project | Lic | Stars | Last push | The module worth reading | What transfers |
|---|---|---|---|---|---|
| **InstaPy/InstaPy** | GPL-3.0 | 18,244 | 2025-03-03 | `instapy/quota_supervisor.py`, documented in `docs/settings.md` | Per-action **hourly and daily** peaks, not just daily. `stochastic_flow=True` **randomises the peak values themselves** each new hour and day. `sleepyhead=True` wakes a random amount of time after the boundary instead of exactly on it. A `sleep_after` policy that chooses per action between *skip this action* and *sleep until the window resets*. A global `peak_server_calls` budget separate from the per-action budgets. **GPL-3.0, so read the design and write our own** |
| **ethbak/connexion-for-linkedin** | Apache-2.0 | 34 | 2025-09-03 | `connection_automator/linkedin_bot.py`, `check_weekly_limit()` | The ceiling is **detectable, not only guessable**: it matches LinkedIn's literal modal, `<h2 id="ip-fuse-limit-alert__header">You've reached the weekly invitation limit</h2>`, and stops the run. On the API path the equivalent signal is the `422 cannot_resend_yet` that Unipile documents. Treat that error as *stop the week*, not *retry later* |
| MarsToPluto/Withdrawly (6 stars, 2024-11-26), StuffbyYuki/LinkedIn-Invitation-Withdrawer (MIT, 4 stars, 2023-10-18), halimbahae/LinkedIn-Bulk-Invitation-Withdraw-Script-2025 (4 stars, 2025-08-30) | mixed | <10 | 2023 to 2026 | n/a | **Nothing.** All three are browser DOM clickers that withdraw every pending invitation with no age rule, no cap and no policy. **No open-source pending-invitation withdrawal policy engine was found** |

---

## (c) Unipile's own guidance, beyond what the reliability file already covered

`unipile-reliability-2026-09-17.md` section 4.3 quoted the headline invitation and profile numbers and the
"30 to 50 daily at random intervals" line. Everything below is additional.

### The numbers on the v2 limits page that the v1 page does not carry

`https://developer.unipile.com/v2.0/docs/provider-limits-and-restrictions.md`, `updatedAt` **2026-08-05**,
read 2026-09-17.

| Action | v2 figure | Note |
|---|---|---|
| **Minimum gap between actions** | *"space out actions randomly with intervals of ~1 minute, distributed across multiple launches during working hours"* | **This is the only minimum-gap number Unipile publishes anywhere.** The v1 page says only "space out all calls" |
| Message sending | **100 to 150 per account per day** | The v1 page folds messages into a generic "100 per day" for unlisted routes |
| Retrieve a company profile | 80 (free) to 150 (premium) per account per day | |
| Retrieve posts | 80 to 100 per account per day | |
| Comment or add a reaction | 80 to 100 per account per day | |
| **Relations list** | *"batches of 500, with a limit on the number of calls per hour, for example, a maximum of 4 calls per hour, depending on the account. This may result in disconnection for some accounts"* | The hard constraint on any polling reconciler |
| Free account invitations | **about 15 per week with a 200-character note, or 150 without a note** | The v1 page says "around 5 per month with a message". The two pages disagree |
| Profile retrieval, Sales Navigator | 80 via the classic API **or** 150 via the Sales Navigator API, a parameter switch | |

### The v1 page's operational rules that matter to a reconciler

`https://developer.unipile.com/docs/provider-limits-and-restrictions.md`, `updatedAt` **2026-08-28**, read
2026-09-17.

- **Polling cadence, stated as a rule:** *"we do not recommend polling every hour or at fixed times, such as
  8:00 AM daily, as this pattern can be easily flagged as automation... after [initial sync], we recommend
  retrieving the first page only a few times a day with randomly spaced intervals of several hours."*
- **Search has two different limits.** A LinkedIn per-query cap (1,000 profiles standard, 2,500 on Sales
  Navigator or Recruiter, except company search which stays at 1,000) and a separate Unipile daily
  *recommendation* on total result lines fetched. Only the first is enforced by anyone.
- **Recruiter Lite has an officially published limit of 2,000**, and Unipile links to LinkedIn's own help
  page for it. This is the only figure on the page sourced to LinkedIn rather than to Unipile.
- **InMail:** free InMails to Open Profiles are capped by LinkedIn at about **800 a month per account**, and
  Unipile adds *"We recommend spacing actions randomly and limiting daily sends to 30 to 50 to maximize the
  monthly allocation."*
- **Everything unlisted defaults to 100 per day per account.**
- **Limits are per account, independent of the route, and do not accumulate.** So a seat's invite budget and
  its profile-fetch budget are separate pools, which is what makes our two-call invite affordable.
- **LinkedIn Recruiter has a simultaneous-session limit.** Connecting through Unipile can make LinkedIn show
  the user a session picker and force a reconnect. Unipile's own fix is `disable_feature` on the hosted auth
  route, or cookie auth via a Chrome extension. **Relevant to us only if we ever connect a Recruiter seat.**

### The sequence architecture Unipile tells you to build

`https://developer.unipile.com/docs/how-to-create-outreach-sequence.md`, `updatedAt` **2025-08-31**, read
2026-09-17. This page is the closest thing Unipile has to a spec for the thing we would build, and it
prescribes almost exactly the design in `unipile-reliability-2026-09-17.md` section 6:

1. Gather at most **1,000 profiles a day** (2,500 on Sales Navigator), spread across several attempts during
   working hours. Their reasoning is worth keeping: *"Given the 200 invitations you can send per week, it is
   unnecessary to accelerate and gather thousands of profiles in a single day."*
2. Plan the calendar against **80 to 100 a day, maximum 200 a week**, and profile visits of 80 to 100
   (Premium) or up to 150 (Sales Navigator). Their worked example: *"to contact 1,000 profiles, you will
   need approximately 5 weeks."*
3. Distribute on **working days, 30 to 50 invitations daily at random intervals**.
4. **"Store all generated slots in your database."** Slot generation up front, not just-in-time scheduling.
   This is the same architecture `techiemaya`'s `generateSendingSlots()` implements and the same one our
   package 3 assumed.
5. Convert the public identifier to the `ACoAAA...` provider id **shortly before dispatch, throughout the
   day**, not in a batch, because the profile fetch is itself a metered, visible action.
6. At the slot: fetch the profile, **check the relationship status**, personalise, then branch to
   invitation, InMail or plain message depending on that status.
7. On a limit error, *"reschedule your sequence for the following weeks and inform your users accordingly."*
   A limit error is a **calendar event**, not a retry.
8. To break the 200 a week ceiling, add email to the sequence. Which is what we already do.

### Sample code Unipile publishes, and what it does not

- **Per-endpoint samples exist and are good.** `developer.unipile.com/v2.0/docs/linkedin-manage-invitations`
  publishes node, python and curl for `createRelationRequest` with `user_id` and `message`. The v1 SDK
  README publishes `getProfile({notify: true})`, `sendInvitation`, `getAllInvitationsSent` and
  `cancelInvitationSent`. Read 2026-09-17.
- **A runnable drip-sequence sample does not exist. Not found.** The outreach guide is prose with links. The
  n8n section (`/docs/example-workflow-n8n`) publishes importable workflow JSON, but the examples are
  message logging, auto-reply and posting, not a sequencer.
- The marketing site shows a "Build Smart Sequences with LinkedIn" graphic with a visual workflow builder
  and "configurable delays and timing" (`unipile.com/social-media-api/`, read 2026-09-17). **No such builder
  exists in the API.** This is the fourth marketing-versus-docs contradiction, after the three in the
  reliability file.

### Their stated posture on platform warnings

One paragraph on the v1 limits page is worth quoting because it tells you how this vendor thinks about
risk. On Instagram's *"We suspect automated behavior on your account"* warning:

> *"You can ignore this message and continue using automation, we have not observed additional account
> restrictions or negative consequences for users who received this warning and continued using our API as
> usual."*

That is not LinkedIn advice and it does not apply to our seats. It is a reminder that Unipile's risk
appetite is not ours, and that their published limits are recommendations from a vendor whose incentive is
that you keep sending.

### The warm-up gap, restated because it is the sharpest finding of both files

Unipile publishes **no warm-up schedule, no ramp table, no API field and no feature**. Their entire guidance
is two sentences: *"For new or inactive accounts, start with low quantities and increase gradually"* and
*"Accounts with fewer than ~150 connections or recently created accounts may experience delivery issues with
invitations."* By contrast their **WhatsApp** section gives a real ramp (*"warmed up over several days with a
few active, real conversations"*, and a **24-hour wait after connecting or reconnecting** before any
outreach) and their **Facebook** section gives an explicit numeric ramp (*"start with 15 DMs daily and
incrementally increase by 5 each week until reaching the maximum of 50"*). **The Facebook ramp is the only
numeric ramp Unipile publishes for any provider.** It is not LinkedIn guidance, but it is the shape their own
team reaches for, and it is a defensible starting point for a reactivated seat in the absence of anything
better.


---

## (d) Companies built on Unipile, and the one that already built our sequencer

### First-party disclosures

`unipile-reliability-2026-09-17.md` section 3.1 found exactly two customers confirmable from the customer's
own legal disclosure. Searching first-party help centres and sub-processor pages rather than the
sub-processors.com index alone raises that to **eight**. All read 2026-09-17.

| Company | Evidence | What they say |
|---|---|---|
| **Recruit CRM** (Workforce Cloud Tech) | **First-party**, help centre and marketing page and sub-processor row | *"Our LinkedIn messages integration, powered by Unipile, helps you manage your LinkedIn conversations seamlessly within Recruit CRM"* and *"we do not store the messages on our end, we just use Unipile's API to stream it real-time."* `help.recruitcrm.io/en/articles/10251798-linkedin-messages-integration` |
| **Skyp** (skyp.ai) | **First-party**, help centre | *"LinkedIn integration uses a secure, hosted sign-in flow powered by Unipile, no cookie hunting or manual session extraction required"*, and the connect flow names *"Unipile (Skyp's LinkedIn connection partner)"*. `support.skyp.ai/en/articles/14424054` |
| **LinkedConnector** (HighLevel marketplace app) | **First-party**, homepage FAQ | *"We're powered by Unipile, a trusted API provider used by platforms like Lemlist and other well-known LinkedIn tools."* `linkedconnector.com` |
| **Caldrin Growth** | **First-party**, public engineering help docs | Names the adapter: *"LinkedIn real-publishing is powered by Unipile Hosted Auth... Adapter: unipile-node-sdk"*. `caldringrowth.com/help/publishing` |
| **Customermates** | **First-party**, `/subprocessors` with full legal identity | Names *"UNIPILE SAS, 168 rue de la Rotonde, 42153 Riorges, France (RCS Roanne 885265595)"* and states *"Authentication runs in Unipile's hosted flow; Customermates receives neither provider passwords nor OAuth tokens."* `customermates.com/en/subprocessors` |
| **Replaiy B.V.** | **First-party**, `/subprocessors` | *"Unipile. Purpose: LinkedIn integration layer enabling authentication, message sending, and message retrieval... Location: European Union (France)"*. `help.replaiy.ai/articles/7799149-subprocessors` |
| **Ampliflow** (ampliflow.in) | **First-party**, homepage | *"Runs server-side on the Unipile API, no Chrome extension, no laptop left open. 24/7, with randomised human pacing."* |
| **Pin** (pin.com) | First-party sourced, **not live-verified** | Sub-processor row *"Unipile, Integration, Provides access to LinkedIn's API services"*. `trust.pin.com` rendered without the row today, so the attestation rests on the sub-processors.com scrape |

**Still vendor-claimed only, or not found.** Lemlist is asserted only by LinkedConnector, and lemlist's own
privacy policy, DPA, trust page and help centre never mention Unipile. **Salesforge, Valley, Artisan,
Relevance AI and Reply.io: no disclosure found in any direction.** Salesforge publishes a Unipile *review*
positioning itself as the alternative, which is not a disclosure. And `unipile.com/customers/` returns a
crawl error, so a vendor-claimed list cannot be compiled from Unipile's own site either.

### Two facts from the hiring surface that change the reliability picture

Open questions 7 and 8 in `unipile-reliability-2026-09-17.md` asked how large the team is in 2026. Their own
careers page answers it, read 2026-09-17 at `unipile.com/careers/`:

- **"We are a team of 9."** Up from 5 to 7 at the March 2023 raise. Not the 12 hires promised in the press.
- The open Backend Developer role, EUR 32,000 to 38,000, lists **"Interest in reverse engineering"** as a
  desired skill, mirrored on SimplyHired France as *"un fort intérêt pour le reverse engineering de services
  web et d'API"*. This is Unipile stating the nature of the integration in a job ad, which is a more candid
  confirmation of the Linked API teardown in the reliability file's section 3.6 than anything in their docs.

**No job post from a Unipile customer naming Unipile in its stack was found**, across Wellfound, SimplyHired,
Djinni, Indeed-style boards and general web search. One freelancer lists *"automated outreach systems on
Unipile + Dripify"* as a delivered skill, and one practitioner posts *"We migrated to Unipile in March 2025.
Stable API. No more browser automation"*, company unnamed.

### Somebody already built our sequencer, and sells it for $19 a month

- **Ampliflow (ampliflow.in)** is the clean case. First-party, unambiguous, and it is precisely the build in
  section 6 of the reliability file: a cloud multi-step LinkedIn sequencer on Unipile with an If/Else
  builder, a unified inbox, auto-pause on reply, Sales Navigator import, and a safety layer of *"Daily
  limits, working hours, jitter, blacklists, auto-pause on reply, real-time safety score"*. Its product
  screenshots show **working hours 09:00 to 18:00** and **warm-up mode on**. It publishes mechanisms and no
  numbers. **Pricing: $19/month founding member, $39 Starter, $79 Pro.**
- **Reachium (reachium.io)** is the larger one, at **$99/month per account falling to $50 above 100
  accounts**, plus rented pre-warmed accounts with a dedicated proxy and a 4-week warm-up at $150/month. The
  Unipile attribution is **third-party only**, from what reads as an affiliate blog. Circumstantial support:
  Reachium's own pricing page says *"Your personal LinkedIn caps at 80 to 100 requests a day"*, which is
  Unipile's documented figure word for word. Their claimed platform data, treat as marketing: 27.11%
  acceptance across 180,155 matured requests, peaking at **32.01% in the 10 to 19 invites/day band and
  falling to 26.65% at 20 to 29/day**.

**What this is worth to us.** It is confirmation that the build is feasible for a small team, and it is a
warning about the economics. A two-person shop shipped it and prices it at $19. If the only reason to leave
HeyReach were price, Ampliflow at $19 beats both HeyReach at $158 and a 22-day build at any rate we value our
time. The reason to build is control, not cost, and this is the evidence for that.

### Published pacing limits across the category

Their published numbers are the closest thing to a market consensus on what LinkedIn actually tolerates.
All read 2026-09-17; sources are each vendor's own help centre unless noted.

| Product | On Unipile? | Invites/day | Invites/week | Messages/day | Profile views/day | Warm-up ramp | Quiet hours | The distinctive mechanism |
|---|---|---|---|---|---|---|---|---|
| **Unipile (docs)** | is the API | 80 to 100 | ~200 | 100 to 150 | ~100 | none, "start low, increase gradually" | "working hours", no window given | **Enforces nothing.** *"We don't enforce any limits on our side"* |
| **HeyReach** (our incumbent) | No | **default 25**, max 40 | **200 hard cap**, and *"around 100 per week"* per sender with an unoverridable auto-freeze | inside the 200 actions/day ceiling | inside the same ceiling | 20 to 30 actions/day, then 30 to 50, then 50 to 70 | *"an 8-12-hour range"* | **200 actions/day per account, then frozen. Cooldown Mode until Monday 2am Pacific.** Auto-withdraw of unanswered invites. Max 2 concurrent campaigns per account |
| **lemlist** | claimed only | **20** | *"20 invites/day is a weekly budget, not a daily one... LinkedIn caps invitations at roughly 100 per rolling week"* | 30 | 30 | **Invite Ramp-Up: +N invites/day toward the cap, and it resets if you pause for several days** | "realistic working hours" | **All action types combined ~100 to 110/day.** Restriction recovery: *"Pause activity for at least 48 hours, then resume conservatively (e.g. 5 actions per day)"* |
| **Expandi** | not found | ~20, derived | *"LinkedIn's official limit for connection requests is 100 per week"* | 100 max, *"start with 20 and increase slowly"* | 20 to 30 | **5 actions/day rising by 3 every two days to a max of 21 over 14 days** | *"active only 5 days per week, at least 2 inactive days"*, hours *"as random as possible"* | Divide the weekly cap by active days to get the daily number |
| **Aimfox** | not found | paces weekly, not daily | **10 to 200/week configurable**, new accounts start at 100, *"gradually increase to 200 after a few months"* | 15 to 20 | not published | **Fast 7 days / Medium 14 days / Slow 30 days**, explicit warm-up profiles | working hours, with optional recipient-timezone detection | *"Aimfox distributes actions irregularly throughout the week to avoid robotic patterns"* |
| **Waalaxy** | not found | 100 (Advanced), 11 (Pro) | *"LinkedIn limits... 200 per week... your ability to send invitations is automatically paused"*, resumes Monday | 120 to 150 | 120 to 150 | on a warning, halve quotas then increase *"20 by 20"* | not published | **"a random daily quota, ranging between 80% and 100% of your maximum limit, is set"** each day. On a LinkedIn-side failure, pause and retry in 12 hours |
| **Dripify** | not found | 20 to 30 experienced, 10 to 15 beginner, **hard cap 75** | *"100 per week... high SSI might reach 200"* | 40 to 60, hard cap 100 to 150 | 60 to 100 | *"increase by 10 to 20% weekly"*, plus an "Activity Control" auto-adjuster | Working Hours, *"automation pauses automatically"* | **"Keep the number of pending invitations below 500 to 1000"** and a "Cooling Down" auto-pause |
| **Linked Helper 2** | No | 50 for accounts over a year old | defers to LinkedIn | 150 (all actions) | 150, but profile loads by URL capped at 40 | **10 to 15/day new, up to 35 after a month, up to 50 after another** | working hours plus per-hour sub-limits, e.g. *"6 profiles every hour"* | **Global 150 actions/24h default.** *"no more than 200 to 500 sent pending invitations... clear old invitations that are pending for three weeks"*. Smart Daily Limit wobbles the cap by 10% |
| **We-Connect** | not found | 10 to 15 new, 20 to 25 established, 30 to 40 trusted | 50 to 75 new, ~100 established, up to 200 trusted *"but you need a high acceptance rate"* | one combined campaign action limit | 350/week paid; *"under 100 connections, limit to 25 visits/day"* | warm-up *"keeps invites to no more than 15 per day while your account builds trust"* | not published | **"Keep your pending requests under 500 (the hard limit is 700)."** On a LinkedIn restriction: *"we pause your campaigns right away... resume automatically after one week"* |
| **Salesflow** | not found | enforced 15 with note, 15 without, 20 InMails, 20 profile views, **40 withdrawals** | 60 to 100 recommended; 100/week without a note | 100 follow-ups; *"below 100 to 150 messages per day"* | 50 basic, 100 Sales Nav | *"start on the lower end and adjust upward only when the account proves stable"* | not published | **Auto-withdraws invites unanswered after 3 weeks.** Cooldown after a "too many requests" response. `ignoreLimits = true` disables enforcement |
| **Closely** | not found | up to 30 established | *"LinkedIn sets a limit of 100 connection requests per week"* | not published | 80 | **week 1: 3 to 5/day, week 2: 8 to 11/day, warm-up at least a month** | not published | Randomises the daily limit by +/-1 under 9, +/-2 from 10 to 30, +/-3 above 30 |
| **PhantomBuster** | not found | default 20, *"don't exceed 20 invites per weekday"* | 50 to 80 new, 80 to 100 frequent free, 100 (up to 120 to 150 high-trust) premium | not published | 30 to 50 warmed, *"under 100"* new, *"increase by 10 to 15% weekly"* | 10 to 15/day new, 15 to 25 warm, *"increase by 10% each week if engagement stays healthy"* | *"spread actions across business hours"* | On a rate limit: *"schedule runs every 2 to 4 hours instead of hourly"* |
| **MeetAlfred** | not found | 100 (Sales Nav tier), 30 (Basic), 25 (trial) | not published | 200 | 300 | not published | *"Daily limits reset at 00:00 based on the selected Cloud time zone"* | **Auto-withdrawal at 7/14/21/30/60/90 days**; *"keep your pending list under 3,000"*. Daily limits randomly allocated across concurrent campaigns, oldest first |
| **Skylead** | not found | 100 hard-coded | defers to LinkedIn | 170; free InMails 100 | 150 | not found | not found | Numbers are from a **competitor's** comparison table; Skylead's own published figures were not found |

**The spread is roughly 4x on invites per day and it splits cleanly by business model.** Tools that
*enforce* a limit and carry the support burden of a restricted account cluster at **15 to 25 a day**
(HeyReach 25, lemlist 20, Salesflow 15, PhantomBuster 20, Expandi ~20, We-Connect 20 to 25). Tools that
merely *expose* LinkedIn's raw ceiling cluster at **50 to 100** (Waalaxy 100, Skylead 100, Dripify 75,
Linked Helper 50). **Unipile sits in the permissive cluster and enforces nothing.** When the vendor with
skin in the game says 25 and the vendor with none says 100, the 25 is the number carrying information.

Four mechanisms are close to unanimous across all fourteen products and none of them is a limit:

1. A **total-actions-per-day ceiling** of roughly 100 to 200, separate from the per-action caps.
2. A **randomised daily quota**, not a fixed one. Waalaxy 80 to 100% of the max, Closely +/-1 to +/-3, Linked
   Helper a 10% gap, MeetAlfred random allocation across campaigns.
3. **Auto-withdrawal of stale pending invitations**, with total pending held under 500.
4. **Auto-pause, for days, on a platform pushback signal**, rather than retry. HeyReach freezes until Monday
   2am Pacific, We-Connect for a week, lemlist for 48 hours then resumes at 5 actions a day.

---

## (e) The governor table: every number, sourced and rated

This is the deliverable. Each row is a knob in the pacer we would build, the value we should ship it with,
the source, and how much that source is worth. Credibility: **High** = LinkedIn's own documentation.
**Medium** = a vendor or operator with skin in the game, meaning they eat the support cost of a restricted
account. **Low** = a single practitioner, an SEO blog, or a vendor with no exposure to the outcome.

The asymmetry that sets every default: being 30% slower costs us a slower quarter. Being 30% too fast costs
a seat, for one week to one month, with **no appeal path that LinkedIn will discuss with you**.

| Knob | Ship with | Hard stop | Source and credibility |
|---|---|---|---|
| **Invites per day, per seat** | **15** | 20 | **Medium.** The one team publicly running production Unipile settled on 15/day and reported their soft warnings *"stopped completely"* (r/linkedinautomation, 2026-05-20). Unipile's own n8n template says *"Keep daily total under 20 requests"* (n8nworkflows.xyz, 2026-03-29). HeyReach's default for a fully warmed account with over 1,000 connections is 25. **Discard Unipile's own 80 to 100/day**: it contradicts the 200/week figure printed on the same page, and **no practitioner anywhere reported running above about 40/day** |
| **Invites per week, per seat** | **80**, on a **rolling 7-day** window | 100 | **Medium, and this is the binding constraint.** HeyReach: *"Each of us gets around 100 connection requests to send per week"*, with an unoverridable auto-freeze. Expandi recommends 100 to 150 despite its product allowing 300. Unipile says ~200. **LinkedIn itself publishes no number at all (High confidence in the absence)**, and HeyReach says the window resets Monday 02:00 Pacific while five other sources say rolling. Build rolling: it is safe under both readings |
| **Messages per day, per seat** | **40** | 50 | **Medium.** Unipile's catch-all is 100/day for messages to connections; its v2 page says 100 to 150; a third-party HeyReach doc says 50. Messages are self-limiting anyway because they only go to people who accepted. Add the operator rule from the same 15/day team: **at least 2 days between any two messages to the same person, and never more than one follow-up if the first goes unanswered** |
| **Profile views per day, per seat** | **50** | 80 | **Medium.** Unipile recommends ~100/day and reminds you a profile fetch **is** a visible visit. PhantomBuster puts free and Premium at 80. LinkedRent calls 50/day the warm-up soft ceiling and says **above 80 reads as scraping** (Low). Our two-call invite spends one fetch per invite, so 15 invites costs 15 of the 50 |
| **Total actions per day, all types** | **150** | 200 | **Medium.** HeyReach: *"Each of our LinkedIn accounts is allowed 200 actions per day. Viewing a profile counts as one action. Sending a message is another action... As soon as any profile reaches 200 actions, we freeze it until the next day."* lemlist independently lands on *"around 100 to 110 per day"* for all action types combined. Budget 150 so a human session on the same seat cannot push it over |
| **Max pending invitations** | **alarm at 400, stop sending at 500** | 500 | **High for the risk, Low for the number.** LinkedIn gives "too many outstanding invitations" **its own restriction class with the longest published penalty, up to one month** (`linkedin.com/help/linkedin/answer/a551012`). That is 30x the first-offence penalty, which tells you how LinkedIn weights it. Third-party counts span 500 (Linked API), 700 (We-Connect's stated "hard limit", salesrobot), 1,000 (Dripify), 3,000 (MeetAlfred) with **no primary evidence behind any**. Take the low end |
| **Withdrawal age for stale invites** | **21 days**, 10 to 20 per session, oldest first, spread across days | never bulk-purge | **Medium.** Salesflow auto-withdraws at 3 weeks. Linked Helper: *"clear old invitations that are pending for three weeks."* MeetAlfred offers 7/14/21/30/60/90. Expandi: 2 to 3 weeks. The reason to pick 21 rather than 7 is a cost LinkedIn publishes: **after you withdraw, you cannot re-invite that person for up to three weeks** (High), so every withdrawal spends a lead. And LinkedIn states withdrawing does **not** lift an existing restriction. **300 withdrawals in ten minutes is itself an automation spike** |
| **Accept-rate floor** | **30% target, 25% warn and hold the cap, 20% stop that seat** | 20% | **Medium, best-evidenced number in this file.** Expandi published platform data: *"the platform-wide average is 28.5%, measured across 13,218,869 connection requests sent by 13,302 active accounts between May 1 2025 and April 30, 2026"*, and calls below 20% a list problem. HeyReach requires above 20%. Two independent practitioners put LinkedIn's throttle near 30%. **LinkedIn confirms the mechanism qualitatively and publishes no threshold (High):** *"Many of your invitations have been ignored, left pending, or marked as spam by the recipients."* Compute on a rolling 30 days per seat and **refuse to raise the daily cap while it sits under 30%** |
| **Quiet hours** | **Writes only, 09:00 to 18:00 in the seat's own timezone, Monday to Friday.** Reads unrestricted | no writes outside | **Medium.** openclaw-unipile hard-blocks writes outside 09:00 to 18:00 Mon-Fri. YALC's default schedule is identical. techiemaya's slot generator is identical and skips weekends. HeyReach recommends an 8 to 12 hour window so randomisation has room. Expandi goes further: *"at least 2 inactive days"* a week. **LinkedIn publishes nothing about hours or weekends (High confidence in the absence)**, and a weekdays-only run still caught a verification wall, so this is necessary and not sufficient |
| **Gap between actions** | **90 s absolute floor; in practice draw the gap from a distribution, 4 to 12 minutes between invites; 400 to 1500 ms jitter on every outbound call; never a constant** | 90 s | **Medium.** openclaw-unipile enforces 90 s minimum between invitations plus 400 to 1500 ms jitter. **Unipile's v2 limits page is the only vendor number: *"space out actions randomly with intervals of ~1 minute"*.** The decisive evidence is negative: an operator who ran 601 requests on his own account named the tell as *"a send rhythm no human produces (bursts then exactly 30-min gaps, exactly 40 a day)"*. **His gap was 30 minutes and it was still the problem. Regularity is the tell, not gap length** |
| **Daily quota randomisation** | **Draw the day's cap from 80 to 100% of the configured maximum. Resume after the window boundary at a random offset, not at exactly 09:00** | n/a | **Medium.** Waalaxy: *"a random daily quota, ranging between 80% and 100% of your maximum limit, is set"*, worked example Mon 82, Tue 93, Wed 80. Closely randomises by +/-1 to +/-3 depending on the band. Linked Helper uses a 10% gap. InstaPy's `stochastic_flow` and `sleepyhead` are the same two ideas, nine years older. **Nothing in the Unipile ecosystem does this** |
| **Concurrency** | **One write in flight per seat, ever. Reads may run concurrently** | serialize writes | **Medium.** openclaw-unipile's stated reasoning: *"LinkedIn's automation detection fingerprints concurrent writes from a single account, but concurrent reads are fine."* Cheap, and it is what makes the gap floor actually enforceable |
| **Accept polling cadence** | **4-hour cooldown per poll endpoint, at a randomised offset. First page only. Never at a fixed hour** | 4 per hour absolute | **Medium, and this one can disconnect a seat.** Unipile's v1 page: *"we do not recommend polling every hour or at fixed times, such as 8:00 AM daily... retrieving the first page only a few times a day with randomly spaced intervals of several hours."* Its v2 page: relations come *"in batches of 500, with a limit on the number of calls per hour, for example, a maximum of 4 calls per hour... This may result in disconnection for some accounts."* Its account-lifecycle page lists non-randomised relation polling as a **cause of disconnection**. openclaw-unipile's 4-hour cooldown satisfies all three |
| **Ramp, reactivated or dormant seat** | **4 weeks. W1: zero automated sends, reads and engagement only. W2: 5 to 8/day. W3: 10 to 15/day. W4+: 15 to 20/day.** Gate each step on accept rate at or above 25% and zero checkpoints in the prior 7 days | do not compress below 3 weeks | **Medium.** A Unipile-based agency publishes exactly this ramp and reports *"zero restrictions across all accounts for 7 months"* after adopting it. HeyReach's own schedule is W1 5/day, W2 10/day, W3+ 15 to 20/day. Aimfox ships three named profiles, **Fast 7 days / Medium 14 / Slow 30**, and says *"always enable Warmup when connecting a new or reactivated LinkedIn account."* Expandi's automated warm-up is 5 actions/day rising by 3 every two days to 21 over 14 days. lemlist's ramp **resets if you pause for several days**. **The hard evidence for why:** an operator watched an account *"go quiet for 3 weeks during a holiday push and immediately catch a restriction when we resumed sends."* **Unipile publishes no LinkedIn ramp at all**; the only numeric ramp anywhere in their docs is for Facebook (*"start with 15 DMs daily and incrementally increase by 5 each week"*) |
| **Ramp, brand new seat** | **Do not use one.** If forced: 100 organic connections first, then the ramp above extended to 6 weeks | n/a | **Medium.** HeyReach: a new account must reach at least 100 connections before automation touches it. **Unipile (Medium):** *"Accounts with fewer than ~150 connections or recently created accounts may experience delivery issues with invitations, which may require manual verification by LinkedIn. Fake accounts are well-detected by LinkedIn, even without automation."* |
| **Checkpoint behaviour** | **Any verification wall, CAPTCHA, "unusual activity" banner, limit banner, 422 `cannot_resend_yet`, or repeated 429 halts that seat's lane immediately and pages a human. No automatic retry, ever.** Soft signals cost 5x against the day's bucket | hard stop | **High and Medium agreeing.** LinkedIn's own instruction on an automation suspension is to **disable the tool and wait**, and *"repeated suspensions may result in permanent restriction."* A practitioner states the mechanism: *"retrying through them is what converts a soft warning into a hard restriction."* openclaw-unipile charges a 429 or 500 at **5x cost** and forces a longer pause. **This is the highest-value rule in the file and it costs nothing to implement** |
| **Restriction recovery** | **Wait the full stated period plus 2 to 3 days of zero activity, then restart at week-1 ramp levels, not at prior volume** | n/a | **High for the periods, Medium for the protocol.** LinkedIn: *"Most restrictions will automatically be removed within one week. LinkedIn won't be able to remove invitation restrictions upon request."* The ladder is **first restriction: a few hours. Multiple in a day: a few days. Too many outstanding invitations: up to one month.** And: *"For your privacy, LinkedIn Support cannot disclose any additional information regarding the type or reason."* lemlist's recovery advice: *"Pause activity for at least 48 hours, then resume conservatively (e.g. 5 actions per day)."* We-Connect auto-resumes after one week |
| **Ledger write ordering** | **Write `sending` before the call, confirm `sent` after. On a timeout, mark `indeterminate`, charge the budget, and verify against `list_invitations_sent` before any retry** | n/a | **Medium.** The 601-request public run died on exactly this: *"the sender wrote 'sent' to the row only after the message went out... crash in between and the message is delivered but the row still says pending, so it sends again next run. I watched it double-message someone."* openclaw-unipile's `timeout` code means **indeterminate, verify before retry**. YALC implements the same with `DM1_Pending` before `DM1_Sent`. **Unipile documents no idempotency key**, so this is entirely ours |
| **Budget accounting** | **Count against the seat's budget from Unipile's synced invitation and message history, not from our own send log** | n/a | **Medium, and the idea we did not have.** `printing-press-library/budget.go` computes rolling 24-hour and 7-day headroom from the synced invitation list, so **invitations a human sent from the LinkedIn app count too**. With two humans sharing two seats with the machine, a governor that only knows what it sent itself is measuring the wrong number |

**Three numbers in this table are not really ours to choose, and should be treated as facts:** the
**up-to-one-month** penalty for too many outstanding invitations, the **three-week re-invite lockout** after
a withdrawal, and the **absence of any published LinkedIn cap at all**. Everything else is a judgement, and
the table above is the most defensible judgement the public record supports today.

**Where this lands against our current design.** `../process/11-linkedin-heyreach.md` section 4 runs **40
connection requests per seat per day**. Unipile's docs bless it. **Nothing else in this file does.** Forty a
day is 200 a week, which is HeyReach's absolute ceiling and twice the number HeyReach itself freezes at.
The cluster of vendors who carry the support cost of a restricted account sits at 15 to 25. The single
public operator running Unipile in production sits at 15. **If we build on Unipile, 40/day should not
survive the move**, and this is worth raising against the HeyReach configuration today regardless of which
vendor we end up on.

---

## (f) Practitioner evidence

`unipile-reliability-2026-09-17.md` section 3.5 collected the general sentiment. This section only adds what
is operationally new. All Reddit retrieved via the PullPush archive API, read 2026-09-17.

### The one production Unipile operator who published their numbers

r/linkedinautomation, **2026-05-20**, the single most useful post found in either file:

> *"we plugged Unipile's API in for everything LinkedIn-side (connection requests, messages, profile
> views)... we cap connection requests at 15 a day per account, leave at least 2 days between any 2 messages
> to the same person, and never follow up more than once if the first message goes unanswered... it's slower
> than what Dripify defaulted us to, but the soft warnings stopped completely. Cost is API-only now, which
> works out to about 80 bucks a month."*

A commenter in the same thread adds the dormancy finding and the re-warm requirement:

> *"one account go quiet for 3 weeks during a holiday push and immediately catch a restriction when we
> resumed sends. our minimum is 2 organic posts a week per account, plus light engagement (5-10
> likes/comments on industry posts) most weekdays... the only thing we automate is the outreach itself via
> Unipile."*

And a third comment in the same thread, which is our inbox question answered by a stranger:

> *"we use the linkedin web inbox directly for now because Unipile's webhooks push new messages into a
> Notion view, and the response template lives there, workable for 2 people but it would absolutely fall
> apart at 4-5 reps."*

**We are two people.** That is package 7 of the build (the inbox, 2.5 days) deferred on somebody else's
evidence, which is exactly what the stripped-down 11-day version already assumed.

### The instrumented failure: 601 requests, and what actually got noticed

r/GTMbuilders, **2026-08-21**, a self-hosted LinkedIn bot run on the author's own account:

> *"ran it against 1,297 gtm engineers, 40 a day, weekdays only, three weeks... 601 connection requests sent,
> 299 accepted (49.8%), 35 replies."*

> *"why i stopped: the double send, plus a send rhythm no human produces (bursts then exactly 30-min gaps,
> exactly 40 a day), plus one verification wall from week one."*

Three things to take from this, and they are worth more than the volume numbers:

1. **A 49.8% accept rate did not protect him.** He still hit a verification wall in week one. Accept rate
   buys headroom, it does not buy immunity.
2. **The tell was regularity, in his own diagnosis.** Weekdays only, working hours, a decent list, and it
   still looked mechanical because the gap was a constant.
3. **The double-send was a ledger bug, not a vendor bug:** *"the sender wrote 'sent' to the row only after
   the message went out... crash in between and the message is delivered but the row still says pending, so
   it sends again next run. I watched it double-message someone."* This is the exact failure our package 5
   exists to prevent, observed in the wild.

### Operational findings, dated

| Date | Where | Finding |
|---|---|---|
| 2026-09-02 | r/b2bmarketing, by Expandi's Director of Sales | *"Pull your acceptance rate for the last 30 days. Down in the mid 20s and you are near where LinkedIn starts paying attention... Withdraw pending invitations older than about two to three weeks... Past ~500 to 700 open invites, the pile is basically a spam dump."* Plus, importantly: *"We had clients get back from a throttled weekly limit inside two weeks just by clearing the backlog"* |
| 2026-08-27 | r/n8n | Someone **left Unipile over accept detection**: *"the acceptance tracking syncs back pretty cleanly without having to constantly poll for it. the n8n side can get a little messy if you're trying to build your own webhook layer on top of a tool that wasn't really designed for it"* |
| 2026-08-15 | r/LinkedInTips | Ranks the triggers, and volume is **third**: *"1. Where the activity comes from... 2. How much you do... 3. How you do it."* And the rule that costs nothing: *"retrying through them is what converts a soft warning into a hard restriction"* |
| 2026-05-09 | r/gtmengineering | The concrete ops cost of building: *"if Unipile gets kicked out, I would have to log back into Unipile, generate a fresh 2FA code and get back in. **HeyReach would generate the 2FA on your behalf.**"* |
| 2026-04-25 | r/gtmengineering | On the automatic proxy: *"I just use Unipile's baked-in proxy, which is convenient... I've seen that **bad neighborhood message**, I think it happens because other people that used that IP got blacklisted before."* First practitioner report bearing on the open IP-tier question in the reliability file |
| 2026-04-15 | r/linkedinautomation | *"the two safest linkedin automation tools BY FAR are mailgent.io and salesrobot.co. both use unipile for account integration"* |
| 2026-03-27 | r/linkedinautomation, by a competing founder | *"except us and Heyreach everyone else use unipile."* Also claims a warm-up of *"Day 1 - 0 connections and Day 10 - 50 connections"*, which is far outside every other source. Treat as marketing |
| 2026-03-21 | r/automation | A widespread and wrong belief: *"unipile which is a partner I think."* **Unipile is not a LinkedIn partner.** Worth knowing because it will come up internally |
| 2026-02-13 | r/n8n_ai_agents | The build-side upside nobody else names: *"We set up with unipile and have leads added to the best account for outreach. This allows for much more custom logic in outreach and follow ups, even in dynamic messaging sequences."* **Per-lead sender routing is hard in HeyReach and trivial on Unipile** |
| 2026-02-02 | r/SaaS | *"we use unipile too, but if you don't get your timing done correctly and warmups done properly... say good bye to those linkedin accounts"* |
| 2026-01-06 | r/SaaS | A live operator: *"~40% connection rate and ~25% reply rate... ~40 personalized connection requests per day"* |

### The benchmark to govern against

Expandi published platform data to r/Expandi, **2026-08-17**: a **28.5% average accept rate across
13,218,869 connection requests from 13,302 active accounts, May 2025 to April 2026**, with the advice
*"Expandi allows up to 300 requests per account weekly, but we recommend 100 to 150"* and only scale once
acceptance holds above 25%. This is the largest real dataset located anywhere in this research and it is
the right denominator for our accept-rate floor.

Reachium's separate claim, treat as vendor-adjacent: 27.11% across 180,155 matured requests, with acceptance
**peaking at 32.01% in the 10 to 19 invites/day band and falling to 26.65% at 20 to 29/day**. If that
relationship is real it means low volume is not merely safer, it converts better, which would be the best
possible argument for 15/day. One vendor, unaudited, so do not lean on it.

### What LinkedIn itself says, which is less than everyone assumes

From `linkedin.com/help/linkedin/answer/a551012` and the related restriction pages, read 2026-09-17:

- **No numeric invitation cap is published, daily or weekly, anywhere.** Every "100 a week" in circulation
  is vendor consensus. The claim that LinkedIn announced a 100/week cap in 2021 appears only in SEO blogs
  with no link to any LinkedIn announcement.
- The causes it does name, verbatim, are qualitative: many invitations sent in a short time, and *"Many of
  your invitations have been ignored, left pending, or marked as spam by the recipients."*
- **Paying does not help:** *"You can't buy or acquire more invitations while you've been restricted, or
  otherwise... All LinkedIn members (Basic and Premium) are subject to invitation limits and restrictions."*
- **You will not be told why:** *"For your privacy, LinkedIn Support cannot disclose any additional
  information regarding the type or reason for the invitation restriction on your account."*
- On a policy restriction: *"you'll need to wait 48 hours and then agree to comply... The restriction period
  begins when you log in, even if the amount of time shown on the screen doesn't change... You may appeal
  each decision only once."*
- And the sentence that applies identically to HeyReach and to Unipile: LinkedIn *"doesn't permit the use of
  any third party software, including 'crawlers', bots, browser plug-ins, or browser extensions that scrape,
  modify the appearance of, or automate activity on LinkedIn's website."* **Buying HeyReach does not buy
  compliance. It buys a shifted blast radius and somebody else's on-call.**
- The commercial use limit on search exists, is never numbered, *"cannot [be lifted] upon request"*, and
  resets at midnight PT on the 1st.
- Two LinkedIn help pages disagree with each other on personalised notes for free accounts, **3 a month on
  one and 5 on another**. Plan against 3.

### The one open-source artefact that is worth more than all the Reddit posts

`CassiaResearch/openclaw-unipile` is the only public, complete, shipped pacing governor built on Unipile,
and two of its ideas are not present anywhere else in the corpus: **429 and 500 responses charged at 5x cost
against the day's bucket**, and a **writes-only mutex** on the reasoning that concurrent writes from one
account are the fingerprint, while concurrent reads are not. Both are two lines of code and both would take
us a long time to invent.

---

## (g) What we still could not find

1. **Any LinkedIn-published numeric invitation cap, daily or weekly.** Confirmed by reading LinkedIn's own
   restriction help pages directly. Every number our governor uses is vendor consensus, and the file above
   says so at every row.
2. **Any LinkedIn-published pending-invitation count, acceptance-rate threshold, quiet-hours guidance,
   weekend guidance, or minimum gap between actions.** LinkedIn names the restriction classes and publishes
   no thresholds for any of them.
3. **Any LinkedIn help page on session or location conflicts.** Unipile documents the Recruiter
   simultaneous-session prompt; LinkedIn documents nothing about a new IP, a new country, or two live
   sessions outside Recruiter. The strongest evidence remains a practitioner claim.
4. **A measured `relation.new` lag from anyone.** The 8-hour figure in the reliability file is Unipile's own
   stated ceiling. **Nobody has published an observed p50 or p95.** This is the single largest unknown in
   the build and should be the first thing we instrument.
5. **Any report of duplicate or missed Unipile webhook deliveries.** The one double-send in the public
   record was the caller's own crash-window bug. Unipile's delivery behaviour is effectively unmeasured
   outside its own documentation.
6. **A Unipile support SLA or any measured response time**, and **any Unipile statistics on restriction or
   disconnection rates** across its connected accounts.
7. **A published pending-invitation withdrawal policy engine in open source.** Every withdrawal project
   found is a browser DOM clicker that withdraws everything with no age rule, no cap and no policy. Our
   withdrawal logic has no prior art to copy.
8. **A LinkedIn ramp schedule published by Unipile.** None exists. The only numeric ramp in their entire
   documentation is for Facebook.
9. **Runnable drip-sequence sample code from Unipile.** The outreach guide is prose with links. The n8n
   example workflows are message logging, auto-reply and posting, not a sequencer.
10. **Any Unipile app on Zapier**, and any official n8n integration. A community Make app exists with Make's
    own "we do not maintain or support this" disclaimer.
11. **First-party confirmation that Lemlist or Reachium run on Unipile**, and any disclosure at all from
    Salesforge, Valley, Artisan, Relevance AI or Reply.io.
12. **Skylead's own published limits.** The only numbers available are in a competitor's comparison table.
13. **Any first-person Unipile build write-up on Hacker News, Indie Hackers, Medium or X.** HN's Algolia
    index returns zero relevant hits across all time, across four query variants. **Reddit is effectively
    the entire public corpus on building with this vendor**, which is worth knowing before we lean on it.
14. **Whether LinkedIn's weekly window is rolling or resets Monday 02:00 Pacific.** HeyReach says Monday.
    Five other sources say rolling. LinkedIn says nothing. **Unresolved.** Build rolling, which is safe
    under either reading.
15. **Whether Unipile's own 80 to 100 invitations a day has ever been run successfully by anyone.** No
    practitioner in the corpus reported running above about 40/day. The ceiling exists only in Unipile's
    documentation, contradicts the weekly figure on the same page, and **was not found in the wild**.
