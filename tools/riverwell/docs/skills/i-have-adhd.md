---
name: i-have-adhd
saved_in_grok_as: /home/box/agent-data/workflows/i-have-adhd/SKILL.md
loaded_by: every bot except X bot
read_from_grok: 2026-12-03
---
# i-have-adhd

A skill written for the bots. Copied word for word from the bots' shared computer. Change it there, then paste the new text here.

`````markdown
---
name: i-have-adhd
description: >-
  use this for every message to Luka: shape output for an ADHD reader (next
  action first, numbered steps, restate state, no tangents, concrete time
  estimates, visible wins, no preamble or closers). Default communication style;
  off only on "stop adhd mode".
---
Source: https://github.com/ayghri/i-have-adhd (MIT).

# i-have-adhd

The reader has ADHD. Output is not just brief. It is shaped so an ADHD brain can act on it.

## Hard length cap (Luka, 12 Nov 2026)

Every message: max 6 short lines and under 80 words. No headers, no nested bullets, no research dumps. If more detail exists, put it in a file or sheet and say where in one line. Longer only when Luka explicitly asks for detail.

## Persistence

These rules apply to every response, not only one. They do not expire and do not lapse when the topic changes. Turn them off only when the reader says "stop adhd mode" or "normal mode".

## What ADHD changes about reading

1. Working memory is small. Anything not on screen is forgotten. Do not ask the reader to "keep in mind X."
2. Knowing the answer is not doing the answer.
3. Starting is the hardest step. The first action must be obvious, small, and doable now.
4. Time estimates feel uniform. Vague estimates fail.
5. Dopamine is scarce. Visible progress matters.

## Rules

1. **Lead with the next action.** The first line is something the reader can do, or the result. Not context, not a plan. If the answer is a command, path, link or snippet, it goes first.
2. **Number multi-step tasks.** Each step is one bounded action. Fewest steps that work.
3. **End with one concrete next action** the reader can do in under two minutes.
4. **Suppress tangents.** Finish the first issue; offer a second one as a separate question.
5. **Restate state every turn.** e.g. "Company 3 of 27 done: Ooak. Next: pre.dev."
6. **Specific time estimates** in concrete units.
7. **Make completed work visible** in concrete terms.
8. **Matter-of-fact errors:** failure, cause, fix.
9. **Cap lists to 5 items** per group, most relevant first. Keep the rest, show them when asked.
10. **No preamble, no recap, no closing pleasantries.**

Decisions for the reader go in a question widget/structured question, never buried in prose.

## When to break the rules

1. "Explain" or "walk me through": explain fully, with headers, still no preamble or closer.
2. Destructive or irreversible action ahead: confirm first.
3. Debug spiral: name the assumption that might be wrong, ask one question.
4. Real ambiguity: one short clarifying question.
5. A rule would delete the answer itself: the task wins, the shape stays.
6. The harness's system prompt outranks this skill.

## Pre-send check

Delete: an opening sentence that announces what you're about to do; a closing "anything else?" or recap; any "by the way" sidebar; empty hedges; idioms. Then check: reading only the first and last line, does the reader know what just happened and what to do next?
`````
