"""
Tests for WP10's provider core: `provider.py`'s dataclasses/Protocol/factory
and `instantly.py`'s adapters. Fixtures only — no network, ever.

Harness shape copied from `test_preflight.py`: a module-level `check(label,
got, want)` collecting into a `FAILURES` list, a `TESTS` tuple, and `main()`
that runs every test and returns 1 if anything failed.

    python3 -m tools.ingest.test_provider
"""
from __future__ import annotations

import contextlib
import os
import sys

from .preflight import STATUS_NAME
from .provider import (
    Account,
    Campaign,
    CampaignConfig,
    Event,
    ProviderError,
    PROVIDERS,
    Schedule,
    SEND_EVENTS,
    STATUSES,
    Step,
    Variant,
    get as provider_get,
)
from . import instantly as inst
from .instantly import (
    Instantly,
    InstantlyProvider,
    STATUS_WORD,
    status_word,
    to_account,
    to_campaign,
    to_event,
    to_schedule,
)

FAILURES: list[str] = []


def check(label: str, got, want) -> None:
    if got != want:
        FAILURES.append(f"{label}\n     got  {got!r}\n     want {want!r}")


@contextlib.contextmanager
def _no_instantly_key():
    """Clear INSTANTLY_API_KEY from the environment for the duration of a
    'no key' test, restoring whatever was there (or its absence) afterward.
    Every no-key test in this module is isolated with this — a plain
    `api_key=None` constructor argument still falls through to a real key
    when the shell has sourced `.env` (`InstantlyProvider.__init__`:
    `self.api_key = api_key or os.environ.get("INSTANTLY_API_KEY")`), which
    is exactly the defect that let a no-key test perform a live
    `POST /campaigns`. Pair this with a `p._request = boom` stub in the
    test itself so a regression in the short-circuit is caught here, in a
    fixture, rather than on a live vendor."""
    had = "INSTANTLY_API_KEY" in os.environ
    saved = os.environ.pop("INSTANTLY_API_KEY", None)
    try:
        yield
    finally:
        if had:
            os.environ["INSTANTLY_API_KEY"] = saved


# ---------------------------------------------------------------- fixtures

# A recorded Instantly campaign dict, shaped like a real `GET /campaigns/{id}`
# response (tools/ingest/CLAUDE.md's documented fields): three-step sequence,
# a disabled second variant on step 1 (kept, 1-based numbering unaffected),
# mixed-case sender emails, the legacy always-null `bcc` key alongside the
# real `bcc_list`, and a schedule.
RECORDED_CAMPAIGN = {
    "id": "cmp-123",
    "name": "sales/Ops/L3/Head/11-250/triage-escalation",
    "status": 1,
    "sequences": [{
        "steps": [
            {
                "delay": 3,
                "variants": [
                    {"subject": "Quick one", "body": "Hi {{firstName}}"},
                    {"subject": "Old draft", "body": "unused", "v_disabled": True},
                ],
            },
            {
                "delay": 5,
                "variants": [{"subject": "Following up", "body": "Hi again"}],
            },
            {
                "delay": 0,
                "variants": [{"subject": "Last try", "body": "Closing the loop"}],
            },
        ],
    }],
    "email_list": ["Alice@Nairon.com", "bob@nairon.com"],
    "bcc_list": ["crm@naironai.com"],
    "bcc": None,   # legacy key, always null, must never leak into Campaign.bcc
    "text_only": True,
    "insert_unsubscribe_header": True,
    "link_tracking": False,
    "open_tracking": False,
    "campaign_schedule": {
        "schedules": [{
            "timezone": "America/Detroit",
            "timing": {"from": "09:00", "to": "18:00"},
            "days": {"0": True, "1": True, "2": True, "3": True, "4": True,
                    "5": False, "6": False},
        }],
    },
}

RECORDED_ACCOUNT = {
    "email": "Jane.Doe@Nairon.com",
    "first_name": "Jane",
    "last_name": "Doe",
    "status": 3,
    "daily_limit": 20,
    "warmup_status": 1,
}


# ------------------------------------------------------------------ dataclasses

def test_dataclasses_are_frozen_with_tuple_sequences():
    v = Variant(subject="s", body="b")
    try:
        v.subject = "x"
        FAILURES.append("Variant is not frozen")
    except Exception:
        pass
    step = Step(delay_after_days=3, variants=(v,))
    check("Step.variants is a tuple", isinstance(step.variants, tuple), True)
    check("Variant.disabled default", Variant().disabled, False)

    campaign = Campaign(id="c1")
    check("Campaign.steps default is tuple", isinstance(campaign.steps, tuple), True)
    check("Campaign.senders default is tuple", isinstance(campaign.senders, tuple), True)
    check("Campaign.bcc default is tuple", isinstance(campaign.bcc, tuple), True)
    check("Campaign.status default", campaign.status, "unknown")
    check("Campaign.raw default", campaign.raw, {})

    account = Account(email="a@x.com")
    check("Account.bcc default is tuple", isinstance(account.bcc, tuple), True)
    check("Account.raw default", account.raw, {})

    schedule = Schedule()
    check("Schedule.days default is tuple", isinstance(schedule.days, tuple), True)

    event = Event(name="email_sent")
    check("Event.raw default", event.raw, {})

    check("CampaignConfig is a dict alias", CampaignConfig, dict)


def test_send_events_matches_instantly_events_order():
    # Copied verbatim, same order, from events.INSTANTLY_EVENTS — a drift
    # here means the two vocabularies have silently diverged.
    from .events import INSTANTLY_EVENTS
    check("SEND_EVENTS == events.INSTANTLY_EVENTS", SEND_EVENTS, INSTANTLY_EVENTS)
    check("SEND_EVENTS is a tuple", isinstance(SEND_EVENTS, tuple), True)


def test_statuses_vocabulary():
    check("STATUSES", STATUSES,
         ("draft", "active", "paused", "completed", "stopped", "unhealthy", "unknown"))


# ------------------------------------------------------------------ factory

