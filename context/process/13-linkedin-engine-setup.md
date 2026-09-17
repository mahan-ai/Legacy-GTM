# 13 · LinkedIn engine: the accounts Luka sets up (2026-09-17)

Two external accounts and one LinkedIn seat. Keys go into `.env`, never into chat. Each step is
verifiable by the swarm afterwards.

## 1 · Convex deployment (the engine's runtime and store)

1. In the team's Convex account create a project `nairon-linkedin-engine` (production deployment; a dev deployment is created automatically when the swarm runs `npx convex dev` once).
2. Run in this repo, once, so the CLI is logged in as you: `! npx convex login` (interactive; the `!` prefix runs it in this session).
3. Generate a deploy key for the production deployment (Dashboard → Settings → Deploy keys) and add to `.env`: `CONVEX_DEPLOY_KEY=…`, `CONVEX_URL=https://<deployment>.convex.cloud`, `CONVEX_SITE_URL=https://<deployment>.convex.site` (webhook host).
4. Nothing else: the swarm creates schema, functions and environment variables through the CLI.

## 2 · Unipile workspace (LinkedIn primitives)

1. Sign up at unipile.com on the plan covering up to 10 accounts (EUR 49 a month at the time of the research); EU hosting.
2. Dashboard → Access tokens: create one; add to `.env`: `UNIPILE_API_KEY=…` and `UNIPILE_DSN=https://<subdomain>.unipile.com:<port>` (the DSN is per workspace).
3. Do not connect any LinkedIn account by hand yet; the engine connects the throwaway seat through Unipile's hosted auth link with the proxy country set to `ae`, so the session and IP story is recorded from the first login.

## 3 · The throwaway seat (Mahan)

- Paid LinkedIn plan confirmed (D1). Mahan owns it: he clicks through any checkpoint and reconnects when asked; Luka gets the Slack ping and decides halts.
- Before the first invite: connect, read LinkedIn's own active-sessions page and confirm the Unipile session shows a UAE location, run the read-only health checks (relations count, pending invitations), and only then let the governor schedule 5 invites a day (week 1).
- "Infinite login" (password plus 2FA secret stored for auto-reconnect) is allowed for this seat only (D4).

## 4 · Slack

- Create a channel for engine alerts, add an Incoming Webhook, put `SLACK_WEBHOOK_URL=…` into `.env`. The same URL serves the email loop's positive-reply DM.

## 5 · What the swarm does with these

`.env` keys are read by the deploy step and pushed into the Convex deployment's environment variables (never committed). The first live test list is PRD §10; the rollout gates are PRD §9.
