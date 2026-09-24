"""
tools/linkedin/probe/allowlist.py — WPU3b's data and counters: the seat
pin, the controlled-recipient allow-list, and the per-kind read/write
budgets that make this probe's writes bounded by its own hard counters
rather than by the governor, which does not exist yet (PRD §10.4 rule 2,
the G15 exception; §10.2 WPU3b; decisions.md 2026-09-18 09:49).

No I/O here except reading prior run reports off disk (`Budgets.from_runs`)
— everything else is data and pure functions, matching this tool's house
style (`tools/ingest`: small functions, no dependencies, docstrings that
explain why).

**The pinned seat.** `decisions.md` (2026-09-18 09:49) names the throwaway
by its LinkedIn public identifier and member id, not by an internal Unipile
account id (which is assigned at connect time and never guessed). Every
stage of this probe refuses an account whose identifier differs from the
pin — see `assert_seat` below — because a probe that silently ran against
the wrong seat would spend this package's tiny write budget against
Mahan's REAL profile, which is off limits during the dev period.

**The one open issue in this file: `RECIPIENTS` is deliberately empty.**
Luka has not named the controlled recipient accounts anywhere in
`decisions.md` or `13-linkedin-engine-setup.md`, and this module MUST NOT
invent them — a guessed recipient is a real LinkedIn profile that would
receive a real invitation or message from the throwaway seat with no
consent on record. Until Luka records the recipient accounts, `RECIPIENTS`
stays `()`, `accept_cohort()` stays empty, and `is_allowed_recipient` /
`recipient_for` refuse everything: every write this probe attempts stops
with `probe:not_allowlisted` (`reasons.py`), which is the correct, safe
behaviour for an unset allow-list, not a bug to work around. This is also
the named cohort round two F10 sizes stage 1's detection-lag gate from
(`len(accept_cohort())` recipients, one first accept per recipient) — until
`RECIPIENTS` is populated, that gate has a denominator of zero and stage 1
cannot claim a single controlled accept.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

# ---------------------------------------------------------------------------
# The pinned seat (decisions.md, 2026-09-18 09:49). Every stage of this
# probe — and every later WPU3b stage that reads this module — refuses an
# account whose identifier differs from these three constants.
# ---------------------------------------------------------------------------

SEAT_LABEL = "mahan-throwaway"
SEAT_PUBLIC_IDENTIFIER = "mahan-javaheri-b70430173"
SEAT_MEMBER_ID = "ACoAACktGYQBv2UDdpsD4LlQpcBat1A9joeG9MY"


@dataclass(frozen=True)
class Recipient:
    """One controlled recipient account this probe is allowed to write to.

    `provider_id` starts unset (`None`) and is filled in by a profile fetch
    at run time — NEVER guessed or hand-typed, because a wrong provider_id
    would silently send this probe's invitation or message to a stranger's
    real LinkedIn profile instead of the recipient it was meant for.
    """

    label: str            # our short name, e.g. "nairon-test-2"
    public_identifier: str
    owner: str             # the human at Nairon who owns it
    role: str              # "accept" (supplies one FIRST accept, round two
                            # F10) or "withdraw_only"
    provider_id: str | None = None


# DELIBERATELY EMPTY. See the module docstring's "one open issue" section —
# never invent a recipient here. Every write refuses with
# `probe:not_allowlisted` (reasons.py) while this stays `()`.
RECIPIENTS: tuple[Recipient, ...] = (
    # Named by Luka, 2026-09-18 13:15 (decisions.md, "WPU3b controlled
    # recipients named"). Both are accept-cohort accounts: each supplies one
    # FIRST accept for stage 1's detection-lag gate. No withdraw-only target
    # is named (Luka offered "anyone's"; the rule is accounts we own only), so
    # the withdrawal probe stays `probe:not_allowlisted` until a colleague's
    # account is added here.
    Recipient(label="nairon-iyad", public_identifier="iyadbugaighis",
              owner="Iyad (named by Luka)", role="accept"),
    Recipient(label="nairon-luka", public_identifier="lukaeric",
              owner="Luka Eric", role="accept"),
    # Named by Luka, 2026-09-24 (decisions.md): the one owned account for the
    # withdrawal probe. Invited then withdrawn in stage 0; he ignores the invite.
    Recipient(label="nairon-filip", public_identifier="filip-kocanovic",
              owner="Filip (named by Luka)", role="withdraw_only"),
)


# ---------------------------------------------------------------------------
# Budgets. PRD §10.2 WPU3b pins the write ceiling (2 invitations, 2
# messages, 1 withdrawal, 6 profile fetches). The read caps are this unit's
# own sizing of "all budgeted, none repeated beyond the budget"; the
# reasoning for each number is in its own comment below.
# ---------------------------------------------------------------------------

READ_BUDGET: dict[str, int] = {
    "accounts_list": 1,          # one look, to confirm the seat is connected
    "account_get": 2,            # once before the writes, once after (a health re-check)
    "profile": 6,                # PRD's own cap: every provider_id resolution this run needs
    "relations": 2,              # once before the writes (baseline), once after (the accept join)
    "relation_requests": 3,      # the sent list is read once before the invitations and once
                                  # after, to answer whether the probe's own invitations appear
                                  # in it; the third covers the withdrawal's own before/after read
    "chats": 2,                  # once before the messages, once after
    "chat_messages": 2,          # the start-chat's own thread, then the existing-chat send
    "webhooks": 1,               # one look at the webhook REGISTRATION shape
                                  # (GET /api/v1/webhooks). Renamed from the retired
                                  # "webhook_conversations" kind on 2026-09-18: that kind
                                  # named `GET /webhooks/conversations/`, a v2-only route
                                  # with no v1 equivalent (http.route_webhooks_list's own
                                  # docstring records the substitution). An old report
                                  # naming the retired kind is simply dropped by
                                  # `from_runs`'s own `kind in cap` filter -- correct, since
                                  # the new route was never called by any of them.
}
WRITE_BUDGET: dict[str, int] = {
    "invitation": 2,
    "message": 2,
    "withdrawal": 1,
}


class BudgetExhausted(Exception):
    """Raised by `Budgets.charge()`. The CLI converts this to a stop, never
    a warning — see `reasons.py`'s `probe:budget_exhausted`."""


