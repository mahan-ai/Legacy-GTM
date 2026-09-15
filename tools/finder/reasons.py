"""
The closed reason vocabulary for tools/finder (context/process/e2e-tests.md,
"the law"). Data only, no logic beyond the module constants themselves. A
new way to drop a row means adding the code here first; an unknown code is a
`LedgerError` from `tools/ingest/ledger.py`, not a silent bucket.

CANONICAL SPINE FILE (unit U1, WP3): `FINDER_STAGES` names all five stations
this tool has — roster, rank, convention, finders, verify — and `REASONS`
covers every one of them, not just the finder-vendor waterfall. If another
module in this tool defines its own, narrower reason vocabulary, it is out
of sync with this file and needs to import from here instead — see this
unit's hand-off notes for the conflict found on 2026-09-14.

**The one non-obvious semantic**: a `stop` at `convention` or `finders`
means "no email from this rung", not "this person is done" — the row
continues down the waterfall to the next stage (`convention:no_pattern`
people become the next stage's `arrive`; a `finders` miss just means no
vendor found an address). Only a `verify` stop is terminal for the email,
and even a `verify:catch_all` row still reaches the hand-off CSV — hand-off
writes everyone who passed `rank`, with or without a usable email (process
rule 4 in `context/process/README.md`).

Cross-check against the worked example in `context/process/e2e-tests.md`
§5: convention arrived 250, passed 58; finders arrived 192 (= 250 - 58, the
convention misses flowing straight into the waterfall); verify arrived 100
(= 58 + 42, the convention hits plus the finder hits, verified together in
one pass).
"""
from __future__ import annotations

FINDER_STAGES = ('roster', 'rank', 'convention', 'finders', 'verify')

# Per-stage closed set of reasons a `stop()` may cite. Reasons are prefixed
# by the concept they name, not always the stage name: `finders` stops carry
# `finder:*` codes (singular — CLAUDE.md's "a credit refusal is
# `finder:credits_exhausted`, never `finder:not_found`").
REASONS: dict[str, frozenset[str]] = {
    'roster': frozenset({
        # process rules 2/3: an account already Engaged, Cooling or Blocked
        # skips the roster run entirely; `detail` carries which state.
        'roster:account_not_available',
        # `bare_domain(a.domain)` is None — blank, or a *.ueniweb.com
        # site-builder subdomain, never a company (bake-off 2026-09-10).
        'roster:no_domain',
        # no Attio company LinkedIn page to run the actor against.
        'roster:no_company_linkedin',
        # the next roster run (up to `cap` profiles) would exceed the
        # per-run soft cap.
        'roster:budget_exceeded',
        # the Apify run finished with status != SUCCEEDED (FAILED,
        # TIMED-OUT, ABORTED, ERROR); `detail` carries status + error.
        'roster:actor_failed',
        # the run succeeded but returned zero people (bake-off: 5 of 48
        # accounts covered nothing).
        'roster:empty',
    }),
    'rank': frozenset({
        # blank first or last name after `split_name`.
        'rank:no_name',
        # neither `enrich.target_level(job_title)` NOR the model tail
        # (`tools/ingest/llm.py`, via `rank.classify_tail`) could put this
        # title in a band — bake-off's measured 31% of a roster's titles
        # before the tail existed. Must be a coded stop, never a silent
        # drop (leak #5 in context/process/e2e-tests.md §6). A run with
        # `--no-llm`, no `OPENROUTER_API_KEY`, or a model call that came
        # back empty lands the same rows here, and the report's `llm`
        # block says which of those it was.
        'rank:unclassified_title',
        # `role_type` classified but doesn't map to a function (Finance /
        # Sales & BD / Admin / Other / blank) — no lane it can fill.
        'rank:unmapped_function',
        # this account already holds `per_slice_candidates` candidates in
        # this function/level bucket, all ranked ahead of this person.
        # NOT the dispatch rule: one ACTIVE person per slice is enforced at
        # fill time, where the lane is known (rank.py, 2026-09-15) —
        # `detail` carries the bucket and the limit that cut the row.
        'rank:slice_taken',
        # the account already holds `candidates_per_account` candidates;
        # `detail` carries the limit.
        'rank:over_account_cap',
        # the profile-resolve gate: resolving the remaining picks would
        # exceed the per-run soft cap.
        'rank:budget_exceeded',
        # the resolved `currentPosition[0].companyName` no longer loosely
        # matches the roster company or account name — a leaver, caught for
        # $0.004 (bake-off E6).
        'rank:left_company',
        # the profile-resolve run itself failed and
        # `config['drop_on_resolve_failure']` is true (default false: a
        # failed resolve normally just leaves `linkedin` blank and the
        # person still passes — the convention rung and all three finders
        # run on name+domain, not on a resolved slug).
        'rank:resolve_failed',
    }),
    'convention': frozenset({
        # no learned pattern for the account's domain yet (from Attio's own
        # verified addresses or from this run's finds) — the row still needs
        # an email, so it flows into `finders` next, it does not vanish.
        'convention:no_pattern',
        # a pattern is known but `build()` needs a name part this person
        # doesn't have (e.g. no last name for `flast`).
        'convention:unbuildable',
        # a candidate was built and batch-verified, and the verifier said
        # not valid — station 4 (finders) is this row's next rung, exactly
        # like `convention:no_pattern`.
        'convention:not_verified',
        # the per-run soft cap would be exceeded by adding one more
        # candidate to the batch verify call.
        'convention:budget_exceeded',
    }),
    'finders': frozenset({
        # at least one vendor actually tried this row and missed (a genuine
        # `not_found`) — never given to a row that only ever saw refusals
        # or missing-key rungs, see the two reasons below.
        'finder:not_found',
        # TERMINAL only: the row fell through every configured rung and was
        # refused by at least one available vendor along the way, but no
        # vendor ever gave it a real try. While the row is still walking
        # the waterfall, the SAME code is used as a FLAG (see FLAGS below)
        # on the rung that refused it — that is not this stop, the row
        # keeps going; never counted as `finder:not_found`, because a
        # refusal means "we didn't get to try", not "we tried and missed".
        'finder:credits_exhausted',
        # TERMINAL only: a vendor call errored (network, 5xx, malformed
        # response) — always terminal, unlike a missing key (below).
        # Also used, terminally, when EVERY rung this row reached had no
        # vendor built for it (`detail='no_api_key'`); a row that reaches
        # only SOME missing rungs but gets a real try elsewhere never stops
        # this way — see the matching FLAG for the skip itself.
        'finder:vendor_error',
        'finder:budget_exceeded',
    }),
    'verify': frozenset({
        # the address is undeliverable.
        'verify:invalid',
        # the domain accepts anything — proven by the garbage-address
        # control in `convention.probe_catch_all`, which is the ONLY thing
        # that decides this since 2026-09-15 (a binary "verified" means
        # nothing on such a domain); the row still reaches the hand-off CSV
        # with this state, only the ledger pass is withheld.
        'verify:catch_all',
        # `checked is False`, an `error` field, or no result row at all for
        # this address — vulnv had nothing definite to say, never treated
        # as either valid or invalid.
        'verify:unknown',
        'verify:budget_exceeded',
        'verify:no_api_key',
        'verify:error',
        # vulnv itself said 'valid', but the catch-all control run for
        # this domain FAILED/TIMED-OUT/ABORTED/ERRORed outright — the
        # whole batched run died, so no domain in it got an answer at all.
        # Distinct from
        # `verify:unknown` (vulnv had nothing to say) and never silently
        # folded into a Verified stamp just because the probe map came back
        # empty for this domain; see `convention.probe_catch_all`.
        'verify:catch_all_probe_failed',
    }),
}