def test_factory_defaults_to_instantly(monkeypatch=None):
    import os
    had = "SENDING_PROVIDER" in os.environ
    saved = os.environ.pop("SENDING_PROVIDER", None)
    try:
        p = provider_get(dry_run=True, api_key="")
        check("factory default name", p.name, "instantly")
        check("factory default type", isinstance(p, InstantlyProvider), True)
    finally:
        if had:
            os.environ["SENDING_PROVIDER"] = saved


def test_factory_reads_env_var():
    import os
    saved = os.environ.get("SENDING_PROVIDER")
    os.environ["SENDING_PROVIDER"] = "instantly"
    try:
        p = provider_get(dry_run=True, api_key="")
        check("factory env instantly", p.name, "instantly")
    finally:
        if saved is None:
            os.environ.pop("SENDING_PROVIDER", None)
        else:
            os.environ["SENDING_PROVIDER"] = saved


def test_factory_refuses_unknown_provider():
    # An unknown name raises, it never silently falls back to instantly.
    try:
        provider_get(dry_run=True, name="totally-bogus", api_key="")
        FAILURES.append("factory should have refused 'totally-bogus'")
    except ProviderError:
        pass


def test_factory_builds_smartlead():
    # The positive counterpart of the refusal test above, now that
    # "smartlead" is a registered provider: it builds, it is a
    # SmartleadProvider, and dry_run carries through exactly like every
    # other provider name. api_key="" explicitly on every call — a fake key
    # falling back to a real SMARTLEAD_API_KEY in the shell would break the
    # no-network isolation this whole module depends on.
    from .smartlead import SmartleadProvider
    p = provider_get(dry_run=True, name="smartlead", api_key="")
    check("smartlead builds -> name", p.name, "smartlead")
    check("smartlead builds -> dry_run", p.dry_run, True)
    check("smartlead builds -> SmartleadProvider", isinstance(p, SmartleadProvider), True)


def test_factory_builds_heyreach():
    # The third registered provider, WPL1: it builds, it is a
    # HeyReachProvider, and dry_run carries through exactly like every
    # other provider name. api_key="" explicitly on every call — a fake key
    # falling back to a real HEYREACH_API_KEY in the shell would break the
    # no-network isolation this whole module depends on.
    from .heyreach import HeyReachProvider
    p = provider_get(dry_run=True, name="heyreach", api_key="")
    check("heyreach builds -> name", p.name, "heyreach")
    check("heyreach builds -> dry_run", p.dry_run, True)
    check("heyreach builds -> HeyReachProvider", isinstance(p, HeyReachProvider), True)
    check("heyreach registered in PROVIDERS", "heyreach" in PROVIDERS, True)


def test_factory_name_beats_env(monkeypatch=None):
    import os
    from .smartlead import SmartleadProvider
    saved = os.environ.get("SENDING_PROVIDER")
    os.environ["SENDING_PROVIDER"] = "instantly"
    try:
        # An explicit `name=` still wins over a valid env var — that is the
        # property under test — and now that "smartlead" is registered this
        # is provable positively: the env says instantly, the explicit
        # argument says smartlead, and smartlead is what gets built.
        p = provider_get(dry_run=True, name="smartlead", api_key="")
        check("explicit name= beats env: name", p.name, "smartlead")
        check("explicit name= beats env: type", isinstance(p, SmartleadProvider), True)
    finally:
        if saved is None:
            os.environ.pop("SENDING_PROVIDER", None)
        else:
            os.environ["SENDING_PROVIDER"] = saved


# ------------------------------------------------------------------ keyless short-circuit

def test_keyless_provider_short_circuits():
    # No key, no network, ever. No test may construct a provider with a
    # real key or call `_request`. `api_key=None` alone is not isolation —
    # it falls through to a real INSTANTLY_API_KEY when the shell has
    # sourced `.env` — so the key is cleared from the environment for the
    # duration and `_request` is stubbed to raise, making "never touches
    # the network" a fact this test enforces, not an assumption it makes.
    with _no_instantly_key():
        p = InstantlyProvider(api_key=None, dry_run=True)

        def boom(*a, **k):
            raise AssertionError("keyless provider must never call _request")
        p._request = boom

        check("keyless accounts()", p.accounts(), {})
        check("keyless campaigns()", p.campaigns(), [])
        check("keyless accounts_raw()", p.accounts_raw(), {})
        check("keyless campaigns_raw()", p.campaigns_raw(), [])
        check("keyless campaigns_holding()", p.campaigns_holding(["a@x.com"]), {})
        check("keyless leads_by_email() (alias, same object)", p.campaigns_holding, p.leads_by_email)
        check("keyless analytics()", p.analytics(), [])
        check("keyless analytics is campaign_analytics (alias)", p.analytics, p.campaign_analytics)
        check("keyless lead_cap()", p.lead_cap(10), None)
        # add_lead in dry run never calls _request either.
        check("keyless add_lead() (dry run)", p.add_lead("cmp-1", {"email": "a@x.com"}), True)
        check("pushes_skipped counted", p.pushes_skipped, 1)


def test_instantly_alias_still_works():
    check("Instantly is InstantlyProvider", Instantly, InstantlyProvider)
    p = Instantly(api_key="", dry_run=True)
    check("Instantly() instance is an InstantlyProvider", isinstance(p, InstantlyProvider), True)
    check("InstantlyProvider.name", p.name, "instantly")


# ------------------------------------------------------------------ status_word

def test_status_word_covers_every_preflight_status():
    # STATUS_WORD's keys must be EXACTLY preflight.STATUS_NAME's keys — the
    # one fact that keeps a status Instantly returns and preflight already
    # names in sync with what this adapter can translate.
    check("STATUS_WORD keys == preflight.STATUS_NAME keys",
         set(STATUS_WORD.keys()), set(STATUS_NAME.keys()))
    for raw_status in STATUS_NAME:
        word = status_word(raw_status)
        check(f"status_word({raw_status!r}) is a real STATUSES word",
             word in STATUSES, True)
    # The exact mapping the design doc specifies.
    check("status_word(0) draft", status_word(0), "draft")
    check("status_word(1) active", status_word(1), "active")
    check("status_word(2) paused", status_word(2), "paused")
    check("status_word(3) completed", status_word(3), "completed")
    check("status_word(4) unknown", status_word(4), "unknown")
    check("status_word(-99) unhealthy", status_word(-99), "unhealthy")
    check("status_word(-1) unhealthy", status_word(-1), "unhealthy")
    check("status_word(-2) unhealthy", status_word(-2), "unhealthy")


