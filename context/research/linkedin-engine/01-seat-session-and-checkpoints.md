# Unipile seat lifecycle, session sharing and checkpoints (2026-09-17)

Component research for a Nairon-built LinkedIn outreach engine on Unipile. Two seats now, four to five
later, first seat a throwaway account. This file answers five questions with evidence and extends, rather
than repeats, `unipile-reliability-2026-09-17.md` (connection, proxies, incidents) and
`unipile-prior-art-2026-09-17.md` (checkpoint rows, the governor table). Where those files already carry a
fact with its own citation, this file points at the section instead of re-quoting it.

Method: Unipile's own developer docs (every page carries a machine-readable `updatedAt` where ReadMe
exposes one), the OpenAPI reference pages under `/reference/`, and Exa web search for practitioner and
vendor evidence on session sharing and restriction recovery. No account was opened, no form was submitted.
Every fact below carries a URL and the date read. Where the public record has nothing, this file says **not
documented** rather than guessing. Facts marked **our synthesis** are this file's own judgement, not a
vendor or LinkedIn statement, and are labelled as such every time.

---

## 1. Connecting a seat

### 1.1 The three ways in, and what each one stores

| Method | What it stores | LinkedIn-side session it creates | Source |
|---|---|---|---|
| **Hosted Auth** | Unipile hosts the login page; Nairon's backend never sees a password. Unipile stores the resulting session token/cookie internally, keyed to the returned `account_id`. Credentials never transit our servers | Same as whichever underlying method the user picks inside the wizard (credentials or cookie) | developer.unipile.com/docs/hosted-auth, developer.unipile.com/developer-auth-on-behalf/, read 2026-09-17 |
| **Custom Auth, credentials** | We POST `username` + `password` directly to `/api/v1/accounts` (our version) -- v2 (not ours) has the equivalent route under its own base; Unipile authenticates and keeps the session server-side | **Creates a new LinkedIn session**, distinct from any browser session, and appears in LinkedIn's own "Active sessions" list. The user can end it there at any time, which flips Unipile's account to `disconnected` | developer.unipile.com/v2.0/docs/linkedin-link-accounts, read 2026-09-17 |
| **Custom Auth, cookies** | We POST `access_token` (`li_at`, and `li_a` for premium products) plus `user_agent` (and, per the docs, the IP the cookie was collected from). Unipile explicitly recommends sending the real `user_agent` "to prevent account disconnection" | **Does not create a new session.** It rides on the exact browser session that produced the cookie. If that browser logs out, Unipile's account disconnects at the same moment | developer.unipile.com/docs/linkedin, developer.unipile.com/v2.0/docs/linkedin-link-accounts, read 2026-09-17 |

Unipile's own recommendation, stated plainly: *"If you want to use Recruiter features, it's recommended to
authenticate accounts using cookies for better compatibility."* (linkedin-link-accounts, read 2026-09-17).
This is the same Recruiter simultaneous-session finding already in the reliability file section 4.3; the new
detail here is that the recommendation is general good practice for the cookie method, not Recruiter-only.

### 1.2 2FA and OTP handling

Checkpoint types on connect: **2FA, OTP, IN_APP_VALIDATION, CAPTCHA, PHONE_REGISTER**, returned as a 202
with an `account_id`. The authentication intent lasts **5 minutes**; a checkpoint not solved in that window
first returns `408 Request Timeout`, then `400 Bad Request` once the intent self-destructs.
(developer.unipile.com/docs/linkedin, read 2026-09-17. This checkpoint list is already in the reliability
file section 4.5; new below is the phone-register format and the intent-timeout behavior.)

- **2FA / OTP**: solved by `POST /accounts/checkpoint` with the numeric `code`.
- **IN_APP_VALIDATION**: needs approval inside the LinkedIn mobile app. Detect completion by long-polling
  `GET` account status until it flips to `OK`/`running`, or by the account-status webhook. `code:
  "TRY_ANOTHER_WAY"` forces LinkedIn to offer a different method, the documented escape when nobody can
  reach the phone.
- **PHONE_REGISTER**: the caller must supply a phone number in international format (e.g.
  `(+33)0612345678`) via the same solve-checkpoint route, then LinkedIn texts a 2FA code to that number.
- **CAPTCHA**: the docs describe it as something that "you will need to show to the e[nd user]"; the page
  text is truncated in every fetch we made and a full worked example was **not found**. Treat it as: no
  automatic solve exists, a human must see the image.
- **Resend**: `POST /accounts/checkpoint/resend` retriggers the code or in-app notification, useful for
  2FA, OTP or IN_APP_VALIDATION.

### 1.3 What Unipile stores, beyond the session

For cookie-based connections, Unipile's Chrome-extension guidance describes storing, per user: `li_a`,
`li_at`, `user_agent`, `ip` (recommended as a country-matched IP), and an internal LinkedIn identifier
parsed out of the page's own JSON (`data.plainId`), refreshed "at regular intervals."
(developer.unipile.com/docs/connect-accounts, read 2026-09-17.) This is the same mechanism the "Infinite
login" pattern below depends on for credentials-based accounts.

### 1.4 "Infinite login": the closest thing to a documented uptime strategy

Unipile's LinkedIn guide has a section literally titled **"Infinite login"** (developer.unipile.com/docs/linkedin,
read 2026-09-17), quoted here in full because it is the single most load-bearing paragraph for "how do we
keep a session alive":

