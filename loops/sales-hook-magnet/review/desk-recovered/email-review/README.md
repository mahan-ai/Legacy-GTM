# Magnet Email Desk

Luka's rule (2026-10-28): every email that goes to a real prospect is reviewed here first.
For each sales lead, the desk shows the full sequence: emails 1, 2 and 3, with the real name and firm filled in, the subject and the campaign, exactly as Smartlead will hold them.

Everything here is read-only. It reads Attio and Smartlead with GETs only, and nothing has an `--apply`.
Run the scripts from gtm-hub-live with `.env` sourced:

```sh
cd /Users/lukaeric/.superset/projects/gtm-hub-live
set -a; source .env; set +a
D=/private/tmp/claude-501/-Users-lukaeric--superset-projects-gtm-hub/0d79e57f-e957-4a3d-af93-8693f4c48f6e/scratchpad/email-review
```

## 1. Build the desk for batch B (after `review render --apply`)

```sh
python3 $D/extract.py <B>        # -> $D/data.json + $D/snapshots/<B>-<set hash>.json
python3 $D/build.py              # -> $D/magnet-email-desk.html (publish this page)
```

- You can list several batches. Add `--dev` to include the dev e2e threads, which show what Smartlead actually sent to our own inbox.
- The page header says `Batch <B> · <n> leads · built <UTC> · fingerprint set <short hash>`. That hash is the version Luka reviews.
- Rebuild and republish after any Attio edit or `set-magnet`. The hash will change.

## 2. Compare before approving (right before `approve_drafts --apply`)

```sh
python3 $D/send_records.py <B> --compare $D/snapshots/<B>-<hash from the page header>.json
```

- The output is `fingerprints: <n> same · <k> changed · <a> added · <r> removed`, followed by the names that changed.
- Exit codes:
  - `0`: the set is the one Luka reviewed. Approve.
  - `1`: something moved. Rebuild, have Luka re-review, then compare again.
  - `2`: the compare could not run (no review report, or the file is not for this batch).
- `--compare $D/data.json` also works, but `data.json` is overwritten on every build. Use the hash-named snapshot that matches the page Luka saw.

`python3 $D/send_records.py <B> [--out FILE] [--full]` prints, or saves, one record per sales lead:
`record_id, name, firm, level, email, campaign_name, campaign_id, hook_id, magnet_id, subject, email_1..3, sender_pool, schedule, steps, fingerprint`, plus hold/problem flags.

## Where the text comes from

- **The text:** `dispatch.lead_payload(person, company, send_vars=dispatch.send_vars_for(person, campaign), per_lead=True)['custom_variables']`. This is the exact body dispatch pushes, read from Attio at build time.
  - Subject and email 1 come from the person's `review_email`, which holds Luka's text if he edited it.
  - Emails 2 and 3 come from `send_vars`, which picks up a later `set-magnet`.
  - The text never comes from the review report or from `send_vars.subject_1/email_1`.
- **Who is in the batch:** `sales_send.review_report(B)`, the newest applied review report. Only its magnet (sales) picks get records.
- **Steps, days, sender:** from the campaign in Smartlead.
  - The prod magnet campaigns have 3 steps, `{{subject_1}}/{{email_1}}`, then `''/{{email_2}}`, then `''/{{email_3}}`, with delays that put them on Day 0 / 3 / 8.
  - A follow-up with a blank subject goes out as `RE: <subject>` in the same thread, from the same mailbox. 31 of 31 dev sends matched this.
  - The sender is "Luka Eric", one of the campaign's 136 mailboxes. Smartlead picks the mailbox at send time, so there is no per-lead sender before dispatch.
- **Fingerprint:** sha256 of `[subject, email_1, email_2, email_3]` as pushed, in plain text. Smartlead's HTML copy is computed from that same text.
  - The set hash covers record id, campaign id, address and fingerprint for every lead.
  - `--compare` also flags any change to the campaign's own step copy.

## What the desk does not cover

- Other email lanes in the batch (podcast, advice) show email 1 only and are not part of the fingerprint.
- LinkedIn picks are not on the desk.

`_test_desk.py` is the offline proof. It makes in-memory edits to real reads (simulating a Luka edit, a `set-magnet` and a broken `review_email`) and checks that the desk shows the edited text and that `--compare` flags all three.
