---
name: Riverwell inbox triage
area: Company
run_by: [Grok bot]
bots: [chief-of-staff]
needs_a_human_go: no
saved_in_grok_as: "Riverwell inbox triage"
state_in_grok: Live
status: Approved
approved: 2026-12-04
read_from_grok: 2026-12-03
---
# Riverwell inbox triage

One bot sorts every email, so nothing is missed and no reply gets two answers.

## When it runs
- Every new email in the Riverwell inbox.
- Run by Chief of Staff. About 20 runs on 3 Dec 2026.

## Steps
1. Read the new email.
2. Junk (newsletter, notice, receipt, auto-reply, cold pitch): archive it. Never delete.
3. Seller reply: tell Head of Sellers.
4. Buyer or stakeholder reply: tell Head of Buyer Relations.
5. Admin that needs Luka (a profile reminder, a verification): keep it in the inbox and tell Luka, with a suggested next step.
6. Any other human (investor, lawyer, a thread already running): keep it in the inbox and say nothing.
7. A junk sender that keeps coming back: ask Luka whether to unsubscribe.

## Never
- Send, reply, draft or unsubscribe.
- Give one email two outcomes.

## Result
- A routed message carries: message id, thread id, sender, company, campaign, one-line gist.
- Unsure whether seller or buyer: best guess, marked "uncertain".

## Run by
- [Chief of Staff](../bots/chief-of-staff.md)

## The instruction as saved in Grok (2026-12-03)

Copied word for word, except that seller names are removed (this repo keeps them out of git).

````text
A new email just reached Luka's Riverwell Data Gmail inbox (luka@riverwelldata.com, the Riverwell Gmail connector). You are the ONLY triage point for this inbox; the seller and buyer bots no longer watch it, so every email must get exactly one outcome below.

1. JUNK: not a genuine email from a real human (newsletters, promos, product/account/security/login notices, receipts, auto-replies, OOO, warmup, templated cold sales pitches). Archive it (remove INBOX label only, never trash). If that sender has sent junk here before, isn't already unsubscribed, and isn't Ahrefs or a Newsletters-label industry newsletter, call WakeParent asking to confirm unsubscribing with Luka (sender name, address, count). Otherwise stay silent.
2. SELLER: a reply from a company owner/exec responding to Riverwell seller outreach (Smartlead campaigns named riverwell/sellers..., the thread is Luka's seller pitch about selling company data, or the sender is in the Sell-side sheet). Call WakeParent with: "ROUTE seller", messageId, threadId, sender name/email/company, campaign if known, one-line gist.
3. BUYER/STAKEHOLDER: a reply from a data buyer, AI lab, data broker, regulator or ecosystem stakeholder (Riverwell buyer campaigns, Buy-side sheet, or the thread is about buying data). Call WakeParent with: "ROUTE buyer", same fields.
4. ADMIN-ACTION: a real follow-up that needs Luka to act but isn't a deal conversation (e.g. PitchBook/Crunchbase profile update reminders, verifications, listings, legal/finance admin). Keep in inbox and call WakeParent with "ROUTE luka", sender, subject, what they want, and a suggested next step.
5. OTHER HUMAN: Luka's own threads, forwards, investors, lawyers, partners, existing conversations already in progress with Luka. Keep in inbox, stay silent.
When torn between seller and buyer, pick the best guess and say "uncertain" in the WakeParent. Never send, reply, draft or unsubscribe yourself.
````
