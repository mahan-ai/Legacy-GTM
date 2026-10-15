# Outreach copy principles — how hooks get written

Set 2026-09-03, after Luka rejected data-recital hooks ("if I looked at their
LinkedIn I would never say that — stalky"). Research pass: Josh Braun's
personalization essays, the Diary of a CEO team's guest process, and three
practitioner guides on making AI copy read human. This is the standing spec
for ALL outreach copy; campaign work starts here.

## The bar

**80% of Bartlett quality at 10× his volume.** DOAC does 20–30-page dossiers
for a handful of guests; we do real-but-timeboxed research per contact
(~5 min of agent work) at ~100 invites/week. Below 80% is spam that burns the
show's name; chasing 100% kills the volume that makes us viable.

## The five rules

1. **Personal beats personalization** (Braun). Reciting scraped facts back
   signals *effort*, not *understanding*. A database compliment is worse than
   none.
2. **Data goes in the selection, curiosity goes in the sentence.** Use what we
   know to *choose* who gets the email; the email itself references what they
   PUT INTO THE WORLD (a post, a talk, an award, a quote) or asks the genuine
   question their situation raises. Never "you manage 10,000+ units across
   four states since 1982."
3. **Confidence must match evidence** — the tier cascade. Verified personal
   artifact → podcast invite. Company-level evidence only → mentorship, spoken
   casually. Nothing found → content-advice, no fake hook. Faking intimacy on
   thin data is the definitive AI tell.
4. **Bartlett's invite test:** the email conveys *what we're desperate to ask
   them*, not *what we know about them*. Guests should feel chosen, not
   targeted.
5. **Coffee register.** Written the way Luka would say it out loud: rounded
   numbers, one imperfect sentence, cheeky over polished. Banned: resume
   recitation, "impressive/masterclass/no small feat", metrics-as-flattery,
   "I hope this finds you well", stacked em-dashes, title-case polish.

## The discovery-verb rule (deep research, 2026-09-03)

Research over X/practitioner sources found the #1 template-tell: **narrating
your research act.** "Came across your interview", "saw your post",
"...caught my attention", "noticed you're" are the literal stock phrases
inside mass AI-SDR tool templates (Alchemail, GTMonly et al. ship them
verbatim). The rule: **the artifact or the person is the subject of sentence
one; your discovering it never is.** "That st michaels veterans project you
talked about..." not "Came across your interview about...". Banned discovery
verbs in openers: saw, read, noticed, came across, caught, stumbled on.

The distilled, reusable version of all copy rules lives in the `human-copy`
skill (`.claude/skills/human-copy/SKILL.md` in this repo; the laptop's `~/.claude/skills` copy links to it) — load it before writing ANY
outreach copy. The 120-phrase AI-tell library (hedges, bridges, marketing
speak, tricolons, "not just X but Y") is condensed there; source:
kompozy.io/brand-voice/banned-words.

## Hard rules from Luka's copy review (2026-09-03)

1. **NO EM DASHES. Ever. The biggest rule.** Use commas, periods, or nothing.
2. **Imperfect capitalization, calibrated.** Sentences still START with a
   capital letter. The looseness applies to proper nouns (hud, st michaels,
   seattle) and mid-sentence "i", plus a light typo here and there. Lowercase
   sentence-starts read broken, not casual (Luka, 2026-09-03).
3. **Opener variety is mandatory.** Never let hooks in a batch share opener
   constructions ("Read that... / Saw your..."). Rotate: direct statement
   ("You bought..."), the artifact as subject ("That flat fee post..."),
   "Noticed / Came across / Caught", "From what i understand", a compliment
   opener. One construction per batch.
3. **Simple beats clever.** "pretty cool that perspective you have on talent
   beats tools. i tend to hear a lot of techie PMs not being able to say that"
   over any polished phrasing. If a sentence is hard to read aloud, cut it.
4. **Never force meaning onto a trivial post.** "That shoutout tells you a lot
   about how a team runs" reads sleazy and over-effortful. A BBQ post is a BBQ
   post. If the artifact is thin, use the AI-thoughts angle instead.
5. **Banned phrases:** "that story stayed with me" and anything else nobody
   says out loud.
6. **The transition IS the invite.** Story found: "would you like to expand on
   that on my podcast?" No story: "curious what you make of AI in property
   management, would love your take on my podcast."
7. **The podcast is about AI in property management.** Operators talking about
   what AI actually changes on the ground. Their stories are a way in, not the
   subject. Copy leans AI.
8. **Never a company's full name, in any email (Luka, 2026-10-12).** "PLEASE
   NEVER USE THE ENTIRE COMPANIES NAME!!! THIS SHOULD BE just 'leasing at
   Atrium'". The name people say: "Atrium", never "Atrium Management
   Company". Fast reply enforces it in code (`reply_text.fix_company_names`);
   hooks already never name the company (`judge:company_named`).
9. **Problem first, then the solution, persona-specific (Luka, 2026-10-12).**
   "here we need to lead with the problem. then offer our solution. just
   telling them a solution isnt good enough. this should be the case across
   the board ... the problem should be perosna specific, not generic." Every
   email that offers what we do: their problem (the one a person in their
   seat has), then our solution, then the ask:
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
   One plain line from their seat or a question, never a lecture. The same
   map is in `human-copy` rule 13 and the reply agent's sales playbook.

## The review loop (Luka's choice, 2026-09-04: in Attio, not sheets)

The research swarm writes drafts straight onto the person record:
`outreach_track` + `outreach_hook` (working copy) + `outreach_evidence`
(finding + source). Luka reviews in an Attio view (filter by track), edits
hooks inline, blanks the bad ones. Before dispatch: diff his versions against
the batch's draft snapshot (`data-hook-drafts-<batch>.json` beside this file),
turn every edit into a `human-copy` rule, redraft blanks. Nothing ships
undiffed; Attio's hook field is the working copy, so a batch is draft until
Luka has touched it and said go.

## The pre-send check (every batch)

Would Luka send this from his own account? Is the referenced thing real and
citable? Would the recipient understand why we chose *them*? Would we be
comfortable if two recipients in the same market compared their emails?

## Volume doctrine per track

- **Podcast** ~15/day cap: every invite backed by a researched, citable
  personal artifact; batch-approved by Luka; no findable presence → demote.
- **Mentorship** ~100/day: company-level evidence, casually phrased.
- **Content advice** ~200/day: the honest-at-scale catch-all; no hook needed.

Sources: joshbraun.com (Killer First Lines, "personal beats personalization",
signal-vs-noise) · podcastbusinessjournal.com Bartlett interview · Daily Star
Bartlett research-period interview · omentir.com prompt-constraints guide ·
experimentoutbound.com coverage-tier architecture · unifygtm.com human-signal
check.
