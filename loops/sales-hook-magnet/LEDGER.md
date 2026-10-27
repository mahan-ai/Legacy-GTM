# LEDGER: sales-hook-magnet (one line per item outcome: item | outcome | evidence ref | why, if failed)

Step 0 base commits (F1.1, F1.9, F1.10, F1.11 part, F1.4, F25.1) | done (earlier session) | a558717d, 3a43e75b, d03cba27, pre-loop-prod 58e180d3 | -
BASE-0 suite pin (F21.5) | done | 5f89f221 (14 labels, vitest 1328/0) | -
chase baseline | done | 64693a50 | -
DS1 checks 1-10 | pass | evidence/DS1/checks-1-10.txt | -
W0c sheet_compare.py (F2.7) | PASS, retried | cdaa9b05, merged ea6bf239 | -
W0d digest.sh (F26.1) | FAIL | ae048d48 | verifier: loose expect regexes give false PASS, F26.2 recheck calls digest.sh recursively, rollback drift ancestor check wrong, F21.8/F10.6 inverted; fix worker stalled 6x (Mac suspended)
Wave 1 W1 W2 W4 W5 W6 W7 | FAIL (never reached a verifier) | none (partial work uncommitted in ../gtm-hub-W*) | all 6 builders killed by the 3-min stall watchdog 6x each: Mac on battery kept suspending; coordinator brief also allowed 10-min commands. Fixed in shm-wave-v2.js (resume from disk, commit per deliverable, <90 s per call)
PROBE-0 | 1 PASS, 2 partial, 3 PASS, 4 pending D14, 5 PASS | evidence/PROBE-0.md | paused Google leads' reply webhooks fired ~59 min late (window 15 min)
## BLOCKED: waiting on Luka for D14 (+ machine awake) — see conversation 2026-10-27 ~05:10 UTC
PROBE-0 lines 2 and 4-outbound | PASS | evidence/PROBE-0.md (dev_relay http 200; both outbound in-thread) | -
Wave 1 relaunch on shm-wave-v2.js (restart-safe) + W0d rerun | running | wf_abf29c73-8f1, wf_be38f4c1-86b | -