class SeatMismatch(Exception):
    """Raised by `assert_seat()` when the live account's identifier is not
    `SEAT_PUBLIC_IDENTIFIER`, or is absent."""


# The closed set of `contract.py` stop reasons that can ONLY occur before
# `budgets.charge()` ever runs for a given row — every one of them is a gate
# `contract.py`'s `run()` checks strictly earlier in its per-call sequence
# (allow-list, `--reads-only`, seat resolution, the abandon rule, the budget
# check itself, then route-building) than the `budgets.charge(kind, 1)` call
# that precedes `_issue()`. A report every one of whose ledger rows stopped
# for one of these reasons — and none of which PASSED, which only happens
# after a charge — is proof, not a guess, that it never issued a single real
# call: see `_proven_zero_spend`, used by `Budgets.from_runs` below. If a
# future gate is ever added to `contract.py` ahead of `charge()`, its reason
# belongs in this set too, or a report that only hit the new gate would be
# fail-closed here even though it, too, spent nothing.
#
# Review fix, 2026-09-18 ("_NO_CHARGE_REASONS includes a reason contract.py
# emits after budgets.charge()"): `probe:precondition_missing` does NOT
# belong here. `contract.py` emits that exact reason string from at least
# three places strictly AFTER a real `charge()`+`_issue()` already ran —
# the `read:webhook_conversations:1` 404 branch (a real HTTP call that
# charged `webhook_conversations`), `assert_seat` raising on a matched
# `GET /accounts` item with no usable id, and a 200 `GET /accounts` page
# with no matching account — because `contract.py` reuses ONE reason
# string for both "this row's own precondition was never met" (pre-charge:
# no recipient named, the seat read never resolved) and "the call went out
# for real and the response says a precondition downstream isn't met"
# (post-charge). A report cannot be told which meaning applies without
# re-parsing its `detail` text, which `_proven_zero_spend` deliberately
# does not do (that would turn "proof" into a guess dressed as one) — so
# this set can only ever prove zero spend from reasons whose SET
# MEMBERSHIP alone settles it, and `probe:precondition_missing` fails that
# bar. Dropping it is the SAFE direction consistent with this file's own
# documented philosophy elsewhere (Part A's report, and any report shape
# `from_runs` cannot fully vouch for, is charged the full cap rather than
# guessed at zero): a report containing a `probe:precondition_missing` row
# now stays fail-closed at the full cap, exactly as if it had a `passed`
# row, unless every other row is ALSO one of the three reasons left below.
_NO_CHARGE_REASONS = frozenset({
    "probe:dry_run", "probe:budget_exhausted", "probe:not_allowlisted",
})


