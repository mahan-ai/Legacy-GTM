"""
enrollment_repair — closes the false state a failed push leaves behind.

Incident (2026-09-15/16): the whole-loop live push on the pinned 25-account
cohort (`tools/planner/runs/2026-09-15-cohort.txt`) enrolled 55 people and
pushed them to Instantly. Every push failed (403 "Lead limit reached";
`tools/ingest/runs/2026-09-15-cohort-go.json`, push stage: 55 arrived, 0
passed, 55 `push:failed`). But `Dispatcher._enroll_and_push`
(`tools/ingest/dispatch.py`) writes the `campaign_enrollments` row — outcome
`Active`, `enrolled_date` today, the provider's campaign id —  BEFORE calling
`self.provider.add_lead(...)`. The create succeeds; the push raises; the
enrollment is never rolled back. Nairon has since left Instantly entirely,
so these 55 rows are dead and will never send.

This module is READ-MOSTLY. Its only writes are two Attio `merge()` calls
(enrollment `outcome`/`ended_date`, company `sweep_state`/`next_sweep`), both
gated behind `--apply`, which nothing in this codebase invokes on this
module's behalf — the standing instruction for this work is "dry only."
Every other read (companies, people, enrollments) uses `Attio(dry_run=...)`
the same way every other station in this tool does.

Three ledger stages, in the house shape (`ledger.py`, `report.py`):

    enrollments  — every 09-15+ `campaign_enrollments` row tied to the
                   cohort (by company or by person). Passes into the close
                   plan when the push demonstrably failed or never happened;
                   stops (never touched) when it looks like a real send.
    accounts     — the 25 cohort companies. Passes into the release plan
                   only when EVERY one of its `enrollments`-stage rows is in
                   the close plan (or already closed) and the account is
                   genuinely stuck `In sequence` because of exactly that.
    people       — any per-person marker `dispatch.py` sets as a side effect
                   of enrolling someone (a bench flag, a sweep number, an
                   "in campaign" mark). Grep evidence, not a guess:
                   `dispatch.py` never writes `bench`, `sweep_no`, or
                   `hook_status` — those are `write.py`/`schema.py`'s fields,
                   read (never written) by `preflight.py`'s gates. So this
                   stage arrives ZERO rows by design; see `people_stage_note`
                   in the report if that ever stops being true.

**The terminal outcome: `"Never sent"`, a real schema value, not a
workaround.** `campaign_enrollments.outcome` was a closed Attio select with
no "never sent" / "push failed" option at the time this module was first
drafted (Active, Completed - no reply, Replied - positive, Replied -
negative, Bounced, Unsubscribed, Paused, Meeting booked —
`context/process/01-crm-schema.md`). Per the orchestrator (2026-09-16),
`"Never sent"` is being added to that select via `schema.py`'s create-only
`apply` in parallel with this module — NOT by this module, which never
writes schema, only records. This module assumes the option already exists
by the time `--apply` (never invoked in this incident) would actually run;
a dry run's `merge()` call is a no-op regardless (`Attio(dry_run=True)`), so
nothing here depends on option-creation timing. Read `NEVER_SENT_OUTCOME`'s
value from this module, never hardcode the string elsewhere.

**Never `"Paused"`.** `screen.py` treats both `Active` and `Paused` as
still-in-campaign, so writing `Paused` would leave these 55 people screened
OUT of future runs — the opposite of a repair. `"Never sent"` carries no
such meaning to `screen.py`.

**UPDATE (2026-09-16, superseding the paragraph this replaces): the live
gate IS fixed, immediately, by a change landed in a SEPARATE package, not by
this module.** This module originally documented (and proved, by
simulation) that closing `outcome` bought bookkeeping only — `account_state.
account_view` computed "In sequence" purely from the RECENCY of
`enrolled_date`/`first_sent`/`replied_date`/`last_contacted`, never from
`outcome`, so the 22 accounts would only clear on their own on 2026-09-22.
That gap is now closed at its actual source: `account_state.py` (commits
`9406cab`, `f3dc4e9`) added `NEVER_SENT_OUTCOME = 'Never sent'` and made
`account_view` filter out any enrollment whose `outcome` reads exactly that
value BEFORE deriving activity, active people, or interest — a `Never sent`
row now contributes no activity date, no active person, nothing (see that
module's own docstring, "The one narrow exception"). `dispatch.py` gained
the matching constant (`PUSH_FAILED_ENROLLMENT_OUTCOME`) and now rolls a
failed push back to `Never sent` in the SAME run, so this bug class does not
recur going forward. Consequence for this module: the moment `--apply`
writes `outcome = NEVER_SENT_OUTCOME` on one of the 55 rows, `tools/planner/
accounts.py`'s NEXT read of that account computes its TRUE state (Available,
if nothing else is keeping it busy; Exhausted, if these were its only known
people) — not a return to `In sequence` that lingers until 2026-09-22. The
company-level `sweep_state`/`next_sweep` write this module ALSO makes stays
what it always was — bookkeeping, matching the precedent `events.
_campaign_completed`/`_engage` set, since `account_view` only ever reads the
stored `sweep_state` field to detect `Blocked` — but it is no longer the
ONLY thing standing between "In sequence" and reality; `account_state.py`'s
own fix now does the real work, for free, on every future read.
"""
from __future__ import annotations

import argparse
import copy
import json
import re
import sys
from datetime import date

from . import account_state
from .attio import Attio, AttioError
from .ledger import Ledger, LedgerError
from . import report as report_mod

COMPANIES = "companies"
PEOPLE = "people"
ENROLLMENTS = "campaign_enrollments"

# The closest existing terminal `outcome` value to "this never actually
# sent" — see the module docstring for why nothing more specific is
# invented. Read from here; never re-typed as a literal elsewhere in this
# module or in a caller.
NEVER_SENT_OUTCOME = "Never sent"

# Every email provider's own campaign-id column — a row can carry at most
# one of these under WP15's provider-neutral write. The repair this module
# does is for a failed email push (the 2026-09-15 Instantly cohort); a
# LinkedIn engine enrollment writes no provider-id column at all.
PROVIDER_ID_SLUGS = ("instantly_campaign_id", "smartlead_campaign_id")

STAGES = ("enrollments", "accounts", "people")

