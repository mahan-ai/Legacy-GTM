"""
Station 4 — Screen.

Decides who is eligible for outreach. Suppressed people are still **written and
enriched** — they are just not queued. A person we can't contact today still
needs correct data for the day they become eligible.

The load-bearing rule is the enrollment one. 10,118 rows currently sit at
outcome `Active` because their campaigns were *paused*, not completed, so
Instantly's `campaign_completed` event never fired. Screening on row status
alone would suppress the bulk of the list forever, with no error and nothing to
notice. So an enrollment blocks only when its campaign is genuinely running:

  * `running_campaign_ids` supplied  -> authoritative; anything else is stale
  * not supplied                     -> fall back to recency. An `Active` row
                                        with no contact in `stale_days` is
                                        treated as dead, not blocking.

The fallback is a heuristic and says so. Pass the real set from Instantly when
you have it.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

from . import account_state
from .attio import Attio
from .qualify import load_icp, qualify_coded
from .reasons import ACCOUNT_STATE_TO_CODE, SCREEN_ACCOUNT_PRECEDENCE

# The person asked us to stop, or is unreachable for good. Distinct from a bad
# email address — see `email_verification`, which blocks a channel, not a person.
TERMINAL_CONTACT_STATUS = {"Unsubscribed", "Do Not Contact", "Replied - negative"}

# An enrollment in one of these is finished; it never blocks.
CLOSED_OUTCOMES = {
    "Completed - no reply", "Replied - positive", "Replied - negative",
    "Bounced", "Unsubscribed", "Meeting booked",
}

# Reaching one of these means the conversation is live and owned by a human.
IN_PLAY_INTEREST = {"Interested", "Meeting booked", "Meeting completed", "Won"}

DEFAULT_STALE_DAYS = 3

# Review fix (2026-09-16): the email columns `sweep_completed._CAMPAIGN_ID_SLUGS`
# also reads — WP15 made dispatch's write provider-selected
# (`dispatch.ENROLLMENT_ID_SLUG`), so a live Smartlead enrollment carries
# `smartlead_campaign_id` and never `instantly_campaign_id`. This is the
# SECOND reader of the same rows (`sweep_completed` is the first) and was
# left checking only the two old columns — a person actively enrolled in a
# running Smartlead campaign read as unenrolled here and could be re-benched
# and re-queued into it. The id read here is only ever compared against a
# running-campaign-id set of the email provider, so only the email columns
# belong here.
CAMPAIGN_ID_SLUGS = (
    "smartlead_campaign_id", "instantly_campaign_id",
)


@dataclass
class Verdict:
    eligible: bool
    reasons: list[str] = field(default_factory=list)
    channels: set[str] = field(default_factory=lambda: {"email", "linkedin"})
    flags: list[str] = field(default_factory=list)  # informational, never block
    # Ledger accounting, appended last so positional construction still works.
    # `codes[0]` is now the reason the **queue** stage stops a suppressed row
    # with (screen itself never stops — every code here is flagged on the
    # **screen** stage instead, purely for visibility); the rest of the
    # story stays in `reason` as `detail`, never a second stop.
    codes: list[str] = field(default_factory=list)
    flag_codes: list[str] = field(default_factory=list)

    @property
    def reason(self) -> str:
        return ", ".join(self.reasons) or "eligible"


def _as_date(value) -> date | None:
    if not value:
        return None
    if isinstance(value, date):
        return value
    text = str(value)[:10]
    try:
        return datetime.strptime(text, "%Y-%m-%d").date()
    except ValueError:
        return None


class Screener:
    def __init__(
        self,
        attio: Attio,
        running_campaign_ids: set[str] | None = None,
        stale_days: int = DEFAULT_STALE_DAYS,
        today: date | None = None,
        account_views: dict[str, account_state.AccountView] | None = None,
    ) -> None:
        self.attio = attio
        self.running_campaign_ids = running_campaign_ids
        self.stale_days = stale_days
        self.today = today or date.today()
        self.icp = load_icp()
        self._enrollments: dict[str, list[dict]] | None = None
        self.uses_fallback = running_campaign_ids is None
        # Injection point for tests and for WP5's planner: a caller who
        # already has an AccountView for a company hands it in here rather
        # than paying for `_account_view`'s own `referencing` calls.
        self._injected_views = account_views or {}
        self._account_cache: dict[str, account_state.AccountView] = {}
        # WP6b review fix: `AccountView.active_slices` (account_state.py)
        # only ever collects people with a NON-empty `slice`, so a person
        # whose slice is unset never shows up there at all — the raw
        # `people` fetch is cached here, alongside the view, so
        # `_has_unclassified_active_person` can still see them without a
        # second `referencing` call.
        self._people_cache: dict[str, list[dict]] = {}

    # ------------------------------------------------------------- enrollments

    def _load_enrollments(self) -> dict[str, list[dict]]:
        """Index enrollments by person — but only the ones that can suppress.

        There are 37,328 enrollment rows and paging all of them costs ~150s on
        every run, before a single lead is screened. The overwhelming majority
        are closed and can never block anyone. Server-side filters return in
        ~1.5s each, so we fetch only the two categories that matter:

          * outcome Active / Paused   -> candidate blockers (see below)
          * interest_status in play   -> a live human-owned conversation

        A row with no outcome at all is not fetched and therefore never blocks.
        That is deliberate: no outcome is no evidence the campaign is live, and
        assuming "live" is exactly the mistake that has 10,118 people suppressed.
        """
        if self._enrollments is None:
            index: dict[str, list[dict]] = {}
            seen: set[str] = set()

            def absorb(rows: list[dict]) -> None:
                for row in rows:
                    rid = Attio.record_id(row)
                    if rid in seen:
                        continue
                    seen.add(rid)
                    for link in (row.get("values") or {}).get("person") or []:
                        pid = link.get("target_record_id")
                        if pid:
                            index.setdefault(pid, []).append(row)

            for outcome in ("Active", "Paused"):
                absorb(self.attio.query("campaign_enrollments", {"outcome": outcome}))
            for status in sorted(IN_PLAY_INTEREST):
                absorb(self.attio.query("campaign_enrollments", {"interest_status": status}))

            self._enrollments = index
        return self._enrollments

    def _blocking_enrollment(self, person_id: str) -> str | None:
        for row in self._load_enrollments().get(person_id, []):
            outcome = Attio.value(row, "outcome")
            if outcome in CLOSED_OUTCOMES:
                continue
            if outcome not in ("Active", "Paused", None):
                continue

            campaign_id = None
            for slug in CAMPAIGN_ID_SLUGS:
                campaign_id = Attio.value(row, slug)
                if campaign_id:
                    break
            if self.running_campaign_ids is not None:
                if campaign_id and campaign_id in self.running_campaign_ids:
                    return f"active enrollment in running campaign {campaign_id}"
                continue

            # No campaign-state feed. Treat a row with no recent contact as dead
            # rather than assume it's live — assuming live is what suppresses
            # 10,118 people.
            last = _as_date(Attio.value(row, "last_contacted"))
            if last and (self.today - last) <= timedelta(days=self.stale_days):
                return f"enrollment contacted {(self.today - last).days}d ago"
        return None

    # ------------------------------------------------------------------ screen

    def screen(self, person: dict | None, company: dict | None = None,
               row=None) -> Verdict:
        """History screening plus the ICP gate.

        The gate (`qualify`) reads company + person FACTS against icp.json —
        deterministic, and the only thing standing between the CRM and the
        Campaign queue. Everything is still written to Attio either way; a
        failing pair just never queues. A person not yet in Attio has no
        history to disqualify them, but the company facts still apply.
        """
        icp_fails, icp_flags = qualify_coded(company, person, self.icp, row)
        icp_fail_codes = [c for c, _ in icp_fails]
        icp_fail_texts = [t for _, t in icp_fails]
        icp_flag_codes = [c for c, _ in icp_flags]
        icp_flag_texts = [t for _, t in icp_flags]

        if person is None:
            # A brand-new person still lands at a real company, and that
            # company can already be Cooling/Blocked/Engaged/at cap — today
            # this branch returned before any account check ran, which is
            # exactly the gap `_account_codes` closes. Computed through the
            # same helper the person-present path uses below, so the two can
            # never disagree about what an account state means.
            account_reasons, account_codes = self._account_codes(person, company, row)
            fail_reasons = icp_fail_texts + account_reasons
            fail_codes = icp_fail_codes + account_codes
            if row is not None:
                blocking = next((c for c in fail_codes if c in SCREEN_ACCOUNT_PRECEDENCE), None)
                if blocking:
                    row.bench_reason = blocking
            return Verdict(eligible=not fail_reasons, reasons=fail_reasons,
                           flags=icp_flag_texts, codes=fail_codes,
                           flag_codes=icp_flag_codes)

        reasons: list[str] = list(icp_fail_texts)
        codes: list[str] = list(icp_fail_codes)
        channels = {"email", "linkedin"}
        pid = Attio.record_id(person)

        if Attio.value(person, "do_not_contact") is True:
            reasons.append("do_not_contact")
            codes.append("screen:do_not_contact")

        status = Attio.value(person, "contact_status")
        if status in TERMINAL_CONTACT_STATUS:
            reasons.append(f"contact_status={status}")
            codes.append("screen:contact_status")

        # A bad address blocks the email channel only. All 140 bounced records
        # have LinkedIn URLs and are reachable today; suppressing the person
        # outright is what made them invisible.
        if Attio.value(person, "email_verification") == "Invalid":
            channels.discard("email")
        if not (person.get("values") or {}).get("email_addresses"):
            channels.discard("email")
        if not Attio.value(person, "linkedin"):
            channels.discard("linkedin")
        if not channels:
            reasons.append("no reachable channel")
            codes.append("screen:no_channel")

        next_eligible = _as_date(Attio.value(person, "next_eligible"))
        if next_eligible and next_eligible > self.today:
            reasons.append(f"next_eligible {next_eligible.isoformat()}")
            codes.append("screen:cooling_off")

        blocking = self._blocking_enrollment(pid)
        if blocking:
            reasons.append(blocking)
            codes.append("screen:running_campaign")

        # A live conversation is owned by a human; outbound must not cut across it.
        # (Named `enr`, not `row` — `row` is this method's own parameter, the
        # normalize.Row the account-block check below still needs.)
        for enr in self._load_enrollments().get(pid, []):
            if Attio.value(enr, "interest_status") in IN_PLAY_INTEREST:
                reasons.append(f"in play: {Attio.value(enr, 'interest_status')}")
                codes.append("screen:in_play")
                break

        if (person.get("values") or {}).get("associated_deals"):
            reasons.append("person on an open deal")
            codes.append("screen:open_deal")
        elif company and (company.get("values") or {}).get("associated_deals"):
            reasons.append("company on an open deal")
            codes.append("screen:open_deal")

        # Account-level state machine, appended LAST: every existing check
        # above already decided codes[0] on the rows it fires on today, so
        # landing this after them leaves every one of those codes exactly
        # where it is. A row lands in exactly one of the new buckets, per
        # SCREEN_ACCOUNT_PRECEDENCE — see `_account_codes`.
        account_reasons, account_codes = self._account_codes(person, company, row)
        reasons.extend(account_reasons)
        codes.extend(account_codes)

        if row is not None:
            blocking = next((c for c in codes if c in SCREEN_ACCOUNT_PRECEDENCE), None)
            if blocking:
                row.bench_reason = blocking

        return Verdict(eligible=not reasons, reasons=reasons, channels=channels,
                       flags=icp_flag_texts, codes=codes, flag_codes=icp_flag_codes)

    # --------------------------------------------------------------- account

    def _account_view(self, company: dict | None, row=None) -> account_state.AccountView | None:
        """The account's sweep state, cached per company for this Screener's
        lifetime. `company is None` means a brand-new company with no
        history at all — never suppress on that, so this returns None and
        `_account_codes` treats None as "nothing to block on".

        An entry in `account_views` (constructor injection, for tests and
        for WP5's planner) is served before this computes anything itself.
        """
        if company is None:
            return None
        cid = Attio.record_id(company)
        if cid in self._injected_views:
            return self._injected_views[cid]
        if cid in self._account_cache:
            return self._account_cache[cid]

        # Two separate reads, not an extension of `_load_enrollments` — that
        # index deliberately fetches only Active/Paused/in-play rows, and
        # this state machine needs the CLOSED rows too (Cooling reads
        # `ended_date`). Keeping them separate is what guarantees no
        # existing screen decision moves.
        people = self.attio.referencing("people", "company", [cid], target_object="companies")
        enrollments = self.attio.referencing(
            "campaign_enrollments", "company", [cid], target_object="companies"
        )

        if row is None:
            # run.py's CLI loop calls screen(person, company) with no row.
            # Without it we cannot know whether this person is the refill
            # that would un-Exhaust the account, so assume yes — over-
            # counting here only ever avoids a wrong Exhausted suppression.
            incoming_emailable = 1
        else:
            # A persona row (the people search, C2) is a banked target
            # person once written: supply even with no email yet, the same
            # rule `account_state` rule 5 applies to banked records
            # (2026-10-05). Without it a first banking reads its own fresh
            # account Exhausted.
            incoming_emailable = 1 if (
                getattr(row, "email_verification", None) in ("Verified", "Catch-all")
                or getattr(row, "persona", None)
            ) else 0

        view = account_state.account_view(
            company, people, enrollments, today=self.today,
            incoming_emailable=incoming_emailable,
        )
        self._account_cache[cid] = view
        self._people_cache[cid] = people
        return view

    def _has_unclassified_active_person(self, company: dict | None,
                                        view: "account_state.AccountView") -> bool:
        """True when an already-active person at this account has no
        `slice` set at all — the case `AccountView.active_slices` cannot
        see (it drops falsy slices before this ever reaches `screen.py`).

        Only consulted from `_account_codes` when the INCOMING row's own
        slice is also unset: two unclassified people are the exact
        "distinct slice" failure decisions.md forbids (e.g. four leasing
        managers at one firm, all still awaiting `outreach_track` /
        classification) that a same-known-slice comparison can never
        catch. No people were fetched for an injected `AccountView` (tests,
        `tools/planner`), so this degrades to "unknown" (False) there,
        same as before this fix — only the real `_account_view` fetch path
        gains the check.
        """
        if company is None or not view.active_person_ids:
            return False
        cid = Attio.record_id(company)
        people = self._people_cache.get(cid)
        if not people:
            return False
        active_ids = set(view.active_person_ids)
        return any(Attio.record_id(p) in active_ids and not Attio.value(p, "slice")
                  for p in people)

    def _account_codes(self, person: dict | None, company: dict | None,
                        row=None) -> tuple[list[str], list[str]]:
        """(reasons, codes) for the account/slice/cap block, computed once so
        the person-present and person-is-None screen() paths can never
        disagree. Empty when the account is fillable (Available or In
        sequence with room), under cap, and the row's slice isn't already
        active there.

        Every code returned here ends up flagged on the **screen** stage
        (`pipeline.ledger_row`) and, when the row is suppressed, becomes the
        reason the **queue** stage stops it with (`codes[0]`) — screen.py
        itself never stops a row any more, it only decides and annotates.

        The elif chain is deliberate: a row lands in exactly ONE new bucket,
        per SCREEN_ACCOUNT_PRECEDENCE — a non-fillable account state
        (Blocked/Engaged/Cooling/Exhausted) is checked first, and the
        slice/cap rules apply to anything fillable, In-sequence included —
        see `account_state.AccountView.fillable`. Before 2026-09-15 this
        checked `view.available` here, which made `screen:slice_active` and
        `screen:account_cap` structurally unreachable: the moment either
        rule's condition could be true, `account_state.account_view` had
        already returned 'In sequence' one precedence step earlier, so the
        row stopped there instead. `screen:account_in_sequence` stays in the
        reason vocabulary (`ACCOUNT_STATE_TO_CODE`, `reasons.py`) for
        whatever else reads a raw `AccountView.state`, but `Screener.screen`
        itself can no longer produce it — every account that has an active
        person now either has room (eligible) or doesn't (`slice_active` /
        `account_cap`).
        """
        reasons: list[str] = []
        codes: list[str] = []
        view = self._account_view(company, row)
        if view is not None and not view.fillable:
            reasons.append(f"account {view.state}: {view.reason}")
            codes.append(ACCOUNT_STATE_TO_CODE[view.state])
        elif view is not None:
            candidate = getattr(row, "slice", None) or (
                Attio.value(person, "slice") if person else None
            )
            if candidate and view.slice_is_active(candidate):
                reasons.append(f"slice {candidate} already active at this account")
                codes.append("screen:slice_active")
            elif not candidate and self._has_unclassified_active_person(company, view):
                # WP6b review fix: an unset slice is UNKNOWN, not "obviously
                # distinct" from whoever is already active. `slices_collide`'s
                # own docstring treats a partial (but present) slice as
                # colliding rather than assuming distinctness it cannot
                # prove ("deliberately conservative... risking a double
                # send") — a fully unset slice deserves the same reading,
                # not the opposite one. Most rows have no `outreach_track`
                # yet (only the finder's CSV sets it), so without this an
                # account could queue any number of unclassified people at
                # once — exactly the "four leasing managers" case
                # decisions.md forbids.
                reasons.append("an unclassified active person already exists at this "
                               "account (slice unset on both sides)")
                codes.append("screen:slice_active")
            elif view.at_cap:
                reasons.append(
                    f"{len(view.active_person_ids)} already active at this account "
                    f"(cap {account_state.ACCOUNT_CAP})"
                )
                codes.append("screen:account_cap")
        return reasons, codes