> *"To enable automatic reconnection for your users, the customer must configure 2FA in 'Authenticator app'
> mode on their LinkedIn account. However, instead of using Google Authenticator (or any third-party
> authenticator), they will use your built-in TOTP code generator. You must securely store: the customer's
> login credentials (username and password), and the 2FA shared secret / setup key (used to generate TOTP
> codes). When the account is disconnected, your backend initiates a new login using the stored credentials
> (custom authentication flow). If a 2FA checkpoint is triggered, you generate the required TOTP code from
> the stored secret and complete the login automatically, without any end-user action."*

This is the same pattern third-party tools (Waalaxy, SuperSend) sell under the same name, which is
corroborating evidence it is a real, workable mechanism and not a one-off Unipile idea
(intercom.help/waalaxy/en/articles/12830900, help.supersend.io/en/article/linkedin-infinite-login-authenticator-secret-d29aig,
both read 2026-09-17). **The cost:** we would store the seat's LinkedIn password and its 2FA shared secret
in our own backend, which is a materially larger secret-custody obligation than Hosted Auth (where Unipile
holds the credential and we hold only an `account_id`). SuperSend's own docs are candid about the blast
radius: *"Anyone who can open this identity in SuperSend can generate valid codes."* **Our synthesis:** for
the throwaway seat this is a reasonable thing to test; for Luka's or Mahan's real seat it trades session
uptime for a live copy of their LinkedIn password sitting in our infrastructure, which is a real security
decision, not a free win.

### 1.5 Account status values and where disconnection is reported

Two parallel vocabularies exist, one per API version, and mixing them up is an easy bug.

**v2 `status` field** (on the `Account` object and in `account.status.*` webhooks), enum: **`running`,
`errored`, `disconnected`, `degraded`, `partial`**. `degraded` and `partial` only apply to multi-product
LinkedIn accounts (Classic plus Sales Navigator or Recruiter) where one product is fine and another is not;
inspect `metadata.products_connection_status` to see which.
(developer.unipile.com/v2.0/reference/getaccount, developer.unipile.com/v2.0/docs/status-lifecycle, both
read 2026-09-17.) A separate `is_locked` boolean on the same object flags whether Unipile itself has locked
API access to the account, independent of the LinkedIn-side status.

| v2 status | Meaning | What to do |
|---|---|---|
| `running` | Operational. API calls and realtime events work | Nothing |
| `disconnected` | Credentials expired or revoked; **401 `provider/invalid_authorization`** on any call, no more realtime events | User must re-authenticate via a new Auth Link (Hosted) or Start Auth Intent (Custom), passing the existing `account_id` |
| `errored` | Service interruption: proxy down, provider down, or a Unipile infra issue; calls may 5xx | Unipile auto-retries. If the cause is a custom proxy, replace it via Update Account |
| `paused` | Org's Unipile subscription is inactive; **403 `api/inactive_subscription`** | Fix billing |
| `degraded` / `partial` | Mixed status across LinkedIn products on one account | Inspect `metadata.products_connection_status` per product |

**v1 webhook `message` field** (this is the vocabulary we build on -- **v2 is not ours**): **OK,
ERROR/STOPPED, CREDENTIALS, CONNECTING, DELETED, CREATION_SUCCESS, RECONNECTED, SYNC_SUCCESS.**
`CREDENTIALS` is the v1 name for what v2 calls `disconnected`. (developer.unipile.com/docs/account-lifecycle,
read 2026-09-17.)

**Confirmed live, v1 (2026-09-18, decisions.md 14:23).** `GET /api/v1/accounts/{id}` has **no top-level
`status` and no `is_locked`** -- the v2 table above does not describe our account object at all. The real
health signal is `sources[].status`, one entry per connected product, values `OK` / `STOPPED` / `ERROR` /
`CREDENTIALS` / `PERMISSIONS` / `CONNECTING` (`account_get.json`, `account_get_after.json`). `CREDENTIALS`
and `PERMISSIONS` map to disconnected/needs_human, `ERROR`/`STOPPED` to errored, `CONNECTING` to degraded
(no sends) -- this mapping is the governor's `seats.isLocked` writer and stays a follow-up amendment for
WPU7's seat-health poll, not redesigned in this file.

**Where disconnection is reported:** the `account.status.*` webhook family (v2, not ours) or the equivalent
`AccountStatus` webhook payload (v1, ours -- and unsigned, a shared-secret header instead of HMAC), both
already covered in the reliability file section 4.5. New here: `account.add` is the "ready" signal for a
brand-new account, fired once with the running account already in the payload, and
`account.status.running`/a `sources[].status: "OK"` read should be read only as a **recovery** signal for an
account that was previously `errored`, `paused` or `disconnected`, not as the initial-connect signal.

### 1.6 Reconnecting after expiry

Hosted Auth: call the same "Create Auth Link" endpoint with `type: "reconnect"` and the existing
`account_id` (`reconnect_account`). The user re-authenticates through the same wizard; on success the
account returns to `running` and a `RECONNECTED` / `account.status.running` signal fires.
(developer.unipile.com/docs/hosted-auth, unipile.com/developer-auth-on-behalf/, both read 2026-09-17.)