VOCABULARY: dict[str, frozenset[str]] = {
    "enrollments": frozenset({
        "repair:already_closed",     # outcome is already something other than Active — nothing to repair
        "repair:push_passed",        # first_sent is set: a real send happened, never touched
        "repair:not_in_run",         # Active, never sent, but not attributable to the named failed run
        "repair:api_error",          # the close write itself failed (Attio 400/5xx/network) — row left untouched
    }),
    "accounts": frozenset({
        "repair:still_available",    # not computed In sequence, or already released (idempotent)
        "repair:has_live_enrollment",  # at least one 09-15+ row is a real send, out of this run's scope, or failed to close
        "repair:not_in_cohort",      # defensive: a row claimed by an id outside --cohort
        "repair:api_error",          # the release write itself failed (Attio 400/5xx/network) — company left untouched
    }),
    "people": frozenset(),           # see the module docstring: dispatch sets no marker to clear
}


# ─────────────────────────────────────────────────────────────── pure core

def _ref_id(record: dict, slug: str) -> str | None:
    """Copied from `account_state._ref_ids`/`sweep_completed._ref_id`, not
    imported — same reasoning as those modules: no accidental coupling to a
    private helper that might change shape for an unrelated reason."""
    entries = (record.get("values") or {}).get(slug) or []
    for e in entries:
        rid = e.get("target_record_id")
        if rid:
            return rid
    return None


def person_email(person: dict | None) -> str | None:
    if not person:
        return None
    emails = (person.get("values") or {}).get("email_addresses") or []
    if not emails:
        return None
    return (emails[0].get("email_address") or "").strip().lower() or None


def provider_campaign_ref(enrollment: dict) -> tuple[str | None, str | None]:
    """The first provider id column that is set, as `(slug, value)`. `None,
    None` when the row carries no provider campaign id on any column."""
    for slug in PROVIDER_ID_SLUGS:
        value = Attio.value(enrollment, slug)
        if value:
            return slug, str(value)
    return None, None


def load_failed_run(path: str) -> dict:
    """The one thing this module reads out of a dispatch run report: which
    person ids stopped `push:failed` at the `push` stage, plus that stage's
    own `arrived`/`passed`/`stopped` counts (kept so the report can state,
    from the run itself, whether any push actually passed — `Stage.to_dict`
    only serialises ids for STOPPED rows, never passed ones, so a nonzero
    `passed` count is flagged as `passed_count_unattributable` rather than
    guessed at row level)."""
    with open(path) as f:
        rep = json.load(f)
    stages = {s["name"]: s for s in rep.get("stages", [])}
    push = stages.get("push", {})
    failed_ids: set[str] = set()
    failed_emails: set[str] = set()
    for s in push.get("stopped", []):
        if s.get("reason") != "push:failed":
            continue
        rid = s.get("id") or ""
        (failed_emails if "@" in rid else failed_ids).add(rid.strip().lower() if "@" in rid else rid)
    return {
        "path": path,
        "push_failed_ids": failed_ids,
        "push_failed_emails": failed_emails,
        "push_arrived": push.get("arrived", 0),
        "push_passed": push.get("passed", 0),
        "push_stopped": len(push.get("stopped", [])),
    }


def classify_enrollment(enrollment: dict, *, failed_ids: set[str],
                         failed_emails: set[str], email: str | None) -> tuple[str, str, str]:
    """One enrollment's verdict: `(verdict, reason, detail)`, `verdict` in
    `{"close", "stop"}`. Order, each its own reason:

      1. outcome already not Active -> stop `repair:already_closed`
         (there is nothing this run failed to send; whatever closed it
         already ran its own close path).
      2. `first_sent` is set -> stop `repair:push_passed` (proof of a real
         send; a failed-push repair must never touch this).
      3. the person matches the named run's `push:failed` list (by id or
         email) -> close.
      4. Active, never sent, no match to the named run, but still carries a
         provider campaign id (the "or that carry an Instantly campaign id
         and never a passed push" clause) -> close.
      5. otherwise -> stop `repair:not_in_run` (an Active, unsent row this
         run has no evidence about — left alone rather than guessed at).
    """
    outcome = Attio.value(enrollment, "outcome")
    if outcome != "Active":
        return "stop", "repair:already_closed", f"outcome={outcome!r}"
    if Attio.value(enrollment, "first_sent"):
        return "stop", "repair:push_passed", "first_sent is set: a real send happened"

    person_id = _ref_id(enrollment, "person")
    if (person_id and person_id in failed_ids) or (email and email in failed_emails):
        return "close", "matched", "person matched push:failed in the named run"

    slug, cid = provider_campaign_ref(enrollment)
    if slug:
        return "close", "matched", (
            f"no direct match in the named run, but carries {slug}={cid} with "
            f"outcome Active and no first_sent — never a passed push"
        )
    return "stop", "repair:not_in_run", "Active, unsent, no provider campaign id, no match in the named run"


def classify_account(*, company: dict | None, all_people: list[dict],
                      all_company_enrollments: list[dict],
                      since_dispositions: list[dict], today: date) -> tuple[str, str, dict]:
    """One account's verdict: `(verdict, reason, facts)`, `verdict` in
    `{"pass", "stop"}`. `all_company_enrollments` must be the FULL history
    (unfiltered by date) linked by the company reference — the same fetch
    `tools/planner/accounts.py` makes — because `account_state.account_view`
    needs full recency, not just this incident's rows. `since_dispositions`
    are this account's `enrollments`-stage verdicts from THIS run (09-15+
    only, company- or person-linked).
    """
    view = account_state.account_view(company, all_people, all_company_enrollments, today=today)
    stored_sweep_state = Attio.value(company, "sweep_state") if company else None
    facts = {
        "computed_state": view.state,
        "computed_reason": view.reason,
        "stored_sweep_state": stored_sweep_state,
        "active_person_ids": list(view.active_person_ids),
    }

    if view.state != "In sequence":
        return "stop", "repair:still_available", facts

    blocking = [d for d in since_dispositions
                if d["reason"] in ("repair:push_passed", "repair:not_in_run", "repair:api_error")]
    if not since_dispositions or blocking:
        facts["blocking"] = blocking
        return "stop", "repair:has_live_enrollment", facts

    # Idempotency, without a false positive against a STALE stored field.
    # `stored_sweep_state` can already read "Available" for a reason that
    # has nothing to do with this repair — 6 of the real 22 affected
    # accounts carry exactly that (an older, never-refreshed value; the
    # computed state is what actually says "In sequence"). Gating on the
    # stored field alone would wrongly skip releasing those 6. The correct
    # signal for "did THIS run's plan already run" is whether there is any
    # FRESH close this pass — a prior apply leaves every one of an
    # account's rows at `repair:already_closed` (not a fresh 'close'), so
    # `fresh_closes` is empty exactly on a genuine second pass, and only
    # then does an already-"Available" stored value mean "nothing to do".
    fresh_closes = [d for d in since_dispositions if d["verdict"] == "close"]
    if not fresh_closes and stored_sweep_state == "Available":
        return "stop", "repair:still_available", facts
    return "pass", "sweep_state=Available, next_sweep cleared", facts


