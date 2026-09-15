# Reaching more people at catch-all domains (side research, 2026-09-15)

Question from Luka: five cohort accounts (renewinginc, burkelycommunities, tamresidential, newportpacific, koelbelco) are catch-all domains; the house rule sends one catch-all address per account per cycle, so they filled 1 of 4. How do we safely reach the other ~15? Run as a dynamic workflow: three Opus researchers, Sonnet verifiers on the load-bearing claims, Opus synthesis. Verified claims only below; the raw findings sit in the workflow journal.

## Recommendation (synthesis)

| # | Option | Why | Cost per contact | Risk |
|---|---|---|---|---|
| 1 | Re-probe the catch-all flag with a garbage-address control before buying anything (code already exists: convention.probe_catch_all) | Our own paid data says these five domains are probably NOT all accept-all. Across every finder run, 19 of 71 distinct addresses at these five domains came back Invalid from vulnv (tools/finder/verify.py only stamps Invalid on an explicit SMTP status:'invalid' — errors and unchecked map to Unknown). A true accept-all domain rejects nothing. Per domain: newportpacific 8 invalid / 14, burkely 4/17, koelbel 3/12, renewing 2/16, tam 2/12. Two Apify actors are disagreeing on the same domains — sumitr_mardy~email-verifier says accept-all, vulnv rejects specific mailboxes. Resolve that before spending a cent. Concrete tells: koelbelco rejected rkoelbel@ but accepted bkoelbel@ for the same man (Robert 'Bob' Koelbel); burkely rejected jody@ and accepted jlongwill@ for the same woman. A server that discriminates between two forms of one person is not a catch-all. If the flag is wrong on even two of five, those accounts go from 1 sendable contact to 4 at zero marginal cost and the rest of this list is moot. The alternative explanation — greylisting or an SEG that the probe misreads as accept-all — is exactly what a third opinion (option 2) is for, so this step also tells you whether you need to buy one. | ~$0.002 per domain, ~$0.0005 per contact. $0.06 to test all five with three garbage local parts each on both actors. | Zero. No mail is sent, no prospect is touched. The only downside is a day's delay, and it is the same day option 2 runs. |
| 2 | BounceBan deepverify + Anymail Finder Verify, send only where the two agree | Two independent verifiers agreeing is a materially stronger signal than either alone, and the two fail in different places — BounceBan's errors skew to false invalids on M365/Proofpoint, Anymail Finder's named weakness is also M365 false invalids (107 reachable addresses dropped in its own study), so agreement on 'valid' is the conservative intersection, not a coin flip. BounceBan is the right primary: deepverify assumes the address domain matches the person's current employer domain from LinkedIn, which is literally the shape of our Apify roster data (we already store the slug on every ranked person), at the same 1-credit cost. The number that matters for a 57-inbox pool is false valids, not accuracy — an independent competitor-run benchmark (8,000 catch-all/greylisted addresses, delivery-test ground truth) recorded 13 false valids for BounceBan, the FEWEST of any tool tested, with 99.8% answer coverage. False invalids cost you coverage; false valids cost you inboxes. That asymmetry is the whole argument. Anymail Finder costs nothing new to onboard — we already pay for it, its verify path explicitly claims catch-all coverage, and 0.2 credits per call with duplicates free for 30 days. Sceptical note: the 81.3% figure for Anymail Finder comes from its own study on its own prior rulings, and a Reddit report cited by Prospeo claims 42% and 31% bounce rates on BounceBan-verified lists. Neither vendor's self-reported number should be believed; the agreement gate and the bounce measurement are what make this safe. | ~$0.009 (BounceBan ~$0.005 PAYG at $50/10k, Anymail Finder ~$0.004 at the $199/10k tier). All 15 contacts for under $0.15. At 15k contacts/month with ~19% catch-all that is ~2,850 verifications, ~$26/month — cost is not the deciding variable here, accuracy is. | Low and bounded. No mail sent during verification. The residual pool risk is whatever slips through both verifiers, which the calibration wave measures directly. Ring-fence the first wave to 6 of 57 inboxes so any damage is contained — this matters more than usual right now because there is no spare pool: 147 M365 inboxes were deleted from the tenant on 2026-09-11 and the restore window closes ~Oct 11. |
| 3 | BounceBan deepverify alone, no second opinion | Same mechanism and the same best-in-class false-valid record as option 2, at half the cost and half the integration work — one REST call, and the synchronous waterfall endpoint (api-waterfall.bounceban.com) holds the connection so it drops into tools/finder/verify.py as a station-5 sibling without any async plumbing. Retries of the same address within 30 minutes are free and results are queryable for 90 days, so a re-check costs nothing. Take this over option 2 only if you want to ship the change today and accept a single vendor's word. The reason it is ranked below the pair: BounceBan's refund guarantee requires a list of 1,000+ emails across 100+ domains sent within 24h of verification, which our 15-contact and even our 80-contact waves do not qualify for, so on small batches you carry the false-valid risk yourself with no recourse. | ~$0.005 PAYG ($50/10k credits, never expire). ~$0.003 at the 100k tier, ~$0.0015 at 500k. 15 contacts = $0.075. | Low, but unhedged. One vendor's algorithm is the only thing standing between a wrong answer and the pool. Its errors skew safe (false invalids), which is the right direction, but the Reddit counter-evidence is real and unrefuted. |
| 4 | Route the residual to HeyReach LinkedIn instead of email | Zero deliverability risk to the pool by construction — a LinkedIn message cannot bounce an inbox. We already have the input for free: the rank station resolves every ranked person to a public LinkedIn slug, and 11 of the 15 target contacts at these five accounts already carry one in the finder CSVs. HeyReach is integrated with webhooks and auto-tags reply sentiment, so the reply loop needs no new work. The hard limit: the live HeyReach workspace has ONE sender seat (Luka Erić, id 210622), which is roughly 20-25 connection requests a day org-wide. That covers 15 contacts comfortably this week and covers nothing at all at 15k contacts a month. So this is the right home for the residual that verifiers cannot resolve, and the wrong answer for the volume problem. One gotcha to carry over: the cross-lane exclusion gap is already live (podcast and advisor lanes can double-enroll the same person) — a LinkedIn lane must exclude the other lanes' enrollees before any send, or the same person gets touched twice. | $0 marginal (seat already paid). Real cost is the capacity ceiling: ~20 touches/day across the entire business on one seat. Adding seats is the spend if this becomes the answer. | None to the 57-inbox pool. Risk is to the LinkedIn account itself (connection-request limits) and to the prospect experience if a lane collision double-touches someone. |
| 5 | Scrubby Deep verification (actually sends probe mail and watches for bounces over 72h) | Included because it is the only option that produces genuine ground truth rather than an inference, and for a single high-value account that can be worth it. But it is the wrong tool here on three counts. First, it sends real email to your actual prospects from burner accounts — a Nairon prospect receiving a blank message from an unknown sender before your campaign lands is a worse outcome than not reaching them. Second, 24-72h latency does not fit a daily batch loop that runs 25 accounts at a time. Third, and structurally fatal for this exact problem: send-and-watch is blind when enterprise gateways silently discard instead of bouncing, which is precisely what Mimecast and Proofpoint do — so on the hardest domains it returns a clean result that means nothing. Its own vendor positions it as a second layer on top of a primary verifier, not a primary. Reviews (G2 4.8/45) include at least one verified report of valid addresses marked invalid. | ~$0.015-0.023 (3 credits at $0.0049-$0.0078). 15 contacts = ~$0.30, plus 72h. | The only option on this list that puts mail in front of your prospects before your campaign does. No risk to the 57-inbox pool itself (different sending infrastructure), but a real risk to the first impression and to the account. |