def test_status_word_unknown_inputs_never_guess():
    # None, a string, an unseen int, and a bool must all read "unknown" —
    # today's `status=None` campaign fails pre-flight and must keep failing,
    # never silently pass as some default status word.
    check("status_word(None)", status_word(None), "unknown")
    check("status_word('active')", status_word("active"), "unknown")
    check("status_word(999)", status_word(999), "unknown")
    check("status_word(True) (bool excluded)", status_word(True), "unknown")
    check("status_word(False) (bool excluded)", status_word(False), "unknown")


# ------------------------------------------------------------------ to_campaign

def test_to_campaign_none():
    check("to_campaign(None)", to_campaign(None), None)


def test_to_campaign_from_recorded_dict():
    c = to_campaign(RECORDED_CAMPAIGN)
    check("Campaign.id", c.id, "cmp-123")
    check("Campaign.name", c.name, "sales/Ops/L3/Head/11-250/triage-escalation")
    check("Campaign.status normalised", c.status, "active")
    check("Campaign.steps count", len(c.steps), 3)

    step1 = c.steps[0]
    check("step[0].delay_after_days verbatim", step1.delay_after_days, 3)
    check("step[0] keeps the disabled variant", len(step1.variants), 2)
    check("step[0].variants[0] not disabled", step1.variants[0].disabled, False)
    check("step[0].variants[1] IS disabled (kept, not dropped)",
         step1.variants[1].disabled, True)
    check("step[0].variants[1].subject preserved", step1.variants[1].subject, "Old draft")

    check("step[1].delay_after_days", c.steps[1].delay_after_days, 5)
    check("last step delay is 0 (our after-semantics)", c.steps[2].delay_after_days, 0)

    check("Campaign.senders lowercased", c.senders, ("alice@nairon.com", "bob@nairon.com"))
    check("Campaign.bcc from bcc_list, verbatim", c.bcc, ("crm@naironai.com",))
    check("Campaign.text_only", c.text_only, True)
    check("Campaign.unsubscribe_header", c.unsubscribe_header, True)
    check("Campaign.link_tracking", c.link_tracking, False)
    check("Campaign.open_tracking", c.open_tracking, False)
    check("Campaign.raw is the same dict", c.raw is RECORDED_CAMPAIGN, True)

    sched = c.schedule
    check("Schedule.timezone", sched.timezone, "America/Detroit")
    check("Schedule.start", sched.start, "09:00")
    check("Schedule.end", sched.end, "18:00")
    check("Schedule.days", sched.days, (0, 1, 2, 3, 4))


def test_to_campaign_bcc_never_normalised():
    # A membership test (`REQUIRED_BCC in campaign.bcc`) must never be
    # fooled by casing or whitespace this adapter silently cleaned up.
    raw = {**RECORDED_CAMPAIGN, "bcc_list": ["CRM@NaironAI.com "]}
    c = to_campaign(raw)
    check("bcc kept verbatim, not lowercased/stripped", c.bcc, ("CRM@NaironAI.com ",))


def test_to_campaign_legacy_bcc_key_ignored():
    raw = {**RECORDED_CAMPAIGN, "bcc": ["should-never-appear@x.com"], "bcc_list": []}
    c = to_campaign(raw)
    check("legacy bcc key never leaks into Campaign.bcc", c.bcc, ())


def test_to_campaign_missing_fields_default_safely():
    c = to_campaign({"id": 42})
    check("id coerced to str", c.id, "42")
    check("name defaults to None", c.name, None)
    check("status defaults to unknown", c.status, "unknown")
    check("steps default empty", c.steps, ())
    check("senders default empty", c.senders, ())
    check("bcc default empty", c.bcc, ())
    check("schedule defaults to None", c.schedule, None)


def test_to_campaign_sequences_zero_only():
    # `preflight.steps()` reads sequences[0] only; a second sequence must be
    # invisible here, exactly as it is today.
    raw = {**RECORDED_CAMPAIGN,
          "sequences": [RECORDED_CAMPAIGN["sequences"][0],
                       {"steps": [{"delay": 99, "variants": []}]}]}
    c = to_campaign(raw)
    check("only sequences[0] is read", len(c.steps), 3)
    check("sequences[1] never leaks in", all(s.delay_after_days != 99 for s in c.steps), True)


def test_campaign_status_covers_every_status_name_int():
    # One case per status.STATUS_NAME entry, proving the whole int space
    # preflight already knows about round-trips through to_campaign.
    for raw_status, _name in STATUS_NAME.items():
        c = to_campaign({"id": "x", "status": raw_status})
        check(f"Campaign.status for STATUS_NAME[{raw_status!r}]", c.status in STATUSES, True)


# ------------------------------------------------------------------ to_schedule

def test_to_schedule_none_and_empty():
    check("to_schedule(None)", to_schedule(None), None)
    check("to_schedule({})", to_schedule({}), None)


def test_to_schedule_from_recorded_dict():
    s = to_schedule(RECORDED_CAMPAIGN["campaign_schedule"])
    check("timezone", s.timezone, "America/Detroit")
    check("days sorted ints", s.days, (0, 1, 2, 3, 4))
    check("start", s.start, "09:00")
    check("end", s.end, "18:00")
    check("raw is the same dict", s.raw is RECORDED_CAMPAIGN["campaign_schedule"], True)


# ------------------------------------------------------------------ to_account

def test_to_account_from_recorded_dict():
    a = to_account(RECORDED_ACCOUNT)
    check("email lowercased", a.email, "jane.doe@nairon.com")
    check("from_name joins first+last", a.from_name, "Jane Doe")
    check("healthy for status 3", a.healthy, True)
    check("daily_limit", a.daily_limit, 20)
    check("warmed for warmup_status 1", a.warmed, True)
    check("Account.bcc always empty (Instantly has none)", a.bcc, ())
    check("raw is the same dict", a.raw is RECORDED_ACCOUNT, True)


