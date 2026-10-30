# Copy Book

Luka's ask before the phase-2 sales go-live (2026-10-30, `context/process/decisions.md`, last entry):
"i need to see copy of all ... i want to see all the prompt that is coming from the sheet for each hook and each magnet. i want to see exactly what the agent is getting for context".

The Copy Book is one static page that shows this for his launch set:

- Hooks H90 Direct, H92 Hiring leasing agents and H1 Slow listing.
- Magnets 92, 93, 10, 11 and 19.
- 10 pairs, each at L4 and L3, so 20 email sequences.

Everything on the page comes from the real code, run offline for a fake sample firm (Oakridge, with Jordan Reyes as L4 and Sam Patel as L3).

## What the page shows

- **Summary.** The launch matrix, with each cell marked "ticked in sheet" or "tick it in the sheet".
  - Below it, a "missing before go-live" list for each row.
  - That list comes from the export's own validator, run as if the launch rows were Live and the pairs ticked.
- **Hooks.** For each hook:
  - every sheet field, verbatim;
  - the hook's own lines from the real email 1 writer prompt;
  - the hook line the reply agent gets.
- **Magnets.** For each magnet:
  - every sheet field, verbatim (Who it's for and Their effort included);
  - the magnet's own lines from the writer prompt;
  - the reply agent's magnet section;
  - what happens on a yes. That is either the link rule (a URL in the Reply context) or the Magnet needed path (the day-3 delivery draft with `[MAGNET LINK]`, plus its exact prompt).
- **All emails.** For each pair and level:
  - Email 1 as the sheet assembles it before the writer edits it.
  - Emails 2 and 3 filled by `sales_send.build_send_vars`.
  - Mail cards for Day 0, Day 3 and Day 8.
  - The full writer prompt, as `email1 prepare` writes it.
  - The reply agent's magnet section.
- **What the agents also read.**
  - `human-copy/SKILL.md` and the outreach-copy contract. The writer is told to read both in full.
  - The reply agent's whole prompt, shown once for one sample reply.

**Preview fills.** Some launch rows are still blank in the sheet. Where Luka has already ruled on a value, the page fills it in and marks the line PREVIEW in blue:

- H1's Signal becomes `listing`.
- L4 is added to magnet 10's Levels.
- A blank subject shows as `[no subject in the sheet yet]`.

The red validator lines still list every gap.

## Run it (repo root)

```sh
D=loops/sales-hook-magnet/review/copy-book
python3 $D/fetch.py /tmp/copy-book-snap          # READ-ONLY: 4 tabs via ~/bin/gsheets get
set -a && . ./.env && set +a                     # not needed by build; harmless
PYTHONPATH=. python3 $D/build.py /tmp/copy-book-snap --out /tmp/copy-book.html
python3 $D/test_copy_book.py                     # offline, from fixtures/snapshot-2026-10-30
```

`build.py` prints `hooks 3 · magnets 5 · email cards 20 · writer prompts 20 · reply sections 20 · stops 0 · blocking errors N`.
`stops` counts sample people the real prepare refused; the reason is on the card.

## Publish (the coordinator does this, never the worker)

```sh
superset pages publish /tmp/copy-book.html --title 'Copy Book' \
  --description 'Phase-2 sales launch: every hook, magnet, email and agent prompt' \
  --label 'snapshot <fetched_at>'
```

To publish a new version of the same page, add `--page <id>`.

## Rules

- `fetch.py` only runs `gsheets get`. Nothing writes the sheet, S3, Attio, Smartlead or Slack.
- `build.py` never exports, never calls a model, and writes only into a temp dir (deleted afterwards) and `--out`.
- The page has no scripts and makes no network calls. The only external resource is a Google Fonts stylesheet.
- The prompts come from the real builders: `email1.prepare`, `magnet_context.block`, and `reply_agent.magnet_link_rule`, `magnet_delivery_brief` and `build_messages`.
  - Never hand-write a prompt here. The test runs `email1.prepare` and `magnet_context.block` + `MAGNET_EXTRA` + `magnet_link_rule` itself and checks each prompt on the page is EQUAL to that output, character for character. A hand-written or trimmed prompt fails it.
- Each writer prompt carries a config version of its own: the preview config with only that one pair ticked, so the real pair picker picks exactly that pair. The page header and the reply-agent text use the preview config with every launch pair ticked. The page says so.
- Text that mentions `fetch(`, `eval(` or `new Function` (a doc, a prompt) is shown through an HTML entity. The page source never holds those literals, so the renderer's guard only fires on raw markup.
- Coupling: `build.py` reads rows with `outreach_copy`'s private helpers (`_find_header_row`, `_norm_header`, `_normalize_magnet_id`, `_version_canon`), so it parses the sheet exactly as the export does. A rename there breaks the build, and the offline test catches it.
- The run path in each writer prompt reads `tools/research/runs/...`, where a real run lives. The offline run sits in a temp dir.
- `copy-book.html` (the default `--out`) is gitignored.