### Per account

- **newportpacific.com**: Do not buy anything for this account yet — re-probe first. It is the strongest evidence in the set that the catch-all flag is simply wrong: 8 of 14 distinct addresses were rejected outright by vulnv, including both owners (mike.sullivan@, jonb.patton@) and five others. A domain that rejects 57% of what you throw at it is not accept-all. Expect the re-probe to come back 'No', which flips all four benched people to ordinary Verified and lifts the cap to 4 at zero cost. Second finding: the convention on record (first.last) is wrong for the executives — mike.sullivan@ and jonb.patton@ were rejected while mike@ and jonathan@ were accepted, so the L4 podcast/mentorship lane should use the first-name form. The three additional contacts to reach, all distinct slices from the current pick: Karri Seeds (Director of Operations, Ops/L3), Nicole Henry (Regional Manager, Ops/L2), Susan Fekete (Regional Manager, Ops/L2) — pick Seeds plus one of the two Regionals plus Jessica Macias to keep slices distinct.
- **renewinginc.com**: The cleanest genuine accept-all candidate, and the best account to spend the verification money on. 14 of 16 addresses accepted, and crucially two different conventions both accepted (firstl: amandaw@/erinh@/stevej@, and first: amanda@/ethan@) — a server accepting two different shapes of the same person is what accept-all actually looks like. The two rejections (andreah@, paulr@) are the only counter-evidence and are consistent with vulnv false-invalids. Run BounceBan deepverify plus Anymail Finder on the bench here and send the three that both approve. Recommended three, distinct slices from Amanda Warren (Ops/L4, the current single pick): Erin Hight (Director of Internal Operations, Ops/L3), Steve Jackson (Director of Maintenance, Maintenance/L3), Robert Hodge (Maintenance Regional Coordinator, Maintenance/L2). Note a second L4 exists — Ethan Fernhaber, Founder, ethan@ — which is why the account has both a podcast and a mentorship lane pick on record; keep the cross-lane exclusion in mind before enrolling both.
- **burkelycommunities.com**: Re-probe, then double-verify — the flag is suspect but less decisively than newportpacific. 13 accepted, 4 rejected. The disqualifying detail for 'accept-all': the server rejected jody@ and rsterling@ but accepted jlongwill@ and rsk@ — the same two people, different address shapes, opposite verdicts. An accept-all server cannot do that. It also means the convention on record ('first') is producing rejects while flast/initials forms are accepted, so re-learn the pattern from the accepted set before generating any new candidates. Recommended three, distinct slices from R Sterling Kelly III (CEO, Ops/L4): Michelle Shinault (Leasing Director, Leasing/L3), Bert Travis (Director of Maintenance Processes, Maintenance/L3), Mark Everhart (Regional Manager, Ops/L2). Jody Longwill (VP Operations, Ops/L3) is a strong fourth but use jlongwill@, not jody@.
- **tamresidential.com**: The best pure test case for whether the catch-all flag is real, because its two rejections are fully explained by bad guesses rather than server discrimination: jonathan.d@ and patricia.m@ are truncated LinkedIn surnames, not real addresses. Every well-formed first.last address accepted (10 of 10). So either the domain is genuinely accept-all and vulnv false-invalided two malformed strings, or the server discriminates — and a garbage-address control probe settles it in one call. Run the re-probe here first and let it calibrate your trust in the flag for the other four. Convention (first.last) is solid and consistent across both runs. Recommended three, chosen for slice diversity because the bench is L3-Ops-heavy: William Ballew (VP of Maintenance Operations, Maintenance/L3), Rhea Carreon (Senior Regional Property Manager, Ops/L2), Moises Garcia (Senior Regional Maintenance Manager, Maintenance/L2). Miriam Flores, Natalie Griego and Lara Stoughton are all VP Operations and collide on Ops/L3 — pick at most one.
- **koelbelco.com**: Check ICP fit before spending anything on this one. The roster reads as a commercial developer and owner-operator, not a third-party residential PM: Construction Manager x2, VP of Investments, VP of Commercial Development, Commercial Property Manager x2. Owner-operators are in ICP under the Rule 3 segmentation, but the owner-facing use cases do not apply, so the copy and lane assignment are different from a third-party PM — confirm the sub_niche stamp before you burn verification credit. On the catch-all question: the flag is likely wrong. rkoelbel@ (the flast convention applied to Robert Koelbel) was rejected while bkoelbel@ (the same man, found by a paid finder) was accepted, and wkoelbeljr@ and smarie@ were also rejected. An accept-all server accepts all three. Re-probe, expect 'No'. If it holds as accept-all after all, the three to reach beyond Carl Koelbel (President/CEO, Ops/L4): Taylor Cox (VP of Investments, Ops/L3), Dean Koelbel (VP, Ops/L3 — pick one of the two), Joey James (Construction Manager, Ops/L2), Ryan Williams (Commercial Property Manager, Ops/L1).

