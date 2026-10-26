- **The "12 paid" headline is too high. Only 9 payers can be traced to a Muse cold DM.**
  - @lailamerchantrealtor has no prospect row. Overview says she paid "after Keylead_Media annual-offer blasts (silent broadcast conversion)".
  - @adamgurewicz is a pre-tracking August warm lead.
  - @kellybrooks_realestate's only Inbox row is a blocked Listings attempt.
  - Corrected: about 9 cold-attributable payers out of 10,921 delivered people. That is 0.08%, or 1 payer per about 3,650 DMs (32,901/9), not 0.11% and 1 per 2,700.
  - Revenue to date is about $3,764 (11 × $297 plus 1 × $497). That is about $114 per 1,000 DMs, or about $1,013 per 1,000 DMs if you count annual value.
  - Neither cost per payer nor Tim's hours are logged. Only 18 threads note a manual Tim answer and 17 mention a pay link, so human close effort is undercounted.

- **Nugget #4 overstates the proof evidence. "4 of 5 payers saw proof" just matches the base rate.**
  - 345 of 423 positive handles (82%) have a proof link logged in their thread anyway (work/crit, regex on `proof:` / `reel/` / `instagram.com/p/`).
  - So 4 of 5 payers is exactly what you'd expect by chance and adds no evidence for proof.
  - Proof should rest only on N1's lift over the natural late-reply rate (1.15% vs 0.12%), and that still has the sender-account confound.

- **The claim "Tim never says free" is wrong.**
  - His N5 and F5 steps push a free profile (`keylead.com/signup`), and the free-profile text appears in about 250 handles' threads. The $97 Starter plan also sits on his pricing page.
  - The right contrast: Tim keeps "free" out of the intro and uses it as a last step. Since N5 reached only 254 people, the free offer was never tested at scale.

- **The sender accounts already have audiences and history. The report treats every DM as cold.**
  - A lead replied: "The amount of views are not balanced with 1-2M followers". So at least one sender account has about 1-2M followers.
  - Some threads show older history, for example a "legacy Houses-network pitch Mar 15, 2025".
  - @krista_nickols asked "Do we still have more time on our plan?", so she was an existing client.
  - Keylead_Media alone has 10 "General tab (pre-tracking)" leads. All 10 are positive and 1 of them paid (Adam).
  - Delivered leads whose logs carry a prior-history marker replied at 23/164 = 14.0%, against 684/13,906 = 4.9% for the rest. The regex is noisy, so treat that as directional.
  - What this means for us: part of Tim's reply rate is borrowed brand reach. A new cold-email domain can't copy that.
  - That makes "say who we are" (nugget #3) weaker than claimed. Naming a brand helps only if the reader already knows it. "Nairon AI" in a signature is not "@houses".

- **New finding: higher volume did not drive results. Small send-days replied better.**
  - I grouped intros by account and send day, non-Dubai only, from 09-25 to 10-20, and excluded Houses (logging gaps) and Keylead_Media (warm or owner threads).
  - Days with fewer than 100 sends replied at 41/724 = 5.7%. Days with 100 or more replied at 215/5,660 = 3.8% (one-sided Fisher p≈0.013).
  - The pattern holds within each account: Casa 8.1% vs 5.5%, Keylead_Partners 4.0% vs 2.0%, Listings 8.3% vs 5.8%.
  - Confounds: small days are likely hand-researched or ramp-up days. The comparison also supports "list quality beats volume" (nugget #6). It goes against Tim's 10-19 "~100 sends/hour" rule.
  - For us: keep batches small and well researched rather than raising volume.

- **The success bar in nugget #1 has weak power.**
  - 5/400 against 1/732 does reach p≈0.023.
  - But if the new copy truly converts at 1.25% (9x today), the chance of seeing 5 or more in 400 is only 56%. At podcast-like 2.4% the chance is 96%.
  - Either run 700-800 per arm, or state that a miss at 400 is not proof the copy failed.

- **Recent payer dates are partly a reporting artefact.** 6 of the 12 payers share "paid 2026-10-20", which is the day Tim named them (10-21), not a real pay date. Intro-to-pay lags for those 6 are unreliable, and anything sent after 10-15 is censored.

- **The Altman Brothers payer may reflect Tim's network more than the cold DM.** One payer, @briandavis__, has the email brian@thealtmanbrothers.com, which looks like a big-name team. His only reply was a neutral "It's already sold", on a different account than the one his payment is credited to. Together with the 3 non-Muse payers, at least 4 of 12 sales may come from relationships, not the DM program.

- **Small fix:** the trust section's "24% of replies sit on rows not marked delivered" (179/733) is right. Nugget #1 still says the intro gets a "3.8% reply rate" while the headline uses 5.1%. Use 554/14,461 = 3.8% by row, or 5.5% per unique person, and say which one.

Scripts are in /private/tmp/claude-501/-Users-lukaeric--superset-projects-gtm-hub/a9be9c6c-d97e-4074-8666-2e1b1a160913/scratchpad/muse/work/crit/ (c1.py–c4.py).