Custom Auth with a Chrome-extension cookie pipeline: on receiving a disconnection webhook, resubmit the
most recently collected cookie via the same `account_id`. If reconnection fails, **retry every hour for 4
hours** "to accommodate LinkedIn downtimes," then fall back to asking the user to reconnect manually.
(developer.unipile.com/v2.0/docs/linkedin-link-accounts, read 2026-09-17. The v1 guide states a looser "wait
1 day" version of the same idea; the v2 page's 4-hour ladder is the newer and more specific number.)

**No LinkedIn-published SLA exists for how long a reconnect takes on the LinkedIn side once a human
completes it.** In practice (our synthesis from the status enums above), the reconnect call itself resolves
in seconds if credentials are valid and no new checkpoint appears; a fresh checkpoint on reconnect is treated
identically to a first-time connect (section 1.2).

### 1.7 Recommended way to keep a session alive

Three documented levers, ranked by cost:

1. **Do nothing extra, use Hosted Auth, and page a human on every `disconnected` webhook.** Lowest secret
   custody, works today, costs a human action per disconnect (LinkedIn sessions expire after **one year**
   in the ordinary case, per the reliability file section 4.4's disconnection-cause list, and sooner on
   password changes, 2FA activation, or the automation-warning triggers already documented there).
2. **Cookie-based Custom Auth kept in sync with the human's real browser**, via the Chrome-extension pattern
   in section 1.3. This piggybacks on a session the human is already refreshing by using LinkedIn normally,
   at the cost of building and maintaining a small browser extension.
3. **"Infinite login," section 1.4.** Fully automated reconnection, at the cost of storing the account's
   password and 2FA secret in our own backend. The highest uptime, the highest secret-custody risk.

**Not documented anywhere in Unipile's public pages:** any guidance on proactively refreshing a healthy
session before it is close to expiring (a "keep-alive ping"), or any numeric warning window before the
one-year session boundary. The one-year figure is the only lifetime Unipile publishes.

---

## 2. Proxy, location, and the shared-seat question

Sections 4.1, 4.6 and 4.7 of the reliability file already cover: the proxy is automatic and mandatory for
LinkedIn, fixed (not rotating) per account, chosen by a documented country-precedence order, and can be a
bring-your-own proxy. That is not repeated here. Two things are new: the exact country list, and the
question this file was actually asked to answer, what happens when one seat serves both a human's daily use
from Dubai and the engine.

### 2.1 UAE is a selectable proxy country

The automatic-proxy country list Unipile publishes is a real, enumerable set, not a vague "near your IP."
It includes `"ae": "United Arab Emirates"` (developer.unipile.com/docs/connect-accounts, read 2026-09-17,
full list truncated in our fetch but the entry for `ae` is present). Practically: for a seat whose human
owner is in Dubai, we can either let Unipile's default lookup infer UAE from the connecting IP, or set
`config.linkedin.auto_proxy_config.country: "ae"` explicitly (Hosted Auth) or the Custom Auth equivalent, so
the proxy country is pinned rather than inferred. This does not by itself solve the shared-seat question
below; it only makes sure the automation's exit country matches the human's.

### 2.2 The two connection methods put the human and the engine in a different relationship to LinkedIn's own session list

This is the mechanical fact everything else in this section depends on, and it comes straight from section
1.1 above: **credentials-based Custom Auth creates a second, LinkedIn-visible session; cookie-based Custom
Auth does not create a new session, it reuses the human's own.**

- With **credentials**, the engine's connection shows up as its own entry under LinkedIn Settings and
  Privacy, Sign in and security, "Where you're signed in." The human can see it, and can end it, which
  disconnects the engine. (developer.unipile.com/v2.0/docs/linkedin-link-accounts, read 2026-09-17.)
- With **cookies**, a third-party vendor's own troubleshooting doc for the identical architecture (session
  reused via API calls rather than a fresh login) states plainly: *"AutoReach's proxy IP will not appear in
  'Where you're signed in'... Not seeing the proxy listed is normal and not a sign of a problem."*
  (doc.autoreach.tech/troubleshooting, read 2026-09-17.) The same should hold for Unipile's cookie method,
  by the same mechanism, though **Unipile's own docs do not explicitly confirm this**, so this line is
  corroborated by analogy, not a first-party Unipile statement.

### 2.3 What LinkedIn itself publishes on session or location conflicts: not documented

Confirmed again on this pass: **LinkedIn has no help page describing what happens when one account is
accessed from two live environments at once**, no numeric threshold, no defined "new device" prompt
behavior. This closes open question 3 from `unipile-reliability-2026-09-17.md` the same way it was left:
unresolved from official sources. Everything below is practitioner and vendor evidence, not LinkedIn
documentation, and is labelled that way.

### 2.4 What practitioners and adjacent vendors report about sharing one account

This is the strongest and most repeated warning found anywhere in this research, independently stated by at
least five unrelated sources:

