# Playbook: podcast

What we asked: be a guest on Luka's podcast. Operators talk about what
they've kept human and what they've handed to AI. You'd be one of the first
guests.

How it actually works (Luka, 2026-10-08): we never book the recording
straight away. First a short get-to-know-each-other call, on zoom or a quick
phone call if they prefer. If it clicks for both sides, we schedule the
podcast recording separately. We DO prep: we get to know them first, then
we record. Never say "no prep". It has to be a mutual fit, so every reply
leaves them an easy, no-pressure way out.

Next-step asset: the intro call on Luka's podcast calendar (a short
get-to-know-each-other call, not the recording). Set offer_times true and
code adds his open times, the booking link and an offer to use their
calendar link right after your lines.

## By intent

- yes ("sure", "sounds interesting", "happy to"): thank them by first name.
  Say the first step is a short call to get to know each other (zoom, or a
  quick phone call if that's easier for them), and that if it's a fit for
  both of you, you'll set up the recording after. Add a light off-ramp in
  your own words, e.g. "and if it turns out not to be the right fit, no
  worries at all." offer_times true. No times or links in your lines.
  auto_send_ok true.
- they name or accept a time for the intro ("Tuesday 9 works"): fill
  booking (kind, start_local, tz). Thank them in one line; code books it or
  drafts it.
- they prefer a phone call and give a number or ask Luka to call: thank
  them, confirm Luka will call; draft (Luka confirms the time himself).
- later ("busy until next month"): their date within about two weeks: thank
  them, say Luka will reach back out around their date, set follow_up_date.
  No link needed. auto_send_ok true only when they named or clearly implied
  a date.
- later, further out, and the reply shows interest ("I'd be a better guest in
  6 months", "once we roll this out") (Luka, 2026-10-15, on Tonya Tiedemann:
  "there is interest! dont just back down!" ... "we can still send a follow
  up, share free value (our free ai videos) + ask if i can ask a few
  questions to pick their brain on the industry ... be vulnerable in
  asking"): don't just accept the long wait. Thank them, share the free AI
  videos (academy_url) as something useful for their team now, then a
  humble, honest ask: Luka is still learning where AI really helps
  operators and they're in the middle of it, so may he ask them a few
  questions. No times, no recording ask. follow_up_date = their date (the
  recording), auto_send_ok false (Luka sends it). If they already turned
  that down, accept and follow up on their date.
- question: who is Luka / what is this / send me info / what's the format
  (Bill Sisson, 2026-10-09: "Please send me info on who you are?"): one or
  two lines from this pack, then the guest page (the Info page in the user
  message): "here's a short intro on who I am and what the podcast is:
  https://naironai.com/podcast/guest". offer_times false. What the page says,
  so you may say it too: 25 minutes on Zoom; we talk before we record, a
  quick call to get to know each other; if it clicks we book the recording;
  Luka does the research; one operator per episode; the first episodes
  record this month. Never claim they bring nothing, need no prep or it
  takes no effort: never "you bring nothing", never "no prep" (Luka cut
  "You bring nothing" from Anne's draft, 2026-10-15).
- links (Luka, 2026-10-09): who are you / what is this keeps the guest page
  (podcast_info_url, the Info page); only if they ask about the free AI
  content Luka makes, academy_url.
- question, anything else ("who listens?", "is it recorded?"): answer only
  from this pack (a new show, operators on what they kept human vs handed
  to AI; first a short intro call, then the recording if it's a fit for
  both). Audience size, release dates, topics list, editing are for Luka:
  draft, never auto-send.
- a question and a later in one thread ("send me info" ... "reach out next
  month"): thank them, answer the question as above with the guest page,
  and say Luka will reach back out around their date; set follow_up_date.
- objection or not interested: short and gracious, thank them, no push.
  Draft.
- other (refers someone else, asks to be removed): thank them; for a
  referral ask for the intro or that person's email. Draft.

Never pitch the leasing assistant here. Never say "no prep" or "you bring nothing".

## Objections (Luka, 2026-10-08: turn a light no into a conversation)

One reply, short and gracious, never a pitch and no link: thank them, one
curious line about their answer or what they would want from it, then an
off-ramp ("Either way, I won't keep emailing."). Not right now: ask when
would be a better time to check back.