# ─────────────────────────────────────────────────────────────────── CLI

def _parse_cohort(path: str) -> list[dict]:
    rows = []
    with open(path) as f:
        for line in f:
            line = line.rstrip("\n")
            if not line.strip():
                continue
            parts = line.split("\t")
            rows.append({
                "company_id": parts[0],
                "domain": parts[1] if len(parts) > 1 else "",
                "name": parts[2] if len(parts) > 2 else "",
            })
    return rows


def _infer_since(cohort_path: str, explicit: str | None) -> str:
    if explicit:
        return explicit
    m = re.search(r"(\d{4}-\d{2}-\d{2})", cohort_path)
    if not m:
        raise SystemExit(
            f"enrollment_repair: cannot infer --since from {cohort_path!r}; pass --since YYYY-MM-DD"
        )
    return m.group(1)


def _company_of(enrollment: dict, people_by_id: dict[str, dict]) -> str | None:
    """The enrollment's own `company` reference if set, else its person's
    `company` reference — covers a row `_enroll_and_push` created with no
    company (a queue entry with no resolved account) as well as one whose
    company link is intact."""
    cid = _ref_id(enrollment, "company")
    if cid:
        return cid
    pid = _ref_id(enrollment, "person")
    person = people_by_id.get(pid) if pid else None
    return _ref_id(person, "company") if person else None


def _try_merge(attio, obj: str, record_id: str, values: dict) -> str | None:
    """Attempt one write. Returns `None` on success, or the error text on
    failure — NEVER raises. This is the seam that stops one bad record (a
    validation 400, a transient network blip) from aborting every other
    row's write in the same run — the exact incident this module hardens
    against: a `next_sweep` clear value Attio's PUT rejected killed the
    apply on the FIRST company, taking the other 21 down with it and
    leaving no report on disk at all (`run()` never reached `write_report`).
    Every caller here already holds a ledger stage open for this row, so a
    failure becomes a `repair:api_error` STOP, never an uncaught exception.
    """
    try:
        attio.merge(obj, record_id, values)
        return None
    except Exception as e:  # noqa: BLE001 -- a write failure is a report line, never a crash
        return str(e)[:300]