| Source | Date read | What it says |
|---|---|---|
| 500accs.com, "LinkedIn Security Failures That Kill Sales Pipelines" | 2026-09-17 (article dated 2026-04-02) | Names "Session Collision and Concurrent Logins" as **Failure 2** of its list, explicitly including *"An automation tool accessing an account while an SDR is also manually browsing it"* as a trigger pattern. Calls it *"one of LinkedIn's strongest restriction signals because it's almost impossible for a real user to do accidentally."* Recommends session isolation: *"each account should be accessed through a single, dedicated browser profile or automation endpoint, with access controls preventing simultaneous logins."* |
| PhantomBuster, "How LinkedIn 'sees' automation" | 2026-09-17 (article dated 2026-03-17) | *"Parallel runs on the same account: Multiple automations at once create overlapping sessions and clustering. Run one automation per account at a time."* Its own product advice: *"Avoid running multiple automations at the same time on the same LinkedIn account."* |
| PhantomBuster, "LinkedIn Session Disconnected" | 2026-09-17 (article dated 2026-02-17) | Describes the exact shared-seat failure mode: *"your phone refreshes the LinkedIn feed while your automation is visiting profiles... this simultaneous access creates conflicting session data."* Its fix is to **run automation in dedicated time blocks, e.g. 2am to 6am, when the human is not using the account.** |
| GoLogin docs | 2026-09-17 | *"Only one person should be working in a LinkedIn profile at a time. LinkedIn detects concurrent sessions from different locations and will log out both sessions or trigger a security check."* |
| AutoReach troubleshooting docs | 2026-09-17 | Describes the mirror-image failure: signing into the **same account from a second browser or phone** (not automation, just the human's own second device) rotates the session token and silently breaks the automation tool's cookie, requiring a manual reconnect. |

**The consistent shape across all five:** the risk is not "an API touched my account," it is **two live
access points to one account existing at the same time**, regardless of whether the second one is human or
automated. A human checking LinkedIn on their phone while the engine is mid-sequence is, from LinkedIn's
side, structurally the same signal as two SDRs sharing a login.

### 2.5 Our synthesis: the recommendation for a seat used by a human in the UAE and by the engine

**This is our own judgement, built from sections 2.2 to 2.4. Neither Unipile nor LinkedIn states this
directly.**

1. **Prefer the cookie method over credentials for a shared seat.** It keeps the human and the engine on
   one session rather than two, which removes the "two live access points" condition that section 2.4's
   sources all flag. The cost is operational: if the human logs out of the browser that produced the
   cookie, or that browser's session naturally rotates, the engine goes down with it (section 1.1), and an
   incorrect `user_agent` sent to Unipile is separately documented to disconnect the human's own browser
   session too (reliability file section 4.4). That coupling is a real cost, and it is the price of not
   running two sessions.
2. **Pin the proxy to the same country the human actually logs in from** (`ae`, section 2.1), and, if the
   human uses a consistent city or ISP, consider a custom static proxy in that same city rather than
   Unipile's automatic "near your IP" pick, so the automation's network fingerprint does not read as a
   second, distant location.
3. **If credentials must be used instead of cookies** (for example because we want the reconnection control
   that "Infinite login" gives us, section 1.4), then the mitigating design is scheduling, not architecture:
   restrict the engine's writes (connection requests, messages) to hours when the human is unlikely to be
   actively using LinkedIn, and never let a manual send and an automated send land in the same short window.
   This directly follows PhantomBuster's own "dedicated time blocks" fix in section 2.4, applied to the
   opposite direction (isolating the human from the machine rather than the other way around).
4. **The honest fallback, if neither of the above is acceptable:** do not share this seat. Every source in
   section 2.4 that has skin in the game (a vendor whose product breaks when this goes wrong) converges on
   one operator per account per environment as the safe default. A shared seat between a daily human user
   and an outreach engine is a deliberate deviation from that default, and the two seats plan (this seat and
   a throwaway) gives us the option to test the shared pattern on the throwaway account first rather than on
   Luka's or Mahan's real profile.

None of this is proven; section 2.3 already establishes that LinkedIn publishes nothing on the mechanism.
It is a risk-weighted design choice built from five independent, non-vendor-neutral sources that all say the
same thing from different angles.

---

## 3. Checkpoint taxonomy: every wall, and what to do

Section 4.5 and 4.4 of the reliability file already cover the connect-time checkpoint API (2FA, OTP,
IN_APP_VALIDATION, CAPTCHA, PHONE_REGISTER) and the disconnection-cause list. This section adds the **full
Unipile error-type catalogue** (not fully enumerated in either prior file) and **LinkedIn-side restriction
recovery times**, which neither prior file researched in depth.

### 3.1 The complete Unipile error-type table

All types, RFC 7807 shape (`object`, `type`, `status`, `title`, `detail`, `req_id`).
(developer.unipile.com/v2.0/reference/error-responses, updated 19 days before 2026-09-17, i.e. roughly
2026-08-29, read 2026-09-17.)

| Status | Type | Meaning |
|---|---|---|
| 400 | `api/invalid_parameters` | Our request shape is wrong |
| 400 | `provider/invalid_parameters` | LinkedIn rejected our parameters |
| 400 | `api/invalid_auth_format` | The account token is malformed |
| 401 | `provider/invalid_authorization` | LinkedIn says re-authenticate; this is the error a `disconnected` account returns on every call |
| 401 | `provider/invalid_credentials` | Bad credentials during auth |
| 401 | `provider/account_mismatch` | A reconnect authenticated a **different** LinkedIn identity than the one on file. Ask the user to reconnect with the same identity, or create a new Unipile account for the new one |
| 401 | `provider/invalid_checkpoint_code` | Wrong 2FA/OTP code |
| 401 | `api/missing_authorization` | Our API key header is missing |
| 401 | `api/expired_authorization` | Our API key expired |
| 401 | `api/proxy_auth_error` | The proxy itself rejected authentication |
| 403 | `api/inactive_subscription` | Our org's Unipile subscription lapsed |
| 403 | `api/insufficient_permissions` | Our API key cannot call this method |
| 403 | `provider/insufficient_permissions` | LinkedIn says the account owner lacks permission for this action |
| 403 | `api/account_restricted` | **Unipile itself has banned this account from its own platform** (fraud/policy abuse pattern at link time). `detail` carries the reason and the provider ID |
| 403 | `api/already_exists` | This LinkedIn identity is already linked under this Application |
| 403 | `provider/unknown_authentication_context` | LinkedIn wants the user to authenticate on linkedin.com directly first |
| 404 | `provider/resource_not_found` | LinkedIn says the resource does not exist |
| 404 | `api/resource_not_found` | Unipile-side 404 |
| 405 | `provider/method_not_allowed` | This method does not exist for this provider |
| 409 | `api/conflict` / `provider/conflict` | Duplicate resource, on our side or LinkedIn's |
| 415 | `provider/invalid_file` | LinkedIn rejected the file type |
| 422 | `provider/unprocessable_entity` | LinkedIn cannot process the request; this is where `cannot_resend_yet` and similar LinkedIn-native rejection reasons surface, per `detail` |
| 429 | `provider/too_many_requests` | LinkedIn's own limiter was hit because Unipile's configured limit was too permissive. No reliable retry time |
| 429 | `api/too_many_requests` | Unipile's own limiter stopped the request first. Has `retry-after` and `x-ratelimit-*` headers |
| 500 | `api/internal_error` | Unipile-side fault |
| 501 | `api/not_implemented` | Method exists on LinkedIn, not yet wired in Unipile |
| 502 | `api/proxy_error` | The proxy failed mid-request |
| 502 | `provider/server_error` | LinkedIn's own server error |
| 504 | `api/proxy_timeout` | The proxy timed out |
| 504 | `provider/timeout` | Unipile could not reach LinkedIn in time |

Unipile's own list of "bad implementation" errors, i.e. ones that usually mean our integration is wrong
rather than LinkedIn pushing back: `api/invalid_parameters`, `api/invalid_auth_format`,
`api/missing_authorization`, `api/insufficient_permissions`, `provider/method_not_allowed`,
`provider/too_many_requests`, `api/too_many_requests`, `api/not_implemented`. Same source, 2026-09-17.

### 3.2 LinkedIn-side restriction classes and how long practitioners report they actually take

LinkedIn's own restriction help page (`linkedin.com/help/linkedin/answer/a551012`, already cited in the
reliability file) gives qualitative causes and one durational anchor: a first invitation restriction clears
in "a few hours," repeats take "a few days," and "too many outstanding invitations" can take **up to one
month**. This section adds practitioner-measured ranges for the checkpoints the task specifically asked
about, none of which were researched in the prior two files.

