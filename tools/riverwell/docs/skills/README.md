# Skills written for the bots

A skill is a saved playbook a bot loads when a task needs it. Eight were written for us. They live on the bots' shared computer, in `/home/box/agent-data/workflows/`, one folder each. This folder is the copy a person or Claude Code can read and diff.

Read from Grok on 2026-12-03, the last three on 2026-12-06. "Loaded by" is what each bot said it loads.

| Skill | What it is for | Loaded by | Copy |
|---|---|---|---|
| northwell-networker | The buyer networking loop, one contact at a time. | Head of Buyer Relations and the seven networkers | [../sops/buyer-networking.md](../sops/buyer-networking.md) |
| i-have-adhd | The shape of every message to Luka. | Every bot except X bot | [i-have-adhd.md](i-have-adhd.md) |
| Google Sheets as crm@ | Reading and writing Google Sheets cells. | Every bot except Head of Legal and X bot | [google-sheets-as-crm.md](google-sheets-as-crm.md) |
| Startup growth OS | The growth compass for decisions and weekly plans. | Chief of Staff and the four heads | [startup-growth-os.md](startup-growth-os.md) |
| Outreach crew ops | Running an outreach crew split by angle. | Head of Sellers, Head of Buyer Relations | [outreach-crew-ops.md](outreach-crew-ops.md) |
| google-tasks-gtasks-helper | Luka's personal to-dos in Google Tasks. | Chief of Staff, Head of Buyer Relations | Read 6 Dec. Not copied |
| WhatsApp access | Reading WhatsApp on Luka's linked device. A send needs his yes on the exact text. | Head of Buyer Relations, Head of Finance | Read 6 Dec. Not copied |
| Mercury bank feed sweep | A step from the old QuickBooks setup. | Head of Finance | Read 6 Dec. Not copied |

## Still open

1. Three skills are read but not copied. None is about Riverwell, and they hold a phone number, bank detail and a personal account.
2. `northwell-networker` still carries the old name and the old booking link.
3. "Startup growth OS" and "Outreach crew ops" do not mention Riverwell anywhere in their text.
4. The Google Tasks skill gives two different ways to sign in again. Chief of Staff flagged it.

## Rules for this folder

1. One file per skill, word for word. Secrets never go in: a path to a token file is a name, the token itself is not copied.
2. When a skill changes on the bots' computer, paste the new text here in the same sitting and update `read_from_grok`.
3. The bots also have 81 built-in skills and 75 plugin skills. Those belong to the vendor and are not copied.
