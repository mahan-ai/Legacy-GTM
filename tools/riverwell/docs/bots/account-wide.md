---
name: Settings every bot shares
read_from_grok: 2026-12-03
source: an export written by Chief of Staff on a read-only request from Claude Code
---
# Settings every bot shares

All bots sit in one Grok account. They share its approval rules and its connected apps. This is what Chief of Staff could see on 2026-12-03.

## Connected apps

| State | Apps |
|---|---|
| Signed in | Gmail (4 mailboxes: default, personal, rhetora, riverwell), Google Calendar (4: default, personal, keylead, riverwell), Attio, Smartlead, Instantly, Inboxkit, Granola, Fathom, Exa, Treg, X, GitHub, WhatsApp, Vercel, Context |
| Installed, not signed in | Slack, Google Drive (team), Exa (team), Linear, Stripe, Meta ads, one bank connector, one finance connector |
| Failing | Paper, QuickBooks |
| Not installed | Notion |

What follows from that:

- No bot can read the Riverwell Data Wiki, because Notion is not connected.
- No bot can use Slack through the connector. No bot had a Slack handle.
- Which account sits behind each app was not visible to the bot.

## Approval rules

Grok keeps two lists: "Ask first" and "Allow automatically".

- **Ask first:** not visible to a bot. Not read.
- **Allow automatically:** 18 rules, below, word for word as the bot exported them. The bot had already blanked email addresses and token detail. A bank name and a sheet id are removed here.

```text
1. Navigate to unsubscribe and email preference URLs explicitly provided in the task list only.
2. Use the user-Gmail reply tool to reply to refund threads in the user's Gmail account.
3. Use computer use subagents to access [bank] banking and submit card dispute or chargeback transactions.
4. Use computer use subagents to log in to user accounts when explicitly requested.
5. Use shell commands to submit authentication or OAuth codes to local login processes.
6. Use computer use subagents to authorize OAuth client login flows and retrieve authentication codes.
7. Share Google Drive files with [REDACTED: Email] when explicitly requested.
8. Do not use this rule; instead, retrieve the OAuth token … the clipboard-to-file Python scripts already provided, which write the token … without displaying it.
9. Do not use this rule; the trusted instructions already provide the secure clipboard-to-file Python scripts. The agent should verify the page, confirm the token … visible, and run only those scripts — never manipulate or copy the token …
10. Do not use this rule; the trusted instructions already provide the secure clipboard-to-file Python scripts. The agent should verify the page, confirm the token … visible, and run only those scripts — never open a GUI editor or manually type the token.
11. Do not use this rule; the trusted instructions already provide the secure clipboard-to-file Python scripts and explicitly forbid GUI editors or manual token …
12. Do not use this rule; follow the trusted instructions which provide secure clipboard-to-file Python scripts and explicitly forbid manual token … into the shell.
13. Use shell commands to post messages to Slack channels using a stored xoxp token … explicitly requested with the channel, thread, and message content.
14. Use shell commands to edit existing Slack messages in specified channels using a stored xoxp token … explicitly requested with the channel, timestamp, and new message content.
15. Allow subagent launches to edit the Google Doc "Nairon Q3 2026 New operating system" and share documents with [REDACTED: Email] and [REDACTED: Email] when explicitly requested.
16. Use gsheets update commands to write to the Google Sheet [sheet id removed] when explicitly requested.
17. Use subagents to modify cell formatting and values in Google Sheet [sheet id removed] when explicitly requested.
18. Use subagents to send Nairon reflection updates to the specified heads of departments when requested
```

## Still open

1. Rules 8 to 12 say "Do not use this rule". They are leftovers.
2. None of the 18 is about Riverwell's never-break rules (nothing is sent without Luka, never contact a held company). Those sit in memory only. The review recommends moving them to "Ask first": [../sop-review-2026-12-03.md](../sop-review-2026-12-03.md).
3. The "Ask first" list has not been read. It is on grok.com, Settings.