| Wall | What practitioners report | Sources, read 2026-09-17 |
|---|---|---|
| **Phone verification** (SMS code to unlock) | Minutes once submitted; "5 minutes" in one worked example | infonet.co/blog/linkedin-account-restricted-recovery (2026-05-09) |
| **Identity/document verification** ("verify your identity," Persona) | No LinkedIn-published timeline. Vendor guides converge on **24 to 72 hours** to **1 to 3 business days** for a clean submission; LinkedIn's own stated processing ceiling is **up to 10 business days**. First-person reports range from **7 to 10 business days** to **several weeks or a couple of months** when a document mismatch (name on ID must exactly match the LinkedIn profile name) forces a resubmission | linkedinsider.blog/how-long-linkedin-restriction-lasts (2026-05-29); infonet.co (2026-05-09); lilachbullock.com/linkedin-account-restricted-why-and-how-to-fix (2026-07-25); genflows.com/blog/linkedin-account-restricted-recovery-playbook-2026 (n.d.) |
| **"We've restricted your account temporarily" / unusual activity banner** | Treated as a distinct middle tier between session friction and a full ban. Practitioner consensus across four independent write-ups: **a few days to roughly two weeks** for a first-offense temporary restriction; escalates on repeats | linkedinsider.blog (2026-05-29); phantombuster.com/blog/linkedin-automation/linkedin-account-restricted-recovery (2026-07-21); cotera.co/articles/linkedin-auto-connect-tools-limits (2026-03-06, first-person account: 26 days on a second restriction, permanently reduced weekly cap afterward) |
| **"Too many outstanding invitations"** | Already sourced in the reliability file to LinkedIn's own help page at up to one month. One agency's own report, independently found here: *"We had clients get back from a throttled weekly limit inside two weeks just by clearing the backlog"* of stale pending invites | r/b2bmarketing, Expandi's Director of Sales, 2026-09-02, already cited in `unipile-prior-art-2026-09-17.md` section (f) |
| **Automation-suspension notice** (LinkedIn explicitly names third-party software as the cause) | Not a duration practitioners estimate; LinkedIn discloses a **specific re-enable time in the notice itself**, and states repeated suspensions escalate toward permanent restriction | genflows.com (n.d.), quoting LinkedIn's own "Automated activity on LinkedIn" help article |
| **CAPTCHA** (as a recurring wall rather than a one-time connect checkpoint) | No independent recovery-time data found; treated by every source as a warning to stop immediately rather than something with a clock | inferred from the same sources above; **not separately documented** |
| **Full/hard restriction with an appeal form** | Appeal review typically **5 to 14 days**; practitioner-observed range is as wide as **same day to five weeks** | infonet.co (2026-05-09); lilachbullock.com (2026-07-25) |
| **Permanent restriction** | No published or reported recovery path | all sources above agree |

### 3.3 Checkpoint and restriction to action

The rule that should govern every row below, already established as the highest-value finding in
`unipile-prior-art-2026-09-17.md` section (e): **retrying through a checkpoint is what converts a soft
warning into a hard restriction.** Every "halt" row means no automatic retry, ever, and a page to a human.

