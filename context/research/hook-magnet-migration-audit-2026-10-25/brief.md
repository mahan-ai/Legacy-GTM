**Why it might go wrong: the short answer**

- The sheet was written for sales, but most of its rules don't say "sales only". Read literally, they would rewrite or switch off podcast, content and advice on day one.
- Three things can't change for those lanes: which lane a person goes to, the exact words sent, and who approves them. Today the planner, the fixed Smartlead copy and the approval lock handle these. The new mechanism takes over all three unless we fence it in.
- Reply rates can't prove "no change". Podcast's 7 of 205 is too small a sample to show even a halving for about 100+ days. So "no change" has to be guaranteed by how it's built, and checked with a word-for-word test before each lane moves.
- **Your next action:** the 4 calls in section 4. They block any non-sales lane from moving.

Evidence key: **Strong** = checked twice in code, the sheet and real data. **Medium** = the code is confirmed, but it only bites if it's built a certain way.

---

**1. Top risks, ranked**

1. **People cross lanes.** **Strong**
   - Why: the sheet splits each person evenly across every Live hook that fits, with no lane filter. H8 (content) fits every L4, L2 and L1, and H6/H7 use the same research. So researched L4s would go about a third each to podcast, advice and content, instead of today's 20/20/10 shares. Every L2 and L1 goes to content. A mentorship L4 can get a podcast invite inside the mentorship campaign. The reply agent then answers with the wrong playbook and calendar link, and the Batches tab credits the wrong lane.
   - Fix: the planner picks the lane, as today. The sheet only picks hook and magnet inside that lane.

2. **The sheet doesn't hold today's live copy.** **Strong**
   - Why: the magnet 1/7/8 lines are new pitches (clips, a backlink, "first season", "Just say yes"). Even the "Old copy (v1)" column isn't what sends today.
   - Emails 2 and 3 are blank, so these lanes lose their step 2. One of podcast's 7 engaged replies came after step 2.
   - There's one subject per hook, so podcast L3 loses "one of my first podcast guests?" and the content subjects collapse to "AI content for operators (live)", with "(live)" possibly sent as written.
   - The rule "email 1 never says ai" clashes with all 293 podcast email 1s sent, which all say AI.
   - One whole-email variable also ends the Smartlead A/B test behind 7 of 205.
   - Fix: a "fixed text" mode for these lanes (section 2).

3. **Today's statuses switch lanes off.** **Strong**
   - Why: content's magnet 7 is "Partly built (academy)" and advice's magnet 8 is "Idea". The rule is "only Live rows get used", so both lanes send nothing.
   - Magnet 1 allows L4 only, so podcast L3 (Live at 10%, 78 picks Oct 12-19) gets nobody.
   - Fix: a check before every batch. Every Live planner row needs a Live hook and a Live magnet for its level, or the batch stops and names the cell.

4. **Approval goes blind to a new email variable.** **Strong on the code, Medium on whether it happens**
   - Why: the approval lock only looks for {{outreach_hook}} and the four listing fields. If the body becomes {{email_1}}, it skips the lock. Review also skips it, so you never see it, and it sends unapproved.
   - Fix: any new email-1 field goes under the same lock as the hook, with a test that a draft gets held.

5. **Content gets a writer and an approval queue it never had.** **Strong**
   - Why: today content is fixed text that sends by itself. The new rules ("agent writes email 1", "Luka approves every email") have no exception for content.
   - Content was the #2 email lane (34 sends on 10-12), so its volume would hang on your approval speed.
   - Magnet 7 also needs a {{video_link}} that nothing supplies.
   - Fix: a no-hook lane is filled by code. No model, no per-person approval, unless you rule otherwise.

**Also real, lower:**

- **The sales fallback quietly feeds content and podcast L3.** **Strong**
  - Accounts with no listing fall back from sales to these lanes. That supplies 57% of content L4 picks and 71% of podcast L3 picks.
  - If redesigned sales stops needing listing research, those lanes shrink by about half and about two thirds.
  - Fix: your explicit call before sales relaunches.
- **LinkedIn shares the same hook field.** **Medium**
  - If email 1 is stored in outreach_hook, LinkedIn podcast and mentorship messages carry a whole email. The LinkedIn queue also auto-approves it.
  - Fix: outreach_hook stays the bare hook.
