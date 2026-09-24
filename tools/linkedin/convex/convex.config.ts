// Declares the seven required environment variables so a deploy missing one
// fails rather than ships. All seven are NON-optional.
//
// WPU16 (decisions.md 2026-09-24): Slack goes through the Nairon Slack app,
// not an incoming webhook. SLACK_WEBHOOK_URL is replaced by SLACK_BOT_TOKEN
// (the app's bot token, a secret: never logged, never printed) and
// SLACK_ALERTS_CHANNEL (the alerts channel id). Operator order on a
// deployment: set the two new variables, deploy, then remove
// SLACK_WEBHOOK_URL (a declared variable cannot be removed while the live
// code still declares it).
//
// NEVER declare CONVEX_SITE_URL or CONVEX_CLOUD_URL: they are already on the
// typed env (`_generated/server`'s `env` import), and redeclaring them fails
// the deploy.
//
// This file only declares the env shape.

import { defineApp } from "convex/server";
import { v } from "convex/values";

const app = defineApp({
  env: {
    UNIPILE_API_KEY: v.string(),
    UNIPILE_DSN: v.string(),
    UNIPILE_WEBHOOK_SECRET: v.string(),
    ENGINE_FACADE_KEY: v.string(),
    SLACK_BOT_TOKEN: v.string(),
    SLACK_ALERTS_CHANNEL: v.string(),
    ATTIO_API_KEY: v.string(),
  },
});

export default app;