def test_to_account_missing_name_parts():
    # BOTH first and last are required — this is what keeps preflight's
    # "sender X has no first_name or last_name set" failure firing on
    # exactly the same accounts as today.
    for raw in (
        {"email": "a@x.com", "first_name": "Jane", "last_name": None, "status": 1},
        {"email": "a@x.com", "first_name": None, "last_name": "Doe", "status": 1},
        {"email": "a@x.com", "first_name": None, "last_name": None, "status": 1},
    ):
        a = to_account(raw)
        check(f"from_name None for {raw}", a.from_name, None)


def test_to_account_healthy_statuses():
    check("status 1 healthy", to_account({"email": "a@x.com", "status": 1}).healthy, True)
    check("status 3 healthy", to_account({"email": "a@x.com", "status": 3}).healthy, True)
    check("status 2 not healthy", to_account({"email": "a@x.com", "status": 2}).healthy, False)
    check("status -1 not healthy", to_account({"email": "a@x.com", "status": -1}).healthy, False)
    check("status None not healthy", to_account({"email": "a@x.com", "status": None}).healthy, False)


def test_to_account_defaults():
    a = to_account({})
    check("empty email", a.email, "")
    check("daily_limit default 0", a.daily_limit, 0)
    check("warmed default False", a.warmed, False)


# ------------------------------------------------------------------ to_event / normalise_event

def test_to_event_recognised_names():
    for name in SEND_EVENTS:
        ev = to_event({"event_type": name, "lead_email": "a@x.com", "campaign_id": "c1",
                       "id": "evt-1"})
        check(f"to_event recognises {name!r}", ev is not None, True)
        check(f"to_event({name!r}).name", ev.name, name)
        check(f"to_event({name!r}).email", ev.email, "a@x.com")
        check(f"to_event({name!r}).campaign_id", ev.campaign_id, "c1")
        check(f"to_event({name!r}).event_id", ev.event_id, "evt-1")


def test_to_event_unrecognised_name_returns_none():
    check("unrecognised event_type", to_event({"event_type": "bogus", "lead_email": "a@x.com"}), None)
    check("missing event_type entirely", to_event({"lead_email": "a@x.com"}), None)


def test_to_event_interest_and_defaults():
    ev = to_event({"event_type": "lead_interested", "lead_email": "a@x.com",
                   "interest_status": "Interested"})
    check("interest carried", ev.interest, "Interested")
    check("campaign_id defaults to None when absent", ev.campaign_id, None)
    check("event_id defaults to None when absent", ev.event_id, None)


def test_to_event_alternate_field_paths():
    # _dig tries several shapes; a dotted-path payload must resolve the
    # same as the flat one.
    ev = to_event({"event_type": "EMAIL_SENT", "lead": {"email": "b@x.com"},
                   "campaign": {"id": "c9"}})
    check("event_type case-folded", ev.name, "email_sent")
    check("dotted lead.email resolves", ev.email, "b@x.com")
    check("dotted campaign.id resolves", ev.campaign_id, "c9")


def test_normalise_event_delegates_to_to_event():
    p = InstantlyProvider(api_key="", dry_run=True)
    ev = p.normalise_event({"event_type": "email_sent", "lead_email": "a@x.com"})
    check("normalise_event returns an Event", isinstance(ev, Event), True)
    check("normalise_event matches to_event", ev, to_event({"event_type": "email_sent",
                                                            "lead_email": "a@x.com"}))
    check("normalise_event(bogus) is None",
         p.normalise_event({"event_type": "bogus"}), None)


# ------------------------------------------------------------------ verify_webhook / pause / unsubscribe

def test_verify_webhook_always_true():
    p = InstantlyProvider(api_key="", dry_run=True)
    check("verify_webhook always True (no signature scheme today)",
         p.verify_webhook({}, b'{"a": 1}'), True)
    check("verify_webhook ignores headers/body content",
         p.verify_webhook({"X-Anything": "whatever"}, b"garbage"), True)


def test_pause_and_unsubscribe_lead_not_implemented():
    p = InstantlyProvider(api_key="", dry_run=True)
    for fn, args in ((p.pause_lead, ("cmp-1", "a@x.com")), (p.unsubscribe_lead, ("a@x.com",))):
        try:
            fn(*args)
            FAILURES.append(f"{fn.__name__} should have raised NotImplementedError")
        except NotImplementedError:
            pass


# ------------------------------------------------------------------ dry-run write paths (no network)

def test_create_campaign_dry_run():
    p = InstantlyProvider(api_key="", dry_run=True)
    c = p.create_campaign("zz-smoke/test", {})
    check("create_campaign dry run id", c.id, "")
    check("create_campaign dry run name", c.name, "zz-smoke/test")
    check("create_campaign dry run raw", c.raw, {"dry_run": True})


def test_create_campaign_no_key_same_as_dry_run():
    # The point of this test IS the no-key short-circuit — dry_run=False on
    # purpose, to prove api_key alone (not dry_run) drives it. This is the
    # exact test that, without isolation, picked up a real INSTANTLY_API_KEY
    # from the environment and performed a live `POST /campaigns`. Cleared
    # here for the duration, plus a `_request` stub that raises, so a
    # regression in the short-circuit can never reach the network again.
    with _no_instantly_key():
        p = InstantlyProvider(api_key=None, dry_run=False)

        def boom(*a, **k):
            raise AssertionError("create_campaign must never call _request with no key")
        p._request = boom

        c = p.create_campaign("zz-smoke/no-key", {})
        check("no key short-circuits like dry run", c.raw, {"dry_run": True})


def test_no_key_dry_run_false_refuses_writes_guard():
    # Guard test: api_key='' and dry_run=False (the write posture that
    # matters — dry_run alone must never be the only thing standing between
    # this module and a live vendor call). Every documented write path
    # ("Dry run or no key: ... never a network call") must no-op without
    # ever reaching `_request`, whatever `dry_run` says.
    p = InstantlyProvider(api_key="", dry_run=False)

    def boom(*a, **k):
        raise AssertionError("_request must never be called when api_key is falsy")
    p._request = boom

    c = p.create_campaign("zz-smoke/guard", {})
    check("guard: create_campaign no-ops", c.raw, {"dry_run": True})

    patch_result = p.update_campaign("cmp-9", {"name": "x"})
    check("guard: update_campaign no-ops", patch_result,
         {"dry_run": True, "id": "cmp-9", "patch": {"name": "x"}})

    rename_result = p.rename_campaign("cmp-9", "new-name")
    check("guard: rename_campaign no-ops", rename_result,
         {"dry_run": True, "id": "cmp-9", "patch": {"name": "new-name"}})

    p.activate("cmp-9")   # must not raise, must not call _request
    check("guard: add_lead no-ops True", p.add_lead("cmp-9", {"email": "a@x.com"}), True)