### First experiment

THE CATCH-ALL BOUNCE CALIBRATION WAVE — one experiment, three steps, runnable this week.

First, the honest answer to the question you asked me to answer honestly: there is no bounce data at all. The loop ledger says "Live sends approved: none yet." So the one-per-account-per-cycle rule is currently guarding a risk nobody has measured, at a cost nobody has measured. That is not a reason to keep waiting, and it is not a reason to lift it on faith. Keep the cap at 1 for unverified catch-all addresses permanently. The experiment's job is to create a SECOND, higher-trust class of address — double-verified — that the cap does not apply to. Do not lift CATCH_ALL_PER_ACCOUNT globally.

STEP 0 — today, $0.06, 15 minutes, uses code that already exists.
Re-probe all five domains with a garbage-address control. convention.probe_catch_all already sends zqv7catchallprobe@<domain>; extend it to three random 12-character local parts per domain and push the same 15 garbage addresses through vulnv~email-validator as well. 30 checks total.
THE NUMBER: how many of the five domains accept all three garbage addresses on BOTH actors. Any domain that rejects even one garbage address is not accept-all — flip catch_all to 'No' in Attio, its benched people become ordinary Verified, and the cap lifts to 4 immediately with zero further spend. My prediction from the existing data: newportpacific and koelbelco fail the control (they already reject real mailboxes at 57% and 25%), tamresidential and renewinginc pass, burkely is a coin flip. If three of five fail, this $0.06 is the entire answer and you buy nothing.

