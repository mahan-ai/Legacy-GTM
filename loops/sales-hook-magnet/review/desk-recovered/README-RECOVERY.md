# Desk builder recovery (2026-10-29)
The session scratchpad (/private/tmp/...) was wiped overnight. The Magnet Email Desk builder lived there.
- `email-review/*`: rebuilt by replaying the session transcripts' Write/Edit calls and inline-python rewrites (recover.py). Two late edits did not replay (extract.py `text_of` paragraph fix; one html post-process); build.py was never captured.
- `published-v4.html`: the exact page Luka reviewed for sm-s2-b1 (app.js + template inline; data = the 5 sequences).
- The reviewed DS7 fingerprint set is in evidence/DS7/desk-snapshot-sm-s2-b1-5d05be33abfa.json.
Next: a wave item consolidates this into in-repo tooling; acceptance = send_records reproduces set 5d05be33abfa for sm-s2-b1.