# Legacy run reports reconciled BY NAME, by an operator decision on record
# (loop-ledger.md 2026-09-18 13:30): the value is that report's spend against
# THIS budget's kinds, hand-read off the report itself; a kind not listed is
# 0. Only reports that predate the `Budgets` ledger belong here — anything
# newer must carry `report.calls` and prove its own spend.
#   2026-09-18-wpu3b-part-a.json: Part A ran before any seat existed — 15
#   organisation-level reads (accounts list, webhooks, hosted-auth shapes)
#   and one hosted-auth link. 0 invitations, 0 messages, 0 withdrawals,
#   0 profile fetches, and none of this budget's per-seat reads (there was
#   no seat to read). Spend against every kind tracked here: 0.
# Kinds whose cap is PER RUN, not per package: these two reads hit Unipile's
# own account store, never LinkedIn (no profile view, no relation or chat
# read on the member's session), and every run must make them to resolve
# and re-check the pinned seat -- the plan is a SEQUENCE of runs by design
# (reads + invitations, then the accept join + messages), so a per-package
# cap of one would fail-close every run after the first before it could
# even confirm it is talking to the throwaway. Operator decision,
# 2026-09-18 14:05 (loop-ledger.md). Every LinkedIn-facing kind stays
# per package.
PER_RUN_ONLY_KINDS: frozenset[str] = frozenset({"accounts_list", "account_get"})

RECONCILED_REPORTS: dict[str, dict[str, int]] = {
    "2026-09-18-wpu3b-part-a.json": {},
}


# `contract.py` builds every ledger row id as `<stage>:<kind-ish>:<slot>`
# (`read:profile:1`, `read:relation_requests:before`, `write:invitation:note`).
# The middle segment IS the budget kind for every row but the two account
# reads, whose ids read more naturally in the singular/plural than their kind
# names do. This map is the only place that difference is written down.
_CALL_ID_KIND_ALIASES: dict[str, str] = {
    "accounts": "accounts_list",
    "account": "account_get",
}


def kind_for_call_id(call_id: str) -> str | None:
    """The budget kind a `report.calls` row belongs to, read off its id —
    `None` for anything that is not a `<stage>:<kind>:<slot>` id or whose
    kind is not one this budget tracks (a retired kind from an older run,
    for instance).

    Read-only inference over a committed report: `report.calls` rows carry
    `id`, `outcome` and `detail`, never the kind, so a seed that needs to
    reason per-kind about prior rows (see `_route_not_found_refunds`) has to
    derive it from the id. Deriving it here, once, is what keeps that
    derivation out of `from_runs`'s own body and testable on its own.
    """
    parts = call_id.split(":")
    if len(parts) < 3:
        return None
    middle = parts[1]
    kind = _CALL_ID_KIND_ALIASES.get(middle, middle)
    cap = {**READ_BUDGET, **WRITE_BUDGET}
    return kind if kind in cap else None