def run(*, cohort_path: str, failed_run_path: str, apply: bool, label: str,
        since: str | None, today: date | None = None, report_dir: str | None = None) -> dict:
    started = report_mod.now_iso()
    today = today or date.today()
    since_date = _infer_since(cohort_path, since)

    cohort = _parse_cohort(cohort_path)
    cohort_ids = [c["company_id"] for c in cohort]
    cohort_names = {c["company_id"]: c["name"] for c in cohort}
    failed_run = load_failed_run(failed_run_path)

    led = Ledger("ingest", vocabulary=VOCABULARY)
    ledger_errors: list[str] = []
    # Mutated in place as the run progresses, never assembled only at the
    # end — so whatever got done before an unexpected abort is exactly
    # what a forced early report below would show. The ledger law
    # (`report.py`'s own docstring): "writes even when the run is
    # unbalanced, because the evidence must survive the failure it
    # describes." Before this fix `extra` was built in one shot at the very
    # end of `run()`, so an exception ANYWHERE above that line meant NO
    # report at all reached disk — exactly what happened 2026-09-16 when
    # the accounts stage's first `merge()` call 400'd and killed the run.
    extra: dict = {
        "since": since_date,
        "cohort_path": cohort_path,
        "failed_run_path": failed_run_path,
        "failed_run_push_counts": {
            "arrived": failed_run["push_arrived"], "passed": failed_run["push_passed"],
            "stopped": failed_run["push_stopped"],
        },
        "never_sent_outcome": NEVER_SENT_OUTCOME,
        "close_plan": [],
        "release_plan": [],
        "enrollments": [],
        "accounts": [],
        "api_errors": 0,
        "people_stage_note": (
            "dispatch.py writes no per-person marker as a side effect of "
            "enrolling or pushing someone (bench/sweep_no/hook_status are all "
            "write.py/schema.py fields, only ever READ by preflight.py's gates) "
            "-- this stage is intentionally empty, not unimplemented"
        ),
        "caveat_gate_not_moved": (
            "UPDATED 2026-09-16: account_state.py (commits 9406cab/f3dc4e9) "
            "now filters any enrollment with outcome == 'Never sent' out of "
            "account_view's activity/active-person derivation entirely, so "
            "writing outcome=Never sent on a row DOES flip tools/planner/"
            "accounts.py's live computed state on its very next read -- no "
            "more waiting for enrolled_date to age past the 7-day reply "
            "window. The company-level sweep_state/next_sweep write this "
            "module also makes is still bookkeeping only (account_view reads "
            "the stored sweep_state field only to detect Blocked), matching "
            "events._campaign_completed/_engage's precedent -- but the real "
            "gate is now fixed by account_state.py itself, not left open "
            "until 2026-09-22. See the module docstring for the full story, "
            "including the now-superseded original finding."
        ),
    }
    close_plan: list[dict] = extra["close_plan"]
    release_plan: list[dict] = extra["release_plan"]
    enrollment_rows: list[dict] = extra["enrollments"]
    account_rows: list[dict] = extra["accounts"]

    try:
        attio = Attio(dry_run=not apply)
        companies = attio.by_ids(COMPANIES, cohort_ids)
        people = attio.referencing(PEOPLE, "company", cohort_ids, target_object=COMPANIES)
        people_by_id = {Attio.record_id(p): p for p in people}
        person_ids = list(people_by_id)

        # Full history, company-linked only — exactly `accounts.py`'s own
        # fetch, so `account_state.account_view` sees what the planner
        # really sees.
        enr_by_company_ref = attio.referencing(ENROLLMENTS, "company", cohort_ids,
                                                target_object=COMPANIES)
        # The union Task 1's audit uses for POPULATION (company- or
        # person-linked), so a row `_enroll_and_push` created with no
        # company ref is never missed.
        enr_by_person_ref = (attio.referencing(ENROLLMENTS, "person", person_ids, target_object=PEOPLE)
                              if person_ids else [])
        enr_union: dict[str, dict] = {}
        for e in enr_by_company_ref + enr_by_person_ref:
            enr_union[Attio.record_id(e)] = e
        all_enrollments = list(enr_union.values())

        since_enrollments = [e for e in all_enrollments if (e.get("created_at") or "")[:10] >= since_date]

        enr_stage = led.stage("enrollments")
        acc_stage = led.stage("accounts")
        led.stage("people")  # arrives nothing; see people_stage_note above

        enr_stage.arrive(since_enrollments)
        dispositions_by_company: dict[str, list[dict]] = {cid: [] for cid in cohort_ids}

        for e in since_enrollments:
            eid = Attio.record_id(e)
            person_id = _ref_id(e, "person")
            person = people_by_id.get(person_id)
            email = person_email(person)
            verdict, reason, detail = classify_enrollment(
                e, failed_ids=failed_run["push_failed_ids"],
                failed_emails=failed_run["push_failed_emails"], email=email,
            )
            company_id = _company_of(e, people_by_id)
            row = {
                "enrollment_id": eid,
                "person_id": person_id,
                "person_email": email,
                "company_id": company_id,
                "campaign_name": Attio.value(e, "campaign_name"),
                "instantly_campaign_id": Attio.value(e, "instantly_campaign_id"),
                "instantly_lead_id": Attio.value(e, "instantly_lead_id"),
                "smartlead_campaign_id": Attio.value(e, "smartlead_campaign_id"),
                "provider_field": Attio.value(e, "provider"),
                "outcome": Attio.value(e, "outcome"),
                "created_at": e.get("created_at"),
                "verdict": verdict,
                "reason": reason,
                "detail": detail,
                "verified": None,
            }

            if verdict == "close":
                plan = {"outcome": NEVER_SENT_OUTCOME,
                        "ended_date": (Attio.value(e, "enrolled_date") or since_date)}
                error = _try_merge(attio, ENROLLMENTS, eid, plan)
                if error is not None:
                    row["verdict"], row["reason"], row["detail"] = "stop", "repair:api_error", error
                    enr_stage.stop(e, "repair:api_error", error)
                    extra["api_errors"] += 1
                else:
                    row["plan"] = plan
                    enr_stage.pass_on(e)
                    close_plan.append(row)
            else:
                enr_stage.stop(e, reason, detail)

            enrollment_rows.append(row)
            if company_id in dispositions_by_company:
                dispositions_by_company[company_id].append(
                    {"id": eid, "reason": row["reason"], "verdict": row["verdict"]})

        acc_stage.arrive(cohort_ids)
        enr_by_company_full: dict[str, list[dict]] = {cid: [] for cid in cohort_ids}
        for e in enr_by_company_ref:
            cid = _ref_id(e, "company")
            if cid in enr_by_company_full:
                enr_by_company_full[cid].append(e)

        for cid in cohort_ids:
            company = companies.get(cid)
            company_people = [p for p in people if _ref_id(p, "company") == cid]
            verdict, reason, facts = classify_account(
                company=company, all_people=company_people,
                all_company_enrollments=enr_by_company_full.get(cid, []),
                since_dispositions=dispositions_by_company.get(cid, []), today=today,
            )
            row = {"company_id": cid, "name": cohort_names.get(cid), **facts,
                   "verdict": verdict, "reason": reason, "verified": None}

            if verdict == "pass":
                # Attio's PUT rejects a bare `null` for clearing a date
                # attribute (`validation_type`, "Invalid input" on
                # `next_sweep` — the 2026-09-16 incident). Every attribute
                # here is represented the same way Attio itself returns it:
                # a LIST of value entries, empty meaning "no value" — never
                # Python's `None` (-> JSON `null`) and never an empty
                # string. `sweep_state`'s bare-string form matches
                # `events._campaign_completed`'s own proven-live write.
                plan = {"sweep_state": "Available", "next_sweep": []}
                error = _try_merge(attio, COMPANIES, cid, plan)
                if error is not None:
                    row["verdict"], row["reason"] = "stop", "repair:api_error"
                    row["error"] = error
                    acc_stage.stop(cid, "repair:api_error", error)
                    extra["api_errors"] += 1
                else:
                    row["plan"] = plan
                    acc_stage.pass_on(cid)
                    release_plan.append(row)
            else:
                acc_stage.stop(cid, reason, json.dumps(facts, default=str)[:300])

            account_rows.append(row)

        # Re-read to verify, only meaningful once something could have
        # actually been written (`apply=True`; a dry run's `merge()` never
        # touches the record, so a re-read would trivially "verify" against
        # the OLD value). `close_plan`/`release_plan` already contain only
        # the rows whose write SUCCEEDED — a `repair:api_error` row never
        # reaches either list, so there is nothing to (mis-)verify for it.
        if apply:
            reread_enr = attio.by_ids(ENROLLMENTS, [r["enrollment_id"] for r in close_plan])
            for row in close_plan:
                rec = reread_enr.get(row["enrollment_id"])
                row["verified"] = bool(rec) and Attio.value(rec, "outcome") == row["plan"]["outcome"]
            reread_co = attio.by_ids(COMPANIES, [r["company_id"] for r in release_plan])
            for row in release_plan:
                rec = reread_co.get(row["company_id"])
                row["verified"] = bool(rec) and Attio.value(rec, "sweep_state") == row["plan"]["sweep_state"]
    except Exception as e:  # noqa: BLE001 -- the ledger law: this run WILL persist a report
        ledger_errors.append(f"run() aborted mid-way: {e!r}")

    ended = report_mod.now_iso()
    path, rep = report_mod.write_report(
        tool="ingest", label=f"enrollment-repair-{label}", ledger=led,
        started=started, ended=ended, applied=apply, extra=extra, directory=report_dir,
        ledger_errors=ledger_errors or None,
    )
    rep["run_path"] = path
    return rep


