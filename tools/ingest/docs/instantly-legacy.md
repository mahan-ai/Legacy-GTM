# Instantly-era gotchas (the `InstantlyProvider` adapter)

What it covers: how the Instantly API and our Instantly-only CLIs behave. Instantly gets no writes; this is for historical reads and a rollback to `SENDING_PROVIDER=instantly`.
Moved verbatim from `tools/ingest/CLAUDE.md` on 2026-10-10; the rules an agent needs every turn stay in that file.
"Above" and "below" in the moved text refer to sections of the old single file; the `## Docs` table at the end of `tools/ingest/CLAUDE.md` says where each one lives now.

### Instantly-era gotchas, history for the `InstantlyProvider` adapter

**Added 2026-09-16.** Everything from here to "The eight sales campaigns are
ONE step, not three" below is about the Instantly API specifically, from
before the Smartlead cutover. Instantly is no longer the sending provider
and gets no writes ever again (see the State block at the top of this
file). These bullets stay because `InstantlyProvider`, `instantly_setup.py`
and `instantly_leads_cleanup.py` still exist in the codebase, and old
enrollment rows still resolve through them. Read this block as "how that
adapter behaves," not as "how mail goes out today."

- **Instantly's step `delay` means "days to wait AFTER this step", not
  "before it"** (the MCP schema says "before" — it's wrong). Setting
  [0, 3, 5] on a 3-step sequence sends steps 1+2 twenty minutes apart and the
  breakup on day 3. Correct for invite → 3d → context → 5d → breakup is
  [3, 5, 0]. This burned both podcast batches on 2026-09-07.
- **Instantly's BCC field is `bcc_list` (array), not `bcc`.** The campaign
  object also carries a legacy `bcc` key that is always null; PATCHing it
  either 500s or silently no-ops. Without `bcc_list: ["crm@naironai.com"]` a
  campaign's sends never reach Attio's email sync — enrollment counters still
  move (webhooks), so the gap is invisible until someone opens the Emails tab.
- **Both of the above are enforced by `preflight.py`**: a campaign failing
  either receives nobody, and its segments stay queued until it is fixed.
- **A campaign cloned by `campaign_reconcile.py` is born in Draft (status 0)
  and Draft campaigns never send** — Instantly accepts the leads and holds
  them. **Push, then activate; a Draft is flagged, never failed; activation
  is a go-step action never done by dispatch (2026-09-15).** Pre-flight used
  to refuse a Draft outright (`status is Draft (0); must be Active (1) or
  Paused (2)`) and that was called correct and not to be relaxed — but it
  made every Draft clone permanently unsendable: Instantly itself refuses to
  activate a campaign with no leads assigned ("The campaign must have leads
  and email accounts assigned"), so failing the Draft before it ever
  received a lead meant dispatch would route around it forever, waiting on
  an activation that itself waits on the push this check was blocking. The
  only possible order is push leads into the Draft, then activate it.
  `judge_campaign` now treats status 0 as a flag,
  `preflight:draft_needs_activation`, never a failure — every other
  non-sendable status (Completed included) still fails exactly as before.
  `Dispatcher.execute`'s report carries `needs_activation`: every Draft
  campaign that received (or, dry run, would receive) at least one lead
  this run, as `{campaign_id, name, pushed}` — the exact punch list for
  which campaigns to activate next. Activation itself is still never done
  here (`Instantly.update_campaign` refuses a `status` key outright) — one
  activate per campaign in Instantly is a human/agent go-step action. **Any
  campaign PATCH, a rename included, pauses an active campaign** — the
  client does the re-activation itself and counts it now (see below), so
  this is no longer a manual step; re-check with
  `python3 -m tools.ingest.preflight CAMPAIGN_ID` after any edit anyway,
  since re-activation only repairs the pause, not whatever the edit itself
  changed.

- **The client now repairs Instantly's own pause-on-any-PATCH behaviour
  itself (2026-09-16, `context/research/outreach-platforms-2026-09-16.md`'s
  first step)** — no more manual re-activation. `Instantly.update_campaign`
  and the new `Instantly.rename_campaign` (the one sanctioned name write;
  `campaign_reconcile.py` no longer calls `_request` directly for a rename)
  both go through a shared `_patch_and_recover`: read the campaign's status
  BEFORE the PATCH, PATCH, read it back, and if it was Active (1) before
  and is not Active after, `POST /campaigns/{id}/activate` and read back
  once more. A campaign that was NOT Active before the PATCH is never
  activated — this is recovery from a side effect, never a way to turn on
  a Draft or Paused campaign. A successful recovery adds `reactivated:
  True` to the returned dict, logs a warning through `Instantly.logger`
  (falls back to `print` on stderr), and increments `self.reactivations`
  so a run report can carry the number across the client's lifetime — the
  counter the research doc asked for, to answer "is this actually costing
  us anything" with data instead of a feeling. Dry-run clients never PATCH,
  so they never reach this path at all. Regression lock:
  `test_instantly_client` in `test_ingest.py` (Active/Draft/Paused PATCHed,
  plus `rename_campaign`).
- **The campaign update route is `PATCH /api/v2/campaigns/{id}`.** POST and
  PUT both 404. Changing a step delay means sending the WHOLE `sequences`
  object back, so deep-copy it and mutate only the delay int — anything you
  drop from a variant is copy you have silently deleted.
- **There is NO bulk lead-delete route.** `/leads/bulk-delete`,
  `/leads/bulk/delete`, `/leads/delete` and `/leads/list/delete` all 404.
  Deletion is `DELETE /api/v2/leads/{id}`, one request per lead, and it must
  be sent with NO Content-Type header — with `application/json` and an empty
  body the API returns `FST_ERR_CTP_EMPTY_JSON_BODY`.
- **`instantly_leads_cleanup.py --delete` reads its filenames from
  `context/research/data/instantly-exports/_manifest.json`, written by
  `--apply`, never from a freshly recomputed `slugify(name)`.** Export
  disambiguates a colliding slug (`solar-list.csv` /
  `solar-list-bbbbbbbb.csv`); recomputing it later at delete time has no way
  to reproduce that disambiguation and will read the wrong campaign's file
  the moment two names collide. **Consequence:** CSVs exported before this
  manifest existed have no manifest entry — `--delete` refuses them with
  `delete:not_exported` until a fresh `--apply` (over the same targets)
  backfills it. A campaign refused for any reason (PM keep-list, not
  exported, or a live/analytics count mismatch) still gets a row in the
  `delete_campaigns` ledger stage and a `"delete": {"status": "refused",
  "reason": ...}` entry in the run report — never a silent skip that leaves
  a "balanced: true" report while leads are still sitting on the cap.
- **`instantly_setup.py`'s run report filename is `<today>-<label>.json`**
  (`--label`, default `instantly-setup`), not a fixed date string — a
  hardcoded date meant every future run overwrote the same file regardless
  of when it actually ran, which is how one real `--apply`'s report got
  silently replaced by a no-op run ten minutes later on 2026-09-14. Give a
  same-day re-run its own `--label` rather than relying on the overwrite
  warning alone.
- **`instantly_setup.py`'s post-PATCH readback verifies the WHOLE patch**,
  not just `sequences` — Instantly can 2xx a PATCH and silently never apply
  a field (the campaign object's legacy `bcc` key is the standing example).
  A field that didn't move stops the campaign with `setup:patch_not_applied`
  and lists the offending field(s) in the report's `unverified_fields`.
- **Instantly account `status`: no account in this workspace has status 1.**
  Healthy SMTP boxes read status 3; 2 is paused; every negative value is an
  error. On 2026-09-14, 166 of 225 mailboxes sat at -1 with a permanent OAuth
  failure ("the user account has been deleted from the directory",
  `autofix_failed` true), leaving 57 usable SMTP boxes at `daily_limit` 20.
  Never compute a sending pool by assuming `status == 1`.
- **The live Instantly campaign names do not match the Campaigns tab names**:
  the tab says `sales/Ops/L3/Head/...` where Instantly says
  `Ops/l3/ops-leader/11-250/owner-reporting`. Match campaigns by id, and use
  the prefixes `Ops/`, `Leasing/`, `Maintenance/`, `PM/` (with the slash —
  "PM list all in one" is a Close-era list, not a PM lane campaign) only as a
  cross-check.
- **The eight sales campaigns are ONE step, not three.**
  `preflight.delays_ok` requires the last delay to be 0, so a single-step
  campaign's correct delay is `[0]`; `[3, 5, 0]` applies only to a three-step
  sequence.

*(End of the Instantly-era block. What follows is general Attio/pipeline
gotchas, not specific to either sending provider.)*
