# Magnet Email Desk

Luka's rule (2026-10-28, `decisions.md`): every email that goes to a real prospect is reviewed here first.
For each sales lead the desk shows the full sequence: emails 1, 2 and 3 with the real name and firm filled in, the subject, the campaign, the sender pool and the Day 0 / 3 / 8 schedule, exactly as Smartlead will hold them.
A fingerprint gate then proves that what gets approved is what he reviewed.

Everything here is read-only. It reads Attio and Smartlead with GETs only, and nothing has an `--apply`.
Run from the repo root with `.env` sourced:

```sh
set -a && . ./.env && set +a
D=loops/sales-hook-magnet/review/desk
```

## 1. Build the desk for batch B (after `review render --apply`)

```sh
PYTHONPATH=. python3 $D/extract.py <B>     # -> $D/data.json + $D/snapshots/<B>-<set hash>.json
python3 $D/build.py                        # -> $D/magnet-email-desk.html
```

- The page header reads `Batch <B> · <n> leads · built <UTC> · fingerprint set <12 hex>`. That hash is the version Luka reviews.
- You can list several batches. `--dev` adds the dev e2e threads (what Smartlead actually sent to our own inbox).
- Rebuild and republish after any Attio edit or `set-magnet`. The hash will change.
- `data.json`, `snapshots/` and the page hold real names and addresses, so they are gitignored. Copy the reviewed snapshot into `loops/sales-hook-magnet/evidence/` (as DS7 did).
- `extract.py` exits `2` (and prints `REFUSED: ...`) if a batch's fingerprint set is unchanged but a campaign's own step copy moved under that same hash (the set hash doesn't cover `copy_hash`) — it never overwrites the existing `snapshots/<B>-<hash>.json`. Recovery: the campaign copy change is real, so there's nothing stale to recover — rebuild is already correct, the snapshot on disk is just the *previous* copy's text. Diff the two step copies, have Luka re-review the new one, then delete the stale snapshot file (or `rm snapshots/<B>-<hash>.json`) and rerun `extract.py` so it writes fresh.
- `fixtures/published-v4.html` is the one exception: it is committed. It holds the same real names and addresses as the committed `evidence/DS7/desk-snapshot-sm-s2-b1-5d05be33abfa.json` it was built from (set `5d05be33abfa`) — nothing is exposed by it that isn't already in that evidence file — and it is pinned forever as the test's golden page for that one reviewed set, never regenerated.

## 2. Compare right before `approve_drafts --apply`

```sh
PYTHONPATH=. python3 $D/send_records.py <B> --compare $D/snapshots/<B>-<hash from the page header>.json
```

- The output is `fingerprints: <n> same · <k> changed · <a> added · <r> removed`, followed by the leads that moved.
- Exit codes:
  - `0`: the set is the one Luka reviewed. Approve.
  - `1`: something moved — a lead's text, campaign or address, a lead added or removed,
    a campaign's own step copy, or the snapshot file itself was hand-edited (its stored
    set hash no longer matches its records). Rebuild, have Luka re-review, then compare again.
  - `2`: the compare could not run at all — no review report, the file is not for this
    batch, a campaign went missing from the provider (deleted, wrong id, or a missing
    ATTIO_API_KEY/SMARTLEAD_API_KEY), or another Attio/Smartlead client error (a
    timeout, a 500). One line on stderr, never a traceback, never exit 1.
- Use the hash-named snapshot that matches the page Luka saw. `data.json` is overwritten on every build.
- If `extract.py` itself exited `2` for this batch (a campaign copy change, see §1), there is no
  usable snapshot to compare against yet — re-review first, then re-run `extract.py`.

## 3. Publish (the coordinator does this)

```sh
superset pages publish $D/magnet-email-desk.html ... --page 2d079a4d-fb1c-4d85-b8a0-9039ffef2032
```

Same page id every time, so Luka's link stays the same and every publish is a new version.

## The files

| File | What it does |
|---|---|
| `send_records.py` | One record per sales pick of batch B, read live; the fingerprint; `--compare`. `<B> [--out F] [--full]` prints or saves the records. |
| `extract.py` | `data.json` for the page (config + records per batch) and the hash-named snapshot. |
| `build.py` | Inlines `template.html` + `app.js` + `data.json` into one page. Refuses `<script src`, `fetch(`, `eval(`, `new Function` — per its own docstring, the page "loads no script from anywhere and fetches nothing". `[--data F] [--out F]`. |
| `template.html`, `app.js` | The page Luka reviewed on 2026-10-28 (published v4), taken from it verbatim: light theme, paragraph breaks kept, full sequence per lead. `template.html` loads one external resource, a Google Fonts stylesheet `<link>` — not a script and not a `fetch(`, so it isn't one of build.py's refusals, and nothing else leaves the page. |
| `test_desk.py` | The offline test (no network, no `.env`). |
| `fixtures/published-v4.html` | That reviewed page, the test's golden file (set `5d05be33abfa`). |

## Where the text comes from

- **The text:** `dispatch.lead_payload(person, company, send_vars=dispatch.send_vars_for(person, campaign), per_lead=True)['custom_variables']`. That is the exact body dispatch pushes, read from Attio at build time.
  - Subject and email 1 come from the person's `review_email`, which holds Luka's text if he edited it.
  - Emails 2 and 3 come from `send_vars`, which picks up a later `set-magnet`.
  - Never from the review report's own text, never from `send_vars.subject_1/email_1`.
- **Who is in the batch:** `sales_send.review_report(B)`, the newest applied review report. Only its magnet (sales) picks get records.
- **Steps, days, sender:** from the campaign in Smartlead. The magnet campaigns have 3 steps (`{{subject_1}}/{{email_1}}`, then `''/{{email_2}}`, then `''/{{email_3}}`) on Day 0 / 3 / 8. A blank follow-up subject goes out as `RE: <subject>` in the same thread, from the same mailbox. Smartlead picks the mailbox at send time, so the desk shows the pool, not one sender.
- **Fingerprint:** sha256 of `json.dumps([subject, email_1, email_2, email_3], ensure_ascii=False, sort_keys=True)`, the 4 pushed fields as plain text. The set hash covers record id, campaign id, address and fingerprint of every lead. `--compare` also flags a change to a campaign's own step copy.

## What the desk does not cover

- Other email lanes in the batch (podcast, advice) show email 1 only and are not in the fingerprint set.
- LinkedIn picks are not on the desk.

## Tests

```sh
python3 $D/test_desk.py
```

Offline, about 85 checks against the reviewed page: the stored fingerprints and set `5d05be33abfa` reproduce, and a change to any of the 4 fields moves the fingerprint. `build.py` rebuilds the page byte for byte. The page's own `app.js` runs in node and shows the header, 3 mail cards per lead and every email exactly with its paragraph breaks. `--compare` exits 0 on the same set; 1 on a 1-character text change (including the UNPARSED-fingerprint-only case), an address change, a campaign change, an added or removed lead, or a campaign's own copy_hash change — each pinned on its own so disabling that one check in `compare()` fails the test; and 2 on a file for another batch, a campaign missing from the provider (e.g. no SMARTLEAD_API_KEY), or an AttioError/SmartleadError. `write_snapshot()` is proven to stay a no-op across lifecycle-only rebuilds (status/hold/would_push/hook_status) and to refuse a genuine copy_hash change. Needs `node` on the PATH.

History: the builder first lived in a session scratchpad that was wiped on 2026-10-29. It was rebuilt here from `../desk-recovered/` (transcript replay + the published page).