| Signal | Where it surfaces | Time-boxed? | Action |
|---|---|---|---|
| `2FA`, `OTP` checkpoint | Connect/reconnect flow | Yes, 5-minute intent | Solve immediately (human or stored TOTP secret via Infinite Login), or the intent self-destructs |
| `IN_APP_VALIDATION` | Connect/reconnect flow | Yes, 5-minute intent | Page human to approve on their phone, or send `TRY_ANOTHER_WAY` to force a code-based checkpoint |
| `CAPTCHA` | Connect/reconnect flow, and can recur on some actions | Yes, 5-minute intent at connect | **Halt and page a human.** No automatic solve exists in the docs |
| `PHONE_REGISTER` | Connect/reconnect flow | Yes, 5-minute intent | Page human for a phone number, then solve as above |
| `disconnected` / `CREDENTIALS` status | Ongoing operation | No | **Halt that seat's lane and page a human** to reconnect. Not a retry-able condition |
| `errored` status, `reason: proxy` | Ongoing operation | No | Retry later, Unipile auto-retries; replace the proxy if custom |
| `paused` status | Ongoing operation | No | Not a LinkedIn signal at all; fix billing |
| `is_locked: true` / `api/account_restricted` | Link time or ongoing | No | **Hard stop.** Unipile has banned the account from its own platform. Do not retry linking; contact Unipile support with the provider ID |
| `429 api/too_many_requests` | Any Methods API call | Yes, `retry-after` header present | Retry after the stated window. Repeated hits should tighten the pacer, not just wait once |
| `429 provider/too_many_requests` | Any Methods API call | No reliable window | **Halt that seat's lane** for the rest of the pacing window (day or week per the governor table in the prior-art file); do not immediately retry |
| `422 provider/unprocessable_entity` (`cannot_resend_yet` and similar) | Sending an invitation | No | **Halt and page a human.** This is LinkedIn's own rejection surfacing through Unipile, and per its own docs must be handled by stopping or adapting the sequence, not retrying |
| "Unusual activity" banner / temporary restriction | Surfaces indirectly, as a `disconnected` or `errored` status, or a banner the human sees on manual login | No fixed clock from LinkedIn; **a few days to two weeks** per practitioners | **Halt and page a human.** Expect the range in 3.2, not an immediate fix |
| Identity verification hold | Surfaces indirectly, same as above, or explicitly if the human logs in manually and sees the Persona prompt | Partially: clock starts on submission, not on the restriction itself | **Halt and page a human** to complete the ID check personally (a human must submit their own ID; this cannot be automated). Expect 1 to 10 business days on a clean submission, longer on a name mismatch |
| Automation-suspension notice (LinkedIn names the tool) | Surfaces as a banner the human sees, or a `disconnected` status | Yes, LinkedIn discloses the re-enable time in the notice | **Halt immediately and stay halted until the disclosed time.** Do not reconnect early; repeated suspensions escalate to permanent |
| Session collision / unexpected "new device" prompt from shared-seat use | Not a distinct Unipile code; surfaces as an unplanned `disconnected` status, or the human being logged out of their own browser | No | Treat as a design smell (section 2), not a retry-able error. Halt, investigate the schedule/method overlap, do not simply reconnect and continue the same pattern |

---

## 4. Rate limiting on Unipile's side

The governor table in `unipile-prior-art-2026-09-17.md` section (e) already prices every practical knob
(invites per day, gaps between actions, polling cadence). This section only adds the mechanics of the limit
itself, which neither prior file fully enumerated.

### 4.1 Scope: per account, not per API key, and not per organization

Unipile's own words: *"Limits are per account. Hitting a limit for one account does not affect other
accounts."* (developer.unipile.com/v2.0/docs/rate-limits, read 2026-09-17.) **Not documented anywhere:**
any ceiling that applies across all accounts under one API key, or across an entire organization or
Application. The three API key types Unipile defines, Service, Global Account, and Scoped Account
(developer.unipile.com/v2.0/docs/api-keys, read 2026-09-17), differ in **which accounts a key can reach and
which Application-level resources it can manage**, not in any distinct rate ceiling. Two seats on the same
key, or on two different scoped keys, are rate-limited identically and independently.

### 4.2 Core API vs Methods API

*"On Methods API, requests are rate limited at multiple levels... On Core API, endpoints does not have a
rate-limit."* (developer.unipile.com/v2.0/reference/api-usage, read 2026-09-17.) Core API covers
account/application/webhook management; Methods API is everything that touches a connected account
(sending, fetching, searching). This is a genuinely new distinction, not found in either prior file: our
own account-management calls (listing accounts, updating metadata, rotating keys) are **not** rate-limited
at all, only the LinkedIn-facing calls are.

### 4.3 The three simultaneous levels, restated precisely

Per-method, per-sensitive-method (e.g. sending messages or invitations, stricter, optional per
provider/method), and per-account (a ceiling across every method call for that account). All three can bind
at once, on **rolling fixed windows**: a window opens on the first request and every subsequent request in
that period counts against it until it expires, at which point the next request opens a new window.
Cached GET responses do not count against any of them. (developer.unipile.com/v2.0/docs/rate-limits, read
2026-09-17. This restates and slightly sharpens the reliability file's section 4.2, which described the
three levels but not the rolling-window mechanic.)

### 4.4 The 429 shape and `Retry-After`

Confirmed directly from the reference page (developer.unipile.com/v2.0/reference/rate-limit, read
2026-09-17):

| Header | Meaning |
|---|---|
| `x-ratelimit-limit` | Max requests allowed in the current window |
| `x-ratelimit-remaining` | Requests left in the current window |
| `x-ratelimit-reset` | Seconds until the window resets |
| `retry-after` | **Only present on 429s.** Seconds to wait before retrying |

The critical asymmetry, stated in Unipile's own troubleshooting guidance: `api/too_many_requests` (Unipile
stopped us first) always carries a reliable `retry-after`; `provider/too_many_requests` (LinkedIn's own
limiter was reached because our configured Unipile limit was too permissive) **does not**, because "the
provider's limit has already been reached, so Unipile cannot reliably determine when it will accept another
request." The documented remedy for repeated `provider/too_many_requests` is to lower the relevant Unipile
limit in the dashboard, not to retry smarter. (Same source, read 2026-09-17.)

### 4.5 v2 server-side limits: still not numerically published