STEP 1 — same day, ~$0.50.
For the domains that survive Step 0 as genuinely accept-all, run every benched Catch-all address through BounceBan deepverify AND Anymail Finder Verify. Do not stop at these five accounts — include the ~56 catch-all people from the 2026-09-15 150-account WP8 run, so the sample is big enough to decide something. Record three columns: BounceBan verdict + score, Anymail Finder verdict, agree/disagree.

STEP 2 — this week, the send.
Take the double-approved set, cap it at 80 sends, and push it as a single-step wave from a RING-FENCED subset of 6 of the 57 inboxes over 3 days (~13 per inbox, normal volume). No follow-up steps until the bounce window closes. Containment matters more than usual right now: 147 M365 inboxes were deleted from the tenant on 2026-09-11 and the restore window closes ~Oct 11, so there is no spare pool to fall back on.

THE NUMBER THAT DECIDES: hard bounces divided by sends on the double-approved set at 72h. The instrument already exists — Instantly's email_bounced webhook is wired into tools/ingest/events.py and sets email_verification = Invalid, so no new tooling is needed to measure this.
  - 0-2 bounces in 80 (<=2.5%) -> lift the cap from 1 to 4, for double-approved addresses only.
  - 3-5 bounces (3.75-6.25%) -> lift to 2, keep both verifiers, re-run the wave.
  - 6+ bounces (>=7.5%) -> keep 1 per cycle, route the residual to HeyReach LinkedIn, stop paying BounceBan.
SECONDARY NUMBER: of the bounces, how many BounceBan scored 'deliverable'. Its published false-valid rate is 13 in 8,000 (0.16%). If our list comes back above ~1%, the benchmark does not generalise to property-management domains and the agreement gate is doing all the work, not BounceBan.

WHY 80 AND NOT 15 — the sceptical part. With 15 sends and zero bounces, the 95% upper bound on the true bounce rate is about 20%. You would learn nothing and feel confident, which is the worst outcome. 80 sends is the smallest number that reliably separates "2.5%, safe to scale" from "7.5%, stop". The 15 contacts at these five accounts ride along inside that wave; they are not the experiment, they are a slice of it.

WHAT IT COSTS TO BE WRONG: 80 bounces confined to 6 inboxes, 51 untouched. What it costs to not run it: at 15k contacts/month with ~19% catch-all, you are permanently leaving ~2,850 contacts a month at one touch per account instead of four, to avoid a risk that ~$26/month of verification would price properly.

## Verified findings

### Findymail verifier  — holds
- How: None
- Evidence: None
- Price: None
- API: None
- Verifier: None

### MillionVerifier — cheapest per credit, recently added catch-all resolution, but weakest measured on hard cases  — holds
- How: None
- Evidence: None
- Price: None
- API: None
- Verifier: None

### Confirmed non-resolvers — Reoon, NeverBounce, Instantly's built-in, Prospeo (they flag catch-all, they do not resolve it)  — holds
- How: None
- Evidence: None
- Price: None
- API: None
- Verifier: None

