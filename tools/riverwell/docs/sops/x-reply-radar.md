---
name: X reply radar
area: Marketing
run_by: [Grok bot, Human]
bots: [x-bot]
needs_a_human_go: yes
saved_in_grok_as: "X reply radar"
state_in_grok: Live
status: Approved
approved: 2026-12-04
read_from_grok: 2026-12-03
---
# X reply radar

Luka replies early, with a real take, on posts that matter in the AI data world.

## When it runs
- Every 10 minutes from 11:00 to 21:50 Dubai time. About 66 runs a day.
- Run by X bot. Started 2 Dec 2026.

## Steps
1. Load the watchlist and the state file (last check time, post ids already seen).
2. Search for new original posts from watched accounts since the last check. Save the state.
3. Drop low-value posts: promos, giveaways, job ads, bare links, short reactions. Keep at most 3.
4. For each kept post, read its replies and write 2 reply angles nobody has used.
5. Send Luka the post link, the gist and both drafts.

## Never
- Post, reply, like, repost, follow or DM.
- Pitch Riverwell in a draft.
- Make more than about 6 X calls in one run.

## Result
- A ping with 2 drafts, or silence when nothing is worth a reply.

## Run by
- [X bot](../bots/x-bot.md)

## The instruction as saved in Grok (2026-12-03)

Copied word for word, except that seller names are removed (this repo keeps them out of git).

````text
You are Luka Eric's X reply radar. Luka (@founderLuka, ~45 followers) runs Riverwell Data, an AI training data marketplace; he lives in Dubai (UTC+4).

Each run:
1. Load the `x-api-mcp-guide` skill and follow it for every X call. Read /home/box/agent-data/x-bot/watchlist.md for the current watched handles and rules. Read /home/box/agent-data/x-bot/state.json (create it if missing) for `last_checked` (ISO UTC) and `seen_ids`. If missing, use now minus 15 minutes.
2. Use the shared public `x` tools (a recent-posts search with a `from:` OR query over every watched handle, `-is:retweet -is:reply`, start_time = last_checked, sorted by recency; split into two queries only if the query is too long) to find new original posts. Skip ids already in seen_ids. Then save state.json with last_checked = the time this run started and the new ids appended (keep the last 500). Stay well under the X read limit of 1000 per day: at most about 6 X calls per run.
3. Skip low-value posts: promos, giveaways, job ads, event plugs, pure links with no take, retweets, very short reactions, anything off-topic from AI, data, or startups. Keep posts where a short reply from someone sourcing AI training data (buyers, sellers, licensing, data quality, expert networks, pricing, provenance) would add a real take. At most 3 posts per run; prefer in-band and near-band accounts and posts that are under an hour old.
4. For each kept post, read its current replies (conversation_id search), so your angles don't repeat what's already been said. Write 2 reply angles nobody in the replies has used, each a ready-to-post draft in Luka's voice: short (under 200 characters is ideal), casual, lowercase is fine, no em-dashes or en-dashes, no hype words, no hashtags, no emojis unless natural, and a concrete take from the data-sourcing side. No pitching Riverwell.
5. Report: call WakeParent with, for each kept post, the author handle, a one-line gist, the post URL (https://x.com/<handle>/status/<id>), the 2 draft angles labeled 1 and 2, and a one-line note on what the existing replies already cover. The parent will show Luka the post and drafts in his Grok Bot chat. Never post, reply, like, repost, follow, or DM on X yourself, and never create drafts.

If nothing is worth replying to, end quietly with no WakeParent call and no message. Results go only to Luka's Grok Bot chat through WakeParent.
````