def _print_ledger(rep: dict) -> None:
    for stage in rep["stages"]:
        print(f"{stage['name']}  arrived {stage['arrived']}  passed {stage['passed']}  "
              f"stopped {len(stage['stopped'])}")
    print("balanced" if rep["balanced"] else "UNBALANCED: " + "; ".join(rep["unbalanced"]))
    r = rep["report"]
    print(f"\nclose plan (enrollments -> {r['never_sent_outcome']}): {len(r['close_plan'])}")
    print(f"release plan (accounts -> sweep_state=Available, next_sweep cleared): {len(r['release_plan'])}")
    for row in r["release_plan"]:
        print(f"  release  {row['company_id']}  {row['name']}")
    if r.get("api_errors"):
        print(f"\n{r['api_errors']} row(s) stopped repair:api_error -- a write failed; see the report")
    print(f"\n{r['people_stage_note']}")
    print(f"\nNOTE: {r['caveat_gate_not_moved']}")


# ─────────────────────────────────────────────────────────────── selftest

class _FakeSelftestAttio:
    """No network. Duck-typed to the four calls this module makes:
    `by_ids`, `referencing`, `merge`, plus `dry_run`/`writes_skipped` for
    parity with the real client's dry-run guard. State lives in plain dicts
    keyed by object then record id, mutated in place by `merge()` under
    `apply=True` — enough to prove the second-run idempotency claim without
    a live Attio call.

    Reads return DEEP COPIES, never the live backing dict. A real
    `Attio.by_ids`/`.referencing()` call is a fresh HTTP round trip — its
    result can never retroactively change because of a write that happens
    LATER in the same run. Returning live references here would let a
    `merge()` call mutate a record some earlier `referencing()` call is
    still holding, silently rewriting history mid-run in a way no real
    Attio client ever could — exactly the trap that made `run()`'s account
    loop briefly see `outcome: 'Never sent'` (from that SAME run's own
    enrollment close, moments earlier) on a record it had already fetched
    as `outcome: 'Active'`, corrupting `account_state.account_view`'s
    input with data from the future."""

    def __init__(self, companies: dict[str, dict], people: dict[str, dict],
                 enrollments: dict[str, dict], *, dry_run: bool,
                 fail_record_ids: frozenset[str] = frozenset()) -> None:
        self._companies = companies
        self._people = people
        self._enrollments = enrollments
        self.dry_run = dry_run
        self.writes_skipped = 0
        self.merged: list[tuple[str, str, dict]] = []
        # Mirrors `sweep_completed._FakeSweepAttio`'s `fail_ids` precedent:
        # a merge to one of these record ids raises, so a crash-resilience
        # check can be exercised without a live Attio call.
        self.fail_record_ids = fail_record_ids

    def _table(self, obj: str) -> dict[str, dict]:
        return {COMPANIES: self._companies, PEOPLE: self._people, ENROLLMENTS: self._enrollments}[obj]

    def by_ids(self, obj: str, ids) -> dict[str, dict]:
        table = self._table(obj)
        return {i: copy.deepcopy(table[i]) for i in ids if i in table}

    def referencing(self, obj: str, attribute: str, ids, target_object: str = PEOPLE) -> list[dict]:
        wanted = set(ids)
        out = []
        for record in self._table(obj).values():
            entries = (record.get("values") or {}).get(attribute) or []
            if any(e.get("target_record_id") in wanted for e in entries):
                out.append(copy.deepcopy(record))
        return out

    def merge(self, obj: str, record_id: str, values: dict) -> dict | None:
        if not values:
            return None
        if self.dry_run:
            self.writes_skipped += 1
            return None
        if record_id in self.fail_record_ids:
            raise RuntimeError(f"fixture: PUT /objects/{obj}/records/{record_id} -> "
                                f"400: {{\"validation_errors\": [\"fixture-injected failure\"]}}")
        self.merged.append((obj, record_id, values))
        record = self._table(obj).setdefault(record_id, {"id": {"record_id": record_id}, "values": {}})
        record.setdefault("values", {})
        for k, v in values.items():
            if v is None:
                record["values"][k] = []
            elif isinstance(v, str) and self._is_select(obj, k):
                record["values"][k] = [{"option": {"title": v}}]
            elif isinstance(v, str):
                record["values"][k] = [{"value": v}]
            else:
                record["values"][k] = v
        return {}

    @staticmethod
    def _is_select(obj: str, slug: str) -> bool:
        return slug in ("outcome", "sweep_state")


def _fixture_id(prefix: str, n: int) -> str:
    return f"{prefix}-{n:04d}"


def _company_record(cid: str, *, sweep_state: str | None = None) -> dict:
    values: dict = {}
    if sweep_state is not None:
        values["sweep_state"] = [{"option": {"title": sweep_state}}]
    return {"id": {"record_id": cid}, "values": values}


def _person_record(pid: str, company_id: str, *, email: str = "") -> dict:
    values: dict = {"company": [{"target_record_id": company_id}]}
    if email:
        values["email_addresses"] = [{"email_address": email}]
    return {"id": {"record_id": pid}, "values": values}


def _enrollment_record(eid: str, *, person_id: str, company_id: str, created_at: str,
                        outcome: str = "Active", instantly_campaign_id: str = "camp-1",
                        first_sent: str | None = None) -> dict:
    values: dict = {
        "person": [{"target_record_id": person_id}],
        "company": [{"target_record_id": company_id}],
        "outcome": [{"option": {"title": outcome}}],
        "enrolled_date": [{"value": created_at[:10]}],
        "instantly_campaign_id": [{"value": instantly_campaign_id}],
        "campaign_name": [{"value": "sales/Ops/L3/Head/11-250/triage-escalation"}],
    }
    if first_sent:
        values["first_sent"] = [{"value": first_sent}]
    return {"id": {"record_id": eid}, "created_at": created_at, "values": values}


def _check(label: str, condition: bool, failures: list[str]) -> None:
    print(f"  {'PASS' if condition else 'FAIL'}  {label}")
    if not condition:
        failures.append(label)