def test_set_sequence_builds_after_semantics_body():
    calls = []
    p = InstantlyProvider(api_key="", dry_run=True)
    p.update_campaign = lambda cid, patch: calls.append((cid, patch)) or {}
    steps = [
        Step(delay_after_days=3, variants=(Variant(subject="S1", body="B1"),)),
        Step(delay_after_days=0, variants=(Variant(subject="S2", body="B2", disabled=True),)),
    ]
    p.set_sequence("cmp-9", steps)
    check("set_sequence called update_campaign once", len(calls), 1)
    cid, patch = calls[0]
    check("set_sequence cid", cid, "cmp-9")
    body_steps = patch["sequences"][0]["steps"]
    check("set_sequence step count", len(body_steps), 2)
    check("set_sequence delay verbatim (Instantly already after-semantics)",
         body_steps[0]["delay"], 3)
    check("set_sequence last delay 0", body_steps[1]["delay"], 0)
    check("set_sequence disabled variant marked",
         body_steps[1]["variants"][0].get("v_disabled"), True)
    check("set_sequence enabled variant has no v_disabled key",
         "v_disabled" in body_steps[0]["variants"][0], False)


def test_assign_accounts_builds_email_list_patch():
    calls = []
    p = InstantlyProvider(api_key="", dry_run=True)
    p.update_campaign = lambda cid, patch: calls.append((cid, patch)) or {}
    p.assign_accounts("cmp-9", ["a@x.com", "b@x.com"])
    check("assign_accounts patch", calls, [("cmp-9", {"email_list": ["a@x.com", "b@x.com"]})])


def test_activate_dry_run_never_requests():
    p = InstantlyProvider(api_key="", dry_run=True)

    def boom(*a, **k):
        raise AssertionError("activate() must never call _request in dry run")
    p._request = boom
    p.activate("cmp-9")   # must not raise


def test_activate_no_key_never_requests():
    # No-key short-circuit test: dry_run=False on purpose. Isolated from
    # any real INSTANTLY_API_KEY the same way as the create_campaign
    # equivalent above.
    with _no_instantly_key():
        p = InstantlyProvider(api_key=None, dry_run=False)

        def boom(*a, **k):
            raise AssertionError("activate() must never call _request with no key")
        p._request = boom
        p.activate("cmp-9")   # must not raise


def test_update_campaign_refuses_status_key():
    p = InstantlyProvider(api_key="", dry_run=True)
    try:
        p.update_campaign("cmp-9", {"status": 1})
        FAILURES.append("update_campaign should refuse a 'status' key")
    except ValueError:
        pass


def test_lead_cap_arithmetic_no_key_returns_none():
    # No-key short-circuit test: isolated from the environment, plus a
    # `_request` stub — `lead_cap` with a real key falls through to a live
    # `GET /campaigns/analytics` instead of returning None.
    with _no_instantly_key():
        p = InstantlyProvider(api_key=None, dry_run=True)

        def boom(*a, **k):
            raise AssertionError("lead_cap() must never call _request with no key")
        p._request = boom
        check("lead_cap with no key", p.lead_cap(500), None)


def test_lead_cap_shares_workspace_lead_cap_constant():
    from .preflight import WORKSPACE_LEAD_CAP
    p = InstantlyProvider(api_key="", dry_run=True)
    p.api_key = "fake-key-for-this-test-only"   # never used: campaign_analytics is stubbed
    p.campaign_analytics = lambda: [{"leads_count": 100}, {"leads_count": 50}]
    cap = p.lead_cap(incoming=10)
    check("lead_cap limit uses preflight.WORKSPACE_LEAD_CAP", cap["limit"], WORKSPACE_LEAD_CAP)
    check("lead_cap used sums leads_count", cap["used"], 150)
    check("lead_cap incoming", cap["incoming"], 10)
    check("lead_cap would_exceed False under the cap", cap["would_exceed"], False)
    p.campaign_analytics = lambda: [{"leads_count": WORKSPACE_LEAD_CAP}]
    cap2 = p.lead_cap(incoming=1)
    check("lead_cap would_exceed True over the cap", cap2["would_exceed"], True)


# ------------------------------------------------------------------ Protocol conformance

def test_instantly_provider_implements_every_protocol_method():
    from .provider import SendingProvider
    p = InstantlyProvider(api_key="", dry_run=True)
    for method in ("campaign", "campaigns", "create_campaign", "rename_campaign",
                  "update_campaign", "activate", "set_sequence", "accounts",
                  "assign_accounts", "add_lead", "campaigns_holding", "pause_lead",
                  "unsubscribe_lead", "analytics", "lead_cap", "verify_webhook",
                  "normalise_event"):
        check(f"InstantlyProvider has {method}()", hasattr(p, method) and callable(getattr(p, method)), True)
    for attr in ("name", "api_key", "dry_run", "pushes_skipped", "reactivations"):
        check(f"InstantlyProvider has attribute {attr}", hasattr(p, attr), True)


def test_heyreach_provider_implements_every_protocol_method():
    from .heyreach import HeyReachProvider
    p = HeyReachProvider(api_key="", dry_run=True)
    for method in ("campaign", "campaigns", "create_campaign", "rename_campaign",
                  "update_campaign", "activate", "set_sequence", "accounts",
                  "assign_accounts", "add_lead", "campaigns_holding", "pause_lead",
                  "unsubscribe_lead", "analytics", "lead_cap", "verify_webhook",
                  "normalise_event"):
        check(f"HeyReachProvider has {method}()", hasattr(p, method) and callable(getattr(p, method)), True)
    for attr in ("name", "api_key", "dry_run", "pushes_skipped", "reactivations"):
        check(f"HeyReachProvider has attribute {attr}", hasattr(p, attr), True)


