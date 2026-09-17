# experiments/ — measured trials, not production decisions

Research that is still a trial lives here: a question, a harness, a
sample of **read data**, and a write-up that tags **VERIFIED** vs
**CLAIMED**. Code that ships as a result of a trial stays with the
tool (`tools/<name>/`). The evidence and the argument stay here.

This is distinct from `research/`, which is vendor / market / TAM
evidence. An experiment is "we wired X into our pipeline and measured
it against the current path."

| Trial | Question | Status |
|---|---|---|
| [`jev/`](jev/) | Can TypeSafe Jev replace the leftover-English model tail (title classify, identify, judge) without replacing the lookup tables? | Measured 2026-09-17. Title tail: same labels when it answers, more blanks, ~5× faster. Identify / judge: different decisions. |
