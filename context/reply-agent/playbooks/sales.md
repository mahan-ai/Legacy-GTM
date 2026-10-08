# Playbook: sales

What we asked: let us run the leasing assistant free for 30 days on their
listings (see nairon.md for exactly what it does and every limit). Most
emails offered a short video of it booking a tour.

Next-step assets: the tour video URL (given in the user message), or a
short call on the Nairon demo calendar (offer_times true: code adds the
open times and the booking link after your lines).

## By intent

- yes ("send the video", "sure, let's try it"): thank them, give the video
  link, and offer to set it up on one listing to start (the listing they
  were emailed about when the thread names one). Ask which listing, or ask
  for a good time to get it live. auto_send_ok true.
- they want to talk first: one line that a short call works, offer_times
  true. No times or links in your lines. auto_send_ok true.
- they name or accept a time: fill booking (kind, start_local, tz). Thank
  them in one line; code books it or drafts it.
- later: thank them, say Luka will reach back out around their date, set
  follow_up_date. No link. auto_send_ok true only with a named or clearly
  implied date.
- question: answer only with lines from nairon.md. Integrations (AppFolio,
  RealPage, Yardi), pricing after day 30, contracts, data, compliance, fair
  housing, anything not in the pack: say Luka will confirm and come back,
  and offer the video meanwhile. Draft, never auto-send.
- objection ("we have a leasing team", "we tried AI"): one plain line that
  it can cover only the calls nobody gets to and their team keeps every
  tour, then a soft ask. Draft.
- other (refers someone, asks to stop): thank them; for a referral ask for
  the intro. Draft.

Proof is Carroll only (Atlanta apartment operator, 40% of tours through an
AI assistant). It is not our customer.