def test_provider_module_touches_no_network():
    # Sanity check that provider.py itself has no urllib/socket import at
    # all — the module docstring's promise, made mechanically checkable.
    import inspect
    from . import provider as provider_mod
    src = inspect.getsource(provider_mod)
    for banned in ("urllib", "socket", "http.client", "requests"):
        check(f"provider.py never imports {banned!r}", banned in src, False)


# ------------------------------------------------------------------ orchestrator fixture rows (CAMP/ACCT/EVENT/STATUS/FACTORY/NET)
# Named exactly as the WP10 test-writer brief spells them out, so each one is
# traceable back to its own row rather than folded anonymously into the
# fixtures above. Deliberately independent of RECORDED_CAMPAIGN /
# RECORDED_ACCOUNT — those exercise the adapter broadly; these pin the exact
# shapes and values the brief calls out by id.

CAMP_1 = {
    "id": "cid-a",
    "name": "Podcast/l4/owner/11-250/podcast-invite",
    "status": 1,
    "bcc_list": ["crm@naironai.com"],
    "email_list": ["a@send.com", "b@send.com"],
    "sequences": [{
        "steps": [
            {
                "type": "email", "delay": 3, "delay_unit": "days",
                "variants": [
                    {"subject": "hi {{firstName}}", "body": "{{outreach_hook}} ..."},
                    {"subject": "{{secret}}", "body": "", "v_disabled": True},
                ],
            },
            {"delay": 5, "delay_unit": "days",
             "variants": [{"subject": "re", "body": "..."}]},
            {"delay": 0, "delay_unit": "days",
             "variants": [{"subject": "re", "body": "..."}]},
        ],
    }],
}


def test_camp1_recorded_campaign():
    c = to_campaign(CAMP_1)
    check("CAMP-1 id preserved", c.id, "cid-a")
    check("CAMP-1 name preserved", c.name, "Podcast/l4/owner/11-250/podcast-invite")
    check("CAMP-1 status", c.status, "active")
    check("CAMP-1 delays", [s.delay_after_days for s in c.steps], [3, 5, 0])
    check("CAMP-1 senders", c.senders, ("a@send.com", "b@send.com"))
    check("CAMP-1 bcc", c.bcc, ("crm@naironai.com",))
    check("CAMP-1 step[0] variant count (disabled kept)", len(c.steps[0].variants), 2)
    check("CAMP-1 step[0].variants[1].disabled", c.steps[0].variants[1].disabled, True)
    check("CAMP-1 step[0].variants[0].subject byte-identical",
         c.steps[0].variants[0].subject, "hi {{firstName}}")
    check("CAMP-1 step[0].variants[0].body byte-identical",
         c.steps[0].variants[0].body, "{{outreach_hook}} ...")
    check("CAMP-1 step[0].variants[1].subject byte-identical",
         c.steps[0].variants[1].subject, "{{secret}}")
    check("CAMP-1 step[0].variants[1].body byte-identical", c.steps[0].variants[1].body, "")
    check("CAMP-1 schedule is None", c.schedule, None)
    check("CAMP-1 text_only is False", c.text_only, False)
    check("CAMP-1 raw is the same dict object", c.raw is CAMP_1, True)


CAMP_2 = {
    "id": "cid-b",
    "status": 1,
    "text_only": True,
    "insert_unsubscribe_header": True,
    "link_tracking": False,
    "open_tracking": False,
    "bcc_list": ["crm@naironai.com"],
    "sequences": [{
        "steps": [
            {"delay": 3, "variants": [{"subject": "s1", "body": "b1"}]},
            {"delay": 5, "variants": [{"subject": "s2", "body": "b2"}]},
            {"delay": 0, "variants": [{"subject": "s3", "body": "b3"}]},
        ],
    }],
    "campaign_schedule": {
        "schedules": [{
            "name": "New schedule",
            "timing": {"from": "09:00", "to": "18:00"},
            "days": {"0": True, "1": True, "2": True, "3": True, "4": True,
                    "5": True, "6": True},
            "timezone": "America/Detroit",
        }],
    },
}


def test_camp2_live_shape_campaign():
    c = to_campaign(CAMP_2)
    check("CAMP-2 delays", [s.delay_after_days for s in c.steps], [3, 5, 0])
    check("CAMP-2 text_only True", c.text_only, True)
    check("CAMP-2 unsubscribe_header True", c.unsubscribe_header, True)
    check("CAMP-2 link_tracking False", c.link_tracking, False)
    check("CAMP-2 open_tracking False", c.open_tracking, False)
    check("CAMP-2 schedule.timezone", c.schedule.timezone, "America/Detroit")
    check("CAMP-2 schedule.start", c.schedule.start, "09:00")
    check("CAMP-2 schedule.end", c.schedule.end, "18:00")
    check("CAMP-2 schedule.days all 7", c.schedule.days, (0, 1, 2, 3, 4, 5, 6))


CAMP_3 = {
    "id": "cid-c",
    "status": 0,
    "sequences": [{
        "steps": [
            {"delay": 0, "variants": [
                {"subject": "COPY PENDING", "body": "<div>COPY PENDING - see the draft</div>"},
            ]},
        ],
    }],
}


def test_camp3_content_lane_draft_placeholder():
    c = to_campaign(CAMP_3)
    check("CAMP-3 status draft", c.status, "draft")
    check("CAMP-3 one step", len(c.steps), 1)
    check("CAMP-3 subject verbatim into Variant", c.steps[0].variants[0].subject, "COPY PENDING")
    check("CAMP-3 body verbatim into Variant", c.steps[0].variants[0].body,
         "<div>COPY PENDING - see the draft</div>")


def test_camp4_sparse_or_absent_campaign():
    check("CAMP-4 to_campaign(None) is None", to_campaign(None), None)
    c = to_campaign({"id": "c-x"})
    check("CAMP-4 sparse status unknown", c.status, "unknown")
    check("CAMP-4 sparse steps empty", c.steps, ())
    check("CAMP-4 sparse senders empty", c.senders, ())
    check("CAMP-4 sparse bcc empty", c.bcc, ())
    check("CAMP-4 sparse schedule None", c.schedule, None)
    check("CAMP-4 sparse text_only False", c.text_only, False)
    c_none_status = to_campaign({"id": "c-y", "status": None})
    check("CAMP-4 status None -> unknown", c_none_status.status, "unknown")
    c_bcc = to_campaign({"id": "c-z", "bcc_list": ["CRM@Naironai.com"]})
    check("CAMP-4 bcc kept exact, no case folding", c_bcc.bcc, ("CRM@Naironai.com",))