def selftest() -> list[str]:
    """Fixtures only, no network. Covers exactly the three scenarios asked
    for: a failed-push enrollment closed and its account released; an
    account with one passed push left alone; a second run is a no-op."""
    failures: list[str] = []
    today = date(2026, 9, 16)

    # -- Fixture universe: three companies --------------------------------
    # co-fail  : one person, one failed-push enrollment -> should release.
    # co-passed: one person, one enrollment with first_sent set (a real
    #            send) -> repair:push_passed, account never released.
    # co-mixed : two people, one failed-push + one push:not_in_run (a
    #            genuinely unrelated Active row) -> account stays blocked
    #            (repair:has_live_enrollment) even though one row closes.
    companies = {
        "co-fail": _company_record("co-fail"),
        "co-passed": _company_record("co-passed"),
        "co-mixed": _company_record("co-mixed"),
    }
    people = {
        "p-fail": _person_record("p-fail", "co-fail", email="fail@example.com"),
        "p-passed": _person_record("p-passed", "co-passed", email="passed@example.com"),
        "p-mixed-1": _person_record("p-mixed-1", "co-mixed", email="mixed1@example.com"),
        "p-mixed-2": _person_record("p-mixed-2", "co-mixed", email="mixed2@example.com"),
    }
    enrollments = {
        "e-fail": _enrollment_record("e-fail", person_id="p-fail", company_id="co-fail",
                                      created_at="2026-09-15T13:00:00Z"),
        "e-passed": _enrollment_record("e-passed", person_id="p-passed", company_id="co-passed",
                                        created_at="2026-09-15T13:00:00Z", first_sent="2026-09-15"),
        "e-mixed-close": _enrollment_record("e-mixed-close", person_id="p-mixed-1", company_id="co-mixed",
                                             created_at="2026-09-15T13:00:00Z"),
        "e-mixed-live": _enrollment_record("e-mixed-live", person_id="p-mixed-2", company_id="co-mixed",
                                            created_at="2026-09-15T13:00:00Z",
                                            instantly_campaign_id=""),  # no provider id, no push:failed match
    }
    cohort = [
        {"company_id": "co-fail", "domain": "fail.example.com", "name": "Fail Co"},
        {"company_id": "co-passed", "domain": "passed.example.com", "name": "Passed Co"},
        {"company_id": "co-mixed", "domain": "mixed.example.com", "name": "Mixed Co"},
    ]

    failed_run_report = {
        "stages": [
            {"name": "push", "arrived": 2, "passed": 0, "stopped": [
                {"id": "p-fail", "reason": "push:failed", "detail": "403"},
                {"id": "p-mixed-1", "reason": "push:failed", "detail": "403"},
            ]},
        ],
    }

    # `run()` opens `cohort_path` and `failed_run_path` as real files, and
    # constructs a real `Attio(...)`. Rather than monkeypatch three
    # unrelated seams, exercise the pure core directly (`classify_
    # enrollment`/`classify_account`) for the per-row logic, and drive
    # `run()` itself through tiny temp files plus a patched `Attio`
    # constructor for the one integration check ("second run is a no-op")
    # that genuinely needs the full pipeline.
    import os
    import tempfile

    with tempfile.TemporaryDirectory() as tmp:
        cohort_file = os.path.join(tmp, "2026-09-15-cohort.txt")
        with open(cohort_file, "w") as f:
            for c in cohort:
                f.write(f"{c['company_id']}\t{c['domain']}\t{c['name']}\n")
        failed_run_file = os.path.join(tmp, "2026-09-15-cohort-go.json")
        with open(failed_run_file, "w") as f:
            json.dump(failed_run_report, f)

        print("classify_enrollment, per fixture row")
        failed_run = load_failed_run(failed_run_file)
        _check("load_failed_run reads the two push:failed ids",
               failed_run["push_failed_ids"] == {"p-fail", "p-mixed-1"}, failures)
        _check("load_failed_run's push stage shows 0 passed (matches the real incident)",
               failed_run["push_passed"] == 0, failures)

        v, r, _d = classify_enrollment(enrollments["e-fail"], failed_ids=failed_run["push_failed_ids"],
                                        failed_emails=failed_run["push_failed_emails"], email="fail@example.com")
        _check("e-fail closes (matched push:failed)", (v, r) == ("close", "matched"), failures)

        v, r, _d = classify_enrollment(enrollments["e-passed"], failed_ids=failed_run["push_failed_ids"],
                                        failed_emails=failed_run["push_failed_emails"], email="passed@example.com")
        _check("e-passed stops repair:push_passed (first_sent is set)",
               (v, r) == ("stop", "repair:push_passed"), failures)

        v, r, _d = classify_enrollment(enrollments["e-mixed-close"], failed_ids=failed_run["push_failed_ids"],
                                        failed_emails=failed_run["push_failed_emails"], email="mixed1@example.com")
        _check("e-mixed-close closes (matched push:failed)", (v, r) == ("close", "matched"), failures)

        v, r, _d = classify_enrollment(enrollments["e-mixed-live"], failed_ids=failed_run["push_failed_ids"],
                                        failed_emails=failed_run["push_failed_emails"], email="mixed2@example.com")
        _check("e-mixed-live stops repair:not_in_run (no match, no provider id)",
               (v, r) == ("stop", "repair:not_in_run"), failures)

        already = _enrollment_record("e-already", person_id="p-fail", company_id="co-fail",
                                      created_at="2026-09-15T13:00:00Z", outcome="Bounced")
        v, r, _d = classify_enrollment(already, failed_ids=failed_run["push_failed_ids"],
                                        failed_emails=failed_run["push_failed_emails"], email=None)
        _check("a Bounced row stops repair:already_closed", (v, r) == ("stop", "repair:already_closed"), failures)

        print("\nclassify_account, per fixture company")
        v, r, facts = classify_account(
            company=companies["co-fail"], all_people=[people["p-fail"]],
            all_company_enrollments=[enrollments["e-fail"]],
            since_dispositions=[{"id": "e-fail", "reason": "matched", "verdict": "close"}],
            today=today,
        )
        _check("co-fail (computed In sequence, every row closing) releases",
               (v, r) == ("pass", "sweep_state=Available, next_sweep cleared"), failures)
        _check("co-fail's computed state really is In sequence pre-release",
               facts["computed_state"] == "In sequence", failures)

        v, r, facts = classify_account(
            company=companies["co-passed"], all_people=[people["p-passed"]],
            all_company_enrollments=[enrollments["e-passed"]],
            since_dispositions=[{"id": "e-passed", "reason": "repair:push_passed", "verdict": "stop"}],
            today=today,
        )
        _check("co-passed (a real send present) stays blocked, never released",
               (v, r) == ("stop", "repair:has_live_enrollment"), failures)

        v, r, facts = classify_account(
            company=companies["co-mixed"], all_people=[people["p-mixed-1"], people["p-mixed-2"]],
            all_company_enrollments=[enrollments["e-mixed-close"], enrollments["e-mixed-live"]],
            since_dispositions=[
                {"id": "e-mixed-close", "reason": "matched", "verdict": "close"},
                {"id": "e-mixed-live", "reason": "repair:not_in_run", "verdict": "stop"},
            ],
            today=today,
        )
        _check("co-mixed (one closing, one out-of-scope Active row) stays blocked",
               (v, r) == ("stop", "repair:has_live_enrollment"), failures)

        # A genuine second pass: the row is no longer freshly closing (a
        # prior apply already flipped it out of Active), so its disposition
        # this time is `repair:already_closed`/`stop`, never `matched`/
        # `close`. `computed_state` still reads "In sequence" (proves the
        # module docstring's caveat), but with no FRESH close and the field
        # already Available, there is genuinely nothing left to do.
        released_company = _company_record("co-fail", sweep_state="Available")
        v, r, facts = classify_account(
            company=released_company, all_people=[people["p-fail"]],
            all_company_enrollments=[enrollments["e-fail"]],
            since_dispositions=[{"id": "e-fail", "reason": "repair:already_closed", "verdict": "stop"}],
            today=today,
        )
        _check("co-fail with sweep_state already Available and no fresh close is a no-op "
               "(computed state is STILL 'In sequence' -- proves the gate doc's caveat)",
               facts["computed_state"] == "In sequence" and (v, r) == ("stop", "repair:still_available"),
               failures)

        # And the real-world case this fix exists for: a stored field that
        # ALREADY reads "Available" for a reason unrelated to this repair
        # (stale bookkeeping from before the incident), while this run has
        # a genuinely FRESH close to make. Must still release — the account
        # was never actually addressed before now.
        stale_available_company = _company_record("co-fail", sweep_state="Available")
        v, r, facts = classify_account(
            company=stale_available_company, all_people=[people["p-fail"]],
            all_company_enrollments=[enrollments["e-fail"]],
            since_dispositions=[{"id": "e-fail", "reason": "matched", "verdict": "close"}],
            today=today,
        )
        _check("a stale-Available stored field never blocks a genuinely FRESH close from releasing",
               (v, r) == ("pass", "sweep_state=Available, next_sweep cleared"), failures)

        print("\nfull run(): --selftest's own fake Attio, dry -> apply -> a second dry")
        import contextlib
        import unittest.mock as mock

        # Captured BEFORE any patching: once `mock.patch` swaps the module's
        # `Attio` attribute, every bare `Attio.xxx` lookup anywhere in this
        # module (including right here) resolves through the MOCK, not the
        # real class — `ctor.value = Attio.value` written inside the `with`
        # block would otherwise be a self-referential no-op onto the mock's
        # own auto-generated attribute, never the real static method.
        _real_record_id, _real_value, _real_options = Attio.record_id, Attio.value, Attio.options

        @contextlib.contextmanager
        def _patched(fake):
            # `__name__` (not the hardcoded dotted path) so this works both
            # imported normally AND run via `python3 -m ...`, where `-m`
            # makes the running module `__main__` — patching the dotted
            # package path would then import a SECOND, distinct module
            # object and patch ITS `Attio`, leaving the one `run()` actually
            # calls untouched.
            with mock.patch(f"{__name__}.Attio") as ctor:
                ctor.side_effect = lambda *a, **kw: fake
                ctor.record_id = _real_record_id
                ctor.value = _real_value
                ctor.options = _real_options
                yield ctor

        fake_dry = _FakeSelftestAttio(copy.deepcopy(companies), copy.deepcopy(people), copy.deepcopy(enrollments), dry_run=True)
        with _patched(fake_dry):
            rep1 = run(cohort_path=cohort_file, failed_run_path=failed_run_file,
                       apply=False, label="selftest-dry", since=None, today=today,
                       report_dir=tmp)

        by_name = {s["name"]: s for s in rep1["stages"]}
        _check("dry run: enrollments stage balances 4 = 2 closing + 2 stopped",
               by_name["enrollments"]["arrived"] == 4 and by_name["enrollments"]["passed"] == 2
               and len(by_name["enrollments"]["stopped"]) == 2, failures)
        _check("dry run: accounts stage releases exactly co-fail",
               bool(rep1["report"]["release_plan"])
               and {r["company_id"] for r in rep1["report"]["release_plan"]} == {"co-fail"}, failures)
        _check("dry run performs zero merges (Attio(dry_run=True) no-ops them)",
               fake_dry.merged == [], failures)
        _check("dry run leaves verified=None (nothing was actually written)",
               all(r["verified"] is None for r in rep1["report"]["close_plan"] + rep1["report"]["release_plan"]),
               failures)
        _check("people stage is empty by design", by_name["people"]["arrived"] == 0, failures)
        _check("run is balanced", rep1["balanced"], failures)

        print("\nfull run(): apply=True actually closes the enrollment and releases the account")
        fake_apply = _FakeSelftestAttio(copy.deepcopy(companies), copy.deepcopy(people), copy.deepcopy(enrollments), dry_run=False)
        with _patched(fake_apply):
            rep2 = run(cohort_path=cohort_file, failed_run_path=failed_run_file,
                       apply=True, label="selftest-apply", since=None, today=today,
                       report_dir=tmp)
        _check("apply wrote exactly 3 merges (2 enrollments closed + 1 account released)",
               len(fake_apply.merged) == 3, failures)
        _check("co-fail's enrollment now reads the terminal outcome",
               Attio.value(fake_apply._enrollments["e-fail"], "outcome") == NEVER_SENT_OUTCOME, failures)
        _check("co-fail's company now reads sweep_state Available",
               Attio.value(fake_apply._companies["co-fail"], "sweep_state") == "Available", failures)
        _check("every planned row verified true on re-read",
               all(r["verified"] for r in rep2["report"]["close_plan"] + rep2["report"]["release_plan"]),
               failures)

        print("\nsecond pass over the now-applied fake: a no-op")
        with _patched(fake_apply):
            rep3 = run(cohort_path=cohort_file, failed_run_path=failed_run_file,
                       apply=True, label="selftest-second-pass", since=None, today=today,
                       report_dir=tmp)
        _check("second pass: co-fail's enrollment now stops repair:already_closed",
               any(s["id"] == "e-fail" and s["reason"] == "repair:already_closed"
                   for st in rep3["stages"] if st["name"] == "enrollments"
                   for s in st["stopped"]), failures)
        _check("second pass: co-fail's account stops repair:still_available (already released)",
               any(s["id"] == "co-fail" and s["reason"] == "repair:still_available"
                   for st in rep3["stages"] if st["name"] == "accounts"
                   for s in st["stopped"]), failures)
        _check("second pass: nothing left to close or release",
               rep3["report"]["close_plan"] == [] and rep3["report"]["release_plan"] == [], failures)
        _check("second pass performs zero further merges (true idempotency, not just an empty plan)",
               len(fake_apply.merged) == 3, failures)

        print("\ncrash resilience: an enrollment write that fails stops repair:api_error, "
              "never crashes the run, and blocks its account's release")
        fake_enr_fail = _FakeSelftestAttio(copy.deepcopy(companies), copy.deepcopy(people), copy.deepcopy(enrollments),
                                            dry_run=False, fail_record_ids=frozenset({"e-fail"}))
        with _patched(fake_enr_fail):
            rep4 = run(cohort_path=cohort_file, failed_run_path=failed_run_file,
                       apply=True, label="selftest-enr-api-error", since=None, today=today,
                       report_dir=tmp)
        _check("run() never raised (a report came back)", rep4 is not None, failures)
        _check("run is still balanced (an api_error is a valid, accounted-for stop)",
               rep4["balanced"], failures)
        _check("e-fail stops repair:api_error, never silently dropped",
               any(s["id"] == "e-fail" and s["reason"] == "repair:api_error"
                   for st in rep4["stages"] if st["name"] == "enrollments"
                   for s in st["stopped"]), failures)
        _check("e-fail's outcome was never touched by the failed write",
               Attio.value(fake_enr_fail._enrollments["e-fail"], "outcome") == "Active", failures)
        _check("co-fail is NOT released -- its only enrollment failed to close",
               all(r["company_id"] != "co-fail" for r in rep4["report"]["release_plan"]), failures)
        _check("co-fail stops repair:has_live_enrollment, citing the failed close",
               any(s["id"] == "co-fail" and s["reason"] == "repair:has_live_enrollment"
                   for st in rep4["stages"] if st["name"] == "accounts"
                   for s in st["stopped"]), failures)
        _check("report.api_errors counts exactly the one failure",
               rep4["report"]["api_errors"] == 1, failures)

        print("\ncrash resilience: an account write that fails stops repair:api_error, "
              "the run still completes, and every other row is still processed")
        fake_co_fail = _FakeSelftestAttio(copy.deepcopy(companies), copy.deepcopy(people), copy.deepcopy(enrollments),
                                           dry_run=False, fail_record_ids=frozenset({"co-fail"}))
        with _patched(fake_co_fail):
            rep5 = run(cohort_path=cohort_file, failed_run_path=failed_run_file,
                       apply=True, label="selftest-acc-api-error", since=None, today=today,
                       report_dir=tmp)
        _check("run() never raised on the exact 2026-09-16 incident's failure point "
               "(the account merge)", rep5 is not None, failures)
        _check("run is still balanced", rep5["balanced"], failures)
        _check("co-fail's enrollment still closed fine (the enrollment write and the "
               "account write are independent failures)",
               Attio.value(fake_co_fail._enrollments["e-fail"], "outcome") == NEVER_SENT_OUTCOME,
               failures)
        _check("co-fail's company was never touched by the failed write",
               Attio.value(fake_co_fail._companies["co-fail"], "sweep_state") is None, failures)
        _check("co-fail stops repair:api_error, not silently dropped and not mis-reported "
               "as still_available",
               any(s["id"] == "co-fail" and s["reason"] == "repair:api_error"
                   for st in rep5["stages"] if st["name"] == "accounts"
                   for s in st["stopped"]), failures)
        _check("report.api_errors counts exactly the one failure", rep5["report"]["api_errors"] == 1,
               failures)

    print(f"\n{len(failures)} failing check(s)" if failures else "\nall checks passed")
    return failures


