**Next:** answer the 8 questions in section 3. It takes about 10 minutes. Reply with picks like "1A 2A 3A 4B 5A 6A 7A 8A".

**Where things stand:** sales email has been on hold since 10-25. Nothing from the new system is built or sending. In the Outreach Copy sheet every sales hook and magnet is still Idea, and the only sales pair ticked is H1 x magnet 24.

**The win:** most of the machine already exists. The redesign reuses the lane picker, the approval lock, the per-lead Smartlead email (the referral campaigns already work this way) and the reply agent. Once you've answered, the build is roughly a week. That is an estimate.

## 1. Already built, nobody asks you

**Who gets emailed (the planner)**
- **Lane picker.** Status, Share % and Fallback on the planner Campaigns tab decide each person's lane. Changing the mix is a sheet edit, not code. `tools/planner/allocate.py`
- **Who gets picked.** One person per level per firm, best title first, leasing roles only, and no re-contact within 90 days. `tools/planner/fill.py`
- **Never the same offer twice.** The memory is keyed on the last word of the campaign name. `tools/planner/fill.py`, `tools/ingest/dispatch.py`
- **The hold switch.** The 5 sales rows sit on Planning. Flipping them back to Live is the relaunch. People already mid-sequence finish.
- **Dry rehearsal.** `plan --what-if-live` replays a relaunch without sending anything. `tools/planner/run.py`

**Facts and writing (research)**
- **Listing research.** It finds one live residential listing that is really theirs. Days are used only between 30 and 69, a listing 70+ days old is never used, and facts expire after 2 days. `tools/research/listings.py`
- **Provenance and truth rules.** These cover podcast and advice only, per your 10-25 rule. `tools/research/angles.py`, `write.py`, outreach-hooks skill. The rules:
  - a true, simple "how I found you"
  - never invent anything; a blank hook beats a fake one
  - business-only sources
  - "chatgpt" is allowed
- **Voice checks.** No dashes, no "saw / noticed / came across", banned AI tells, short company names. `tools/research/judge.py`, human-copy skill, `tools/ingest/reply_text.py`
- **Hook judge.** It passes, rewrites or holds podcast, advice and LinkedIn hooks. It stays as is. `tools/research/judge.py`
- **"The writer sees the whole email."** Built but never switched on. `tools/research/openers.py --copy`

**Approval and sending**
- **Your Attio "To approve" view.** Dispatch sends only the exact text you approved and holds any whose facts have expired. `tools/ingest/review.py`, `dispatch.py`
- **Missing variable means held.** An email is never sent with a blank. `tools/ingest/dispatch.py`
- **A whole email per lead in Smartlead.** The referral campaigns already send the subject and body as per-lead variables. Email 1 copies this. `tools/ingest/referrals.py`
- **Hidden keys.** Anything in send_vars that starts with "_" is stored but never sent. That's where hook id, magnet id and config version go, so no new Attio field is needed.
- **Campaign builder.** It turns the copy doc into Smartlead drafts and never activates them itself. Live campaigns only take text edits, so the new sales emails need new campaigns. `tools/ingest/campaign_reconcile.py`

**After a send**
- **The reply agent sees the real email.** It reads the full sent thread from Smartlead every time, so it already sees whatever email 1 said. `tools/ingest/reply_agent.py`
- **Lane from the name.** A campaign named "sales/..." is read as sales by the reply agent and counted in the Batches tab Sales column. `reply_agent.py`, `batch_log.py`
- **Auto-send only for a clean yes.** Questions, objections and anything off-script become Slack drafts. Replies state only facts in `context/reply-agent/nairon.md`.
- **Chase and bookings.** 4 drafted touches at 2, 5, 10 and 20 days, and a booking stops them. `tools/ingest/chase.py`, `bookings.py`

**Left alone by the redesign**
- **Content.** A template with no hook and no approval. It already works this way.
- **LinkedIn.** Approved copy, and the judge's pass is the approval. `linkedin_approve_queue.py`
- **Both batch systems.** Claude Code and Cursor run the same code and read the same Campaigns tab, so the relaunch switches both at once.
- **Firm reply rule.** Designed and deferred. `context/process/19-firm-reply-rule.md`

## 2. Already decided by you

**The hold**
- The 5 email sales rows moved from Live to Planning. People mid-sequence finish, and LinkedIn sales is unchanged. (10-25)
- The whole sales sequence gets redesigned at once: all 4 levels, one email each. Email 1's only job is a human reply, and a direct yes-to-magnet ask gets tested against other forms. (10-25)
- The listing-fact openers are "garbage", and H5 is Dropped. (10-24, 10-25)
- Nothing in the sheet gets deleted. "Drop" means Status Dropped. (10-24)

**How a person gets their email (10-25)**
- The Outreach Copy sheet drives it. Each batch reads which hooks and magnets are Live, and you tick the pairs on the Hook x magnet tab.
- People are split evenly across the Live hooks that fit, then across that hook's ticked Live magnets.
- Levels, listing age and who a hook suits are sheet columns, never code.
- Colleagues get a different hook or magnet only when that's easy.
- A hook answers "why are you writing to me?" and a magnet answers "why would I reply?". There's one row per approach, even when two are nearly the same.

