# Content campaigns — L3/L4 and L2 · 2026-09

Status: **copy under review with Luka** · 2026-09-03
Voice: `human-copy` skill. This is the catch-all lane, so no researched
per-lead hooks; personalization = seniority-appropriate framing plus
{{firstName}} and {{companyName}}. CTA is a one-line reply, not a call.
Two-step sequence (Luka, 2026-09-07). Bodies A/B rotate via Instantly per
campaign; the single follow-up is A/B tested and body-agnostic.

| Campaign | Audience | Available today | Daily cap |
|---|---|---|---|
| `PM/2026-09/content-advice-l2` | Manager + IC segments, incl. plain Property Managers | ~1,000 in queue | 200/day |
| `PM/2026-09/content-advice-l34` | VP/Director, C-suite, Owner/Founder segments not tracked podcast/mentorship | ~9–16 (L4s reserved for podcast/advisor) | 100/day |

---

## L2 campaign · subject: `am i getting this wrong?`

**Body A**

> {{firstName}}, im writing a piece on where property management teams lose
> the most hours. My list so far: chasing owner approvals, maintenance triage,
> lead follow up. You run this stuff every day, what would you put first?
>
> Context on me, i make content for property managers curious about AI. Even a
> one line answer helps, and ill credit you by name if you want.
>
> - Luka

**Body B**

> {{firstName}}, quick question from someone whos been wrong before. Ive been
> telling people the biggest time sink in property management is maintenance
> coordination. Someone doing the job daily at {{companyName}} would know
> better than me, whats yours?
>
> Im asking because i make content for property managers curious about AI, and
> id rather print what operators say than what vendors claim.
>
> - Luka

---

## L3/L4 campaign · subject: `one thing i keep getting wrong`

**Body A**

> {{firstName}}, im putting together a piece on where PM companies actually
> lose margin, and every vendor deck says one thing while every operator i
> talk to says another. You have the view from the top at {{companyName}}. If
> you had to name one process your team still does by hand that shouldnt be,
> whats the first that comes to mind?
>
> For context i make content for property managers curious about AI. One line
> back is plenty, happy to credit you or keep it anonymous, your call.
>
> - Luka

**Body B**

> {{firstName}}, a question id normally have to buy you a coffee for. Whats
> the one thing in your operation you suspect AI could take off your teams
> plate, but nobody has shown you how?
>
> Im collecting real answers from PM leaders for the content i make about AI
> in property management. Ill share back what everyone says, the patterns are
> usually worth more than my opinion.
>
> - Luka

---

## Follow-up (both campaigns, same thread, A/B) · two-step sequence

**Email 2 · 3 days later · close the loop with a redirect**

Variant A:

> Last one from me, i wont keep at it. If this just isnt your lane, no
> worries. Parting question though, who at {{companyName}} would have the
> strongest opinion on where the hours actually go? Happy to quote them
> instead.
>
> - Luka

Variant B:

> Ill leave you alone after this one. If youd rather not weigh in, all good.
> If someone on your team lives this stuff daily and would have a take, point
> me at them and ill make it worth their two minutes.
>
> - Luka

---

## Example assembled · L2 (Jenna Rutherford, Walters Apartments × body B)

> **Subject:** am i getting this wrong?
>
> Jenna, quick question from someone whos been wrong before. Ive been telling
> people the biggest time sink in property management is maintenance
> coordination. Someone doing the job daily at Walters Apartments would know
> better than me, whats yours?
>
> Im asking because i make content for property managers curious about AI, and
> id rather print what operators say than what vendors claim.
>
> - Luka

## Example assembled · L3/L4 (Tom Colombo, Incity Properties × body A)

> **Subject:** one thing i keep getting wrong
>
> Tom, im putting together a piece on where PM companies actually lose margin,
> and every vendor deck says one thing while every operator i talk to says
> another. You have the view from the top at Incity Properties Holdings. If
> you had to name one process your team still does by hand that shouldnt be,
> whats the first that comes to mind?
>
> For context i make content for property managers curious about AI. One line
> back is plenty, happy to credit you or keep it anonymous, your call.
>
> - Luka

---

## Pilot batch 1 — 10 contacts (7 L2 + 3 L3/L4)

The seven L2s are the shelved podcast batch-1 contacts plus Jenna: identities
already verified during the podcast research, stale titles corrected, emails
Instantly-verified. Content is their designated lane.

| # | Contact | Role | Company | Campaign | Body |
|---|---|---|---|---|---|
| 1 | Veronica J Lee | Regional PM | Signature Property Management, KC | L2 | A |
| 2 | Ken Wolson | Business Development Mgr | Sureway Property Management, NJ/PA | L2 | B |
| 3 | Orleanais Minch | Regional PM | Yarco, Indianapolis | L2 | A |
| 4 | Laurette Valdez | Senior PM | Westchester PM Group, NY | L2 | B |
| 5 | Judy Boley | Regional PM | Easlan Management, SC | L2 | A |
| 6 | Susan Brubaker | Regional PM | Management Services Corp, Roanoke | L2 | B |
| 7 | Jenna Rutherford | Training & Development Mgr | Walters Apartments, NJ | L2 | A |
| 8 | Tom Colombo | President & Co-Owner | Incity Properties Holdings, Seattle | L3/L4 | A |
| 9 | Ryan Tull | CFO | Prism Real Estate Services, KS | L3/L4 | B |
| 10 | Melissa Sullivan | EVP & CFO | The Ashforth Company, NY | L3/L4 | A |

The three L3/L4s have NOT had the podcast-grade identity check (this copy
makes no personal claims, so the risk is a wasted send, not an embarrassing
one). Say the word for a quick verification pass on them.

Mechanics for this batch: the seven L2s are already in Attio and queued; the
three L3/L4s need the mini-ingest + verification stamp (same flow as the
podcast 9, ~10 min).

---

## Mechanics on approval

- `email_verification: Verified` backfill on the 1,033 TAM people is running
  (dispatch prerequisite; their emails were 100% Instantly-verified at
  import).
- Then: create both campaigns mirroring the 8 drafts' config (10000 campaign
  limit, gap 12 + random 5, ESP matching, unsub header, text only, no
  tracking, 7 days 9-18 Detroit; senders shared from the fleet, no repooling)
  → dispatch routes Manager/IC segments to l2 and untracked senior segments to
  l34, enrollment rows written first → activate.
- The podcast 9 are excluded automatically (active-enrollment suppression).

Assumptions to correct if wrong: plain PMs (L1) ride in the L2 campaign;
200 vs 100/day is the intended 2x; first-name fix from the podcast lesson
gets applied to these leads at push time (their Attio names are full-name
strings).