- **Names.** **Medium**
  - The sheet says "Advice" and the code says "mentorship". Mentorship and content campaigns both end in "/advice".
  - Renaming campaigns breaks the memory of who already got which offer, the reply agent's lane detection and the Batches tab counts.
  - Fix: one alias map. Keep campaign names.
- **Editing live campaigns breaks 188 people mid-sequence.** **Strong**
  - Those leads don't have the new field.
  - Fix: never edit the 6 live campaigns. Build new ones and let the old ones drain.
- **Swapping the judge for a reader-style verifier.** **Medium**
  - Today the judge holds bad people (46 in October: off-ICP, left, deceased) and rewrites hooks (146 of 519).
  - A whole email always fails the judge's length and opener checks, and a podcast pick that fails gets dropped to mentorship.
  - Fix: keep the judge on the hook. Add the verifier as a second pass, logging only at first.

---

**2. Design rules the new mechanism must follow**

1. **Lane first, then hook.** The planner's Share % picks the lane. The sheet chooses hooks and magnets only inside that lane. One map: Podcast = podcast, Advice = mentorship, Content = content. Any value not on the map stops the batch.
2. **"Fixed text" mode for podcast, content and advice.**
   - The model writes only the hook (podcast and advice), exactly as today.
   - Code pastes today's live body word for word: both A/B variants, the subject for each level, step 2, no step 3, day 0 and day 3 timing.
   - Sheet rules like "no ai", "~40 words" and "subject from hook" get an "Applies to: Sales" tag.
3. **Same approvals as today.** Podcast and advice: your approval of the hook. Content: none per person. Any new email field sits under the same approval lock.
4. **Don't touch what other systems read.**
   - outreach_hook stays the bare hook, because LinkedIn reads it.
   - Campaign names and copy-angles stay as they are.
   - Live campaigns are never edited in place.
   - The mechanism acts on email picks only.
5. **Record and freeze.**
   - Store hook id, magnet id and variant on each person's enrollment.
   - Snapshot the sheet once per batch round, with a fingerprint logged, so a mid-round edit can't split a round.
   - Strict status values (Idea / Live / Dropped only). If the sheet can't be read, the batch stops.
   - One shared code module for both batch systems (Claude Code and Cursor).

---

**3. Parity test before switching each lane**

Run it per lane and per level, dry only:

1. **Words match.** Rebuild every past send in that lane from the same inputs (name, stored hook, variant). Subject, email 1 and step 2 must match exactly, with zero differences. Podcast sends are already on file. Content and mentorship need a read-only pull first.
2. **Routing matches.** Replay the frozen Oct 12-19 batch plans through the new path. Same person, same lane, same campaign, same counts per level.
3. **Locks match.** A podcast or advice pick with an unapproved hook is held. A content pick sends as it does today, or is held only if you've ruled that.
4. **Smartlead setup matches.** The campaign check shows 0 differences in steps, timing and senders.
5. **Two shadow batches, then a tripwire.** Two dry batches with the differences reviewed. After go-live: if podcast L4 hits 110 sends with 0 engaged replies, stop and roll back. That's the earliest point a collapse is statistically visible.

---

**4. What should NOT move yet (your calls)**

- **Content:** don't move. Magnet 7 isn't Live, it needs a video link nobody supplies, and you haven't ruled whether content now needs per-person approval.
- **Advice (mentorship):** don't move. Magnet 8 is an "Idea", and making it Live changes the ask from 20 minutes to a one-line question. The reply playbook still promises the 20 minutes.
- **Podcast L3:** don't move. Magnet 1 is L4 only. Your call: let magnet 1 cover L3, or retire the L3 row (0 human replies of 88).
- **Podcast L4:** closest to ready, but only after the parity test passes. Note that the reply playbook has no answer for clips or backlinks if the new magnet line ever ships.
- **Before sales relaunches:** decide the fallback chain. Either keep it on purpose, or cut it and raise content and podcast L3 shares to their real rates (about 23% and 28%). Either way it sets those lanes' volume.

Everything here was done read-only. No file was written, and nothing went to Smartlead, Attio, Sheets, Slack or Convex. I re-checked the key code lines just now: `tools/ingest/preflight.py:1027`, `tools/ingest/dispatch.py:434` and `:2008`, `tools/ingest/review.py:247-249`, `tools/ingest/reply_agent.py:655` and `context/strategy/campaign-copy-2026-10.md:642,690,756`.