def _route_not_found_refunds(data: dict) -> dict[str, int]:
    """Per-kind count of this report's rows that stopped
    `probe:route_not_found` — the amount of that report's recorded spend
    which never actually reached LinkedIn.

    **Why this exists (2026-09-18, run 23).** Every budget in this file
    exists to bound what this probe does TO A LINKEDIN ACCOUNT: a profile
    view, a relations read, an invitation. A `probe:route_not_found` row
    did none of that. It was charged — `contract.py` charges before it
    issues, deliberately, so a crash mid-call cannot under-count — and then
    Unipile's own HTTP router answered 404 before any provider call was
    made at all, because the route did not exist on our tenant (run 23:
    six reads, every one of them a v2 account-in-path route on a v1
    tenant). Charging those against a LinkedIn-facing cap spends a budget
    on calls LinkedIn never saw, and would leave the corrected v1 run with
    nothing left to spend.

    Evidence-only, like `_proven_zero_spend`: the count comes from the
    report's own `report.calls` rows, matched on an exact outcome string
    and a kind derived from the row id (`kind_for_call_id`). A report with
    no readable `calls` list refunds nothing — `{}` — and stays charged at
    whatever its `spent_this_run` said.
    """
    refunds: dict[str, int] = {}
    try:
        calls = data["report"]["calls"]
    except (KeyError, TypeError):
        return refunds
    if not isinstance(calls, list):
        return refunds
    for row in calls:
        if not isinstance(row, dict):
            continue
        outcome = row.get("outcome")
        kind = kind_for_call_id(str(row.get("id", "")))
        if kind is None:
            continue
        if outcome == "probe:route_not_found":
            refunds[kind] = refunds.get(kind, 0) + 1
            continue
        # A WRITE that Unipile refused with a 4xx (run 30: `POST /chats` →
        # 422 "recipient appears not to be first degree connection") delivered
        # nothing to LinkedIn: the caps on invitation, message and withdrawal
        # count things DONE to an account, and a refused write did nothing.
        # Evidence-only: the row must be a write kind, carry `probe:api_error`
        # and a detail that starts "HTTP 4". Anything ambiguous (a 5xx, a
        # timeout, `probe:indeterminate`) stays charged, fail closed.
        # Operator decision 2026-09-18 15:40 (loop-ledger.md).
        if (kind in WRITE_BUDGET and outcome == "probe:api_error"
                and str(row.get("detail", "")).startswith("HTTP 4")):
            refunds[kind] = refunds.get(kind, 0) + 1
    return refunds


def _proven_zero_spend(data: dict) -> bool:
    """True only when a parsed run-report's OWN ledger `calls` list proves
    every one of its rows stopped at a gate strictly before `charge()` runs
    (`_NO_CHARGE_REASONS`) and none of them passed — i.e. this report could
    not possibly have issued a single real Unipile call, however its
    `budgets` block is shaped (missing `spent_this_run`, missing `budgets`
    entirely, or anything else `from_runs`'s own parse gave up on).

    This is evidence read directly off the report, never an assumption
    about what an old report "probably" did — a report with even one row
    outcome outside this closed set (`"passed"`, or a reason that only
    fires after a charge: `probe:api_error`, `probe:network_error`,
    `probe:route_not_found`, `probe:indeterminate`) fails this check and
    stays fail-closed at the caller. Never raises: any shape this function
    doesn't recognise (no `report.calls`, not a list, a row with no
    `outcome`) returns `False`, the safe default.
    """
    try:
        calls = data["report"]["calls"]
    except (KeyError, TypeError):
        return False
    if not isinstance(calls, list) or not calls:
        return False
    for row in calls:
        if not isinstance(row, dict):
            return False
        if row.get("outcome") not in _NO_CHARGE_REASONS:
            return False
    return True