**What the email says**
- A magnet earns a yes first, and the work comes after. One concrete line, then "Just say yes and I'll send it." No forced problem line. (10-24)
- Researched hooks are for podcast and advice only. The research's sales variants were rejected as forced. You prefer the "I was googling..." style. (10-25)
- The subject comes from the hook, and email 1 never says "ai". The 30-day trial is a follow-up after a yes, not email 1. (10-24, 10-25)
- The opt-out line and postal address stay as they are. (10-25)
- Magnet 24, the Tim-style "interested in getting your listings leased quicker?", gets tested with H1 at L4/L3. (10-25)

**Writing, approval, measuring (10-25)**
- The agent writes email 1 whole, and Smartlead gets it as one variable. Fixed-text magnets are allowed, but the hook must join the magnet.
- Emails 2-3 are pre-written per magnet and filled by code, with no model and no verifier.
- A verifier reads every email 1 as the recipient, then you approve every email in Attio.
- The sheet is exported to one committed file that agents read. Each email records its hook, its magnet and the config version.
- Email 1 is judged by engaged replies per person sent: yes, question, later, referral. No auto-scoring, reports on request, from our own analysis rather than Smartlead's.

**Parked by you (not asked again)**
- **Which hooks and magnets go Live, and which pairs get ticked.** You set this for after more brainstorming. Two things come with that pick:
  - magnets 19, 11 and 16 mean calling operators as a renter, which is a new process and needs your go
  - H2 needs a job-post source, priced before any spend (about $0.00015 a call for Indeed through treg)
- **Firm-level reply rule.** Deferred. The 11 people still mid-sequence at firms where a colleague replied stay as they are.
- **Colleagues mid-sequence after a firm reply.** Best-practice research comes first.
- **Bench re-pick.** Can a firm we already used come back later? On 10-21 you said "will decide later". This also decides whether the 1,184 people who got the old sales email ever get the new one.

**How we'll read your rulings (say if wrong)**
- You approve emails 2-3 once in the sheet, not per person. They go out on day 3 and day 8 (your 10-05 cadence) as replies in email 1's thread.
- The new sales emails go out from new Smartlead campaigns, one per level, named "sales/...". The old ones run out on their own, and live campaigns are never edited.
- If no Live hook and magnet pair fits a level, the batch stops before any spend and names the empty cell.
- The signature stays "Best, Luka", as in your magnet 24 example. Saying who's writing is the job of the hook (H3/H4), not a signature line.
- Where a sheet cell breaks your own rules, we draft a fix for your review instead of asking. The cells today:
  - H1 has no subject
  - H4's example and magnet 10's line say "ai"
  - emails 2-3 are blank for every sales magnet
  - magnet 24's copy cell is empty
  - H1's Criteria cell needs today's 30-69 day rule written in

## 3. Genuine open decisions

### Hooks

**Q1. A firm with no listing: does it stay in sales, or fall to content or podcast?**
- **Why it's open:** two of your rulings disagree.
  - 10-05: a firm we researched and found no listing for falls to content (L4, L2, L1) or podcast L3, through the Fallback column.
  - 10-25: a person gets any Live hook that fits, and H3/H4 "fit everyone".
  - That fallback supplied over half of content L4 picks and about 70% of podcast L3 picks in the Oct 6-19 plans.
- A) The newer rule wins. A no-listing L4/L3 stays in sales on H3/H4 when a Live magnet that doesn't need a listing fits (20, 11 or 16). Content L4 and podcast L3 shrink unless you raise their Share %.
- B) The older rule wins. No listing still goes to content or podcast, and H3/H4 only reach firms that have a listing.
- C) Decide per hook, with a "Needs a listing" column you set.
- **Recommended: A.** It's your newest rule and it keeps sales volume.
- Either way, L2/L1 with no listing still fall back, because every L2/L1 magnet uses {{listing_name}} (10 and 22). Anyone nothing fits falls down the Fallback column as today and is never parked.

### Magnets

- Nothing open here. The only magnet decision left is your parked pick of which go Live (section 2).

### The writing + verifier step

**Q2. Your magnet line: sent word for word, or rewritten by the model each time?**
- **Why it's open:** 10-25 says both "the agent writes email 1 whole, guided by the Copy columns" and "fixed-text magnets are allowed". The sheet has no column saying which. This decides how clean the test results are and how you edit in Attio.
- A) Word for word. The model writes only the hook line, so that it joins your magnet line. You keep editing the hook line in Attio, as you do for podcast today.
- B) The model rewrites both lines every time. In Attio you can only approve or reject, and a reject goes back to the writer.
- C) Decide per magnet, with a "Fixed text" column you tick.
- **Recommended: A.** Your approved words go out, there's less AI slop, and a magnet's results reflect that magnet.
- Note on A: H3/H4 emails become nearly identical. You'd still approve each one, per your rule. Say if you'd rather approve those once per pair.