Confirmed again on this pass: Unipile's docs describe the **mechanism** (three levels, rolling windows,
configurable defaults, header-driven backoff) in full, and publish **zero concrete numbers** for any
specific LinkedIn method's limit, pointing instead to "the Rate Limits section of the dashboard." This
matches open question 4 in the reliability file, unresolved from public sources, and is exactly the reason
the 48-hour test plan in section 6 below still needs a step to read the dashboard's actual values.

---

## 5. Health signals we can read without acting

Neither prior file enumerated the specific endpoints for this. All confirmed from Unipile's OpenAPI
reference pages, read 2026-09-17.

| Signal | Endpoint | What it returns |
|---|---|---|
| **Connection/account health (v1, ours)** | `GET /api/v1/accounts/{id}` | `sources[].status` (`OK`/`STOPPED`/`ERROR`/`CREDENTIALS`/`PERMISSIONS`/`CONNECTING`) per connected product, `connection_params`. **No top-level `status` and no `is_locked`** -- confirmed live, `account_get.json`; the v2 fields in this row's original v2 route (`status`, `is_locked`, `metadata.*`) do not exist on our object |
| **Bulk health check across seats (v1, ours)** | `GET /api/v1/accounts?limit&cursor` | Same `sources[]` shape for every account, plus live-observed `total_count` and `status_counts`, filterable by `status` or `provider` |
| **Pending invitation count (v1, ours)** | `GET /api/v1/users/invite/sent?account_id&limit&cursor` | Paginated list of pending sent invitations, flat `InvitationSent` items (confirmed live, `invitations_sent_page.json`); no documented `total_count` on this route -- alarm on page count instead |
| **Connection/relations count (v1, ours)** | `GET /api/v1/users/relations?account_id&limit&cursor` | Paginated list of the seat's own relations, flat `UserRelation` items (confirmed live, `relations_page.json`); no documented `total_count` here either |
| **SSI (Social Selling Index)** | **No dedicated endpoint on either version.** Reachable only via the generic raw-data escape hatch | Whatever LinkedIn's own internal SSI endpoint returns, unparsed. Confirmed present in Unipile's own worked example (developer.unipile.com/docs/get-raw-data-example) and listed among the "Get raw data" capabilities on unipile.com's own LinkedIn feature pages. **Not a first-class, documented, stable field**, it is a pass-through to a LinkedIn-internal API that could change without notice |
| **Restriction flag, pushed** | `account.locked` / `account.unlocked` webhook events (already named in the reliability file section 2.2's event catalogue) | The closest thing to a push-based restriction signal, complementing the pull-based `is_locked` field above |
| **Restriction flag, pulled** | `is_locked` on the Account object (section above) | Boolean only; **no reason code is exposed on this field**. The reason, when Unipile itself imposed the lock, arrives separately as `detail` on an `api/account_restricted` error at link time (section 3.1) |

**Not documented anywhere:** any endpoint that reports LinkedIn's own internal restriction level, warning
count, or trust score, other than the SSI pass-through above. Unipile's own account object carries no field
for "this account has a pending restriction" short of it actually flipping to `disconnected`, `errored`, or
`is_locked`.

---

## Proposed spec section: Seat lifecycle

For the PRD. States are Unipile's own vocabulary (section 1.5) plus one state that is entirely ours.

### States

| State | Source | Meaning |
|---|---|---|
| `connecting` | Unipile intent, our tracking | Auth Link generated or Custom Auth intent started. 5-minute clock if a checkpoint appears |
| `needs_checkpoint` | Sub-state of `connecting` | One of 2FA / OTP / IN_APP_VALIDATION / CAPTCHA / PHONE_REGISTER is outstanding |
| `running` | Unipile `status` | Operational, engine may send |
| `degraded` / `partial` | Unipile `status` | Only relevant once a seat also carries Sales Navigator or Recruiter |
| `errored` | Unipile `status` | Service interruption, Unipile auto-retrying |
| `disconnected` | Unipile `status` | Credentials required, no auto-recovery |
| `paused` | Unipile `status` | Our subscription is inactive |
| `locked` | Unipile `is_locked` | Unipile has blocked API access to this account |
| `halted_by_governor` | **Ours, not Unipile's** | Our own pacer or checkpoint handler has stopped this seat's lane for a safety reason (section 3.3), independent of what Unipile reports. This state can be true even while Unipile still reports `running` |

### Transitions and who acts

| From | To | Trigger | Who acts |
|---|---|---|---|
| (none) | `connecting` | We call Create Auth Link or Start Auth Intent | Engine |
| `connecting` | `needs_checkpoint` | Unipile returns a 202 with a checkpoint type | Unipile |
| `needs_checkpoint` | `running` | Checkpoint solved within 5 minutes | Human (or Infinite Login's stored TOTP, if adopted) |
| `needs_checkpoint` | (intent dies) | 5 minutes elapse unsolved | Nobody; must restart from `connecting` |
| `running` | `errored` | Proxy or provider failure | Unipile detects; auto-retries |
| `errored` | `running` | Unipile's retry succeeds, or we replace a custom proxy | Unipile, or a human via Update Account |
| `running` | `disconnected` | Credentials revoked, session ended, or a LinkedIn-side restriction that kills the session | LinkedIn-side event; Unipile reports it |
| `disconnected` | `connecting` (`reconnect`) | Human clicks a reconnect link, or Infinite Login's stored credentials retry | Human, or engine if Infinite Login is adopted |
| `running` | `paused` | Org subscription lapses | Billing owner |
| `paused` | `running` | Subscription restored | Billing owner |
| `running` | `locked` | Unipile bans the account (`api/account_restricted`, `is_locked: true`) | Unipile |
| `locked` | (terminal, pending Unipile support) | Contact support with the provider ID | Human |
| `running` | `halted_by_governor` | A checkpoint reappears mid-session, a `422`/`429 provider/*` fires, or an "unusual activity" pattern is detected | Engine's governor, immediately, no retry |
| `halted_by_governor` | `running` | A human reviews the cause, confirms it is resolved, and clears the halt after the cool-down period appropriate to the trigger (section 3.2) | Human, never automatic |

### Alerts

| Signal | Alert | Latency target |
|---|---|---|
| `account.status.disconnected` / `CREDENTIALS` webhook | Page the seat owner with a reconnect link | Within minutes of the webhook -- v1 webhooks are unsigned (shared-secret header, decisions.md 2026-09-18 13:43) and carry no delivery guarantee we should lean on; do not rely on the webhook alone, poll account status hourly as a backstop |
| `account.status.errored`, `reason: proxy` | Notify on-call, no page | Same business day |
| `is_locked: true` / `api/account_restricted` | Page immediately, hard stop | Immediate |
| Any checkpoint beyond 2FA/OTP appearing outside the initial connect flow | Page immediately | Immediate, 5-minute clock |
| `422 provider/unprocessable_entity` or repeated `429 provider/too_many_requests` on sends | Page on-call, auto-set `halted_by_governor` | Immediate |
| Pending-invitation `total_count` crosses the alarm threshold (400, per the prior-art governor table) | Notify on-call | Same business day |
| Seat has been `halted_by_governor` for more than the expected cool-down window with no human action | Escalate | Daily digest until cleared |

---

## Checkpoint-to-action table

See section 3.3 above; it is the deliverable and is not duplicated here.

---

## Tests for the throwaway seat, first 48 hours, reads plus one connect only

Section 7 of the reliability file already specifies a thorough 14-step test plan for the throwaway seat,
covering IP/proxy testing, accept-lag measurement, webhook signature and retry verification, and support
responsiveness. **Do not re-run that list wholesale.** The tests below are the narrower set this file's
questions actually require, scoped to reads plus exactly one connect, no messages, no real prospects.

1. **Connect the throwaway seat via Hosted Auth.** Record which checkpoint types actually appear (2FA, OTP,
   CAPTCHA, etc.) versus what the docs describe, and time the whole flow against the 5-minute intent window.
2. **Read `GET /api/v1/accounts/{id}` immediately after connect.** Confirm every `sources[].status` reads `OK`
   without waiting for a webhook, per section 1.5's note that a new account is immediately operational.
3. **Set the proxy country explicitly to `ae`** (or whatever country the throwaway seat's operator is
   actually in) and confirm via the dashboard or an IP-lookup tool that the assigned proxy matches.
4. **Read pending invitations** (`GET /api/v1/users/invite/sent?account_id`) and **relations**
   (`GET /api/v1/users/relations?account_id`) on a freshly connected seat -- confirmed live (run 30) neither
   route carries a documented `total_count`; confirm the page itself looks sensible (near zero pending, the
   seat's real connection count in relations) instead.
5. **Attempt the SSI raw-data call** (section 5) and confirm it returns data, confirming the escape hatch
   actually works rather than just being present in the docs.
6. **Read the dashboard's Rate Limits page** and record the actual per-method numbers for LinkedIn, since
   section 4.5 confirms these are not published anywhere else.
7. **Force a `disconnected` state** (log the throwaway account out of LinkedIn in a browser) and confirm the
   webhook and the polled `GET` account status agree, and time how long the disagreement window is if any.
8. **Reconnect via Hosted Auth with `type: reconnect`** and confirm the `account_id` is preserved (already
   flagged as a veto-level test in the reliability file's section 7, restated here because it is directly
   relevant to the seat-lifecycle spec above).
9. **Do not send anything.** No connection request, no message, to any real profile. If a two-way accept-lag
   or send test is wanted, it belongs to the reliability file's existing 48-hour plan, not this one.

---

## Open questions

1. **Full CAPTCHA-handling documentation was not retrievable.** Every fetch of `developer.unipile.com/docs/linkedin`
   truncated mid-sentence at the CAPTCHA section. What the human-facing UI for solving it actually looks
   like, and whether Unipile provides a rendering helper or only raw image data, is unresolved.
2. **Whether cookie-based Custom Auth is genuinely invisible on LinkedIn's "Where you're signed in" page is
   corroborated only by analogy to a different vendor's (AutoReach's) architecture**, not confirmed directly
   by Unipile. This should be checked directly in the 48-hour test plan if the shared-seat pattern is ever
   tested for real (not on the throwaway account, given the risk).
3. **No LinkedIn or Unipile source describes a "new device" prompt mechanism at all**, confirming the same
   gap already logged in the reliability file. Section 2.4's evidence is entirely third-party and
   non-LinkedIn.
4. **Whether Unipile enforces any limit across an entire organization or Application, as opposed to per
   account, is not documented.** Section 4.1's reading (no such limit exists) is an absence-of-evidence
   inference, not a confirmed "there is no limit" statement from Unipile.
5. **Whether the SSI raw-data call is stable across Unipile releases is unknown.** It rides on LinkedIn's own
   undocumented internal API (`sales-api/salesApiSsi`), which could change or disappear without any Unipile
   changelog entry, the same reverse-engineering exposure already flagged for the rest of the LinkedIn
   surface in the reliability file section 2.4.
6. **No practitioner report anywhere in this research describes running the exact shared-seat pattern this
   file was asked about** (one human's daily manual LinkedIn use plus an API-based outreach engine on the
   same account). Section 2.4's evidence is all either pure-automation collision reports or pure-human
   multi-device reports; the specific human-plus-machine combination is inferred, not observed.
