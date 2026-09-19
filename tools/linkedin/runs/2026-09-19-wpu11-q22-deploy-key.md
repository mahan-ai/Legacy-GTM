# WPU11 · Q22 — can a Convex deploy key be scoped down?

**Date:** 2026-09-19. **Deployment:** `fine-ladybug-452` (dev). **Command run:**
`npx convex deployment token create wpu11-q22-probe --deployment fine-ladybug-452`,
then immediately `npx convex deployment token delete wpu11-q22-probe --deployment fine-ladybug-452`.

This step does not depend on the pre-flight blocker recorded in
`2026-09-19-wpu11-deploy.json` (three of the six PRD 3.7 variables absent) — a
deployment token is a deployment-level auth artifact, unrelated to whether the
app's own code or env vars have been pushed. It ran for real.

## What the CLI actually offers

`npx convex deployment token create --help` output (scopes and flags only,
verbatim):

```
Usage: convex deployment token create [options] <name>

Creates a deploy key that, when set as `CONVEX_DEPLOY_KEY`, scopes all commands
to the target deployment.

Options:
  --save-env [path]          Save the new key as CONVEX_DEPLOY_KEY in an env
                             file instead of printing it. Defaults to
                             .env.local.
  --prod                     Create a deploy key for this project's default
                             production deployment.
  --deployment <deployment>  Create a deploy key for a specific deployment.
                             Accepts a deployment name, a deployment
                             reference, `dev`, `prod`, `local`, or a
                             cross-project reference.
```

`npx convex deployment token` also offers `delete <nameOrToken>` — a token can
be revoked. There is no `list` subcommand and no third scope-shaping verb.

**The only axis of scoping the CLI exposes is which deployment the key
targets** (a name, or `dev`/`prod`/`local`). There is no flag, subcommand, or
documented option for narrowing a key to specific functions, to read-only
access, or to "run internal functions only, no data read or write" — the
exact shape PRD §11.2 Q22 asks about. `docs.convex.dev/cli/deploy-key-types`
(read in full, per the unit instruction) confirms the same three key
*shapes* — `prod:`, `preview:`, `project:<team>:<project>|` — differ only in
which deployment/project they resolve to, never in what the holder can do
once resolved: every deploy key is a full-access admin credential for its
target deployment (read every table, push code, set env vars).

## What was actually minted (shape only — the value itself was never printed
to any file, log, or report; the minted token is redacted here too)

- **Prefix observed:** `dev:fine-ladybug-452|` followed by a base64-looking
  payload (~44 characters). This IS a dev-deployment-scoped key, not a
  project-wide or production key — confirmed by the `dev:` prefix and by
  `--deployment fine-ladybug-452` being the only scoping flag passed.
- **Full value:** never recorded anywhere outside the single terminal
  round-trip that minted it. The token was deleted (`convex deployment token
  delete wpu11-q22-probe --deployment fine-ladybug-452`) immediately after
  this file's contents were confirmed — CLI output: `✔ Deleted deploy key for
  fine-ladybug-452.` The CLI can revoke a key by name, and this one no
  longer exists.
- **Blast radius while it existed:** full read/write access to
  `fine-ladybug-452` only (not to the project's other deployments, not to
  production) — the "most restrictive" shape the CLI's own scoping axis
  offers.

## Verdict

**Q22 closes permanently, per PRD §11.2's own stated rule:** *"If it cannot be
scoped, nothing changes and this closes permanently."* It cannot be scoped —
the CLI has exactly one scoping dimension (which deployment) and none for
function allowlisting or read/write restriction. **Nothing changes: the
Python facade behind a shared secret (`ENGINE_FACADE_KEY`, §3.2) stays the
boundary.** A deploy key remains a full-access admin credential, which is
exactly why the facade exists rather than handing the Python side a
`convex` package client and a deploy key.

This is independent of the pre-flight blocker — it does not need
`ENGINE_FACADE_KEY`, `SLACK_WEBHOOK_URL` or `UNIPILE_WEBHOOK_SECRET` to be
set, and would have produced the identical answer either way.