class Budgets:
    """Per-package counters, not per-invocation.

    PRD §10.2 WPU3b's hard ceiling (2 invitations, 2 messages, 1
    withdrawal, 6 profile fetches) applies across every `--apply` this
    package ever runs, not once per run — otherwise a second invocation
    could send two MORE invitations on top of a first run's two.
    `from_runs` is what makes that true in practice: it sums every prior
    run report's recorded spend before this run charges anything of its
    own.
    """

    def __init__(self, read: dict[str, int] | None = None,
                 write: dict[str, int] | None = None,
                 spent: dict[str, int] | None = None) -> None:
        self._read_cap = dict(READ_BUDGET if read is None else read)
        self._write_cap = dict(WRITE_BUDGET if write is None else write)
        self.cap: dict[str, int] = {**self._read_cap, **self._write_cap}
        self.spent: dict[str, int] = {kind: 0 for kind in self.cap}
        # THIS INSTANCE's own charges only -- never seeded, even when `spent`
        # seeds `self.spent` above. This is the field a run report persists
        # (`to_dict()`'s `spent_this_run`) and the field `from_runs` sums
        # across reports: `self.spent` is a cumulative-at-that-moment
        # SNAPSHOT, and summing snapshots across reports double- (then
        # quadruple-, then octuple-) counts every prior run's spend, which is
        # exactly the compounding bug this split fixes.
        self.charged_this_run: dict[str, int] = {kind: 0 for kind in self.cap}
        if spent:
            for kind, n in spent.items():
                if kind in self.spent:
                    self.spent[kind] += int(n)
                # A kind named by an old report that is no longer in the
                # closed vocabulary is dropped, not raised on — the
                # vocabulary only ever grows, so an old run naming a
                # retired kind must not crash a new one.

    @classmethod
    def from_runs(cls, runs_dir: str | Path) -> "Budgets":
        """Seeds `spent` from every `tools/linkedin/runs/*wpu3b*.json`
        report already on disk, so the budget is enforced across the whole
        package's history rather than reset by each new invocation.

        Sums each report's OWN `report.budgets.spent_this_run` — the amount
        THAT invocation itself charged — never `report.budgets.spent` (a
        cumulative-at-that-moment snapshot which already includes every
        earlier run's spend). Summing the cumulative field would double-,
        then quadruple-count every prior run's spend each time a new report
        is added to `runs_dir`; summing each report's own delta does not.

        A report this cannot cleanly read a `report.budgets.spent_this_run`
        dict out of — missing, malformed JSON, wrong shape, or an unreadable
        file — is counted as though IT ALONE had spent every kind's full
        cap (fail closed): the alternative, counting it as zero, is
        exactly the gap that would let a second `--apply` send two more
        invitations on top of a first run this code failed to make sense
        of. **Review fix, 2026-09-18** ("the budget seed makes WPU3b
        permanently unable to issue a single call"): fail-closed used to
        apply unconditionally to every such report, which meant a report
        that could PROVE — from its own ledger rows — that it never
        reached `budgets.charge()` at all (see `_proven_zero_spend`) still
        cost every future run a full cap's worth of every kind, forever,
        for a report that in fact spent nothing. That check now runs
        first, on evidence in the report itself, never a guess about what
        a report "probably" did. A report that fails even that check (no
        `calls` list to read at all — e.g. `2026-09-18-wpu3b-part-a.json`,
        a pre-`Budgets` hand-rolled script with a different report shape
        entirely) still fails fully closed — unless it is reconciled BY
        NAME in `RECONCILED_REPORTS` by an operator decision on record.
        Part A's report is (2026-09-18 13:30, loop-ledger.md): 0 spend
        against every kind here, read off the report by hand.

        **Review fix, 2026-09-18 (run 23): a `probe:route_not_found` row is
        refunded.** Every cap here bounds what this probe does to a
        LINKEDIN account. A row that stopped `probe:route_not_found` did
        nothing to one: it was charged before the call went out (by
        design), and then Unipile's router answered 404 before any provider
        call happened, because the route did not exist on our tenant. Run
        23 spent `profile`, `relations`, `relation_requests` and `chats`
        that way against v2 routes a v1 tenant does not serve. Those counts
        are subtracted, per kind, from what that report is charged —
        evidence read off its own `report.calls` rows
        (`_route_not_found_refunds`), never a blanket discount.
        """
        cap = {**READ_BUDGET, **WRITE_BUDGET}
        seed_spent: dict[str, int] = {}
        runs_path = Path(runs_dir)
        if runs_path.is_dir():
            for path in sorted(runs_path.glob("*wpu3b*.json")):
                parsed: dict[str, int] | None = None
                data: object = None
                try:
                    data = json.loads(path.read_text())
                    prior_spent = data["report"]["budgets"]["spent_this_run"]
                    if not isinstance(prior_spent, dict):
                        raise ValueError(f"{path}: report.budgets.spent_this_run is not a dict")
                    parsed = {kind: int(n) for kind, n in prior_spent.items()
                              if kind in cap}
                    # A row that 404'd on a route Unipile's own router
                    # rejected never reached LinkedIn, so it is refunded
                    # out of what THIS report is charged (see
                    # `_route_not_found_refunds`). Clamped at zero: a
                    # report can never be charged a negative amount.
                    for kind, refund in _route_not_found_refunds(data).items():
                        if kind in parsed:
                            parsed[kind] = max(0, parsed[kind] - refund)
                except (OSError, ValueError, KeyError, TypeError):
                    parsed = None
                if parsed is None and path.name in RECONCILED_REPORTS:
                    # Reconciled by name, by an operator decision on record
                    # (see RECONCILED_REPORTS) — never by guessing.
                    known = RECONCILED_REPORTS[path.name]
                    parsed = {kind: int(known.get(kind, 0)) for kind in cap}
                if parsed is None and isinstance(data, dict) and _proven_zero_spend(data):
                    parsed = {kind: 0 for kind in cap}
                if parsed is None:
                    # Fail closed: this report might have spent anything up
                    # to its own cap, so it is charged as if it spent every
                    # kind's full cap rather than as zero. Never more than
                    # the cap, though — see `remaining()`'s own clamp below;
                    # a kind is either exhausted or it isn't, and "exhausted
                    # six times over" is not a real quantity.
                    for kind, n in cap.items():
                        seed_spent[kind] = seed_spent.get(kind, 0) + n
                else:
                    for kind, n in parsed.items():
                        if kind in PER_RUN_ONLY_KINDS:
                            continue  # per-run cap only; see PER_RUN_ONLY_KINDS
                        seed_spent[kind] = seed_spent.get(kind, 0) + n
        return cls(spent=seed_spent)

    def remaining(self, kind: str) -> int:
        # Never negative: `spent` (informational, cumulative) can exceed
        # `cap` when `from_runs` fail-closes several unreadable reports at
        # once (each contributes a full cap's worth) — the review finding's
        # own complaint ("remaining() returns -5, -10, -15 ... nonsense
        # rather than 0"). A kind is either exhausted or it isn't; there is
        # no such thing as "exhausted by more than the cap".
        return max(0, self.cap[kind] - self.spent.get(kind, 0))

    def would_exceed(self, kind: str, n: int = 1) -> bool:
        return self.spent.get(kind, 0) + n > self.cap[kind]

    def charge(self, kind: str, n: int = 1) -> None:
        if self.would_exceed(kind, n):
            raise BudgetExhausted(
                f"{kind}: charging {n} would exceed the cap of {self.cap[kind]} "
                f"(already spent {self.spent.get(kind, 0)})"
            )
        self.spent[kind] = self.spent.get(kind, 0) + n
        self.charged_this_run[kind] = self.charged_this_run.get(kind, 0) + n

    def to_dict(self) -> dict:
        return {
            "cap": dict(self.cap),
            "spent": dict(self.spent),
            "spent_this_run": dict(self.charged_this_run),
            "remaining": {kind: self.remaining(kind) for kind in self.cap},
        }