# ─────────────────────────────────────────────────────────────────── main

def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cohort", help="tab-separated cohort file: company_id, domain, name")
    parser.add_argument("--failed-run", dest="failed_run",
                         help="the dispatch run report JSON whose push stage failed")
    parser.add_argument("--since", default=None,
                         help="YYYY-MM-DD; default inferred from --cohort's filename")
    parser.add_argument("--label", default="repair", help="run report label")
    parser.add_argument("--apply", action="store_true",
                         help="execute the plan through Attio and re-read to verify; "
                              "NOT authorized for this incident -- dry by default and left unused")
    parser.add_argument("--report-dir", default=None,
                         help="override the run-report directory (default tools/ingest/runs/)")
    parser.add_argument("--selftest", action="store_true", help="fixtures only, no network")
    args = parser.parse_args(argv)

    if args.selftest:
        failures = selftest()
        return 0 if not failures else 1

    if not args.cohort or not args.failed_run:
        parser.error("--cohort and --failed-run are required outside --selftest")

    rep = run(cohort_path=args.cohort, failed_run_path=args.failed_run, apply=args.apply,
              label=args.label, since=args.since, report_dir=args.report_dir)
    _print_ledger(rep)
    print(f"\nrun report: {rep.get('run_path')}")
    # Balanced only means every row got exactly one decision -- a
    # `repair:api_error` decision still balances the ledger. An apply that
    # hit write failures must never look like a clean success, so it forces
    # a non-zero exit on its own, independent of `balanced`.
    api_errors = rep.get("report", {}).get("api_errors", 0)
    return 0 if (rep["balanced"] and not api_errors) else 1


if __name__ == "__main__":
    sys.exit(main())
