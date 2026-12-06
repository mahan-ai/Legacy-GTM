---
name: Google Sheets as crm@
saved_in_grok_as: /home/box/agent-data/workflows/google-sheets-as-crm/SKILL.md
loaded_by: every bot except Head of Legal and X bot
read_from_grok: 2026-12-03
---
# Google Sheets as crm@

A skill written for the bots. Copied word for word from the bots' shared computer, except that a Google Sheet id is removed. Change it there, then paste the new text here.

`````markdown
---
name: Google Sheets as crm@
description: >-
  use this when any agent needs to read or write Google Sheets cells as
  crm@naironai.com (in-place edits, not Drive copies)
---
# Google Sheets as crm@

All of this user's Grok Bot agents share one computer. Google Sheets **cell writes** go through `crm@naironai.com` OAuth, not the Drive MCP (Drive can create/copy/read files but cannot write cells).

## Auth

- Token file: `/home/box/.config/gcp/crm-bot-token.json` (chmod 600). That string is a live refresh token. **Never print, paste, or copy it into chat, Outreach, or a log.**
- Python: `/home/box/.local/sheets/bin/python3` with `gspread`.
- Helper: `/home/box/.local/bin/gsheets` (same file as `/home/box/.local/sheets/gsheets.py`).
- Identity: `crm@naironai.com` (display name CRM Nairon). Confirm with `gsheets whoami`.
- New spreadsheets must be shared with `crm@naironai.com` as Editor before writes will work.

## Commands

```
gsheets whoami
gsheets get <file_id> "<tab>" "<A1_range>"
gsheets update <file_id> "<tab>" "<A1_range>" '[["row1col1","row1col2"],["row2col1","row2col2"]]'
gsheets log-plan <podcast|mentorship|sales|partnerships> YYYY-MM-DD <count> [--replace]
gsheets log-send <podcast|mentorship|sales|partnerships> YYYY-MM-DD <count> [--replace]
```

`update` uses `USER_ENTERED` so formulas stay formulas.

## Outreach planner/tracker layout

File id `[sheet id removed]`. Month tabs (e.g. `Sep 2026`): row 1 = day numbers, row 2 = `P`/`E` labels, then approach rows Podcast / Mentorship / Sales / Partnerships, then formula Total. Each calendar day is two columns: Planned then Executed. `log-plan` writes **P**; `log-send` writes **E** (confirmed sends only). Do not rebuild the file; edit in place. Campaigns tab is separate (Instantly registry).

## Rules

- Edit cells **in place**. Never rebuild or replace a live sheet just to change values.
- Do not use the Google Drive MCP to write cells.
- Do not use Luka's personal `gsheets-token.json`. `crm@` only.
- If refresh fails (`invalid_grant`), the OAuth app may be in Testing (7-day token death) or consent was revoked. Tell the user; do not dump the token.
- Share any new sheet with `crm@naironai.com` as Editor.
`````