# Provider ids ("ACoAA…"/"ADo…") resolved for a named recipient by an actual
# profile fetch THIS PROCESS, keyed provider_id -> recipient label. Written by
# `note_resolved_provider_id` (called from `contract.py`'s
# `_capture_runtime_state`, the one place a provider id is ever learned) and
# read by `recipient_for`, which is what lets `sanitise.py` keep OUR OWN
# provider ids verbatim-as-`<ours:label>` in a fixture while pseudonymising a
# stranger's.
#
# Deliberately NOT written onto the frozen `Recipient` rows in `RECIPIENTS`:
# that tuple is a module constant shared by every import, and mutating it
# would make one run's resolved id look like a hand-written allow-list entry
# in the next. This dict is per-process run state instead, and
# `reset_resolved_provider_ids()` exists so a test can prove it.
RESOLVED_PROVIDER_IDS: dict[str, str] = {}


def note_resolved_provider_id(public_identifier: str, provider_id: str) -> None:
    """Records a provider id a profile fetch resolved for an ALREADY
    allow-listed recipient. A public identifier that is not on
    `RECIPIENTS` is ignored outright — this is a lookup table for our own
    accounts, never a back door that adds a recipient to the allow-list."""
    if not public_identifier or not provider_id:
        return
    recipient = next((r for r in RECIPIENTS
                      if r.public_identifier == public_identifier), None)
    if recipient is None:
        return
    RESOLVED_PROVIDER_IDS[provider_id] = recipient.label


def reset_resolved_provider_ids() -> None:
    """Clears the registry. Called by `contract.run()` at the top of every
    invocation, so "ours" always means "this run's own profile fetch said
    so" — a real run is one process, but a test process runs many, and an
    id resolved by an earlier one must not make a later one's fixture claim
    an account it never looked up."""
    RESOLVED_PROVIDER_IDS.clear()


def is_allowed_recipient(identifier: str) -> bool:
    """True only for a public_identifier or resolved provider_id that
    matches a named row of `RECIPIENTS`. Always False while `RECIPIENTS`
    is empty — see the module docstring's open issue."""
    return recipient_for(identifier) is not None


