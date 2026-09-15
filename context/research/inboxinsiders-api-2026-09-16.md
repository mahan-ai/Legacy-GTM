# Inbox Insiders API — read-only recon (2026-09-16)

Goal: find out whether Jay's mailbox platform (**Inbox Insiders**,
inboxinsiders.io, "Perfect Cold Email Mailboxes by Lead Gen Jay") exposes an
API we can read to pull SMTP/IMAP credentials and hand them to Smartlead via
WP13's `fleet connect`. Strictly read-only probing (GET/HEAD only). No order,
renew, cancel, or change was attempted.

**Bottom line up front:** the API exists and our key is a real, live-format key
(`ii_live_` + 64 hex), but **we could not authenticate from outside**. Every
`/api/*` route on inboxinsiders.io sits behind one blanket middleware that
returns an identical `401 {"error":"Authentication required"}` — for real
routes, fake routes, and every auth header/query/cookie variant of the key
alike. The actual programmatic API ("**Instant Order API**"), its auth header
name, its endpoint list, and the one-command skill installer are documented
**only inside two gated surfaces**: the login-only dashboard at
`inboxinsiders.io/api`, and the Lead Gen Jay members portal
(`leadgenjay.com/skills/inbox-insiders`, "AI Automation Insiders" — Cohort #14).
So: **no inventory could be taken, and credential-exportability could not be
confirmed from the outside** — though the vendor's own marketing states a
"credential export" capability exists (see §4). Next step is to ask Jay for
three specifics (§6), or just take the credentials CSV (Path 1 of the handoff),
which needs no API at all.

---

## 1. Auth scheme

- **Key we hold** (`.env` → `INBOXINSIDERS_API_KEY`): format `ii_live_` +
  64 lowercase hex chars, 72 chars total. This is a normal live-mode API-key
  shape (Stripe-style prefix), so the key itself looks legitimate and current.
- **What authenticates the public site API:** a session **cookie** from
  dashboard login, not our key. The homepage says the skill/CLI use "**the same
  auth as your dashboard**." The dashboard is a Next.js app on Vercel; visiting
  any human page under `/api` (e.g. `GET /api`) returns `307 → /login?redirect=…`.
- **What the middleware does to API calls:** `GET /api/<anything>` returns
  `401 {"error":"Authentication required"}` with `content-type: application/json`.
  This is emitted by middleware that runs **before routing** — a nonsense path
  like `/api/a/b/c` or `/api/zzzznonexistent` returns the byte-identical 401.
  Route existence is therefore **masked**: from outside you cannot tell a real
  endpoint from a fake one without first passing auth.
- **The message never changes to "invalid key".** It stays "Authentication
  required" for a missing credential and for our key in every slot — a strong
  sign the middleware isn't finding a credential it recognizes where it looks
  (i.e. we're using the wrong slot/endpoint), rather than validating-and-rejecting
  the key.

### Auth variants probed against `GET https://inboxinsiders.io/api/mailboxes`

All returned `401 {"error":"Authentication required"}` — no deviation:

| Variant | Result |
|---|---|
| (no auth) | 401 |
| `Authorization: Bearer <key>` | 401 |
| `Authorization: <key>` (raw) | 401 |
| `Authorization: Token / ApiKey / Key <key>` | 401 (each) |
| `X-API-Key`, `x-api-key`, `api-key`, `apikey` | 401 (each) |
| `X-Auth-Token`, `X-Api-Token`, `x-api-token` | 401 (each) |
| `x-inbox-api-key`, `x-ii-api-key`, `x-inboxinsiders-api-key` | 401 (each) |
| `?api_key=`, `?apiKey=`, `?key=` (query) | 401 (each) |
| `Cookie: token= / session= / api_key= / apiKey=` | 401 (each) |
| `+ Accept: application/json` | 401 |
| `+ x-vercel-protection-bypass` | 401 |

Realistic browser `User-Agent` + `Accept` were sent on every call, so this is
not a bot-block. The probe script redacted the key from all logged bodies; the
key was never printed.

---

## 2. Endpoints found (all gated / masked)

Two ways the surface answers, cleanly split:

**(a) `/api/*` API middleware → `401 {"error":"Authentication required"}`**
(runs before routing, masks existence). Confirmed on: `/api/mailboxes`,
`/api/accounts`, `/api/orders`, `/api/domains`, `/api/inboxes`, `/api/me`,
`/api/user`, `/api/workspace`, `/api/health`, `/api/docs`, `/api/openapi.json`,
`/api/swagger`, `/api/mcp`, `/api/client-info`, `/api/v2/mailboxes`, and
nonexistent control paths.

**(b) Human/page routes → `307/308 → /login?redirect=…`** (login wall).
Includes `/api` itself, `/docs`, `/developers`, `/install.sh`, `/skill.sh`,
`/cli.sh`, `/mcp`, `/robots.txt`, and even `/.well-known/openapi.json`. On this
site the header-nav buttons **"Get your API key"** and **"API Docs / Read the
docs" both link to `/api`** — i.e. the API key and the docs live on the same
login-gated dashboard page. There is no public docs site.

**Real endpoint names leaked from the front-end JS** (the order form's own
fetch calls — all still 401 without a session, but they confirm the shape of
the surface): `/api/client-info`, `/api/domain-suggestions`,
`/api/domain-suggestions/check`, `/api/order-form/scan-dns`,
`/api/order-form/check-dnssec`, `/api/order-form/validate-registrar`,
`/api/order-form/upload-headshot`. Note the `X-API-Key`/`apiKey` strings in the
JS are for **the customer's own domain-registrar credentials** (Porkbun,
Spaceship, Dynadot, Cloudflare) pasted into the order form — **not** for
authenticating to Inbox Insiders.

**Public paths that returned real bodies (not useful):**
`GET /sitemap.xml` → only `/`, `/updates`, `/order`, `/pre-warmed`.
Doc paths `/docs`, `/api-docs`, `/swagger.json`, `/openapi.json`, `/redoc`,
`/developers` all served the SPA HTML shell (Next.js), not a spec.

**Subdomains checked:** `api.` / `app.` / `dashboard.inboxinsiders.io` all
resolve (Vercel IPs) but return Vercel's `404 DEPLOYMENT_NOT_FOUND` — no
separate API host is deployed there. `docs.` / `developers.` / `help.` resolve
to the same Vercel edge (wildcard) with nothing distinct served.

No response body beyond the two shapes above was ever obtained, so **no
response schema (redacted or otherwise) could be captured.**

---

## 3. Account inventory

**Not obtainable.** Because no request authenticated, we could not read the
account: mailbox count, domains, provider mix (M365 / Google / SMTP), or
status (active / warming / suspended) are all unknown from the outside. The WP13
inventory table cannot be filled until we can either authenticate the key or get
an export from Jay.

(For scale context only — vendor's public marketing, not our account: the
homepage advertises "25,000+ deployed mailboxes" platform-wide and three
infra tiers — LGJ Premium SMTP $3.5/mo, Google Workspace $3.5/mo, Microsoft 365
$30 per 49 mailboxes/mo. Our own numbers are not visible without login.)

---

## 4. Are credentials exportable? (what the vendor claims)

We could not verify this against our account, but the vendor states the
capability plainly in three places:

- Homepage FAQ: *"You'll get a **credentials export** the moment everything goes
  green."* and *"we … hand you working credentials."*
- Homepage: *"Standard **SMTP/IMAP credentials** work with **Smartlead**,
  Lemlist, Reply, and any other tool that accepts custom mailbox connections."*
- The members-only skill description: *"Provisions domains + SMTP + Instantly
  upload in one async order. … idempotency keys, and **credential export**."*

Two important limits for us:

1. **Auto-upload is Instantly / EmailBison only.** The built-in "connect to
   sequencer" feature does **not** target Smartlead. So for our migration we
   must take the raw SMTP/IMAP credential export and connect to Smartlead
   ourselves — exactly WP13's `fleet connect` job.
2. **The API is order-centric ("Instant Order API").** Its primary verbs
   provision mailboxes and charge a saved Stripe card (async orders). The
   read-only slices we care about are **status polling** and **credential
   export**; both are real per the marketing but their paths/auth are behind the
   members portal, so we can't call them read-only yet.

**LGJ Premium SMTP is the tier to order** if we go the API route later — it
yields plain SMTP/IMAP the fleet tool can bulk-connect. M365/Google tiers may
land as OAuth-only mailboxes (see §5 gap).

---

## 5. How WP13 `fleet connect` should pull the mailboxes

WP13's connect path reads `tools/ingest/fleet_credentials.csv` with **exactly**
these columns and calls `SmartleadProvider.save_smtp_account` one row at a time:

```
email, first_name, last_name,
smtp_host, smtp_port, smtp_user, smtp_password,
imap_host, imap_port, imap_user, imap_password,
daily_limit            # optional
```

**Recommended field mapping — from an Inbox Insiders credential export to the
CSV.** (Field names are inferred from the standard cold-email credential-export
shape; confirm against the real export once we can read it.)

| CSV column | Source from II export | Notes |
|---|---|---|
| `email` | mailbox address | primary key; `fleet connect` skips rows already in `provider.accounts()` (idempotent) |
| `first_name`, `last_name` | sender identity on the mailbox | II sets these at order time (persona) |
| `smtp_host` | export SMTP host, else by provider | LGJ SMTP: vendor host · M365: `smtp.office365.com` · Google: `smtp.gmail.com` |
| `smtp_port` | export SMTP port | `587` (STARTTLS) typical |
| `smtp_user` | usually = `email` | some SMTP tiers use a distinct login |
| `smtp_password` | export password / **app password** | M365/Google need an **app password**, not the login password |
| `imap_host` | export IMAP host, else by provider | M365: `outlook.office365.com` · Google: `imap.gmail.com` |
| `imap_port` | export IMAP port | `993` (implicit TLS) typical |
| `imap_user` | usually = `email` | — |
| `imap_password` | usually = `smtp_password` | same app password on both legs |
| `daily_limit` | our policy, not II | 10–15 post-warmup, 2–5 during (handoff); passed to `save_smtp_account` at connect time |

**Two ways to produce that CSV:**

- **Path A — API (blocked today).** Once the auth header + credential-export
  endpoint are known, add an `inboxinsiders.py` reader that GETs the export and
  emits `fleet_credentials.csv` in the column order above. WP13's spec already
  anticipates a `--from inboxinsiders` source (loop-ledger, 2026-09-16 06:00).
  This is the automated dream, but it depends on §6.
- **Path B — CSV from Jay (works now, zero API).** This is Path 1 of
  `context/process/jay-mailbox-handoff.md`: Jay delivers one row per mailbox in
  these columns over a non-chat channel; `fleet connect --csv <path> --apply`
  bulk-connects them. **No Inbox Insiders API access is required for the
  migration to proceed.** Recommend defaulting to this and treating Path A as a
  later automation.

---

## 6. The gap, and what to ask Jay

**Gap:** we cannot authenticate the API from outside. The key looks valid, but
the auth header/endpoint that accepts it is documented only in gated surfaces,
and the middleware masks everything with a generic 401. We therefore can't
inventory the account or confirm the export shape read-only. A second gap to
expect: **M365/Google mailboxes may be OAuth-only** (no SMTP AUTH), which the
API export cannot make Smartlead-connectable — those follow Path 2 (manual
consent in the Smartlead UI), which WP13's `oauth-status` only *reports*, never
connects.

**Ask Jay for any one of these (in priority order):**

1. **The credentials CSV** (Path 1 of the handoff) — unblocks the whole
   migration with no API at all. Simplest, do this first. Confirm per mailbox:
   provider (M365 / Google / SMTP), whether **SMTP AUTH is enabled**, and
   whether the password is an **app password** (required if MFA is on).
2. **The install command for the "Inbox Insiders" Claude skill** (members
   portal → `leadgenjay.com/skills/inbox-insiders`). It "teaches Claude the
   whole API": auth header, base URL, status-polling and **credential-export**
   endpoints. That is the fastest path to the automated `--from inboxinsiders`
   reader. Jay is the author (Jay Feldman) and is an Insiders member, so he can
   share it.
3. **The three raw facts**, if he'd rather not share the skill: (a) the exact
   **auth header name** and prefix the API expects for an `ii_live_` key;
   (b) the **base URL / path** of the credential-export (and mailbox-list /
   status) endpoint; (c) a **sample redacted export** row so we can finalize the
   field mapping in §5.

---

## Appendix — probe method (reproducible, read-only)

- All calls GET, realistic `User-Agent` + `Accept`, 20s timeout, key redacted
  from every logged body. No POST/PUT/PATCH/DELETE; nothing ordered or changed.
- Key loaded with `set -a && . ./.env && set +a`; value never printed (only its
  length/prefix/charset were inspected to establish the `ii_live_`+64-hex shape).
- Front-end JS chunks were downloaded and grepped for `fetch`/endpoint strings
  and auth-header names to enumerate real route names without hitting them
  authenticated.
- Web recon via Exa/WebSearch across the vendor site, `inbox.leadgenjay.com`,
  the LGJ skills marketplace, GitHub, npm, Postman/Apidog — **no public OpenAPI,
  Postman, or mirrored SKILL.md for Inbox Insiders exists** (the many
  "mailbox API" hits are unrelated vendors: inkbox.ai, inboxkit, devinbox,
  openinbox, mailhooks, cheapinboxes — none are Jay's platform).
