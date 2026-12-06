# Company files: the shared drive "Riverwell"

Every company file has one home: the Google shared drive **Riverwell**. Attio and Notion link to it and never hold a copy. Set up on 2026-12-06 (ruling in `context/process/decisions.md`).

- **Open it:** https://drive.google.com/drive/folders/0AG4D9YfuePCXUk9PVA (Google Drive, Shared drives, Riverwell).
- **Reach it from Claude Code:** the `drive-luka-riverwell` MCP in `.mcp.json`. It can read, create, move and rename. It cannot share a file or add members.
- **The Grok bots cannot reach it yet.** Google Drive is installed in Grok but not signed in (read 2026-12-03).

| Folder | Holds |
|---|---|
| `1 Company` | Thesis and objectives, policies |
| `2 Sellers` | One folder per seller, each with `Agreements` and `Listing` |
| `3 Buyers` | One folder per buyer, made when its first document arrives |
| `4 Templates` | `Agreements` (NDA, seller agreement, letterhead) and `Sales` (one-pager, decks, worksheet, proposal) |
| `5 Brand` | Logo, business cards, LinkedIn and X media |
| `6 Research` | Finished research reports |
| `9 Archive` | Old versions and anything retired |

## Rules

1. A file lives once. Link to it, never copy it.
2. Name files `Company - Document - State`, for example `Acme - Mutual NDA - signed 2026-12-10.pdf`. States: draft, sent, signed.
3. A buyer's or seller's own agreement gets "(theirs)" in the name and goes in their folder.
4. Finished documents only. Raw data, screenshots, scripts and build sources stay out.
5. Seller data never goes in the Drive. Riverwell holds documents about a deal, never the data itself.
6. Nothing is shared outside the company without Luka's go. Adding members to the drive is his step.
7. Seller names stay out of this repo. Do not paste a Drive file or folder name that carries one into git.

## Not in the Drive

The two live validation sheets (Buy-side, Sell-side) stay where they are; their ids are in `../CLAUDE.md`. The Drive's `9 Archive` holds two old copies of them from 2026-11-21.
