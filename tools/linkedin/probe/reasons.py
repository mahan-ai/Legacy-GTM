"""
The closed reason and flag vocabulary for WPU3b's contract-validation probe
(`context/process/12-linkedin-engine-prd.md` §10.2 WPU3b, §11.2, round two F10).
Data only, no logic beyond the module constants themselves — modeled on
`tools/finder/reasons.py` and `tools/linkedin/reasons.py`.

**This vocabulary is the probe's own, and it is NOT `tools/linkedin/reasons.py`.**
That file is WPU1's: it is the closed vocabulary for the ENGINE's ledger stages
(`select`, `govern`, `send`, `record`, `events`, `sequence`), it is mirrored by
`convex/reasons.ts`, and it is proved to match by `tools/linkedin/test_reasons.py`.
None of that applies here. This package (`tools/linkedin/probe/`) runs BEFORE
the engine exists, talks to no Convex table, and is not under the governor
(PRD §10.4 rule 2, the G15 exception) — so it needs its own closed per-call
vocabulary, scoped to what a standalone `urllib` probe can observe about a
single HTTP call, and this file is it. Adding a probe reason to
`tools/linkedin/reasons.py` instead, or vice versa, would be wrong: the two
vocabularies describe different machines at different times.

**What a stop reason means here.** Per the ledger law (`tools/CLAUDE.md`,
`context/process/e2e-tests.md` §2: "arrived = passed + stopped ... no reason
is not a reason"), a stop reason is for a call that DID NOT COMPLETE the way
the probe needed it to — refused before it ran, refused mid-run by a budget
or an allow-list, or a network/API failure that produced no usable response.
A call that DID complete needs no stop reason: passing is silent, because a
pass is the fixture existing one layer down
(`context/process/e2e-tests.md` §2: "Successes need no announcement: a
success is the record existing one stage further down"). For this probe that
record is a sanitised fixture file under `tools/linkedin/fixtures/unipile/real/`
for a read or a write, or a clean `scan()` result for the sanitiser stage.

**The four stages** (`PROBE_STAGES`) map onto the four things WPU3b's spec
asks this probe to do, not onto the engine's six ledger stages:

- `reads` — the budgeted GET calls (accounts, users, relations, sent
  invitations, chats, chat messages, the webhook registration list). The
  webhook DELIVERY LOG is not among them: that route exists only on
  Unipile v2 and has no v1 equivalent, so the plan substitutes
  `GET /api/v1/webhooks` and says so in the run report
  (`contract.ROUTE_SUBSTITUTIONS`).
- `writes` — the budgeted, allow-list-enforced POST/DELETE calls: an
  invitation (`POST /api/v1/users/invite`), a chat and a message
  (`POST /api/v1/chats`, `POST /api/v1/chats/{id}/messages`), and a
  withdrawal (`DELETE /api/v1/users/invite/sent/{id}`). The profile
  fetches every write depends on are READS, budgeted as such.
- `fixtures` — writing a sanitised response to disk, which can fail on its
  own terms even after the call itself succeeded (the sanitiser refuses a
  dirty result, or the filesystem write itself fails).
- `taxonomy` — re-running WPU3's inferred error taxonomy against the real
  pinned fixtures and recording every place the two disagree (PRD §10.2
  WPU3b: "record every place the real shape differs from the inferred one").

Codes follow the same closed `concept:detail` shape as `tools/linkedin/reasons.py`,
namespaced `probe:` throughout so a probe code can never collide with an
engine code even though the two files are never compared against each other.
"""
from __future__ import annotations

PROBE_STAGES = ("reads", "writes", "fixtures", "taxonomy")

