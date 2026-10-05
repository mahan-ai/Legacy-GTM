"""
account_state.py — the shared account state machine.

One pure module computing an account's sweep state: Available, In sequence,
Engaged, Cooling, Exhausted or Blocked (`context/process/04-decision-layer.md`,
"Account state, the table the sweep and the selector share"; 7-day reply
window and 14-day cooldown from `decisions.md`). It is imported by
`screen.py` today (a person at a non-Available account is suppressed) and by
`tools/planner` tomorrow (which picks accounts and, alone, writes
`sweep_state`/`next_sweep` back to Attio). **Nothing here writes** — this
module only computes a view over already-fetched, Attio-shaped dicts. Never
call the network from here; that is why it imports only `Attio` (for its
`value`/`options`/`record_id` static helpers, which need no API key) plus
`dataclasses` and `datetime` — never `reasons.py`, `screen.py`, `qualify.py`
or anything else in `tools/ingest`, so the planner can import this module
standalone without dragging the ingest pipeline in with it.

**The single most important invariant: outcome alone never keeps an account
In sequence — recency does.** 10,118 enrollment rows sit at outcome `Active`
today because their campaigns were *paused*, not completed (the same fact
`screen.py` already had to design around). Trusting `outcome == 'Active'`
here would freeze most of the CRM permanently, with no error and nothing to
notice. So a person counts as active on ONE rule, no special cases: they own
an enrollment whose most recent activity date falls within
`REPLY_WINDOW_DAYS` of today — whatever that enrollment's outcome says.
`test_account_state_stale_active_is_not_in_sequence` is the regression test
for this; do not "fix" it by reading `outcome`.

**The one narrow exception: `outcome == 'Never sent'` (2026-09-16).** A
push that fails after `dispatch._enroll_and_push` already wrote the
enrollment row leaves an enrollment with a real, recent `enrolled_date` but
no email ever sent — `dispatch.PUSH_FAILED_ENROLLMENT_OUTCOME`. Recency
alone would read that row exactly like a real send and freeze the account
In sequence for the full 7-day window over nothing. This is not a
contradiction of the invariant above (which says outcome never *confirms*
activity) — reading `Never sent` only ever *discards* a row, it never keeps
one alive that recency would otherwise drop. `account_view` filters every
`Never sent` enrollment out before any derivation runs: it contributes no
activity date, no active person, no interest_status — the account's state
comes from its other enrollments, or is Available. A `Never sent` row that
also happens to carry a `replied_date`/`interest_status` (should not occur
in practice) is filtered identically; nothing reads those fields on a
`Never sent` row. `test_account_state_never_sent_is_ignored` is the
regression test for this.

`ENGAGED_INTEREST` is deliberately narrower than `screen.IN_PLAY_INTEREST`
(which also holds 'Meeting completed' and 'Won'): the per-person screen keeps
its own four-value set, unchanged, because a completed meeting or a won deal
still means "don't re-contact this person" even off an Engaged account. The
account state uses exactly the two `decisions.md` names ('Interested',
'Meeting booked') for "a human owns the whole account now, freeze it." Do
not unify the two sets in this work package — they answer different
questions at different altitudes.

**Emailable counts do not require `bench is True`.** `bench` is a marker
`write.py`/`queue.py` stamp onto a person once they are found and queued,
not a precondition this module can depend on: this module is what decides
whether an account is Exhausted, which is upstream of any bench write for a
brand-new refill, so requiring `bench` here would be a chicken-and-egg — the
very people this module needs to see, to decide the account isn't
Exhausted, are the ones who haven't been benched yet.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta

from .attio import Attio

STATES = ('Available', 'In sequence', 'Engaged', 'Cooling', 'Exhausted', 'Blocked')

REPLY_WINDOW_DAYS = 7
COOLDOWN_DAYS = 14
ACCOUNT_CAP = 4
# A banked person whose email lookup ran inside this many days and found
# nothing is not supply: the lookup is not paid for again until then
# (15-process-upgrade-build.md C6; the planner's `LOOKUP_RETRY_DAYS`).
LOOKUP_RETRY_DAYS = 30
# C6: a person contacted before is supply again only after this many days
# with no reply (the planner's `RECONTACT_DAYS`).
RECONTACT_DAYS = 90
# A reply of any kind makes a person a conversation, not bank (the
# planner's `fill.REPLIED_CONTACT_STATUS` / `REPLIED_OUTCOMES`).
REPLIED_CONTACT_STATUS = frozenset({'Replied - positive', 'Meeting booked'})
REPLIED_OUTCOMES = frozenset({'Replied - positive', 'Replied - negative', 'Meeting booked'})

# Exactly the two decisions.md names for "a human owns this account now."
# See the module docstring for why this is narrower than screen.IN_PLAY_INTEREST.
ENGAGED_INTEREST = frozenset({'Interested', 'Meeting booked'})

CLOSED_OUTCOMES = frozenset({
    'Completed - no reply', 'Replied - positive', 'Replied - negative',
    'Bounced', 'Unsubscribed', 'Meeting booked',
})

UNREACHABLE_CONTACT_STATUS = frozenset({
    'Unsubscribed', 'Do Not Contact', 'Replied - negative', 'Bounced',
})

BLOCKED_ACCOUNT_STATUS = frozenset({'Do Not Contact'})

# An enrollment closed at this outcome never sent anything — the row exists
# only because `dispatch._enroll_and_push` writes the enrollment BEFORE the
# provider push, and the push itself failed (`dispatch.
# PUSH_FAILED_ENROLLMENT_OUTCOME`). It must count for NOTHING here: no
# activity date, no active person, no interest_status read — the account's
# state comes from its other enrollments, or is Available. See the module
# docstring's 2026-09-16 addition for the incident this fixes (22 cohort
# accounts stuck In sequence on a push that never sent a single email).
NEVER_SENT_OUTCOME = 'Never sent'


def as_date(value) -> date | None:
    """Tolerant ISO-prefix parse. Same shape as `screen._as_date` — copied,
    not imported, because this module may not import `screen` (see the
    module docstring)."""
    if not value:
        return None
    if isinstance(value, date):
        return value
    text = str(value)[:10]
    try:
        return datetime.strptime(text, '%Y-%m-%d').date()
    except ValueError:
        return None


def slices_collide(a: str | None, b: str | None) -> bool:
    """Two slices collide when they agree on every function/level/approach
    token they have in common. Split both on '/', drop empty tokens; blank
    or missing on either side never collides (nothing to compare). Otherwise
    compare the first `min(len(a), len(b))` tokens position by position —
    equal there means collide.

    This is deliberately conservative: 'Ops/L4' (an approach-pending L4, no
    lane chosen yet) collides with 'Ops/L4/podcast', so a pending L4 still
    blocks a same-function/level person rather than risking a double send.
    'Ops/L3/sales' does not collide with 'Ops/L4/sales' (different level),
    and 'Leasing/L2/sales' does not collide with 'Ops/L2/sales' (different
    function).
    """
    tokens_a = [t for t in (a or '').split('/') if t]
    tokens_b = [t for t in (b or '').split('/') if t]
    if not tokens_a or not tokens_b:
        return False
    n = min(len(tokens_a), len(tokens_b))
    return tokens_a[:n] == tokens_b[:n]


@dataclass(frozen=True)
class AccountView:
    state: str
    next_sweep: date | None
    reason: str
    active_person_ids: tuple[str, ...]
    active_slices: tuple[str, ...]
    verified_people: int
    catch_all_people: int
    last_send: date | None
    sequence_end: date | None
    # 2026-10-05: banked target people with no sendable email yet (emails
    # are looked up only for picks), counted as supply by rule 5.
    bankable_people: int = 0

    @property
    def available(self) -> bool:
        return self.state == 'Available'

    @property
    def fillable(self) -> bool:
        """Available, or In sequence with room left.

        `04-decision-layer.md` node 4: up to `ACCOUNT_CAP` people at an
        account, one per slice. That rule needs to keep considering an
        account once it already has an active person, not only when it is
        untouched — "In sequence" just means at least one person is
        currently being sequenced, it says nothing about whether the other
        `ACCOUNT_CAP - 1` slices are free. Blocked/Engaged/Cooling/Exhausted
        are the genuine freezes: a human owns the account, or a send there
        would violate the cooldown, or there's nobody left to send to.
        `screen._account_codes` reads this instead of `available` so the
        slice/cap rule actually runs on an In-sequence account rather than
        being pre-empted by it — see CLAUDE.md, "screen:slice_active and
        screen:account_cap cannot fire today" (fixed 2026-09-15).
        """
        return self.state in ('Available', 'In sequence')

    @property
    def at_cap(self) -> bool:
        return len(self.active_person_ids) >= ACCOUNT_CAP

    def slice_is_active(self, value: str | None) -> bool:
        return any(slices_collide(value, s) for s in self.active_slices)


def _ref_ids(record: dict, slug: str) -> list[str]:
    """Every `target_record_id` a reference attribute points at. `Attio.value`
    has no reference case (it reads `value`/`option`/`full_name`/`domain`/
    `email_address`), so enrollment -> person and company -> deals links are
    read directly off the raw shape, the same way `screen.py` reads them."""
    entries = (record.get('values') or {}).get(slug) or []
    return [e.get('target_record_id') for e in entries if e.get('target_record_id')]


def _bankable(person: dict, own_enrollments: list[dict], today: date) -> bool:
    """A banked target person with no sendable email yet is supply (rule 5,
    2026-10-05): emails are looked up only for picks. Mirrors the planner's
    candidate rule (C6, `fill._screen_stop`) so an account this module calls
    Available is one the planner can actually pick from: a `persona` value;
    never replied; never contacted, or last contacted at least
    RECONTACT_DAYS ago; and no failed lookup inside LOOKUP_RETRY_DAYS
    (`contact_checked_at` empty or at least that old). The caller has
    already excluded active, do-not-contact, unreachable and
    Verified/Catch-all people. `own_enrollments` are this person's
    enrollments, `Never sent` rows already dropped."""
    if not Attio.value(person, 'persona'):
        return False
    if (Attio.value(person, 'contact_status') in REPLIED_CONTACT_STATUS
            or Attio.value(person, 'last_replied')):
        return False
    contacted = [as_date(Attio.value(person, 'last_contacted'))]
    for enr in own_enrollments:
        if Attio.value(enr, 'replied_date') or Attio.value(enr, 'outcome') in REPLIED_OUTCOMES:
            return False
        contacted.append(_activity(enr))
    present = [d for d in contacted if d is not None]
    if present and (today - max(present)).days < RECONTACT_DAYS:
        return False
    checked = as_date(Attio.value(person, 'contact_checked_at'))
    return checked is None or (today - checked).days >= LOOKUP_RETRY_DAYS


def _activity(enrollment: dict) -> date | None:
    """The most recent date this enrollment shows any life at all, over
    whichever of the four candidate fields are present."""
    candidates = (
        as_date(Attio.value(enrollment, 'last_contacted')),
        as_date(Attio.value(enrollment, 'first_sent')),
        as_date(Attio.value(enrollment, 'replied_date')),
        as_date(Attio.value(enrollment, 'enrolled_date')),
    )
    present = [d for d in candidates if d is not None]
    return max(present) if present else None


def account_view(company: dict | None, people, enrollments, *,
                  today: date | None = None, incoming_emailable: int = 0) -> AccountView:
    """Compute the sweep state of one account from its already-fetched
    people and enrollment rows. Pure — no network, no writes.

    `people` are the person records whose `company` points at this account;
    `enrollments` are the campaign_enrollments rows for this account (by
    company or by person). Both are trusted as already scoped to this
    account; this function does not re-filter them.

    `incoming_emailable` is the count of rows the CALLER is about to add
    that would themselves be emailable — it exists so a refill person
    arriving at an otherwise-dry account is not suppressed by the very
    Exhausted state they are there to fix. `screen.py` passes 1 when the
    incoming row carries a Verified or Catch-all email, 0 otherwise.

    State precedence, first match wins:

      1. Blocked      — account_status in BLOCKED_ACCOUNT_STATUS, or
                         sweep_state == 'Blocked', or company do_not_contact.
      2. Engaged      — any enrollment interest_status in ENGAGED_INTEREST,
                         or an open deal on the company or on any person.
      3. In sequence  — active_person_ids is non-empty (recency, not outcome
                         — see the module docstring).
      4. Cooling      — cooldown_end is not None and today < cooldown_end
                         (strict: today == cooldown_end is Available/Exhausted).
      5. Exhausted    — company exists and verified_people + catch_all_people
                         + incoming_emailable + bankable_people == 0.
                         `bankable_people` (2026-10-05) are banked target
                         people: a `persona` value, not do-not-contact or
                         unreachable, not active, no Verified/Catch-all
                         email, never replied, not contacted inside
                         RECONTACT_DAYS, and `contact_checked_at` empty or
                         at least LOOKUP_RETRY_DAYS old (`_bankable`). Emails are looked up only
                         for picks, so they ARE supply. A brand-new company
                         (company is None) has no history to be exhausted
                         from and always reads Available instead — see
                         `test_account_state_no_company`.
      6. Available    — everything else.
    """
    today = today or date.today()
    people = list(people or [])
    enrollments = list(enrollments or [])
    # `Never sent` never sent an email — drop it before ANY derivation
    # touches it, so it contributes no activity date, no active person, no
    # interest_status: every read below (In sequence, Cooling, Engaged) is
    # already blind to it once this line runs.  See `NEVER_SENT_OUTCOME`.
    enrollments = [e for e in enrollments
                   if Attio.value(e, 'outcome') != NEVER_SENT_OUTCOME]

    activities: list[date] = []
    endeds: list[date] = []
    for enr in enrollments:
        act = _activity(enr)
        if act is not None:
            activities.append(act)
        ended = as_date(Attio.value(enr, 'ended_date'))
        if ended is not None:
            endeds.append(ended)

    last_send = max(activities) if activities else None
    ended_max = max(endeds) if endeds else None
    reply_window_end = (last_send + timedelta(days=REPLY_WINDOW_DAYS)
                        if last_send is not None else None)
    seq_candidates = [d for d in (ended_max, reply_window_end) if d is not None]
    sequence_end = max(seq_candidates) if seq_candidates else None
    cooldown_end = (sequence_end + timedelta(days=COOLDOWN_DAYS)
                    if sequence_end is not None else None)

    # ACTIVE PEOPLE — one rule, no special cases: recency, never outcome.
    active_ids: dict[str, None] = {}
    for enr in enrollments:
        act = _activity(enr)
        if act is None or (today - act).days > REPLY_WINDOW_DAYS:
            continue
        for pid in _ref_ids(enr, 'person'):
            active_ids[pid] = None
    active_person_ids = tuple(active_ids)
    active_id_set = set(active_person_ids)

    people_by_id = {Attio.record_id(p): p for p in people}
    enrollments_by_person: dict[str, list[dict]] = {}
    for enr in enrollments:
        for pid in _ref_ids(enr, 'person'):
            enrollments_by_person.setdefault(pid, []).append(enr)
    active_slices_list: list[str] = []
    for pid in active_person_ids:
        person = people_by_id.get(pid)
        if person is None:
            continue
        slice_value = Attio.value(person, 'slice')
        if slice_value:
            active_slices_list.append(slice_value)
    active_slices = tuple(active_slices_list)

    verified_people = 0
    catch_all_people = 0
    bankable_people = 0
    for p in people:
        if Attio.record_id(p) in active_id_set:
            continue
        if Attio.value(p, 'do_not_contact') is True:
            continue
        if Attio.value(p, 'contact_status') in UNREACHABLE_CONTACT_STATUS:
            continue
        has_email = bool((p.get('values') or {}).get('email_addresses'))
        verification = Attio.value(p, 'email_verification')
        if has_email and verification == 'Verified':
            verified_people += 1
        elif has_email and verification == 'Catch-all':
            catch_all_people += 1
        elif _bankable(p, enrollments_by_person.get(Attio.record_id(p), []), today):
            bankable_people += 1

    def view(state: str, next_sweep: date | None, reason: str) -> AccountView:
        return AccountView(
            state=state, next_sweep=next_sweep, reason=reason,
            active_person_ids=active_person_ids, active_slices=active_slices,
            verified_people=verified_people, catch_all_people=catch_all_people,
            last_send=last_send, sequence_end=sequence_end,
            bankable_people=bankable_people,
        )

    # ---- 1. Blocked ----
    account_status = Attio.value(company, 'account_status') if company else None
    sweep_state_val = Attio.value(company, 'sweep_state') if company else None
    company_dnc = Attio.value(company, 'do_not_contact') if company else None

    if account_status in BLOCKED_ACCOUNT_STATUS:
        return view('Blocked', None, f"account_status={account_status}")
    if sweep_state_val == 'Blocked':
        return view('Blocked', None, "sweep_state=Blocked")
    if company_dnc is True:
        return view('Blocked', None, "company do_not_contact")

    # ---- 2. Engaged ----
    for enr in enrollments:
        interest = Attio.value(enr, 'interest_status')
        if interest in ENGAGED_INTEREST:
            return view('Engaged', None, f"interest_status={interest}")
    if company is not None and (company.get('values') or {}).get('associated_deals'):
        return view('Engaged', None, "open deal on company")
    for p in people:
        if (p.get('values') or {}).get('associated_deals'):
            return view('Engaged', None, "open deal on person")

    # ---- 3. In sequence ----
    if active_person_ids:
        reason = (f"last send {last_send.isoformat()}, "
                  f"reply window to {reply_window_end.isoformat()}")
        return view('In sequence', cooldown_end, reason)

    # ---- 4. Cooling ----
    if cooldown_end is not None and today < cooldown_end:
        reason = (f"sequence ended {sequence_end.isoformat()}, "
                  f"cooldown to {cooldown_end.isoformat()}")
        return view('Cooling', cooldown_end, reason)

    # ---- 5. Exhausted ----
    if (company is not None
            and verified_people + catch_all_people + incoming_emailable + bankable_people == 0):
        reason = (f"{verified_people} verified + {catch_all_people} catch-all + "
                  f"{incoming_emailable} incoming + {bankable_people} banked = 0 supply")
        return view('Exhausted', None, reason)

    # ---- 6. Available ----
    if company is None:
        reason = "new company, no history yet"
    else:
        parts = []
        if verified_people:
            parts.append(f"{verified_people} verified")
        if catch_all_people:
            parts.append(f"{catch_all_people} catch-all")
        if incoming_emailable:
            parts.append(f"{incoming_emailable} incoming")
        if bankable_people:
            parts.append(f"{bankable_people} banked")
        reason = (", ".join(parts) + " supply") if parts else "available, no history"
    return view('Available', None, reason)