### Scrubby — the only one that resolves catch-alls by actually sending mail (Deep mode)  — holds
- How: None
- Evidence: None
- Price: None
- API: None
- Verifier: None

### Bouncer — "Deep Catch-All Verification", strongest API surface, best PAYG terms  — holds
- How: None
- Evidence: None
- Price: None
- API: None
- Verifier: None

### Anymail Finder's Verify endpoint — you already pay for this  — holds
- How: None
- Evidence: None
- Price: None
- API: None
- Verifier: None

### ZeroBounce — two separate mechanisms: Verify+ catch-all Phase 2, and AI Scoring 0-10  — holds
- How: None
- Evidence: None
- Price: None
- API: None
- Verifier: None

### BounceBan — the dedicated catch-all/SEG resolver (no probe mail sent)  — holds
- How: None
- Evidence: None
- Price: None
- API: None
- Verifier: None

### LinkedIn Open Profile free InMail — message the named person with no connection request and no InMail credit  — holds
- How: None
- Evidence: None
- Price: None
- API: None
- Verifier: None

### Second-pass catch-all resolution with vendors you already pay for (Findymail + Anymailfinder), before treating the domain as unverifiable  — holds
- How: None
- Evidence: None
- Price: None
- API: None
- Verifier: None

### A separate burner-domain sending pool that carries only catch-all and other risky segments  — holds
- How: None
- Evidence: None
- Price: None
- API: None
- Verifier: None

### Quarantined low-volume sends with strict bounce monitoring and a 72-hour hold before scaling  — holds
- How: None
- Evidence: None
- Price: None
- API: None
- Verifier: None

### LinkedIn outreach via HeyReach (connection request + post-accept message)  — holds
- How: None
- Evidence: None
- Price: None
- API: None
- Verifier: None

### Phone — mobile numbers from enrichment vendors, or the company switchboard  — holds
- How: None
- Evidence: None
- Price: None
- API: None
- Verifier: None

### Personal-domain email fallback (gmail/outlook.com/yahoo) from data vendors  — did not hold
- How: None
- Evidence: None
- Price: None
- API: None
- Verifier: None

### Cross-channel confirmation — LinkedIn or phone first, email only after the person reveals or implicitly confirms the address  — did not hold
- How: None
- Evidence: None
- Price: None
- API: None
- Verifier: None

## Step 0 result (2026-09-15)

Ran, read-only against Attio, ~$0.03 actual spend: 3 random 12-character
lowercase local parts (`rdglwiyrhnmy`, `fvoqitczwtlv`, `wltgtkcetgti`),
reused across all 5 domains for 15 distinct garbage addresses, pushed
through both probes the finder already uses — `convention.probe_catch_all`
(`sumitr_mardy~email-verifier`, one call per garbage local so the function
ran unmodified) and `vulnv~email-validator` (one batched call, same shape
`verify.py` makes, verdicts read with `verify._vulnv_verdict`). No helper
added — both existing functions were callable directly. No email sent, no
Attio record touched. Raw sanity check on `rdglwiyrhnmy@newportpacific.com`
and `rdglwiyrhnmy@renewinginc.com` confirmed `checked: true`, an explicit
`status: "invalid"`, no `error` — genuine SMTP verdicts, not probe failures.

**THE NUMBER: 0 of 5 domains accept all three garbage addresses on both
probes.** `sumitr_mardy~email-verifier` says `Yes` (accept-all) on all 5
domains, all 3 rounds — but `vulnv~email-validator` rejected all 15 garbage
addresses as `invalid`, on every domain, every round. The two actors
disagree completely on this cohort, and the actor the finder actually
verifies real people with (`vulnv`) says none of these five domains are
genuinely catch-all.

| Domain | Probe A: sumitr_mardy (3 garbage) | Probe B: vulnv (3 garbage) | Truly accept-all (both)? | Today's yield — verify stage (Verified / Catch-all / Invalid) |
|---|---|---|---|---|
| renewinginc.com | Yes, Yes, Yes | invalid, invalid, invalid | **No** | 0 / 9 / 2 |
| burkelycommunities.com | Yes, Yes, Yes | invalid, invalid, invalid | **No** | 0 / 7 / 4 |
| tamresidential.com | Yes, Yes, Yes | invalid, invalid, invalid | **No** | 0 / 9 / 2 |
| newportpacific.com | Yes, Yes, Yes | invalid, invalid, invalid | **No** | 0 / 4 / 8 |
| koelbelco.com | Yes, Yes, Yes | invalid, invalid, invalid | **No** | 0 / 8 / 3 |

