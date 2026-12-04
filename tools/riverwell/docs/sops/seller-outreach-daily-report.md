---
name: Seller outreach daily report
area: Sellers
run_by: [Grok bot]
bots: [head-of-sellers]
needs_a_human_go: no
saved_in_grok_as: "Riverwell seller campaigns daily email report"
state_in_grok: Live
status: Approved
approved: 2026-12-04
read_from_grok: 2026-12-03
---
# Seller outreach daily report

Luka, Mahan and Obaid see yesterday's seller outreach numbers without opening Smartlead.

## When it runs
- Every day at about 08:00 Dubai time.
- Run by Head of Sellers. Started 2 Dec 2026.
- It emails with no approval step. Luka asked for that on 2 Dec 2026.

## Steps
1. Read Smartlead, read only. Take every campaign whose name starts with riverwell/sellers.
2. For each: yesterday (the Dubai calendar day) and total to date. New contacts sequenced, emails sent, replies, bounces, campaign status, leads still waiting.
3. Add one total row.
4. Check the Sent folder for today's subject. If it is there, stop.
5. Email the report as plain text from the Riverwell mailbox to the three readers. Subject: "Riverwell seller outreach, date of yesterday".
6. Add at most 2 lines on anything unusual: a paused campaign, a jump in bounces, zero sends on a weekday.

## Never
- Change anything in Smartlead.
- Estimate a number. A missing number is reported as missing.
- Send twice.

## Result
- One email a day. If Smartlead or Gmail fails, nothing is sent and the bot reports what failed.

## Run by
- [Head of Sellers](../bots/head-of-sellers.md)

## The instruction as saved in Grok (2026-12-03)

Copied word for word, except that seller names are removed (this repo keeps them out of git).

````text
Send the daily Riverwell seller outreach report. Luka Eric asked for this report on 2 Dec 2026, and he asked that it be emailed every day without a draft step.

1. Read Smartlead with read-only tools only. Never change campaigns, leads, mailboxes, schedules or webhooks. Find every campaign whose name starts with "riverwell/sellers". Campaign 4439097 was the only active one as of 2 Dec 2026, but include any new ones.
2. For each of those campaigns, cover yesterday in Asia/Dubai time (the full calendar day before this run) and the campaign total to date: contacts newly sequenced (leads that got their first email), emails sent, replies, and bounces. Also give the campaign status, plus leads still waiting to start if available. Then add a total row across all seller campaigns. Use only numbers the Smartlead tools return. If a number isn't available, say so; never estimate.
3. Email the report from the riverwell Gmail account (luka@riverwelldata.com) to luka@riverwelldata.com, mahan@riverwelldata.com and obaid@naironai.com. Use the subject "Riverwell seller outreach, <date of yesterday>". Write a short plain-text body: one line per campaign, then the total, then at most 2 lines on anything unusual, such as a campaign paused, a spike in bounces, or zero sends on a weekday. Say Riverwell Data, never Northwell. Never mention Nairon, OpenHour or property management anywhere in the body or subject. No em dashes. Send it exactly once. Before sending, check the Sent folder for a report with today's subject and skip sending if one is already there.
4. If Smartlead or Gmail fails, send nothing and call WakeParent with what failed.

This report goes only to those three email addresses. Post nothing in the Grok Bot chat unless something failed.
````