**Q3. When the verifier fails an email 1, what happens?**
- **Why it's open:** 10-25 says what the verifier reads, not what it does when an email fails. With today's code a held person is never picked again, so a hold loses them for good.
- A) It goes back to the writer once with the reason and gets checked again. It's held only if it fails a second time.
- B) It's held straight away, with the reason shown in your Attio view.
- C) The verifier fixes it itself, as the hook judge does, and code checks it again.
- **Recommended: A.** One retry saves most people, and you never see a failed email.

### After a yes (delivery)

**Q4. What does a yes to a magnet get back, and does it auto-send?**
- **Why it's open:**
  - Today a sales yes auto-sends in about 3 minutes, with the old tour video or call times.
  - 10-25 only says the magnet work happens after a yes.
  - A magnet yes needs real work, like a review summary, a call test or a demo number. The reply pack won't let us promise a date it doesn't hold, and nobody owns delivery.
  - Magnet 24's yes also needs a ready answer to "how?".
- A) A fixed "on it" reply per magnet auto-sends. This needs a new "Reply after a yes" column in the sheet, with a delivery time you set.
- B) Every magnet yes is a Slack draft for your one-tap Send. Claude delivers the desk-research magnets (20, 22, 23) the same day for your review. The product magnet (10) is yours.
- C) The reply offers a call only, and the magnet is delivered on the call.
- **Recommended: B for the first test.** There will be few yeses and each one matters. Move a magnet to A once it has proven itself.

**Q5. An L1 or L2 says yes to a magnet. Do they get it?**
- **Why it's open:** your 10-12 rule says an L1/L2 sales reply always gets the intro ask ("who runs leasing at Pure?") and never an asset. But the sheet's L2/L1 magnets (22, the follow-up texts, and 10, the live demo) were built for them. Both can't hold.
- A) Give them what they said yes to, and ask who runs leasing in the same reply. Always a draft.
- B) Send the magnet only.
- C) Send the intro ask only, as today. The magnet is never delivered.
- **Recommended: A.** It keeps the promise and still reaches the decision-maker.

**Q6. The old tour video: pull it now?**
- **Why it's open:**
  - The sheet marks it Dropped ("not exciting"), and the new 60-90 second video (#12) is still an Idea.
  - Code still sends the old one in four places: on a sales yes, on "send me info", on questions, and in chase touch 2.
  - People finishing the old sequences still reply.
- A) Replace it now with the "hear it call you" demo link (#9, which already exists) everywhere the video is sent.
- B) Keep it until #12 exists.
- C) Send nothing and offer a call only.
- **Recommended: A.** It's a small change, and it stops us sending something you dropped.

### Rollout / test

**Q7. Does only sales move to the sheet, or podcast, advice and content too?**
- **Why it's open:**
  - 10-25 limits the redesign to sales.
  - But the sheet now marks podcast (H6 x 1), advice (H7 x 8) and content (H8 x 7) as Live.
  - Their copy cells are new pitches, not what sends today:
    - podcast: a media pack and "first season"
    - advice: a one-line question
    - content: a {{video_link}} that nothing supplies
  - Read literally, the first batch would rewrite podcast, the one lane that works (7 interested of 205).
- A) Only sales for now. The other lanes keep today's live copy, and their sheet rows are just reference until you move one.
- B) Sales plus podcast L4, once the new path is proven to produce the same words as today's podcast sends and the media pack exists.
- C) All lanes at once.
- **Recommended: A.** It protects podcast, and changing one thing at a time means you can read the sales result.
- Under B or C only: podcast L3 needs a decision too, because magnet 1 is L4 only.

**Q8. Do batches run before sales relaunches?**
- **Why it's open:**
  - No batch can run right now, because the daily totals are blank from Oct 24.
  - Once you set them, the planner parks every sales-slotted person at a firm that has a listing. Sales was 210 of the 388 email slots a day.
  - Today's code never re-picks a used firm (that's your pending bench re-pick call), so those firms never get the new email.
  - The fresh pool is small: 260 firms at 51-250 had never been picked as of 10-23.
- A) Pause new batches until relaunch, meaning your magnet pick plus roughly a week of build.
- B) Run with sales Share % at 0, which is a sheet edit. Those slots go to podcast, advice and content, and the firms get used up there.
- C) Run as is, and accept the parked firms.
- **Recommended: A.** It saves the fresh firms for the new email. The cost is that new podcast L4 and LinkedIn picks pause for that time.

**Already answered by the system, not asked:**
- Piloting on one batch system first: there's one shared switch.
- LinkedIn on the sheet: your wording keeps the new system to email.
- The batch report tables: the plan table builds itself.
- Email 3's subject: it replies in email 1's thread.
- Where hook and magnet ids live: hidden keys in send_vars.
- Whether a referral counts as engaged: it does, by your 10-25 rule.

**Next:** reply with your 8 picks, for example "1A 2A 3A 4B 5A 6A 7A 8A".