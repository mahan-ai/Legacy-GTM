# Reply agent bug sweep — 2026-10-19

Read-only review of the prod fast-reply agent (`gtm-reply-agent` + reply path in `gtm-ingest`), launch 2026-10-08 → 2026-10-19.
Four lenses: coverage (Smartlead ground truth vs our logs), quality (all 23 threads), operations (crons, Lambda, integrations), history (61 fix commits).

Evidence base: prod CloudWatch logs Oct 6–19, S3 `prod/reply-*` + `prod/referrals/`, Smartlead message history for 14 prod campaigns (88 replies / 83 leads), Slack #alerts threads, selftests.

## Headline

- Coverage is clean: 78/78 human-path replies since launch reached the agent, 0 missed, 0 double-handled, 17 agent sends = 17 Smartlead SENTs.
- Infra is clean: 0 Lambda errors/throttles in 14 days, every cron fired, prod = main (deployed 10-19 09:51 UTC), all selftests pass (1,146 checks + 229 pytest).
- The bugs are in judgment and state, not plumbing.

## Confirmed, still live (ranked)

| # | Bug | Evidence | Cause | Lead-facing |
|---|---|---|---|---|
| 1 | Explicit "Unsubscribe" not honoured when sent from the lead's second address | Kelsey Richtmyer, 10-12 18:54:46 `possible_opt_out keyword:true model:true` → 18:54:49 `hard_no`; Smartlead `is_unsubscribed=False`, no Attio DNC | `reply_agent.py:5934` treats any other sender address as "not the lead"; opt-out then downgrades to hard no | Yes: a future dispatch can email her |
| 2 | "You bring nothing" in podcast emails | Sent to Greg Paielli touch 2, 10-13 13:42; Luka cut it from Anne's draft (`reply-edits/2026-10-15/d7ecaf533ddd4594-1.json`) | `context/reply-agent/playbooks/podcast.md:56-57` explicitly allows it; guard at `reply_agent.py:823` only blocks "no prep" | Yes |
| 3 | Chase touches always use Eastern time | All 4 prod touches `lead_tz America/New_York`; Brittany (MI) offered 8:30am ET | Touch event (`reply_agent.py:4236`) carries no `person_id`/`company_id`, so `attio_crm` (`:2356`) returns nothing → ET fallback | Yes: breaks the 8am rule |
| 4 | Spam-filter verification email treated as a human | Ryan Harvey, 10-15 18:46:56 (2 s after our bump); draft pending 4 days, in every digest | Auto-reply types in `events.py:1045-1046` lack challenge-response | No (noise; our mail likely never reached him) |
| 5 | Wrong-person contact ask closed as "said no" | Jennifer Millican, Attio "Closed - said no"; her "who runs leasing?" ask never chased | `chase.py:441` — confident not_interested + intent "other" = no, no wrong-person exception; pre-fix state never backfilled | No (lost follow-up) |
| 6 | Smartlead rate-limit retry too short | jaazy 10-09 20:18:54 `category_failed` 429 | `Smartlead._call` `reply_agent.py:1919-1930` retries at 2 s + 4 s, ignores Retry-After; window is 60 s; sends share it | Possible (a send could fail) |
| 7 | Sales demo bookings fire no Cal.com webhook | 10-19 08:53 test: podcast booking arrived, demo booking didn't | Team event types can't take an API webhook (known gap) | No (chase name-check still stops follow-ups) |

## Confirmed, minor

- Smartlead "Out Of Office" sits on 11 real replies (Anne, Jennifer, Kelsey, jbelair…); agent never overwrites a category it didn't set (`reply_agent.py:4453-4466`). No sequence restarted.
- Reviewer label can contradict the draft text (Brittany draft `411fd6d440aa469c`; label set from a flag, `reply_agent.py:5369-5371`, `5748-5749`).
- Michigan and Florida mapped to Central (`tools/linkedin/timezones.py:63,76`).
- IAM ListBucket omits `prod/reply-digest/` (`deploy/deploy.sh:225-230`); a missing digest file would read as 403 and be swallowed.
- `booking_unmatched` log line doesn't record attendee/event (`reply_agent.py:3712`).

## Process gaps (not code bugs)

- Edit log under-counts Luka's corrections: ~10 rejected first drafts were redrafts, never in `reply-edits/`.
- Martin Ensbury's chase touch 1 (due 10-19) adds times to book, against the 10-14 value-before-call ruling. Draft only.
- Drafts wait 11–41 h for Send; Brittany (a yes) and Harvey waiting since 10-15.
- Inbox check ran 7,610 times with 0 mailboxes: none of the 80 Outlook boxes is on a live campaign, so the Microsoft path is untested in prod.

## Fixed and holding (since launch)

21 of 26 historical bugs hold in prod with regression tests: threading/quoting (Greg), link re-sends (Bill), stale times at Send, auto-book on a question, double sends, full company names, opt-out line on bumps, digest strike-offs, IAM edits crash, Joel booked under another address. 3 are untested live (Microsoft paths), 2 open (#4, #5 above).

## Recurring classes

1. Copy rules caught by Luka after drafting (~10) — playbooks allow phrasing he rejects; default pull toward a call ask.
2. Reading the reply wrong: human vs machine, wrong person, question (6) — still the main misroute source.
3. Times / timezones / booking (7) — fixes hold except the chase path.
4. Fixes don't backfill state created before the fix (Jennifer, Harvey).

## Outcome (same day)

- #1–#5 fixed in `c494c7f8`, all selftests + 692 pytest green, deployed to `gtm-reply-agent` and `gtm-ingest` 2026-10-19 10:55 UTC from a clean worktree (another session's uncommitted Better Stack edits left out).
- Kelsey Richtmyer unsubscribed by hand (Smartlead global + Attio do_not_contact), Luka's go.
- Jennifer Millican's chase reopened (Chasing, touch 1 due; Attio list "Scheduled").
- Still open: #6 rate-limit retry, #7 demo-booking webhook (manual Cal.com setting), the minor list, Harvey's stale draft.
