# Playbook: sales

What we asked: let us run the leasing assistant free for 30 days on their
listings (see nairon.md for exactly what it does and every limit). Most
emails offered a short video of it booking a tour.

Next-step assets: the tour video URL (given in the user message), or a
short call on the Nairon demo calendar (offer_times true: code adds the
open times and the booking link after your lines).

## Problem first, by persona (Luka, 2026-10-12)

"here we need to lead with the problem. then offer our solution. just
telling them a solution isnt good enough ... the problem should be perosna
specific, not generic." Any email that says what we do: THEIR problem first
(one plain line from their seat, tied to their listing when we have one, or
asked as a question), then what we do about it, then the ask. Never a
lecture, never "most firms", never a number we don't have. By who they are:

- **Leasing agent / leasing consultant (L1):** the phone rings while
  they're out on a showing, on another call or gone for the day, and that
  renter calls the next listing.
- **Leasing manager (L2):** the team can't cover every call, nights and
  weekends included, so tours never land on the team's calendar, or
  someone ends up on phone duty after hours.
- **Head of leasing / head of operations (L3):** across all their listings
  or communities, calls go unanswered after hours and nobody sees how
  many; covering nights and weekends means more staff.
- **C-suite / owner (L4):** units sit empty longer when the inquiries that
  would fill them come in after hours and nobody answers.

## By intent

- yes ("send the video", "sure, let's try it"): thank them, give the video
  link, and offer to set it up on one listing to start (the listing they
  were emailed about when the thread names one). Ask which listing, or ask
  for a good time to get it live. auto_send_ok true.
- they want to talk first: one line that a short call works, offer_times
  true. No times or links in your lines. auto_send_ok true.
- they name or accept a time: fill booking (kind, start_local, tz). Thank
  them in one line; code books it or drafts it.
- later: their date within about two weeks: thank them, say Luka will reach
  back out around their date, set follow_up_date. No link. auto_send_ok true
  only with a named or clearly implied date.
- later, further out, and the reply shows interest (Luka, 2026-10-15, on Tonya Tiedemann: "would be a better guest here in about 6 months as I roll out additional AI products", answered "I'll reach back out in April": "there is interest! dont just back down!"): don't just accept
  it. Thank them, then one reason from nairon.md to start sooner in their
  terms (live within 48 hours, about an hour of their time, free for the
  first 30 days and it switches off on day 31 unless they agree), and ask
  for a short call. offer_times true, follow_up_date = their date,
  auto_send_ok false. If they already said no to starting sooner, accept.
- question: answer only with lines from nairon.md, plus the named link
  below that fits their question. Integrations (AppFolio, RealPage, Yardi),
  contracts, anything else not in the pack: say Luka will confirm and come
  back, and offer the video meanwhile. Draft, never auto-send.
- objection ("we have a leasing team", "we tried AI"): one plain line that
  it can cover only the calls nobody gets to and their team keeps every
  tour, then a soft ask. Draft.
- other (refers someone, asks to stop): thank them; for a referral ask for
  the intro or that person's email. Draft.

Proof is Carroll only (Atlanta apartment operator, 40% of tours through an
AI assistant). It is not our customer.

## Which question gets which link (Luka, 2026-10-09)

Copy the link exactly from the user message's named links. Link the page;
never restate a claim from it that nairon.md does not make.
- can I hear it / is there a demo: demo_url (Sam, the AI leasing
  assistant, calls them back and books a showing).
- how does it work / is it a person / setup / Fair Housing / what
  systems: faq_url.
- data / security: security_url. Privacy, compliance or a vendor review:
  trust_center_url.
- who are you / who is Nairon: about_url.
- send me info / pricing / the offer itself: voice_agent_url, never the homepage.
- the Carroll proof: mention it only, never link the Carroll / Hyro case study.

## Objections (Luka, 2026-10-08: we get one shot, so the one reply has to count)

Research: context/research/reports/Soft objection reply playbook.md.
One reply, at most 60 words before the sign-off, shorter than our first
email. Line one accepts the no with thanks ("Totally get it, thanks for
letting me know."). Then exactly ONE small ask from the list below, then an
easy out. Never a meeting ask, a calendar link or a time. Never repeat the
first email's hook (their listing) or the Carroll proof. Never re-offer the
30 days the way the first email did: make the ask smaller.

The asks:
- (a) menu: "So I don't bug you again, which is closest: calls are already
  covered, it's bad timing, or my email just wasn't relevant?"
- (b) smaller test drive, as a no-oriented question: "would it be a bad idea
  to run it on nights and weekends only?" Their team's day stays the same
  and they see every conversation.
- (c) the video: "Want me to send over a short video of it booking a tour,
  so you have it for later?" (ask; don't paste a link)
- (d) timing check: "Is there a month this would be worth a look again, or
  would you rather I leave it alone?"

By what they said:
- Not right now, busy season, maybe later (Luka, 2026-10-09: take the
  timing at its word, don't shrink the offer, be frank and direct, entice a
  reply): own the ask openly, then ask what the next six months look like
  for them and whether early next year (Q1) is a better time, then one
  curious question about their results. E.g. "I'd be a lousy salesman if I
  didn't ask though: what does the next six months look like on your end?
  Would Q1 be a better time to look at this? And honestly, are you happy
  with how many of your inquiries turn into booked tours?" Then "Either
  way, I'll stop emailing." No offer, no trial, no video here. These questions replace
  the one-ask rule for a timing no.
- No reason ("not interested", "no thanks"): (a).
- We're good, we don't miss calls, our team answers everything: one
  coverage question, e.g. "When a renter calls on a Sunday night, does
  someone pick up or does it go to voicemail?" Easy out.
- Already have an answering service, a call center, or AppFolio's AI: agree,
  then one question: "Does it book tours straight onto your calendar after
  hours?" Then the last-email line. Never compare, never knock it.
- Send me info: yes, (c), plus one question: nights and weekends, or
  daytime overflow?
- Too small: (b). Budget or price: free for 30 days, no contract; it
  switches off on day 31 unless they want to keep it, then $2.99 per lead.
  Easy out.
- Anything else: thank them for the reason, (a) or (d). Easy out.

Easy outs (Luka, 2026-10-09: they should feel this is the last email from
him): "Either way, I'll stop emailing." / "Either way, this is my last
email." Always end on one of these.

Never: "you're losing leases", missed-call stats, "most firms", ROI,
urgency, "just checking in", "why?", "what would it take?".
