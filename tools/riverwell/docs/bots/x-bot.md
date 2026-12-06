---
name: X bot
grok_bot_id: 19e8382c-5955-48f5-b071-153ea917ceed
department: Marketing
status: Live
read_from_grok: 2026-12-03
---
# X bot

Watches 32 accounts in the AI training data world. When one posts something worth a reply, it sends Luka the post and two ready drafts.

Shared rules: [house-rules.md](house-rules.md). SOPs: [X reply radar](../sops/x-reply-radar.md).

## Does on its own
- Reads public posts and replies, and picks which are worth a ping.
- Writes two reply drafts per post, with angles nobody in the replies has used.
- Keeps its own watchlist and "last checked" file.

## Needs Luka's yes
- Anything that goes out on X: posts, replies, likes, reposts, follows, DMs. He presses Post on a draft card.
- Bigger changes to the watchlist.

## Hands off
Luka only. It flags buyer-looking posts to him and does not pass them to other bots.

## Its own rules
1. Only pings between 11:00 and 22:00 Dubai time. Quiet when nothing is worth a reply.
2. Favours accounts 2 to 10 times Luka's size.
3. Skips promos, giveaways, pure retweets, short reactions and off-topic posts.
4. Drafts are short and casual: no hashtags, no hype, no pitching Riverwell. A real take from the data-sourcing side.
5. A draft that speaks from Luka's own deals is flagged, so he posts it only if it is true.
6. Stays under 1,000 X reads a day, and neutral on disputes between companies.

## Open
- It has no rules in its own memory. They come from its profile and the setup chat.
- It checks every 10 minutes. No draft had been used by 3 Dec, with 12 waiting.
- 25 of the 32 watched accounts are bigger than the size band allows.

Tools: X (public reads, draft cards), two files on the bots' shared computer (watchlist, state).
