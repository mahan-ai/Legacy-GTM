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
        # TERMINAL only: no vendor ever answered this row. Every call it
        # got errored (a transport failure, a non-2xx such as Prospeo's 400
        # INTERNAL_ERROR, an error body, a malformed response; detail = the
        # last one, `<vendor> http_<status>: ...`), or every rung it reached
        # had no vendor built for it (`detail='no_api_key'`). Since
        # 2026-10-08 an error falls through to the next rung like a
        # refusal, so a row that gets a real answer elsewhere never stops
        # this way; see the matching FLAG for each errored or skipped rung.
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
        # vulnv said 'invalid' on an address a VENDOR found, at a domain
        # whose control said accept-all ('Yes') or could not settle
        # ('Unknown'): there vulnv's 'invalid' is a guess (it called 28 of
        # 28 garbage addresses at accept-all domains invalid, 2026-10-08),
        # so it never overrules the vendor. Graded 'Unknown', never
        # 'Invalid', and the contact step writes no lockout for it
        # (bug sweep 2026-10-09 #10).
        'verify:invalid_on_catch_all',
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
    # regardless — this flag is reporting only. (One in another country is
    # not kept: `finder:foreign_domain` below.)
    'finders': frozenset({
        'finder:off_domain',
        # this vendor refused the row (credits/quota/plan) but the row is
        # continuing to the next configured rung, not terminated — see
        # `finder:credits_exhausted` in REASONS for the terminal case
        # (never reached by ANY available vendor with a real answer).
        # detail = `<vendor> http_<status>: <what it said>`.
        'finder:credits_exhausted',
        # this rung did not answer the row: the vendor's call errored
        # (detail `<vendor> http_<status>: ...`) or no vendor was built for
        # it (missing API key, detail `no_api_key`). The row is continuing
        # to the next configured rung — see `finder:vendor_error` in
        # REASONS for the terminal case (no rung ever answered it).
        'finder:vendor_error',
        # a vendor's find was screened out before verify (only when the
        # caller passes `screen` to `run_waterfall`; the contact step does):
        # a shared inbox (info@, leasing@...), an address with no trace of
        # the person's name, or the address vulnv just rejected for this
        # person. It counts as that vendor's miss and the row continues to
        # the next rung. detail = `<vendor> <address>: <why>`.
        # (bug sweep 2026-10-09 #10, #17)
        'finder:rejected_find',
        # a vendor's find at a domain in another country than the account's
        # (`finders.foreign_find`: the country-code TLDs differ, a generic
        # TLD such as .com/.net/.us counting as no country): another company
        # abroad, never this person. Applied on every caller, screen or not.
        # It counts as that vendor's miss and the row continues to the next
        # rung. detail = `<vendor> <address>: <why>`. (audit 2026-10-10 fix
        # 10: ryangreer@mcgrath.com.au was sent for McGrath Property Group,
        # Madison WI)
        'finder:foreign_domain',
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


# ------------------------------------------------- the find path (WP-A, 2026-10-05)
#
# `python3 -m tools.finder find` (contract C1 in
# context/process/15-process-upgrade-build.md) is a separate run with its own
# stages; the five-station vocabulary above stays as it is for the old run
# path. Ledger units: account `acct:<domain>` (account, identity, result),
# pull `pull:<domain>:<E|L|O|X>` (a repair's second set `...:<key>:r`), site
# `site:<domain>`, extracted row `xr:<domain>:<i>`, person
# `SourceRecord.ledger_id`.

FIND_STAGES = ('account', 'identity', 'linkedin', 'website', 'extract', 'label', 'merge',
               'cap', 'result')

FIND_REASONS: dict[str, frozenset[str]] = {
    'account': frozenset({
        # the file line or --account value has no usable domain.
        'account:no_domain',
        # no Attio company carries that domain.
        'account:not_in_attio',
        # the read of the people Attio already holds at the batch's accounts
        # failed; without it Short-mode URN rows cannot be matched to the
        # banked people, so nothing is searched (before any spend).
        'account:bank_read_failed',
    }),
    # Luka, 2026-10-05: "if couldn't be confirmed automatically just bin
    # them." The Attio name shares no word with the domain or the homepage's
    # names, and no firm name on the homepage shares one with the domain (or
    # the homepage did not load). The account gets no pulls (no spend); it
    # stays in the accounts CSV and the ingest stamp marks it icp_status
    # Unreachable, which the planner never picks. detail says why.
    #
    # identity:homepage_unread (2026-10-08): the homepage could not be read
    # (an error status, no answer, an empty body, a bot-check page) and
    # neither the Attio name nor the company LinkedIn page confirms the
    # account. An unread page is no evidence against a firm, so it is never
    # binned: no pulls, no spend, left out of the accounts CSV (not marked
    # searched), so the planner sends it to find again in a later batch.
    #
    # identity:homepage_unread_cap (2026-10-08): the same, on the third
    # day the homepage could not be read (`identity.UNREAD_TRIES`, Luka's
    # default of 3; earlier days come from the `identity.retry` lists of
    # the finder's run reports). Binned like `identity:unverified` (the
    # accounts CSV row has name_action unverified, so the ingest stamp
    # writes icp_status Unreachable, never over an Out verdict); the reason
    # says why it was binned. detail counts the days.
    'identity': frozenset({'identity:unverified', 'identity:homepage_unread',
                           'identity:homepage_unread_cap'}),
    'linkedin': frozenset({
        # the Attio company has no LinkedIn page, so no pull can run.
        'linkedin:no_company_linkedin',
        # the pull's expected cost would push the run past its soft cap.
        'linkedin:budget_exceeded',
        # the Apify run ended != SUCCEEDED, raised, or APIFY_TOKEN is unset;
        # detail carries status + error.
        'linkedin:actor_failed',
        # the run succeeded and returned nobody for this persona filter.
        'linkedin:empty',
    }),
    'website': frozenset({
        # no OPENROUTER_API_KEY or --no-model; checked before any fetch or
        # Exa spend, because pages nobody can read are not worth paying for.
        'website:model_unavailable',
        # no usual page had people words and the Exa fallback could not run
        # (no key, credits, error); detail says which.
        'website:exa_failed',
        # the Exa search was refused by the budget gate (the extraction call
        # is never refused, reach leak 2026-10-09).
        'website:budget_exceeded',
        # neither a fetched page nor an Exa result had people words.
        'website:no_team_page',
        # bug 14 (2026-10-09): not one page fetch got an answer (no answer,
        # blocked, server error) and Exa had nothing: a source that could
        # not run, so the account is not marked searched. detail = errors.
        'website:unreadable',
        # the extraction call failed or its reply was not {"people": [...]}.
        'website:model_error',
        # the model read the pages and returned an empty list.
        'website:no_people',
    }),
    'extract': frozenset({
        # the model returned a person with no title.
        'extract:no_title',
        # the name is not written in the page text (invented, or script text).
        'extract:name_not_on_page',
        # the title is not written in the page text (completed or guessed).
        'extract:title_not_on_page',
        # name and title are both on the page, but the title is not next to
        # the name: the model paired a real name with someone else's title.
        'extract:title_not_near_name',
        # the name does not split into a first and a last name.
        'extract:incomplete_name',
        # the same person (name_key) was already extracted at this account.
        'extract:duplicate',
    }),
    'label': frozenset({
        # blank first or last name.
        'label:no_name',
        # no job title to label.
        'label:no_title',
        # no current position, or a title saying former / retired.
        'label:not_current',
        # a title that only looks senior (Talent Acquisition Partner, ...).
        'label:title_noise',
        # owner of a separate franchise location, not the firm.
        'label:franchise_owner',
        # board member, chair or advisor.
        'label:board_or_advisor',
        # the model says the title belongs to another company.
        'label:different_company',
        # the model says the title is the person's side business.
        'label:side_business',
        # a real title, but none of the five personas.
        'label:not_target',
        # rules said unknown and the model gave no usable answer.
        'label:unclassified',
        # a company-check row (bare partner, business owner, extra words, a
        # LinkedIn position at another company) the model did not answer;
        # never banked on the rule's guess, the account is searched again.
        'label:unchecked',
    }),
    'merge': frozenset({
        # the same person already came from another record; detail = the
        # primary record id it merged into.
        'merge:duplicate',
    }),
    # The bank cap (cap.py, Luka 2026-10-12): who of the people found at an
    # account reaches the people CSV and so the bank. Ledger unit: the
    # merge-passed `FoundPerson.ledger_id`. A cut person is a real target,
    # just past the limit: detail = name | title | persona level, and the
    # limit that cut them; the report's `bank_cap.people` lists every one.
    'cap': frozenset({
        # the account already keeps `bank_per_level_cap` people at this
        # target level, all ranked ahead of this one.
        'cap:over_level_cap',
        # the account already keeps `bank_per_account_cap` people.
        'cap:over_account_cap',
    }),
    'result': frozenset({
        # a source that applies to the account could not run (a pull failed
        # or was refused by the budget; the website step hit a budget, model
        # or Exa failure); detail names each one. The account stays out of
        # the accounts CSV, so people_found_at is not stamped and it is
        # searched again. The people the other sources found are still in
        # the people CSV and get banked (2026-10-08; until then an account
        # where one source answered was marked searched, flagged
        # result:some_sources_failed, and never searched again).
        'result:source_failed',
    }),
}

FIND_FLAGS: dict[str, frozenset[str]] = {
    'account': frozenset({
        # the same domain appears more than once in the accounts input; it
        # arrives once.
        'account:duplicate_in_file',
        # the input's record_id differs from the Attio record found by domain.
        'account:record_id_mismatch',
    }),
    'identity': frozenset({
        # the Attio name shares no word with the domain, the homepage does
        # not write it, and a firm name on the homepage does share one (a
        # building or parent brand in Attio); detail = old -> new. The
        # accounts CSV carries it, ingest writes it (C10).
        'identity:name_fix',
        # Attio has no company LinkedIn page and the homepage links exactly
        # one; the pulls use it. detail = the page.
        'identity:linkedin_from_homepage',
    }),
    'linkedin': frozenset({
        # items reached the pull's cap (maxItems / maxItemsPerCompany; M's
        # 200, 2026-10-14), or the run's bill reached its charge ceiling
        # (it ends SUCCEEDED with fewer items, silently): there may be more
        # people at the firm than were banked. detail = how many, and why.
        'linkedin:capped',
        # profiles already returned by an earlier pull at the same account;
        # detail carries the count.
        'linkedin:duplicate_profile',
        # every pull answered empty (or there was no page) and the repair
        # found another company page; the pulls ran once more on it
        # (`pull:<domain>:<key>:r`). On the account's first pull row; detail
        # = old -> new.
        'linkedin:repaired',
        # the same, but neither the homepage nor the Exa company search named
        # a page other than the one already tried; detail says why.
        'linkedin:repair_none',
        # the repair did not run: the firm's own website already gave people
        # for the account (`exa_repair.skip_when_site_found_people`,
        # context/process/19-exa-cost-trim.md). detail = how many.
        'linkedin:repair_skipped',
        # the pull was answered from the pull cache (`*-pulls.jsonl`, 3 days):
        # an earlier find's own single run (the repeat-search cache,
        # 2026-10-14) or the batched prepull; charged nothing here, the
        # report that fetched it carries the bill. detail = the run id, when
        # it was fetched, what it billed and on which label (for reading).
        'linkedin:cached',
    }),
    'website': frozenset({
        # the homepage redirected to another host; detail = the final host.
        'website:redirected',
        # some fetches got no answer, were blocked or hit a server error;
        # detail = the count.
        'website:fetch_errors',
        # no usual page had people words and the Exa fallback was used.
        'website:exa_used',
        # the page text was cut at team_pages.max_chars before extraction.
        'website:truncated',
    }),
    # the person's own address, printed next to them at the firm's domain
    'extract': frozenset({'extract:site_email'}),
    'label': frozenset({
        # the model decided or confirmed this persona.
        'label:model',
        # the model named a different persona on a company-check row; the
        # rule persona is kept.
        'label:model_disagreed',
        # the LinkedIn current position is another company; sent to the model.
        'label:company_mismatch',
    }),
    'merge': frozenset({
        # the merged records carried different personas.
        'merge:persona_conflict',
        # one name at one account came with two different LinkedIn profiles;
        # kept as two people.
        'merge:same_name_two_profiles',
        # a team-page record joined this profile under another spelling of
        # the name (Tom / Thomas); detail = the website name and record id.
        'merge:name_variant',
        # the URN (or blank) LinkedIn URL was replaced by the public slug
        # URL Attio already holds for this person; detail = old -> new.
        'merge:linkedin_from_bank',
    }),
    'cap': frozenset(),
    'result': frozenset({
        # RETIRED 2026-10-08, emitted by nothing: an account where one source
        # answered and another failed used to pass flagged with this and be
        # stamped searched for good. It now stops result:source_failed and is
        # searched again. Kept only so the run reports that carry it (the
        # 2026-10-07/08 loop batches) still read against this vocabulary.
        'result:some_sources_failed',
        # rows the persona model had to read but did not answer
        # (label:unchecked / label:unclassified); the account is still
        # written to the accounts CSV, those rows are not banked.
        'result:labels_unanswered',
    }),
}

# ------------------------------------------- the ICP pre-check (2026-10-08)
#
# `python3 -m tools.finder identity` runs a third stage after `account` and
# `identity`: the ICP pre-check, one cheap-model call on the homepage text
# the identity station already read, for an account whose Attio icp_status
# is blank. Kept out of FIND_STAGES because `find` never runs it (the
# identity command builds its ledger from FIND_* plus these). Ledger unit
# `acct:<domain>`, the accounts that passed `identity`.
#
# An out verdict stops the account (detail = the page phrase the model
# quoted): the batch never picks it, and `tools.ingest.run identity --apply`
# writes the matching icp_status. Only a clear answer stops: anything unsure
# is `unclear` and passes (fail closed, never out on a guess).
ICP_STAGES = ('icp',)

ICP_REASONS: dict[str, frozenset[str]] = {
    'icp': frozenset({
        # manages only commercial property (office, retail, industrial).
        'icp:out_commercial',
        # manages only homeowner / condo / community associations.
        'icp:out_hoa',
        # manages only vacation or short-term rentals.
        'icp:out_str',
        # does not manage rental property at all.
        'icp:out_not_pm',
    }),
}

ICP_FLAGS: dict[str, frozenset[str]] = {
    'icp': frozenset({
        # the model answered in_icp (long-term residential rentals); detail =
        # the page phrase it quoted. Passes.
        'icp:in_icp',
        # the model could not decide, or its answer was not usable (a verdict
        # outside the closed set, a quote not on the page). Passes.
        'icp:unclear',
        # Attio already holds an icp_status, so the model was not asked
        # (unless --icp-recheck). Passes; detail = the status.
        'icp:status_set',
        # the homepage gave no text to read. Passes, verdict blank.
        'icp:no_text',
        # no model (no OPENROUTER_API_KEY), the call failed, or the budget
        # gate refused it. Passes, verdict blank; detail says which.
        'icp:not_checked',
    }),
}

# ------------------------------------------------------------------ presence
# `python3 -m tools.finder presence` (presence.py, Luka 2026-10-08): one
# Apify profile read per LinkedIn candidate the planner is about to pick,
# turned into a verdict (strong / weak / left). One stage, one row per
# person: a pass means a verdict was written to the facts file; a stop
# means no verdict (the planner lists the person again next plan).
PRESENCE_STAGES = ('presence',)
PRESENCE_REASONS: dict[str, frozenset[str]] = {
    'presence': frozenset({
        # the needed row has no record_id: nothing to key a verdict on.
        'presence:bad_input',
        # the same record_id twice in the needed file; it arrives once.
        'presence:duplicate',
        # the person has no LinkedIn URL on record.
        'presence:no_url',
        # the --cap-usd budget refused the read (profile or activity).
        'presence:budget_exceeded',
        # an Apify run failed (profile, posts or comments); retried next plan.
        'presence:actor_failed',
    }),
}
PRESENCE_FLAGS: dict[str, frozenset[str]] = {
    'presence': frozenset({
        # an unexpired verdict from an earlier presence run was reused (no
        # spend); detail = the run's found_at.
        'presence:cached',
        # Apify returned no profile for the URL (private, deleted, or
        # unreadable), or an error item in its place (`error` / `status`,
        # no profile fields): verdict weak until it is re-checked in 30 days.
        'presence:profile_missing',
        # the profile was not returned and the URL's member id is all
        # lowercase (`/in/acwaa...`): a member id is case-sensitive, so the
        # scraper cannot read it; the stored id needs its original case back.
        # Verdict weak. 94 of 114 people on 2026-10-09.
        'presence:bad_linkedin_id',
        # the profile lists no current position (neither `currentPosition`
        # nor an undated `experience` entry): still at the account cannot
        # be confirmed, verdict weak.
        'presence:no_current_position',
    }),
}

# ------------------------------------------------------------------- prepull
# `python3 -m tools.finder prepull` (prepull.py, Luka 2026-10-14): the E, L, O
# and X persona pulls of a whole round, batched up to 10 company pages a run
# (one start fee), written to a cache `pulls.run_pulls` reads. One stage,
# one row per listed account and batched pull, `pull:<domain>:<key>`. A pass
# means a cache entry was written; a stop means none was, so the finder
# runs that pull singly, exactly as before batching. Every stop is a guard.
PREPULL_STAGES = ('prepull',)
PREPULL_REASONS: dict[str, frozenset[str]] = {
    'prepull': frozenset({
        # no Attio company carries the domain.
        'prepull:not_in_attio',
        # the Attio read for this account failed; detail = the error.
        'prepull:attio_read_failed',
        # the Attio company has no LinkedIn page (find may still take one
        # from the homepage; that search runs singly).
        'prepull:no_company_linkedin',
        # a numeric company page (linkedin.com/company/83172963): never
        # batched, it returned 0 batched against 6 singly in the probe.
        'prepull:numeric_company_id',
        # a fresh cache entry for this page, pull and filters already exists
        # (an earlier prepull within ttl_days); nothing paid twice.
        'prepull:already_cached',
        # the run's worst case (start fee + every profile it may return)
        # would pass the --cap-usd budget.
        'prepull:budget_exceeded',
        # the page would be the only one of its run: that saves nothing over
        # a single run, and a guard tripping on it would pay twice.
        'prepull:single_page',
        # the run ended != SUCCEEDED, or raised; detail = status + error.
        'prepull:run_failed',
        # the run charged no start fee: a run that did not really search.
        'prepull:no_start_fee',
        # the run log says this company page's slug was not found; the run
        # was re-run once without it.
        'prepull:slug_not_found',
        # the log says a slug was not found but names none of the run's
        # pages, so nobody in it can be trusted.
        'prepull:slug_unknown',
        # the run returned its whole total maxItems: one page may have
        # crowded out another.
        'prepull:capped',
        # the run's bill reached its maxTotalChargeUsd ceiling: it may have
        # been cut short.
        'prepull:ceiling',
        # an item of the run could not be attributed to any of its pages:
        # it may be one page's executive, so no page of the run is cached
        # and each is searched singly. detail = the run.
        'prepull:unattributed',
        # no item of any batched pull was attributed to this page (a
        # dropped or unknown page, or one with nobody on LinkedIn).
        'prepull:no_items',
    }),
}
PREPULL_FLAGS: dict[str, frozenset[str]] = {
    'prepull': frozenset({
        # more items were attributed to the page than the pull's own cap;
        # all are kept in the cache, a hit uses the first `cap` (the single
        # run's limit). detail = how many over.
        'prepull:over_cap',
        # the entry came from the one re-run without a not-found slug.
        'prepull:rerun',
    }),
}