def recipient_for(identifier: str) -> Recipient | None:
    """Matches on `public_identifier` OR `provider_id`, so a write target
    resolved to a provider id at run time is still found even though the
    allow-list was written down by public identifier.

    Three sources, in order: a row's own hand-written `public_identifier`,
    a row's own hand-written `provider_id` (always `None` today — never
    guessed, see `Recipient`), and `RESOLVED_PROVIDER_IDS`, the registry a
    profile fetch fills in at run time."""
    for recipient in RECIPIENTS:
        if identifier == recipient.public_identifier:
            return recipient
        if recipient.provider_id is not None and identifier == recipient.provider_id:
            return recipient
    label = RESOLVED_PROVIDER_IDS.get(identifier)
    if label is not None:
        return next((r for r in RECIPIENTS if r.label == label), None)
    return None


def accept_cohort() -> tuple[Recipient, ...]:
    """Recipients with `role == "accept"`. `len()` of this is what sizes
    stage 1's detection-lag gate (round two F10): one first accept per
    named recipient, floor of 2 — a floor this returns 0 against until
    `RECIPIENTS` is populated."""
    return tuple(r for r in RECIPIENTS if r.role == "accept")


def find_seat_account(items: object) -> dict | None:
    """Scans a GET `/accounts` page's `items` for the ONE entry whose
    `connection_params.im.publicIdentifier` equals `SEAT_PUBLIC_IDENTIFIER`
    — never assumes the pinned throwaway is `items[0]`.

    **Review fix, 2026-09-18** ("the seat pin only inspects items[0] of GET
    /accounts"): decisions.md 2026-09-18 09:49 pins the throwaway by public
    identifier precisely BECAUSE the workspace will hold more than one
    account (this throwaway and Mahan's real seat share the same €49
    10-account Unipile workspace, and Unipile accounts include non-LinkedIn
    types too) — the moment the throwaway is not the first item Unipile
    happens to return, the old `items[0]`-only check would raise
    `SeatMismatch` and stop every read and write for the rest of the run,
    even though the pinned seat was sitting right there in the same page.

    Returns `None`, never raises, when `items` is not a list or no entry
    matches (including every non-dict item, skipped rather than crashing
    the scan) — the caller turns that into its own `SeatMismatch`/stop, the
    same as an empty page always has.
    """
    if not isinstance(items, list):
        return None
    for item in items:
        if not isinstance(item, dict):
            continue
        connection_params = item.get("connection_params")
        im = connection_params.get("im") if isinstance(connection_params, dict) else None
        if isinstance(im, dict) and im.get("publicIdentifier") == SEAT_PUBLIC_IDENTIFIER:
            return item
    return None


def assert_seat(account_body: dict) -> str:
    """Reads the live `GET /accounts/{id}` item and refuses anything that
    is not the pinned throwaway.

    The live shape (verified 2026-09-18,
    `tools/linkedin/runs/2026-09-18-wpu3b-part-a.json`) is
    `{object, name, type, created_at, id, sources:[{id,status}],
    connection_params:{im:{id, publicIdentifier, username,
    connection_method, organizations:[…], proxy:{country}}}}` — the LinkedIn
    public identifier lives at `connection_params.im.publicIdentifier`, not
    at the top level, and is read from exactly that path. Any difference or
    absence raises `SeatMismatch`; nothing here guesses or falls back.
    """
    identifier = None
    connection_params = account_body.get("connection_params")
    if isinstance(connection_params, dict):
        im = connection_params.get("im")
        if isinstance(im, dict):
            identifier = im.get("publicIdentifier")
    if identifier != SEAT_PUBLIC_IDENTIFIER:
        raise SeatMismatch(
            f"account public identifier {identifier!r} does not match the "
            f"pinned throwaway seat {SEAT_PUBLIC_IDENTIFIER!r}"
        )
    account_id = account_body.get("id")
    if not isinstance(account_id, str) or not account_id:
        raise SeatMismatch("account body carries no usable id")
    return account_id


# Our own words, kept verbatim in every fixture — §5.5's verifier matches on
# normalised text equality, so the sanitiser must never redact these two.
PROBE_NOTE_TEXT = "Contract validation probe for our own tooling. Ignore."
PROBE_MESSAGE_TEXT = "Contract validation probe, ignore. Nairon GTM."
