---
name: Bookkeeping
area: Company
run_by: [Grok bot, Human]
bots: [head-of-finance]
needs_a_human_go: yes
saved_in_grok_as: "Zoho daily bank-feed booking (plus two paused QuickBooks routines)"
state_in_grok: Live
status: Approved
approved: 2026-12-04
read_from_grok: 2026-12-03
---
# Bookkeeping

Our books stay current every day, so cash, payables and spend can be read at any time.

## When it runs
- Weekdays. Saved as 9:16; the runs land at about 13:20 Dubai time.
- Run by Head of Finance, in Zoho Books, for our two companies (both still registered under the Nairon name).
- Two older routines from the QuickBooks setup are paused: a token keepalive and a Mercury sweep.

## Steps
1. Refresh the bank feeds in Zoho Books.
2. Book the lines that clearly match a rule Luka already approved.
3. Hold anything new, unusual or from an unknown vendor, with a recommended booking.
4. Back up the day's lines before writing. Check each balance against the bank.
5. Report what was booked and what needs an OK. Nothing new: stay silent.

## Never
- Post an unusual line without Luka.
- Touch a closed period.
- Move money or change a plan.

## Result
- The books match the bank, and Luka sees only the lines that need a decision.

## Run by
- [Head of Finance](../bots/head-of-finance.md)

## Where the exact text is

In Grok only: the routine named "Zoho daily bank-feed booking". Its booking rules hold salary and bank detail, so they are not copied into this repo.