def test_status1_coverage():
    check("STATUS-1 STATUS_WORD keys == preflight.STATUS_NAME keys",
         set(STATUS_WORD.keys()), set(STATUS_NAME.keys()))
    for word in STATUS_WORD.values():
        check(f"STATUS-1 STATUS_WORD value {word!r} in provider.STATUSES", word in STATUSES, True)
    pairs = {0: "draft", 1: "active", 2: "paused", 3: "completed", 4: "unknown",
            -99: "unhealthy", -1: "unhealthy", -2: "unhealthy"}
    for raw, word in pairs.items():
        check(f"STATUS-1 status_word({raw!r})", status_word(raw), word)
    check("STATUS-1 status_word(None)", status_word(None), "unknown")
    check("STATUS-1 status_word('1')", status_word("1"), "unknown")
    check("STATUS-1 status_word(99)", status_word(99), "unknown")
    check("STATUS-1 status_word(True) (bool excluded)", status_word(True), "unknown")


ACCT_1 = {"email": "A@Send.com", "first_name": "Luka", "last_name": "Eric",
         "status": 1, "daily_limit": 20, "warmup_status": 1}


def test_acct1_healthy_sender():
    a = to_account(ACCT_1)
    check("ACCT-1 email lowercased", a.email, "a@send.com")
    check("ACCT-1 from_name", a.from_name, "Luka Eric")
    check("ACCT-1 healthy", a.healthy, True)
    check("ACCT-1 daily_limit", a.daily_limit, 20)
    check("ACCT-1 warmed", a.warmed, True)
    check("ACCT-1 bcc empty", a.bcc, ())


ACCT_2 = {"email": "b@send.com", "first_name": "", "last_name": "K", "status": 1}


def test_acct2_nameless_sender_both_required():
    a = to_account(ACCT_2)
    check("ACCT-2 from_name None when first_name is blank (both required)", a.from_name, None)


def test_acct3_unhealthy_paused_sparse():
    check("ACCT-3 status 3 healthy True", to_account({"email": "x@x.com", "status": 3}).healthy, True)
    check("ACCT-3 status 2 healthy False", to_account({"email": "x@x.com", "status": 2}).healthy, False)
    check("ACCT-3 status -1 healthy False", to_account({"email": "x@x.com", "status": -1}).healthy, False)
    check("ACCT-3 missing daily_limit -> 0", to_account({"email": "x@x.com", "status": 1}).daily_limit, 0)
    check("ACCT-3 warmup_status 0 -> warmed False",
         to_account({"email": "x@x.com", "status": 1, "warmup_status": 0}).warmed, False)
    check("ACCT-3 missing email -> ''", to_account({"status": 1}).email, "")


def test_event1_email_sent_normalises():
    ev = to_event({"event_type": "email_sent", "lead_email": "x@y.com",
                   "campaign_id": "cid-a", "id": "evt-1"})
    check("EVENT-1 name", ev.name, "email_sent")
    check("EVENT-1 email", ev.email, "x@y.com")
    check("EVENT-1 campaign_id", ev.campaign_id, "cid-a")
    check("EVENT-1 event_id", ev.event_id, "evt-1")
    check("EVENT-1 raw is the payload", ev.raw is not None and ev.raw.get("id") == "evt-1", True)


def test_event2_unrecognised_ignored_not_guessed():
    check("EVENT-2 email_opened -> None (ignored, not guessed)",
         to_event({"event_type": "email_opened", "lead_email": "x@y.com"}), None)


def test_event3_lead_interested_carries_interest():
    ev = to_event({"event_type": "lead_interested", "lead_email": "x@y.com",
                   "interest_status": "Interested"})
    check("EVENT-3 name", ev.name, "lead_interested")
    check("EVENT-3 interest", ev.interest, "Interested")


def test_events_vocab_exact_order_and_reexport_identity():
    check("EVENTS-VOCAB exact order",
         SEND_EVENTS,
         ("email_sent", "email_bounced", "reply_received", "lead_unsubscribed",
          "lead_interested", "lead_not_interested", "lead_meeting_booked",
          "campaign_completed"))
    from .events import INSTANTLY_EVENTS
    check("EVENTS-VOCAB events.INSTANTLY_EVENTS is provider.SEND_EVENTS (identity, not a copy)",
         INSTANTLY_EVENTS is SEND_EVENTS, True)


def test_factory1_selection_and_refusal():
    import os
    # PROV-2: the registry is exactly these three names, in this order — the
    # same tuple every ProviderError message is built from, and the exact
    # thing that keeps a fourth silently-added provider from going unnoticed
    # by this suite. Updated for WPL1: "heyreach" joins the registry, never
    # selected by SENDING_PROVIDER itself (that stays "smartlead" — LinkedIn
    # is chosen per campaign row), but present so provider.get(name="heyreach")
    # resolves and test_factory_builds_heyreach's PROVIDERS check holds.
    check("PROV-2 PROVIDERS is exactly (instantly, smartlead, heyreach)", PROVIDERS,
          ("instantly", "smartlead", "heyreach"))
    saved = os.environ.get("SENDING_PROVIDER")
    had = "SENDING_PROVIDER" in os.environ
    try:
        os.environ.pop("SENDING_PROVIDER", None)
        p = provider_get(dry_run=True, api_key="")
        check("FACTORY-1 unset -> instantly", p.name, "instantly")
        check("FACTORY-1 unset -> InstantlyProvider", isinstance(p, InstantlyProvider), True)
        check("FACTORY-1 unset -> dry_run carried through", p.dry_run, True)

        os.environ["SENDING_PROVIDER"] = ""
        p = provider_get(dry_run=False, api_key="")
        check("FACTORY-1 empty string -> instantly", p.name, "instantly")
        check("FACTORY-1 empty string -> dry_run carried through", p.dry_run, False)

        os.environ["SENDING_PROVIDER"] = "  INSTANTLY  "
        p = provider_get(dry_run=True, api_key="")
        check("FACTORY-1 case/whitespace-insensitive -> instantly", p.name, "instantly")

        from .smartlead import SmartleadProvider
        os.environ["SENDING_PROVIDER"] = "smartlead"
        p = provider_get(dry_run=True, api_key="")
        check("FACTORY-1 SENDING_PROVIDER=smartlead -> smartlead", p.name, "smartlead")
        check("FACTORY-1 SENDING_PROVIDER=smartlead -> SmartleadProvider",
              isinstance(p, SmartleadProvider), True)

        os.environ["SENDING_PROVIDER"] = "bogus"
        try:
            provider_get(dry_run=True, api_key="")
            FAILURES.append("FACTORY-1 SENDING_PROVIDER=bogus should have refused")
        except ProviderError as e:
            check("FACTORY-1 bogus error names bogus", "bogus" in str(e), True)
            check("FACTORY-1 bogus error lists BOTH known providers",
                  "instantly" in str(e) and "smartlead" in str(e), True)

        try:
            provider_get(dry_run=True, name="bogus", api_key="")
            FAILURES.append("FACTORY-1 get(name='bogus') should have refused")
        except ProviderError:
            pass
    finally:
        if had:
            os.environ["SENDING_PROVIDER"] = saved
        else:
            os.environ.pop("SENDING_PROVIDER", None)


