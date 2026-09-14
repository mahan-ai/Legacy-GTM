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

from .attio import Attio
from .qualify import load_icp, qualify_coded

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


@dataclass
class Verdict:
    eligible: bool
    reasons: list[str] = field(default_factory=list)
    channels: set[str] = field(default_factory=lambda: {"email", "linkedin"})
    flags: list[str] = field(default_factory=list)  # informational, never block
    # Ledger accounting, appended last so positional construction still works.
    # `codes[0]` is the reason pipeline.py stops a suppressed row with; the
    # rest of the story stays in `reason` as `detail`, never a second stop.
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
    ) -> None:
        self.attio = attio
        self.running_campaign_ids = running_campaign_ids
        self.stale_days = stale_days
        self.today = today or date.today()
        self.icp = load_icp()
        self._enrollments: dict[str, list[dict]] | None = None
        self.uses_fallback = running_campaign_ids is None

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

            campaign_id = Attio.value(row, "instantly_campaign_id") or Attio.value(
                row, "heyreach_campaign_id"
            )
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
            return Verdict(eligible=not icp_fails, reasons=icp_fail_texts,
                           flags=icp_flag_texts, codes=icp_fail_codes,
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
        for row in self._load_enrollments().get(pid, []):
            if Attio.value(row, "interest_status") in IN_PLAY_INTEREST:
                reasons.append(f"in play: {Attio.value(row, 'interest_status')}")
                codes.append("screen:in_play")
                break

        if (person.get("values") or {}).get("associated_deals"):
            reasons.append("person on an open deal")
            codes.append("screen:open_deal")
        elif company and (company.get("values") or {}).get("associated_deals"):
            reasons.append("company on an open deal")
            codes.append("screen:open_deal")

        return Verdict(eligible=not reasons, reasons=reasons, channels=channels,
                       flags=icp_flag_texts, codes=codes, flag_codes=icp_flag_codes)
