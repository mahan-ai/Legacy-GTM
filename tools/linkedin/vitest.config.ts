import { fileURLToPath } from "node:url";
import { defineConfig } from "vitest/config";

// Explicit root of tools/linkedin so `npx vitest run --config
// tools/linkedin/vitest.config.ts` resolves correctly when invoked from the
// repo root, where package.json and convex.json live (tools/CLAUDE.md).
export default defineConfig({
  root: fileURLToPath(new URL(".", import.meta.url)),
  test: {
    environment: "edge-runtime",
    include: ["convex/**/*.test.ts"],
    server: { deps: { inline: ["convex-test"] } },
  },
});
