// Declares the six required environment variables so a deploy missing one
// fails rather than ships. All six are NON-optional.
//
// NEVER declare CONVEX_SITE_URL or CONVEX_CLOUD_URL: they are already on the
// typed env (`_generated/server`'s `env` import), and redeclaring them fails
// the deploy.
//
// This file only declares the env shape. No file in this unit imports `env`
// or reads `process.env`.

import { defineApp } from "convex/server";
import { v } from "convex/values";

const app = defineApp({
  env: {
    UNIPILE_API_KEY: v.string(),
    UNIPILE_DSN: v.string(),
    UNIPILE_WEBHOOK_SECRET: v.string(),
    ENGINE_FACADE_KEY: v.string(),
    SLACK_WEBHOOK_URL: v.string(),
    ATTIO_API_KEY: v.string(),
  },
});

export default app;
