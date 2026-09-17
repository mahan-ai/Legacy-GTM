"""
sweep_completed — the deterministic completion sweep.

Smartlead publishes no `campaign_completed` event (design §2.6,
`context/process/10-smartlead-migration.md`), and `06-instantly-dispatch.md`
already records what that gap costs: the Instantly event was never
subscribed for most of the CRM's life and 10,118 enrollment rows sat at
`Active` forever because nothing ever closed them. This sweep is
provider-agnostic and derives the close from the campaign's OWN steps — an
`Active` enrollment whose `first_sent` plus its campaign's own sequence
duration plus the reply window has passed with no reply is completed,
whichever platform ran the send. It is a daily job, not an event handler:
`python3 -m tools.ingest.sweep_completed [--apply]`.

Pure core, no Attio, no provider, no clock of its own: `judge_enrollment`
and `find_completed_enrollments` take already-fetched enrollment dicts and
an already-resolved `{campaign_id: Campaign}` map, and a `today` the caller
supplies. The CLI (`run`, `main`) is the only part that reads Attio, resolves
campaigns through a `SendingProvider`, and writes the close.

Review fix (2026-09-15, medium): "resolves campaigns through a
SendingProvider" is now ONE PER ERA, never one shared client for every id.
A Smartlead numeric id and an Instantly hash id are never valid keys into
the other vendor's API — `_build_slug_providers`/`_resolve_campaigns` route
each id to the client for the column it actually came from
(`_SLUG_PROVIDER_NAME`). This was written when HeyReach had no
`SendingProvider` at all, so its column honestly stopped every row at
`sweep:campaign_unknown`. WPL4 unit D (below) replaces that with something
stronger for LinkedIn specifically: not "no client yet", but "no client
EVER, by design" — a LinkedIn row's close never depends on resolving a
campaign, whether or not `heyreach.py`'s `HeyReachProvider` exists or is
ready.

Never invent a default sequence duration. A campaign we cannot read stops
its rows at `sweep:campaign_unknown` — it does not fall back to the day-8
figure the podcast/mentorship lanes happen to use; a 1-step sales campaign
(duration 0) and a 3-step podcast campaign (duration 8) must both close on
their own numbers.

WPL4 unit D: LinkedIn stragglers, a fixed 21-day horizon, no campaign read.
A LinkedIn enrollment normally closes on HeyReach's own `campaign_completed`
webhook (`events.handle_heyreach` -> `apply_event` -> `_campaign_completed`),
which is why a row the event already closed stops here at `sweep:not_active`
— this sweep never re-closes it. This sweep is the straggler net for the two
cases the event never fires for: a connection request that was never
accepted (no acceptance, no messages, no completion — the lead just goes
quiet) and a campaign that finishes without ever POSTing the event. Unlike
every email row, a LinkedIn row's duration is NOT its campaign's own step
delays: HeyReach's sequence is a branching tree (`conditionalNode`/
`unconditionalNode`, `context/research/heyreach-api-2026-09-16.md` §6), not
this module's flat `Step` tuple, and a lead who never accepts the request
never reaches messages 1–3 at all — there is no single "this campaign takes
N days" number to read. So a LinkedIn row's close is judged on a fixed
21-day horizon from `first_sent` alone (`LINKEDIN_HORIZON_DAYS`), never on a
resolved campaign's steps, and `_resolve_campaigns` never spends a call
reading one.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import date, timedelta

from . import account_state
from . import events
from . import provider as provider_mod
from . import report as report_mod
from .attio import Attio
from .ledger import Ledger, LedgerError
from .provider import Campaign, Step
from .reasons import SWEEP_FLAGS, SWEEP_REASONS

# Aliased, never hardcoded: the whole point of this module is that a
# campaign's own steps decide its duration, and the reply window on top of
# that is the one constant every lane shares (`decisions.md`, "7-day reply
# window, then a 14-day cooldown").
REPLY_WINDOW_DAYS = account_state.REPLY_WINDOW_DAYS

# WPL4 unit D. LinkedIn has no per-campaign duration to read (module
# docstring, above) — every LinkedIn row closes on the SAME fixed horizon
# from `first_sent`, never on a resolved campaign's own steps.
LINKEDIN_CHANNEL = "LinkedIn"
LINKEDIN_HORIZON_DAYS = 21   # decisions.md / 11-linkedin-heyreach.md §1: request + 3 + 7 +
                             # the 7-day reply window. Also HeyReach's own connection-request
                             # withdrawal window (research §6, `toBeWithdrawnAfterDays: 21`),
                             # so a still-pending request is never closed before HeyReach
                             # itself gives up on it.
LINKEDIN_SEQUENCE_DAYS = LINKEDIN_HORIZON_DAYS - REPLY_WINDOW_DAYS  # 14, reported as
                             # `duration_days` so the fact stays consistent with the email
                             # formula (due = first_sent + duration_days + REPLY_WINDOW_DAYS).


def is_linkedin(enrollment: dict) -> bool:
    """The `channel` select first (dispatch writes it, `01-crm-schema.md`),
    the `heyreach_campaign_id` column second. Either alone is enough, so a
    legacy row written before the channel field existed is still judged as
    LinkedIn."""
    return (Attio.value(enrollment, "channel") == LINKEDIN_CHANNEL
            or bool(Attio.value(enrollment, "heyreach_campaign_id")))

# The Smartlead-first, Instantly-second, HeyReach-third order — the sweep
# closes rows from every era, not just the current provider.
_CAMPAIGN_ID_SLUGS = (
    "smartlead_campaign_id", "instantly_campaign_id", "heyreach_campaign_id",
)

# Review fix (2026-09-15, medium): which SendingProvider (by the same names
# `provider.get()`/`_get_provider` understand) owns each id column. A
# Smartlead numeric id and an Instantly hash id are never valid keys into
# the OTHER vendor's API — asking one client for both eras' ids is exactly
# how every pre-migration row died at `sweep:campaign_unknown` no matter
# which `SENDING_PROVIDER` the sweep ran under.
#
# WPL4 unit D: `heyreach_campaign_id` stays in this map for shape (every
# slug this module knows about names a provider), but `_resolve_campaigns`
# below never asks it for anything — a LinkedIn row's close is judged on a
# fixed 21-day horizon, never a resolved campaign's steps (module
# docstring), so there is nothing for a HeyReach client to answer here even
# now that `heyreach.py`/`HeyReachProvider` exist as a sibling package's
# file. Skipping the slug entirely, rather than building the client and
# never calling it, is what keeps this sweep from gaining a dependency on
# that client's readiness (its own test suite is not green yet as of
# 2026-09-17) and from spending a single call resolving an id whose answer
# `judge_enrollment` would throw away regardless.
_SLUG_PROVIDER_NAME = {
    "smartlead_campaign_id": "smartlead",
    "instantly_campaign_id": "instantly",
    "heyreach_campaign_id": "heyreach",
}


def _ref_id(record: dict, slug: str) -> str | None:
    """The first `target_record_id` a reference attribute points at, or
    None. Copied from `account_state._ref_ids`/`events._ref_ids`, not
    imported — this module's pure core stays free of any Attio-touching
    dependency (see the module docstring)."""
    entries = (record.get("values") or {}).get(slug) or []
    for e in entries:
        rid = e.get("target_record_id")
        if rid:
            return rid
    return None


def _campaign_id_of(enrollment: dict) -> str | None:
    """Smartlead's column first, then Instantly's, then HeyReach's, so the
    sweep closes both the current era and the legacy one."""
    for slug in _CAMPAIGN_ID_SLUGS:
        value = Attio.value(enrollment, slug)
        if value:
            return str(value)
    return None


def sequence_duration_days(campaign: Campaign) -> int:
    """Sum of every step's `delay_after_days` — our after-semantics,
    already normalised by whichever provider built this `Campaign` (WP11's
    `SmartleadProvider` inverts Smartlead's own before-semantics on read).
    A 3-step podcast campaign `[3, 5, 0]` is 8; a 1-step sales campaign
    `[0]` is 0. Never the literal 8 — that is exactly the default this
    function must not fall back to."""
    return sum(step.delay_after_days for step in campaign.steps)


def judge_enrollment(enrollment: dict, campaigns: dict[str, Campaign | None],
                      today: date) -> tuple[bool, str | None, dict]:
    """One enrollment's verdict: `(completed, stop_reason_or_None, facts)`.

    `facts` accumulates as far as the judgement gets — every key is always
    present, but `first_sent`/`due`/`duration_days` stay `None` past the
    point this row stopped short of computing them. `campaign_name` prefers
    the resolved campaign's own name (once one is known) over whatever the
    enrollment itself carries, so a renamed campaign's rows report the
    current name.

    Order, each its own reason: not Active -> `sweep:not_active`; a
    genuinely ENGAGED reply -> `sweep:replied`; no `first_sent` ->
    `sweep:not_sent`; no campaign id on any provider column ->
    `sweep:no_campaign`; that id not resolvable -> `sweep:campaign_unknown`;
    the reply window still open -> `sweep:window_open`; otherwise completed.

    WPL4 unit D: a LinkedIn row (`is_linkedin`) branches right after the
    `first_sent` check, before the `campaign_id`/`campaigns.get(...)` lookups
    below even run — see the module docstring for why a per-campaign
    duration is impossible for this channel. A LinkedIn row with no campaign
    id on any column still stops `sweep:no_campaign` (the same reason an
    email row with no id gets, for the same missing fact); otherwise its
    `duration_days`/`due` are computed from the fixed
    `LINKEDIN_HORIZON_DAYS`, never a resolved campaign, and it is judged
    against the same `due >= today` test every other row uses. A LinkedIn
    row therefore can never stop `sweep:campaign_unknown` — there is no
    campaign lookup on this path to fail.

    Review fix (2026-09-15, medium): "a genuinely ENGAGED reply", not "a
    reply of any kind" as this used to read. `events.apply_event`'s
    `reply_received` branch writes `replied_date`/`replies` on EVERY reply,
    sentiment or none — and sentiment only ever rides on a SEPARATE
    `LEAD_CATEGORY_UPDATED` event Smartlead does not always send (§2.5;
    Luka has not created his own categories yet, so an un-sentimented
    reply is the COMMON case, not an edge case). Stopping at `sweep:replied`
    for every reply, sentiment or not, meant a "not now" left the row
    Active FOREVER: it never gets a terminal outcome (nothing in the
    webhook path sets one without sentiment) and this sweep — the only
    other thing that ever closes a row — refused to touch it either,
    breaking `context/process/e2e-tests.md` §7's "every enrollment row
    leaves Active for a terminal outcome within 10 days of first send".
    Only `interest_status in account_state.ENGAGED_INTEREST` — the exact
    fact a POSITIVE reply sets (decisions.md: "Positive reply freezes the
    account"; a negative or unclassified one does not) — freezes the row
    here now; a neutral or negative reply with no interest_status still
    runs its course and closes on schedule like a plain no-reply row,
    `outcome` ending "Completed - no reply" the same way (an acceptable,
    known wrinkle in that specific label's wording for a row that did in
    fact get a reply — flagged as an open issue below, not fixed here: a
    distinct terminal outcome value would need a new Attio select option,
    which is a schema change outside a review fix's scope).
    """
    campaign_id = _campaign_id_of(enrollment)
    linkedin = is_linkedin(enrollment)
    facts: dict = {
        "id": Attio.record_id(enrollment),
        "campaign_id": campaign_id,
        "campaign_name": Attio.value(enrollment, "campaign_name"),
        "channel": LINKEDIN_CHANNEL if linkedin else None,
        "first_sent": None,
        "due": None,
        "duration_days": None,
        "person_id": _ref_id(enrollment, "person"),
        "company_id": _ref_id(enrollment, "company"),
    }

    if Attio.value(enrollment, "outcome") != "Active":
        return False, "sweep:not_active", facts

    interest_status = Attio.value(enrollment, "interest_status")
    if interest_status in account_state.ENGAGED_INTEREST:
        return False, "sweep:replied", facts

    first_sent = account_state.as_date(Attio.value(enrollment, "first_sent"))
    if first_sent is None:
        return False, "sweep:not_sent", facts
    facts["first_sent"] = first_sent

    if linkedin:
        # WPL4 unit D: no campaign id -> the exact same missing-fact reason
        # an email row gets; otherwise a fixed horizon, never a campaign
        # read (module docstring).
        if not campaign_id:
            return False, "sweep:no_campaign", facts
        facts["duration_days"] = LINKEDIN_SEQUENCE_DAYS
        due = first_sent + timedelta(days=LINKEDIN_HORIZON_DAYS)
        facts["due"] = due
        if due >= today:
            return False, "sweep:window_open", facts
        return True, None, facts

    if not campaign_id:
        return False, "sweep:no_campaign", facts

    campaign = campaigns.get(campaign_id)
    if campaign is None:
        return False, "sweep:campaign_unknown", facts

    facts["campaign_name"] = campaign.name or facts["campaign_name"]
    duration = sequence_duration_days(campaign)
    facts["duration_days"] = duration
    due = first_sent + timedelta(days=duration + REPLY_WINDOW_DAYS)
    facts["due"] = due
    if due >= today:
        return False, "sweep:window_open", facts

    return True, None, facts


def find_completed_enrollments(enrollments: list[dict], campaigns: dict[str, Campaign | None],
                                today: date) -> list[dict]:
    """A thin filter over `judge_enrollment`: the `facts` dict of every row
    it judged completed. This is the signature design section 2.6 names;
    the CLI calls `judge_enrollment` directly so every stopped row still
    carries its own reason on the ledger — this function alone would throw
    that account away."""
    out = []
    for enrollment in enrollments:
        completed, _reason, facts = judge_enrollment(enrollment, campaigns, today)
        if completed:
            out.append(facts)
    return out


# ─────────────────────────────────────────────────────────────────── CLI


def _get_provider(name: str | None, *, dry_run: bool):
    """`provider.get()` for every name it already knows; `smartlead`
    imported directly, because `provider._REGISTRY` only gains that entry in
    WP15's cutover (`tools/ingest/CLAUDE.md`, "OPEN ISSUE"). Kept as its own
    function so the CLI and the eventual WP15 registry entry are the only
    two places that need to change."""
    resolved = provider_mod.resolved_name(name)
    if resolved == "smartlead":
        from .smartlead import SmartleadProvider
        return SmartleadProvider(dry_run=dry_run)
    return provider_mod.get(dry_run=dry_run, name=name)


def _build_slug_providers(*, dry_run: bool) -> dict[str, object | None]:
    """One provider client per id column, keyed by the slug it belongs to
    (`_SLUG_PROVIDER_NAME`) — built once per run, never per row or per id.
    A name `_get_provider` cannot build (`ProviderError`) maps to `None`
    rather than failing the whole sweep; `_resolve_campaigns` treats a
    `None` provider as "every id on this column resolves to
    `sweep:campaign_unknown`" for the columns it actually reads.

    WPL4 unit D: whatever this returns for `heyreach_campaign_id` — a real
    `HeyReachProvider`, or `None` if one couldn't be built — is moot.
    `_resolve_campaigns` skips that slug before it ever looks at
    `slug_providers`, so building (or failing to build) a HeyReach client
    here has zero effect on any LinkedIn row's outcome; this function keeps
    trying anyway only because iterating `_SLUG_PROVIDER_NAME` uniformly is
    simpler than special-casing one key out of a three-entry dict."""
    out: dict[str, object | None] = {}
    for slug, name in _SLUG_PROVIDER_NAME.items():
        try:
            out[slug] = _get_provider(name, dry_run=dry_run)
        except provider_mod.ProviderError:
            out[slug] = None
    return out


def _resolve_campaigns(enrollments: list[dict],
                        slug_providers: dict[str, object | None]) -> dict[str, Campaign | None]:
    """One `provider.campaign(cid)` read per distinct id, never per row — 35
    campaigns cost 35 reads on a queue of thousands of enrollments.

    Review fix (2026-09-15, medium): each id is resolved against the
    provider whose OWN column it came from (`slug_providers[slug]`), never
    against whichever single provider the sweep happens to be configured
    for. Before this fix, every id was asked of one shared provider client,
    so a Smartlead-configured sweep could never resolve an Instantly or
    HeyReach id (and vice versa) — exactly the legacy rows this module's
    docstring claims to close across every era. A column whose provider is
    `None` (no `SendingProvider` built for it) resolves every one of its
    ids to `None` without a call. A read that raises is caught per id and
    stored as `None`, same as before: `judge_enrollment` already treats
    that identically to "not found" (`sweep:campaign_unknown`), never a
    crashed run.

    WPL4 unit D: `heyreach_campaign_id` is skipped here entirely, never
    added to `candidates` — LinkedIn never needs a campaign read (module
    docstring, `is_linkedin`'s branch in `judge_enrollment`), so this
    function spends no call resolving one and gains no dependency on
    whatever HeyReach client `slug_providers` happens to hold at run time
    (built or not, healthy or not — WPL1's own client is a sibling
    package's file and this sweep never waits on its readiness)."""
    candidates: dict[str, set[str]] = {slug: set() for slug in _CAMPAIGN_ID_SLUGS}
    for enrollment in enrollments:
        for slug in _CAMPAIGN_ID_SLUGS:
            if slug == "heyreach_campaign_id":
                continue  # LinkedIn never needs a campaign read — see above
            value = Attio.value(enrollment, slug)
            if value:
                candidates[slug].add(str(value))

    resolved: dict[str, Campaign | None] = {}
    for slug, ids in candidates.items():
        provider = slug_providers.get(slug)
        for cid in ids:
            if provider is None:
                resolved[cid] = None
                continue
            try:
                resolved[cid] = provider.campaign(cid)
            except Exception:
                resolved[cid] = None
    return resolved


def run(*, apply: bool, label: str, limit: int | None, provider_name: str | None,
        report_dir: str | None, today: date | None = None) -> dict:
    """One sweep: fetch every `Active` enrollment, judge it, close the ones
    that are completed. Dry by default — `apply` is the only thing that
    writes, exactly like every other station in this tool."""
    started = report_mod.now_iso()
    today = today or date.today()

    attio = Attio(dry_run=not apply)
    enrollments = attio.query("campaign_enrollments", {"outcome": "Active"})
    if limit is not None:
        enrollments = enrollments[:limit]

    provider = _get_provider(provider_name, dry_run=True)  # reads only, never writes; reported below
    slug_providers = _build_slug_providers(dry_run=True)  # every era's own client, reads only
    campaigns = _resolve_campaigns(enrollments, slug_providers)

    led = Ledger("ingest", vocabulary=SWEEP_REASONS, flag_vocabulary=SWEEP_FLAGS)
    sweep_stage = led.stage("sweep")
    close_stage = led.stage("close")

    sweep_stage.arrive(enrollments)
    to_close: list[tuple[dict, dict]] = []
    for enrollment in enrollments:
        completed, reason, facts = judge_enrollment(enrollment, campaigns, today)
        if completed:
            sweep_stage.pass_on(enrollment)
            to_close.append((enrollment, facts))
        else:
            sweep_stage.stop(enrollment, reason)

    sink = events.EventSink(attio)
    # Review fix (2026-09-15, medium): one batched company read for the
    # whole run instead of one `companies` query per row inside the loop
    # below (see `EventSink.preload_sweep_states`'s docstring) — both the
    # efficiency fix (10,118+ rows was 10,118+ queries) and the correctness
    # fix: a read failure now raises `SweepStateUnknown` out of
    # `_campaign_completed` for just the affected companies' rows, caught
    # by the existing `except Exception` below as `close:apply_failed`,
    # rather than every per-row failure silently reading as "not Blocked".
    close_company_ids = [sink.company_id(None, enrollment) for enrollment, _facts in to_close]
    unread_companies = sink.preload_sweep_states(close_company_ids)
    if unread_companies:
        print(f"sweep_completed: {len(unread_companies)} company sweep_state "
              f"read(s) failed and will stop their row(s) close:apply_failed",
              file=sys.stderr)

    close_stage.arrive([e for e, _facts in to_close])
    closed_ids: list[str] = []
    would_close: list[dict] = []
    for enrollment, facts in to_close:
        would_close.append({
            "id": facts["id"], "campaign_id": facts["campaign_id"],
            "campaign_name": facts["campaign_name"],
        })
        company_id = sink.company_id(None, enrollment)
        try:
            # Review fix (2026-09-15, high): `ended_date=facts["due"]`, not
            # the sweep's own run date — see `events._campaign_completed`'s
            # docstring. Closing the historical backlog must anchor each
            # row's cooldown on when ITS sequence ended, not on today.
            closed = events._campaign_completed(sink, enrollment, company_id,
                                                 ended_date=facts["due"])
            sink.touch_enrollment(enrollment, closed["enroll_values"])
        except Exception as e:
            close_stage.stop(enrollment, "close:apply_failed", detail=str(e))
            continue
        if not closed["company_id"]:
            close_stage.flag(enrollment, "close:no_company")
        if closed["engaged_freeze_kept"]:
            close_stage.flag(enrollment, "close:engaged_freeze_kept")
        if closed["blocked_freeze_kept"]:
            close_stage.flag(enrollment, "close:blocked_freeze_kept")
        close_stage.pass_on(enrollment)
        closed_ids.append(facts["id"])

    ended = report_mod.now_iso()
    path, rep = report_mod.write_report(
        tool="ingest", label=label, ledger=led, started=started, ended=ended, applied=apply,
        extra={"provider": provider.name, "would_close": would_close, "closed": closed_ids},
        directory=report_dir,
    )
    rep["run_path"] = path
    return rep


def _print_ledger(rep: dict) -> None:
    for stage in rep["stages"]:
        print(f"{stage['name']}  arrived {stage['arrived']}  passed {stage['passed']}  "
              f"stopped {len(stage['stopped'])}")
    print("balanced" if rep["balanced"] else "UNBALANCED: " + "; ".join(rep["unbalanced"]))
    if not rep.get("applied"):
        for row in rep["report"].get("would_close", []):
            print(f"  would close  {row['id']}  {row['campaign_name']}  ({row['campaign_id']})")


# ─────────────────────────────────────────────────────────────────── selftest

def _fixture_path(name: str) -> str:
    return os.path.join(os.path.dirname(__file__), "fixtures", "smartlead", name)


def _load_fixture_campaigns() -> dict[str, Campaign]:
    with open(_fixture_path("wp14-sweep-campaigns.json")) as f:
        raw = json.load(f)
    out: dict[str, Campaign] = {}
    for cid, spec in raw.items():
        steps = tuple(Step(delay_after_days=d) for d in spec["delays"])
        out[cid] = Campaign(id=cid, name=spec["name"], status="active", steps=steps)
    return out


def _load_fixture_enrollments() -> list[dict]:
    with open(_fixture_path("wp14-sweep-enrollments.json")) as f:
        return json.load(f)


def _load_fixture_linkedin_enrollments() -> list[dict]:
    """WPL4 unit D's own fixture — deliberately NOT under `fixtures/smartlead/`
    (that directory is WP14's, untouched by this unit): one file at
    `fixtures/wpl4-sweep-linkedin-enrollments.json`, loaded alongside the
    smartlead fixture in `selftest()`, never merged into it on disk."""
    path = os.path.join(os.path.dirname(__file__), "fixtures",
                         "wpl4-sweep-linkedin-enrollments.json")
    with open(path) as f:
        return json.load(f)


class _FakeSweepAttio:
    """No network, duck-typed like `Attio`. `merge` mirrors the real
    dry-run guard (`_FakeEventsAttio`'s precedent in events.py) so a dry
    run can genuinely be proven to write nothing; `fail_ids` makes one
    record's merge raise, to exercise `close:apply_failed` without a live
    vendor call."""

    def __init__(self, *, dry_run: bool, fail_ids: frozenset[str] = frozenset()) -> None:
        self.dry_run = dry_run
        self.writes_skipped = 0
        self.merged: list[tuple[str, str, dict]] = []
        self.fail_ids = fail_ids

    def merge(self, obj: str, record_id: str, values: dict):
        if not values:
            return None
        if self.dry_run:
            self.writes_skipped += 1
            return None
        if record_id in self.fail_ids:
            raise RuntimeError(f"fixture: merge failed for {record_id}")
        self.merged.append((obj, record_id, values))
        return {}


def _check(label: str, condition: bool, failures: list[str]) -> None:
    print(f"  {'PASS' if condition else 'FAIL'}  {label}")
    if not condition:
        failures.append(label)


def _stage_balanced(stage) -> bool:
    try:
        stage.balance()
        return True
    except LedgerError:
        return False


# Review fix (2026-09-15, medium): `enr-replied-date`/`enr-replies-count`
# moved OUT of here and INTO EXPECTED_COMPLETED below. Both carry a reply
# with no `interest_status` — the common, un-sentimented case
# (`judge_enrollment`'s docstring) — and their `first_sent` is well past
# due; `sweep:replied` now only catches a genuinely ENGAGED reply
# (`enr-interested`/`enr-meeting`, which keep their entries here).
EXPECTED_STOPS = {
    "enr-3step-open": "sweep:window_open",
    "enr-1step-open": "sweep:window_open",
    "enr-interested": "sweep:replied",
    "enr-meeting": "sweep:replied",
    "enr-not-sent": "sweep:not_sent",
    "enr-bounced": "sweep:not_active",
    "enr-no-campaign": "sweep:no_campaign",
    "enr-unknown-camp": "sweep:campaign_unknown",
    # WPL4 unit D: the LinkedIn horizon, `fixtures/wpl4-sweep-linkedin-
    # enrollments.json`. A LinkedIn row can never stop `sweep:campaign_
    # unknown` (no campaign lookup on this path) — that reason has no
    # LinkedIn row here on purpose.
    "enr-li-open": "sweep:window_open",       # 10 days back, horizon is 21 not 7
    "enr-li-boundary": "sweep:window_open",   # due == today, the existing due >= today strictness
    "enr-li-channel-only": "sweep:no_campaign",       # channel says LinkedIn, no id on any column
    "enr-li-closed-by-event": "sweep:not_active",     # the webhook already closed it
    "enr-li-interested": "sweep:replied",             # a genuinely ENGAGED interest_status
}
EXPECTED_COMPLETED = {"enr-3step-due", "enr-1step-due", "enr-legacy-inst", "enr-no-company",
                       "enr-replied-date", "enr-replies-count",
                       # WPL4 unit D: completed on the id column alone (enr-li-no-channel-field
                       # carries no `channel` value at all) and on the fixed 21-day horizon
                       # (enr-li-due, 26 days back).
                       "enr-li-due", "enr-li-no-channel-field"}


def selftest() -> list[str]:
    """Fixture tier, no network: the 14 enrollments in
    `fixtures/smartlead/wp14-sweep-enrollments.json` against the 3
    campaigns in `wp14-sweep-campaigns.json`, one row per known stop
    reason plus the four completions design section 2.6 asks for, PLUS
    (WPL4 unit D) the 7 LinkedIn rows in
    `fixtures/wpl4-sweep-linkedin-enrollments.json`, loaded alongside — a
    separate file, never merged into WP14's fixture on disk — judged
    against the same `today`, exercising the fixed 21-day horizon rather
    than any campaign's own steps."""
    failures: list[str] = []
    today = date(2026, 9, 15)
    campaigns = _load_fixture_campaigns()
    enrollments = _load_fixture_enrollments() + _load_fixture_linkedin_enrollments()

    print("sequence_duration_days")
    _check("3-step podcast [3,5,0] -> 8", sequence_duration_days(campaigns["4001"]) == 8, failures)
    _check("1-step sales [0] -> 0", sequence_duration_days(campaigns["4002"]) == 0, failures)

    # Review fix (2026-09-15, medium): `_resolve_campaigns` must route each
    # id to the provider whose OWN column produced it. No network: these
    # are hand-built stand-ins, not `SmartleadProvider`/`InstantlyProvider`.
    print("_resolve_campaigns: each id resolves only against its own column's provider")

    class _FakeSlugProvider:
        """Duck-typed like a SendingProvider client, standing in for
        exactly the one method `_resolve_campaigns` calls."""

        def __init__(self, known: dict[str, Campaign]) -> None:
            self._known = known
            self.asked: list[str] = []

        def campaign(self, cid: str) -> Campaign | None:
            self.asked.append(cid)
            return self._known.get(cid)

    sl_campaign = Campaign(id="4001", name="sl-only", status="active",
                            steps=(Step(delay_after_days=0),))
    inst_campaign = Campaign(id="i-4003", name="inst-only", status="active",
                              steps=(Step(delay_after_days=0),))
    hr_campaign = Campaign(id="hr-1", name="hr-only", status="active",
                            steps=(Step(delay_after_days=0),))
    fake_sl_provider = _FakeSlugProvider({"4001": sl_campaign})
    fake_inst_provider = _FakeSlugProvider({"i-4003": inst_campaign})
    fake_hr_provider = _FakeSlugProvider({"hr-1": hr_campaign})
    fake_slug_providers = {
        "smartlead_campaign_id": fake_sl_provider,
        "instantly_campaign_id": fake_inst_provider,
        "heyreach_campaign_id": fake_hr_provider,
    }
    mixed_era_enrollments = [
        {"id": {"record_id": "e-sl"},
         "values": {"smartlead_campaign_id": [{"value": "4001"}]}},
        {"id": {"record_id": "e-inst"},
         "values": {"instantly_campaign_id": [{"value": "i-4003"}]}},
        {"id": {"record_id": "e-hr"},
         "values": {"heyreach_campaign_id": [{"value": "hr-1"}]}},
    ]
    mixed_resolved = _resolve_campaigns(mixed_era_enrollments, fake_slug_providers)
    _check("the Smartlead id resolves via the Smartlead provider",
           mixed_resolved.get("4001") is sl_campaign, failures)
    _check("the Instantly id resolves via the Instantly provider",
           mixed_resolved.get("i-4003") is inst_campaign, failures)
    _check("the Smartlead provider is never asked for the Instantly id "
           "(this is the exact bug: one shared client for every era)",
           "i-4003" not in fake_sl_provider.asked, failures)
    _check("the Instantly provider is never asked for the Smartlead id",
           "4001" not in fake_inst_provider.asked, failures)
    # WPL4 unit D: `heyreach_campaign_id` never even reaches `candidates` —
    # a HeyReach provider given a KNOWN answer for "hr-1" is still never
    # asked, proving the skip is a genuine short-circuit and not an
    # accident of a `None` provider. LinkedIn never needs a campaign read.
    _check("a HeyReach id never resolves through this function at all",
           "hr-1" not in mixed_resolved, failures)
    _check("the HeyReach provider is never asked for its own id either — "
           "the slug is skipped before any provider is consulted",
           fake_hr_provider.asked == [], failures)

    print("_build_slug_providers: real clients per column, including HeyReach's own "
          "(unused by _resolve_campaigns, which skips the slug regardless)")
    real_slug_providers = _build_slug_providers(dry_run=True)
    _check("smartlead_campaign_id gets a SmartleadProvider",
           getattr(real_slug_providers.get("smartlead_campaign_id"), "name", None) == "smartlead",
           failures)
    _check("instantly_campaign_id gets an InstantlyProvider",
           getattr(real_slug_providers.get("instantly_campaign_id"), "name", None) == "instantly",
           failures)
    _check("heyreach_campaign_id builds fine (or maps to None if it can't) — either way "
           "irrelevant, since _resolve_campaigns never looks at it",
           real_slug_providers.get("heyreach_campaign_id") is None
           or getattr(real_slug_providers.get("heyreach_campaign_id"), "name", None) == "heyreach",
           failures)

    print("judge_enrollment, per row")
    led = Ledger("ingest", vocabulary=SWEEP_REASONS, flag_vocabulary=SWEEP_FLAGS)
    sweep_stage = led.stage("sweep")
    sweep_stage.arrive(enrollments)
    completed_ids: set[str] = set()
    for enrollment in enrollments:
        rid = Attio.record_id(enrollment)
        completed, reason, facts = judge_enrollment(enrollment, campaigns, today)
        if completed:
            sweep_stage.pass_on(enrollment)
            completed_ids.add(rid)
            _check(f"{rid} completed", True, failures)
        else:
            sweep_stage.stop(enrollment, reason)
            expected = EXPECTED_STOPS.get(rid)
            _check(f"{rid} stops {reason} (expected {expected})", reason == expected, failures)

    _check("sweep stage balances 21 = 8 passed + 13 stopped (14 smartlead-era + 7 LinkedIn)",
           len(enrollments) == 21 and len(completed_ids) == 8
           and len(enrollments) == len(completed_ids) + 13, failures)
    _check("completed set is exactly the 8 named rows", completed_ids == EXPECTED_COMPLETED, failures)
    try:
        sweep_stage.balance()
        sweep_balanced = True
    except LedgerError:
        sweep_balanced = False
    _check("sweep stage's own balance() holds", sweep_balanced, failures)

    print("find_completed_enrollments")
    found = find_completed_enrollments(enrollments, campaigns, today)
    _check("returns exactly the 8 completed facts dicts",
           {f["id"] for f in found} == EXPECTED_COMPLETED, failures)

    print("LinkedIn horizon: the facts a fixed 21-day horizon must produce, exactly")
    li_by_id = {Attio.record_id(e): e for e in enrollments}
    _, _, facts_li_due = judge_enrollment(li_by_id["enr-li-due"], campaigns, today)
    _check("enr-li-due: due = first_sent (2026-08-20) + 21 = 2026-09-10",
           facts_li_due["due"] == date(2026, 9, 10), failures)
    _check("enr-li-due: duration_days = 21 - 7 = 14, the same reply-window formula "
           "email rows use",
           facts_li_due["duration_days"] == 14, failures)
    _check("enr-li-due: facts['channel'] == 'LinkedIn'",
           facts_li_due["channel"] == LINKEDIN_CHANNEL, failures)
    _, _, facts_li_nc = judge_enrollment(li_by_id["enr-li-no-channel-field"], campaigns, today)
    _check("enr-li-no-channel-field: completed on the heyreach_campaign_id column alone, "
           "with no channel value at all — is_linkedin() still says yes",
           facts_li_nc["channel"] == LINKEDIN_CHANNEL, failures)
    _, _, facts_li_boundary = judge_enrollment(li_by_id["enr-li-boundary"], campaigns, today)
    _check("enr-li-boundary: due == today (2026-09-15) itself",
           facts_li_boundary["due"] == today, failures)
    _, _, facts_email = judge_enrollment(li_by_id["enr-3step-due"], campaigns, today)
    _check("an email row's facts['channel'] is None, never 'LinkedIn'",
           facts_email["channel"] is None, failures)

    print("LinkedIn rows never appear in campaign resolution — no campaign read on this path")
    li_fixture_campaign = Campaign(id="900001", name="li/podcast/L4/Owner/no-note",
                                    status="active", steps=(Step(delay_after_days=0),))
    li_slug_providers = {
        "smartlead_campaign_id": _FakeSlugProvider({}),
        "instantly_campaign_id": _FakeSlugProvider({}),
        "heyreach_campaign_id": _FakeSlugProvider({"900001": li_fixture_campaign}),
    }
    li_resolved = _resolve_campaigns(enrollments, li_slug_providers)
    heyreach_ids_in_fixture = {Attio.value(e, "heyreach_campaign_id") for e in enrollments
                                if Attio.value(e, "heyreach_campaign_id")}
    _check("the fixture actually carries HeyReach ids to test against",
           heyreach_ids_in_fixture == {"900001", "900002"}, failures)
    _check("none of those ids ever became a key in the resolved campaigns dict",
           not (heyreach_ids_in_fixture & li_resolved.keys()), failures)
    _check("the HeyReach slug provider (which COULD have answered '900001') "
           "was never asked, over the full 21-row fixture set",
           li_slug_providers["heyreach_campaign_id"].asked == [], failures)

    print("an Engaged row is never even reached for a downgrade")
    for rid in ("enr-interested", "enr-meeting"):
        enrollment = next(e for e in enrollments if Attio.record_id(e) == rid)
        completed, reason, _facts = judge_enrollment(enrollment, campaigns, today)
        _check(f"{rid}: stops at sweep:replied, never judged completed",
               not completed and reason == "sweep:replied", failures)

    print("close: dry run performs zero merges")
    by_id = {Attio.record_id(e): e for e in enrollments}
    fake_dry = _FakeSweepAttio(dry_run=True)
    sink_dry = events.EventSink(fake_dry)
    close_dry = Ledger("ingest", vocabulary=SWEEP_REASONS, flag_vocabulary=SWEEP_FLAGS).stage("close")
    to_close = [by_id[rid] for rid in EXPECTED_COMPLETED]
    close_dry.arrive(to_close)
    for enrollment in to_close:
        company_id = sink_dry.company_id(None, enrollment)
        _, _, facts = judge_enrollment(enrollment, campaigns, today)
        closed = events._campaign_completed(sink_dry, enrollment, company_id, ended_date=facts["due"])
        sink_dry.touch_enrollment(enrollment, closed["enroll_values"])
        if not closed["company_id"]:
            close_dry.flag(enrollment, "close:no_company")
        if closed["engaged_freeze_kept"]:
            close_dry.flag(enrollment, "close:engaged_freeze_kept")
        if closed["blocked_freeze_kept"]:
            close_dry.flag(enrollment, "close:blocked_freeze_kept")
        close_dry.pass_on(enrollment)
    _check("zero merges recorded on the fake Attio", fake_dry.merged == [], failures)
    _check("close stage balances 8 = 8 passed + 0 stopped", _stage_balanced(close_dry), failures)

    print("close: apply, one merge fails")
    fail_id = "enr-1step-due"
    fake_live = _FakeSweepAttio(dry_run=False, fail_ids=frozenset({fail_id}))
    sink_live = events.EventSink(fake_live)
    close_live = Ledger("ingest", vocabulary=SWEEP_REASONS, flag_vocabulary=SWEEP_FLAGS).stage("close")
    close_live.arrive(to_close)
    for enrollment in to_close:
        rid = Attio.record_id(enrollment)
        company_id = sink_live.company_id(None, enrollment)
        try:
            _, _, facts = judge_enrollment(enrollment, campaigns, today)
            closed = events._campaign_completed(sink_live, enrollment, company_id,
                                                 ended_date=facts["due"])
            sink_live.touch_enrollment(enrollment, closed["enroll_values"])
        except Exception as e:
            close_live.stop(enrollment, "close:apply_failed", detail=str(e))
            continue
        if not closed["company_id"]:
            close_live.flag(enrollment, "close:no_company")
        if closed["engaged_freeze_kept"]:
            close_live.flag(enrollment, "close:engaged_freeze_kept")
        if closed["blocked_freeze_kept"]:
            close_live.flag(enrollment, "close:blocked_freeze_kept")
        close_live.pass_on(enrollment)
    _check("the failing row stops close:apply_failed",
           any(s.id == fail_id and s.reason == "close:apply_failed" for s in close_live._stopped),
           failures)
    _check("close stage still balances 8 = 7 passed + 1 stopped", _stage_balanced(close_live), failures)
    _check("enr-no-company flagged close:no_company",
           any(f.id == "enr-no-company" and f.reason == "close:no_company"
               for f in close_live._flags), failures)

    print("close values, exactly (webhook path: no ended_date given, defaults to today)")
    expected_next_sweep = (date.today() + timedelta(days=account_state.COOLDOWN_DAYS)).isoformat()
    enr_plain = by_id["enr-3step-due"]
    fake_values = _FakeSweepAttio(dry_run=False)
    sink_values = events.EventSink(fake_values)
    company_id = sink_values.company_id(None, enr_plain)
    closed_plain = events._campaign_completed(sink_values, enr_plain, company_id)
    _check("enrollment close values",
           closed_plain["enroll_values"] == {"outcome": "Completed - no reply",
                                              "ended_date": events._today()}, failures)
    _check("company close values: Cooling + next_sweep = today + 14",
           closed_plain["company_values"] == {"sweep_state": "Cooling",
                                               "next_sweep": expected_next_sweep}, failures)

    print("close values, exactly (sweep path: ended_date anchors on the derived due date)")
    # Review fix (2026-09-15, high): before this fix, `run()` reused
    # `_campaign_completed` with no `ended_date`, so closing this exact row
    # would have written `ended_date = today` (2026-09-15) and a cooldown
    # to 2026-09-29 — 15 days after the sequence actually ended. `due` for
    # `enr-3step-due` (first_sent 2026-08-30, 3-step duration 8, +7 reply
    # window) is 2026-09-14, one day before `today` — close enough that the
    # old bug would pass any check that merely compared dates loosely, so
    # the assertions below pin exact values and also assert `!= today`.
    _, _, facts_due = judge_enrollment(enr_plain, campaigns, today)
    _check("fixture sanity: due date is a real day before today, not today itself",
           facts_due["due"] == date(2026, 9, 14) and facts_due["due"] != today, failures)
    fake_derived = _FakeSweepAttio(dry_run=False)
    sink_derived = events.EventSink(fake_derived)
    company_id_derived = sink_derived.company_id(None, enr_plain)
    closed_derived = events._campaign_completed(sink_derived, enr_plain, company_id_derived,
                                                 ended_date=facts_due["due"])
    expected_ended_derived = facts_due["due"].isoformat()
    expected_next_sweep_derived = (facts_due["due"]
                                    + timedelta(days=account_state.COOLDOWN_DAYS)).isoformat()
    _check("ended_date is the derived due date (2026-09-14), not today (2026-09-15)",
           closed_derived["enroll_values"]["ended_date"] == expected_ended_derived == "2026-09-14",
           failures)
    _check("company next_sweep = due date + 14 (2026-09-28), not today + 14 (2026-09-29)",
           closed_derived["company_values"]["next_sweep"]
           == expected_next_sweep_derived == "2026-09-28", failures)

    print(f"\n{len(failures)} failing check(s)" if failures else "\nall checks passed")
    return failures


# ─────────────────────────────────────────────────────────────────────── main

def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true",
                         help="write the close (outcome, ended_date, company cooldown); "
                              "dry by default")
    parser.add_argument("--label", default="sweep-completed", help="run report label")
    parser.add_argument("--limit", type=int, default=None,
                         help="judge at most N enrollments (testing only)")
    parser.add_argument("--selftest", action="store_true", help="fixtures only, no network")
    parser.add_argument("--report-dir", default=None,
                         help="override the run-report directory (default tools/ingest/runs/)")
    parser.add_argument("--provider", default=None,
                         help="SendingProvider name; default SENDING_PROVIDER, else instantly")
    args = parser.parse_args(argv)

    if args.selftest:
        failures = selftest()
        return 0 if not failures else 1

    rep = run(apply=args.apply, label=args.label, limit=args.limit,
              provider_name=args.provider, report_dir=args.report_dir)
    _print_ledger(rep)
    print(f"run report: {rep.get('run_path')}")
    return 0 if rep["balanced"] else 1


if __name__ == "__main__":
    sys.exit(main())
