# Riverwell Seller Outreach v1: PRD (approved by Luka, 2026-11-13)

**Why:** Mahan has 4,336 qualified sellers in 5 projects and a brief. The current seller system sends ~33 a day, approved one by one. We need 300 a day (rising to 800), Mahan's say over the copy, and a ping the moment a human replies.

**Done:** 300 sellers (60 per project) in Smartlead with checked emails and Mahan's go, sending in recipient hours; a human reply pings #alerts within a minute, an out-of-office does not; every sending domain redirects to riverwelldata.com; a seed email lands with the Riverwell signature.

## How it works
1. Batch builder (code) reads Mahan's 5 project tabs, picks 60 per project; skips no-email, "check before sending", anyone already contacted or in a Nairon campaign, and a second executive at a company (next one a week later, only if nobody there replied).
2. Template fill (code): one template per project (Mahan's, or a fallback drafted from his brief by 21:00 for his edit), filled per row with company size, years in business, what they do, and the project's comparable value range for their size band. Never a figure for their company. Riverwell signature from riverwell-website's brand kit.
3. Checker agents read every email against the rules; failures held.
4. Mahan's sample: the Head of Seller Relations posts 10 random emails in its Grok chat; Mahan says go.
5. Send: riverwell/sellers, opener + follow-up 3 days later, every day in recipient hours (Middle East studios via riverwell/sellers-me on Dubai time).
6. Replies: a human reply posts a card to #alerts; auto-replies logged only. Luka/Mahan answer and book by hand.

## Decisions (grill, 2026-11-13)
Nairon's 6 campaigns paused; ~40 warmed Nairon mailboxes at 20/day; emails leave tonight, recipient hours every day; sender Luka with the Riverwell signature; email only; no opt-out line; California included; 300 new/day until Luka changes it; 2 emails, follow-up day 3; stagger, next executive a week later; code fills Mahan's template, agents check; sample in the Grok chat; Sell-side Contacts is the working sheet; human-reply pings only; all sending domains redirect to riverwelldata.com. Testing (Luka): test users through dev campaigns only, no real data contaminated.

## Not in v1
Drafted answers, auto-booking, LinkedIn for sellers, new lists beyond Mahan's 4,336, any value estimate for a specific company.

## Risks
One timezone per Smartlead campaign (US Central 08:00-18:00 covers ET 09-19, PT 06-16); signature images slightly hurt inbox placement; replies sent to luka@riverwelldata.com (from the signature) bypass the #alerts ping.