# Informational markers. A flag never affects balance() and a row may carry
# several. Every stage key from REASONS is present here too, even when empty
# (Ledger.stage() looks flags up per stage regardless).
FLAGS: dict[str, frozenset[str]] = {
    'roster': frozenset({
        # a URN arrived twice within one account's roster and was dropped
        # before rank ever saw it — rank raises LedgerError on a duplicate
        # arrival, so this can never be a rank-stage stop.
        'roster:duplicate_profile',
        # the actor returned `cap` (or more) profiles — there may be more
        # staff than the cap let through.
        'roster:capped',
    }),
    'rank': frozenset({
        # the profile-resolve run failed and the person was `pass_on`'d
        # anyway with `linkedin` left blank (the default; see
        # `rank:resolve_failed` in REASONS for the opposite, config-gated
        # case where the same reason is used as a stop instead).
        'rank:resolve_failed',
        # the resolve output never joined back to this pick (name join
        # empty, dataset-index fallback not applicable) — the join result
        # is ignored and the person still passes with `linkedin` unset.
        'rank:slug_unresolved',
    }),
    'convention': frozenset({
        # the first person of a domain whose pattern was learned this run
        # (not set when the pattern came from `Account.email_convention`
        # already — that path never calls `learn()`). `detail` carries the
        # learned pattern.
        'convention:pattern_learned',
        # this person's domain probed 'Yes' on the catch-all check — their
        # candidate was built and passed WITHOUT spending a verify credit,
        # leaving the real verdict to station 5.
        'convention:catch_all_domain',
    }),
    # a finder hit at a domain that isn't the account's own (bake-off: 19 of
    # 156 SuperSearch leads came back on an alternate corporate domain).
    # `company_domain` in the hand-off CSV is always the account's domain
    # regardless — this flag is reporting only.
    'finders': frozenset({
        'finder:off_domain',
        # this vendor refused the row (credits/quota) but the row is
        # continuing to the next configured rung, not terminated — see
        # `finder:credits_exhausted` in REASONS for the terminal case
        # (never reached by ANY available vendor with a real answer).
        'finder:credits_exhausted',
        # this rung was skipped because no vendor was built for it
        # (missing API key), but the row is continuing to the next
        # configured rung — see `finder:vendor_error` in REASONS for the
        # terminal case (every rung the row reached was missing its key).
        'finder:vendor_error',
    }),
    'verify': frozenset({
        # this person's domain never got a definite catch-all answer: the
        # garbage-address control (`convention.probe_catch_all`) came back
        # 'Unknown' — vulnv errored, or nothing joined back, on at least
        # one of the three random locals and rejected none of them. The
        # person keeps vulnv's own verdict on their OWN address (Verified /
        # Invalid / Unknown) — a flag, never a stop, because the control
        # failing says nothing about whether their mailbox exists. Distinct
        # from `verify:catch_all_probe_failed`, which is the control RUN
        # dying outright and IS a stop.
        'verify:catch_all_unknown',
    }),
}