# Per-stage closed set of reasons a stop() may cite, keyed by probe stage.
# Every code here is a call, or a step of one, that did NOT complete the way
# the probe needed it to (see the module docstring). A completed call is
# never stopped — it passes silently, because its fixture is its record.
REASONS: dict[str, frozenset[str]] = {
    "reads": frozenset({
        # dry run is the default (WPU3b constraint): the call was planned
        # and budgeted but never issued because --apply was not passed.
        "probe:dry_run",
        # this read's per-kind counter (allowlist.READ_BUDGET) is already
        # at its ceiling for this invocation; refused, never warned.
        "probe:budget_exhausted",
        # a fact the read needs is missing before the call can even be
        # built — no connected account, no account_id resolved yet, no
        # public_identifier supplied.
        "probe:precondition_missing",
        # the route 404s outright — a route-shape mismatch, not a missing
        # resource. Run 23 (2026-09-18) is what this code is FOR: six reads
        # 404'd because they were Unipile v2 account-in-path routes
        # (`/api/v1/{account_id}/users/me/relations`) issued against a v1
        # tenant, where the account id is a query param and v2 is a separate
        # API we have no key for. A row stopping here never reached LinkedIn
        # — Unipile's own router answered before any provider call — which is
        # why `allowlist.Budgets.from_runs` refunds it rather than charging
        # it against a LinkedIn-facing cap.
        "probe:route_not_found",
        # Unipile answered with a non-2xx status this probe was not
        # expecting (an RFC 7807 body, a 429, a 5xx) for a READ call,
        # where 5.5's retry/disposition machinery does not apply because
        # nothing was written.
        "probe:api_error",
        # the request never reached Unipile at all: DNS, TLS, connection
        # refused, or a socket timeout before any response arrived.
        "probe:network_error",
    }),
    "writes": frozenset({
        # dry run is the default (WPU3b constraint): the write was planned
        # and budgeted but never issued because --apply was not passed.
        "probe:dry_run",
        # the target is not on the named allow-list (allowlist.RECIPIENTS)
        # — the probe refuses to run, full stop, never a warning.
        "probe:not_allowlisted",
        # this write kind's hard counter (allowlist.WRITE_BUDGET) is
        # already at its ceiling for this invocation; refused, never
        # warned, and never rounded up "just this once".
        "probe:budget_exhausted",
        # a fact the write needs is missing before the call can be built
        # — no connected account, no resolved provider_id, no existing
        # chat/invitation id to act on.
        "probe:precondition_missing",
        # same route-shape mismatch as the read case, for a write route.
        "probe:route_not_found",
        # Unipile answered with a non-2xx status for a WRITE call (a
        # classified definite failure per PRD §5.5's table — this probe
        # does not retry any of them, it only records the shape).
        "probe:api_error",
        # the request never reached Unipile at all, for a WRITE call —
        # recorded distinctly from a read's network error because an
        # in-flight write whose request bytes may or may not have left
        # is exactly PRD §5.5's "maybe sent" case, one level down from
        # the engine that does not exist yet.
        "probe:network_error",
        # the write's outcome could not be classified as delivered or not
        # delivered from the response alone (PRD §5.5's "everything else"
        # row) — charged against the budget regardless, never retried by
        # this probe, and never silently treated as either outcome.
        "probe:indeterminate",
    }),
    "fixtures": frozenset({
        # sanitise() then scan() found the sanitised result still not
        # clean; write_fixture() raises SanitiserError and writes nothing
        # (sanitise.py's own contract) — recorded here as the stop the
        # ledger sees for that fixture.
        "probe:sanitiser_refused",
        # the sanitised, scanned-clean body could not be written to disk
        # (an OSError from write_fixture — a bad directory, a permissions
        # problem, a full disk).
        "probe:write_failed",
    }),
    "taxonomy": frozenset({
        # this taxonomy row names a call this invocation did not (or
        # could not, under budget) actually pin a real fixture for —
        # nothing to diff against, so the row is skipped rather than
        # compared against a stand-in.
        "probe:no_real_fixture",
        # the real fixture's shape (fields present, error type, pagination
        # style) differs from the shape WPU3's inferred taxonomy assumed —
        # this is exactly PRD §10.2 WPU3b's "record every place the real
        # shape differs from the inferred one".
        "probe:shape_mismatch",
    }),
}

# Per-stage closed set of flags — informational notes that never change a
# row's fate (never counted in arrived/passed/stopped), matching
# tools/ingest/ledger.py's Stage.flag().
FLAGS: dict[str, frozenset[str]] = {
    "reads": frozenset({
        # the real response's shape differs from what convex/unipile.ts or
        # convex/errors.ts currently assumes, short of a hard mismatch —
        # noted for the taxonomy stage and for PRD §11.2's write-up.
        "probe:contract_diff",
        # the real response's shape was checked and matches the inferred
        # one exactly — positive confirmation, same spirit as part A's
        # "rfc7807_confirmed" diff entry.
        "probe:shape_confirmed",
        # the fixture this read produced had at least one value redacted
        # by sanitise.py before it was written.
        "probe:redacted",
        # a read that would have cost budget was instead served from an
        # already-pinned fixture or an earlier call in the same run, and
        # its budget slot was given back rather than spent twice.
        "probe:budget_refunded",
        # the planned route 404'd or otherwise failed, and the probe took a
        # documented alternate path to answer the same question rather than
        # stopping outright. (Not used today: the v1 re-route of 2026-09-18
        # changed the PLAN itself rather than falling back at run time —
        # `account_id` as a query param is now the only path there is, and
        # the one genuine substitution, `/webhooks/conversations/` ->
        # `/api/v1/webhooks`, is recorded in the report's own
        # `extra.route_substitutions`, not as a run-time flag.)
        "probe:alternate_path_used",
    }),
    "writes": frozenset({
        "probe:contract_diff",
        "probe:shape_confirmed",
        # Q5: the invite response's `usage` percentage field was present.
        "probe:usage_percent_present",
        # Q5: the invite response's `usage` percentage field was absent.
        "probe:usage_percent_absent",
        # this write's cost was folded into an existing budget window
        # instead of opening a new one — the G15 exception's own language
        # ("folded into the seat's rolling 7-day window by the first
        # invitations poll as source 'human' rows").
        "probe:folded_into_window",
        "probe:redacted",
        "probe:budget_refunded",
        "probe:alternate_path_used",
    }),
    "fixtures": frozenset({
        "probe:redacted",
    }),
    "taxonomy": frozenset({
        "probe:contract_diff",
        "probe:shape_confirmed",
    }),
}

# Sorted per-stage tuples, the same shape `tools/linkedin/reasons.py` exposes
# for its own stages (`SELECT_STOPS`, `GOVERN_STOPS`, ...), so any later
# mirror or count-based test has a stable, deterministic sequence to walk.
READS_STOPS: tuple[str, ...] = tuple(sorted(REASONS["reads"]))
WRITES_STOPS: tuple[str, ...] = tuple(sorted(REASONS["writes"]))
FIXTURES_STOPS: tuple[str, ...] = tuple(sorted(REASONS["fixtures"]))
TAXONOMY_STOPS: tuple[str, ...] = tuple(sorted(REASONS["taxonomy"]))