This is stronger than the prediction in Step 0 above (which expected 2 of 5
to fail decisively and tamresidential/renewinginc to pass) — every domain
in the cohort fails the control on `vulnv`. Combined with the per-account
notes above (rejected real mailboxes discriminating between two forms of
the same person — e.g. `rkoelbel@` rejected but `bkoelbel@` accepted), the
weight of evidence is that `catch_all` is currently wrong for all five
domains in Attio, not just the two flagged as strongest cases.

**Recommendation, not yet applied**: flip `catch_all` to `No` in Attio for
all five domains, pending Luka's OK — this run made no Attio writes. If
applied, every benched Catch-all person at these five accounts becomes an
ordinary Verified person under `verify.py`'s existing grading (ordinary
SMTP-valid, non-catch-all path), and the one-per-account-per-cycle cap
lifts to the normal cap immediately, at zero further spend — no need for
Step 1/2's double-verification wave on this cohort specifically, since the
open question there (is a "catch-all" address real) resolves to "domain
isn't catch-all in the first place" for all five. Full data:
`tools/finder/runs/2026-09-15-catchall-step0.json`.

## Correction (2026-09-15, applied)

Step 0's finding was acted on. The finder's catch-all detection was wrong,
the cohort was corrected, and everything else Attio holds at
`catch_all = Yes` was re-probed dry.

### What was actually wrong

`convention.probe_catch_all` decided "is this domain accept-all?" from
`sumitr_mardy~email-verifier`'s own accept-all flag. Nothing else in the
tool ever read that actor. On the pinned cohort it said Yes for all five
domains while `vulnv~email-validator` — the actor the finder grades real
people with — rejected all fifteen garbage addresses on those same domains
as invalid. A server that rejects a mailbox nobody owns is not accept-all.

The mislabel did not stop at the company record. `verify.py` reads the
company's catch-all state in and grades every person at the domain against
it, so an entire account's bench was stamped `Catch-all` off a domain flag
rather than off each person's own address — renewinginc.com's yield run
recorded 0 Verified / 9 Catch-all / 2 Invalid. The planner then applied the
house rule (one catch-all address per account per cycle) and capped those
accounts at 1 of 4.

### The new rule

Catch-all is decided by the garbage-address control and by nothing else
(`decisions.md` 23:15). `probe_catch_all` now asks vulnv itself about three
random 12-character locals per domain, one batched call:

- all three accepted -> `Yes`
- any one rejected -> `No`
- anything else (vulnv errored, nothing joined back) -> `Unknown`, a retry
  candidate and never a verdict
- the run itself failing -> `Error`, unchanged, still `verify:catch_all_probe_failed`

A person's grade then follows vulnv's verdict on their **own** address —
valid -> Verified, invalid -> Invalid — and `Catch-all` is reached only when
the control proved the domain accept-all. An `Unknown` control never
downgrades anyone; the person keeps their own verdict and carries the new
`verify:catch_all_unknown` flag. Cost is three vulnv checks a domain, once
per account per cycle, metered under `catch_all_probe`. The `sumitr_mardy`
actor and its config keys are gone.

### Why the control is trustworthy: both halves, same domain, same window

A verifier that simply rejected every address it had never seen would
produce the identical negative result, so the negative half alone proves
nothing. The positive half is what closes it: on the same domains, in the
same run window, vulnv **accepted** the real mailboxes. renewinginc.com:
3 garbage locals invalid, 11 real addresses valid. Across the 21 swept
domains, 16 show both halves (the other 5 hold no Catch-all person, so
there was no real address to accept). That is a server discriminating
between addresses, which is precisely what an accept-all server cannot do.

### The cohort correction — applied

`tools/finder/runs/2026-09-15-catchall-correction.py --apply`,
report `tools/finder/runs/2026-09-15-catchall-correction.json`.
Both ledger stages balanced (companies 5/5, people 47/47).