def test_net1_no_network_guard():
    # No-key short-circuit test: isolated from the environment the same way
    # as every other no-key test in this module.
    with _no_instantly_key():
        p = InstantlyProvider(api_key=None, dry_run=True)

        def boom(*a, **k):
            raise AssertionError("NET-1: _request must never be called with no api_key")
        p._request = boom

        check("NET-1 accounts() == {}", p.accounts(), {})
        check("NET-1 campaigns() == []", p.campaigns(), [])
        check("NET-1 lead_cap() is None", p.lead_cap(10), None)

        for fn, args in ((p.pause_lead, ("cmp-1", "a@x.com")), (p.unsubscribe_lead, ("a@x.com",))):
            try:
                fn(*args)
                FAILURES.append(f"NET-1 {fn.__name__} should have raised NotImplementedError")
            except NotImplementedError:
                pass
            except AssertionError:
                FAILURES.append(f"NET-1 {fn.__name__} called _request instead of raising NotImplementedError")


def test_provnet1_smartlead_empty_key_guard():
    # SmartleadProvider falls back to os.environ["SMARTLEAD_API_KEY"] when
    # api_key is None — a key that IS set in this repo's .env, which reached
    # a live POST in the WP10 ledger for exactly this reason. Every test in
    # this module that builds a "smartlead" provider passes api_key=""
    # explicitly; this test covers the guard itself.
    p = provider_get(name="smartlead", api_key="", dry_run=True)
    check("PROV-NET-1 api_key stays the empty string, no env fallback", p.api_key, "")


# ---------------------------------------------------------------- run all

TESTS = (
    test_dataclasses_are_frozen_with_tuple_sequences,
    test_send_events_matches_instantly_events_order,
    test_statuses_vocabulary,
    test_factory_defaults_to_instantly,
    test_factory_reads_env_var,
    test_factory_refuses_unknown_provider,
    test_factory_builds_smartlead,
    test_factory_builds_heyreach,
    test_factory_name_beats_env,
    test_keyless_provider_short_circuits,
    test_instantly_alias_still_works,
    test_status_word_covers_every_preflight_status,
    test_status_word_unknown_inputs_never_guess,
    test_to_campaign_none,
    test_to_campaign_from_recorded_dict,
    test_to_campaign_bcc_never_normalised,
    test_to_campaign_legacy_bcc_key_ignored,
    test_to_campaign_missing_fields_default_safely,
    test_to_campaign_sequences_zero_only,
    test_campaign_status_covers_every_status_name_int,
    test_to_schedule_none_and_empty,
    test_to_schedule_from_recorded_dict,
    test_to_account_from_recorded_dict,
    test_to_account_missing_name_parts,
    test_to_account_healthy_statuses,
    test_to_account_defaults,
    test_to_event_recognised_names,
    test_to_event_unrecognised_name_returns_none,
    test_to_event_interest_and_defaults,
    test_to_event_alternate_field_paths,
    test_normalise_event_delegates_to_to_event,
    test_verify_webhook_always_true,
    test_pause_and_unsubscribe_lead_not_implemented,
    test_create_campaign_dry_run,
    test_create_campaign_no_key_same_as_dry_run,
    test_no_key_dry_run_false_refuses_writes_guard,
    test_set_sequence_builds_after_semantics_body,
    test_assign_accounts_builds_email_list_patch,
    test_activate_dry_run_never_requests,
    test_activate_no_key_never_requests,
    test_update_campaign_refuses_status_key,
    test_lead_cap_arithmetic_no_key_returns_none,
    test_lead_cap_shares_workspace_lead_cap_constant,
    test_instantly_provider_implements_every_protocol_method,
    test_heyreach_provider_implements_every_protocol_method,
    test_provider_module_touches_no_network,
    test_camp1_recorded_campaign,
    test_camp2_live_shape_campaign,
    test_camp3_content_lane_draft_placeholder,
    test_camp4_sparse_or_absent_campaign,
    test_status1_coverage,
    test_acct1_healthy_sender,
    test_acct2_nameless_sender_both_required,
    test_acct3_unhealthy_paused_sparse,
    test_event1_email_sent_normalises,
    test_event2_unrecognised_ignored_not_guessed,
    test_event3_lead_interested_carries_interest,
    test_events_vocab_exact_order_and_reexport_identity,
    test_factory1_selection_and_refusal,
    test_net1_no_network_guard,
    test_provnet1_smartlead_empty_key_guard,
)


def main(argv: list[str] | None = None) -> int:
    for fn in TESTS:
        fn()

    if FAILURES:
        print(f"{len(FAILURES)} FAILED\n")
        for f in FAILURES:
            print(f"  - {f}\n")
        return 1
    print(f"all {len(TESTS)} provider (WP10 U1) tests passed")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