| Domain | catch_all | People before | People after |
|---|---|---|---|
| renewinginc.com | Yes -> No | Catch-all 11, Invalid 2 | **Verified 11**, Invalid 2 |
| burkelycommunities.com | Yes -> No | Catch-all 12, Invalid 2 | **Verified 12**, Invalid 2 |
| tamresidential.com | Yes -> No | Catch-all 9, Invalid 2, none 1 | **Verified 9**, Invalid 2, none 1 |
| newportpacific.com | Yes -> No | Catch-all 6, Invalid 6, none 2 | **Verified 6**, Invalid 6, none 2 |
| koelbelco.com | Yes -> No | Catch-all 9, Invalid 2 | **Verified 9**, Invalid 2 |
| **Total** | 5 flipped | **47 Catch-all** | **47 Verified, 0 Invalid, 0 Unknown** |

Every one of the 47 came back `valid` from vulnv on its own address and was
read back from Attio as `Verified` with an `active_from` of 2026-09-15 —
the date `preflight.verification_age_days` ages a benched address from. All
five accounts go from 1 sendable contact a cycle to their normal cap, at
zero further spend.

### The sweep — DRY, awaiting Luka's OK

`tools/finder/runs/2026-09-15-catchall-sweep.py`,
report `tools/finder/runs/2026-09-15-catchall-sweep-dry.json`. No Attio
write of any kind. 21 companies carry `catch_all = Yes` beyond the cohort;
every one was stamped by a 2026-09-15 `wp8-*` / `wp8r-*` finder run.

**All 21 fail the control — 63 of 63 garbage addresses rejected — and all
33 Catch-all people at them re-verify `valid`.** So 26 of 26 domains the old
decider ever called accept-all were false positives; it has no true positive
anywhere in Attio.

| Domain | Garbage | Catch-all people | Would become |
|---|---|---|---|
| accessmgt.com | 3 invalid | 3 | Verified 3 |
| cottonwoodpropertiesnc.com | 3 invalid | 0 | — |
| edinhart.com | 3 invalid | 1 | Verified 1 |
| grantmgmt.com | 3 invalid | 2 | Verified 2 |
| gulfstreamdev.com | 3 invalid | 3 | Verified 3 |
| hoamgmt.com | 3 invalid | 2 | Verified 2 |
| keypm.com | 3 invalid | 0 | — |
| legendsre.com | 3 invalid | 0 | — |
| northoak.com | 3 invalid | 3 | Verified 3 |
| pmisouthernstates.com | 3 invalid | 1 | Verified 1 |
| ptmproperties.com | 3 invalid | 2 | Verified 2 |
| realwise.com | 3 invalid | 1 | Verified 1 |
| rubinproperties.com | 3 invalid | 2 | Verified 2 |
| scc1031.com | 3 invalid | 3 | Verified 3 |
| serenerealtyinc.com | 3 invalid | 0 | — |
| sternmanagement.com | 3 invalid | 3 | Verified 3 |
| sturgespg.com | 3 invalid | 0 | — |
| transwest.us | 3 invalid | 3 | Verified 3 |
| triumphpm.com | 3 invalid | 1 | Verified 1 |
| vidaltalife.com | 3 invalid | 1 | Verified 1 |
| wpirealestate.com | 3 invalid | 2 | Verified 2 |
| **Total** | **63/63 rejected** | **33** | **33 Verified** |

Sweep spend: $0.0841 reported against a $2.00 cap (63 control checks + 33
positive-control checks). Note the meter records Apify's own
`usageTotalUsd`, which came back well under the $0.002 list rate on these
runs — the list-rate cost of 96 checks is ~$0.19.

### What this does to the rest of the plan

Steps 1 and 2 of the calibration wave are **not needed for this cohort, and
not needed for any domain currently in Attio**. Their open question — "is a
Catch-all address real?" — resolves to "the domain was never catch-all" in
26 of 26 cases. Nothing was bought: no BounceBan, no Anymail Finder Verify,
no Scrubby. Total spend to settle it, including both sweeps and the
correction, is under $0.25.

The 19%-of-TAM catch-all figure from bake-off E7 came from the same
`sumitr_mardy` actor and should be treated as unmeasured until a domain
actually passes the new control. Keep the one-per-account-per-cycle cap for
genuine catch-all domains — it is now simply a rule with nothing in scope,
which is the right state for a guard against a risk nobody has measured.
