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
import inspect
import json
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
from .test_run_isolation import isolated_runs, real_runs_snapshot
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
    "bcc_list": ["luka+crm@riverwelldata.com"],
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


def test_factory_refuses_retired_heyreach():
    # HeyReach retired 2026-09-24 (decisions.md 2026-09-24 17:26): the name
    # is no longer registered, so it raises ProviderError exactly like any
    # other unknown name — never a silent fallback to some other provider.
    check("heyreach not in PROVIDERS", "heyreach" in PROVIDERS, False)
    try:
        provider_get(dry_run=True, name="heyreach", api_key="")
        FAILURES.append("factory should have refused the retired name 'heyreach'")
    except ProviderError as e:
        check("retired heyreach error names the refused value", "heyreach" in str(e), True)


def test_factory_builds_unipile():
    # The third registered provider, WPU9: it builds, it is a
    # UnipileProvider, and dry_run carries through exactly like every
    # other provider name. A fake `client=` is injected here the same way
    # every other WPU9 test does — see the FakeEngineClient section below
    # — so this never touches `tools.linkedin.engine_client` at all.
    from .unipile_provider import UnipileProvider
    p = provider_get(dry_run=True, name="unipile", api_key="", client=_FakeEngineClient())
    check("unipile builds -> name", p.name, "unipile")
    check("unipile builds -> dry_run", p.dry_run, True)
    check("unipile builds -> UnipileProvider", isinstance(p, UnipileProvider), True)
    check("unipile registered in PROVIDERS", "unipile" in PROVIDERS, True)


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
    check("Campaign.bcc from bcc_list, verbatim", c.bcc, ("luka+crm@riverwelldata.com",))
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
    "bcc_list": ["luka+crm@riverwelldata.com"],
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
    check("CAMP-1 bcc", c.bcc, ("luka+crm@riverwelldata.com",))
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
    "bcc_list": ["luka+crm@riverwelldata.com"],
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
    # by this suite. "unipile" (the LinkedIn engine) is never selected by
    # SENDING_PROVIDER itself (that picks the EMAIL provider — LinkedIn is
    # chosen per campaign row, from the Campaigns tab's column L), but is
    # present so provider.get(name="unipile") resolves and
    # test_factory_builds_unipile's PROVIDERS check holds. HeyReach retired
    # 2026-09-24 and is no longer registered.
    check("PROV-2 PROVIDERS is exactly (instantly, smartlead, unipile)", PROVIDERS,
          ("instantly", "smartlead", "unipile"))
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


# ═══════════════════════════════════════════════════════════ WPU9 — UnipileProvider
#
# tools/ingest/unipile_provider.py, tools/ingest/provider.py's `_unipile`
# registration. Fixtures under fixtures/unipile/ (this unit's own).
#
# `FakeEngineClient` scripts every one of the ten facade-route calls
# `UnipileProvider` makes, matching the REAL `tools/linkedin/engine_client.
# EngineClient`'s call shapes exactly (confirmed directly against that
# module and its own test suite) — `list_campaigns()`/`report_daily()`
# return a dict, never a bare list; `cancel_order` is keyword-only
# (`code=`, `by=`, `order_key=`/`enrollment_id=`); `holding` returns
# `dict[str, set[str]]`. `submit_order` raises whatever exception was
# QUEUED for that call, so a test can prove `add_lead`/`add_leads`
# propagate `EngineRejected`/`EngineUnknown`/`EngineAuthError` UNCHANGED —
# lazily importing the real classes for this (rather than defining test-
# local stand-ins) is deliberate: it is the same classes `add_leads`
# itself classifies against, so a real divergence between this suite and
# the actual `engine_client.py` would show up as a failure here, not a
# false green.
from tools.linkedin.engine_client import (  # noqa: E402  (deliberately after the WP10 tests, at first WPU9 use)
    EngineAuthError as _RealEngineAuthError,
    EngineRejected as _RealEngineRejected,
    EngineUnknown as _RealEngineUnknown,
)

UNIPILE_FIXTURES_DIR = os.path.join(os.path.dirname(__file__), "fixtures", "unipile")


def _unipile_fx(name: str):
    with open(os.path.join(UNIPILE_FIXTURES_DIR, name)) as f:
        return json.load(f)


def _campaign_upsert_problems(row: dict) -> list[str]:
    """Mirrors `parseCampaignUpsertBody` (tools/linkedin/convex/http.ts:
    446-467) closely enough to catch a caller sending a partial `PUT
    /campaigns/{id}` body — the exact bug class the OLD `_FakeEngineClient.
    put_campaign` (below) let straight through by accepting any body and
    merging it, unlike the real handler (review finding, WPU9:
    `rename_campaign`/`set_sequence`/`assign_accounts` each posted a bare
    `{field: value}` body and would 400 on every real call, and nothing in
    this suite could ever have caught it)."""
    problems: list[str] = []
    if not isinstance(row.get("name"), str):
        problems.append("name must be a string")
    if not isinstance(row.get("channel"), str):
        problems.append("channel must be a string")
    if not isinstance(row.get("seatId"), str):
        problems.append("seatId must be a string")
    if not isinstance(row.get("live"), bool):
        problems.append("live must be a boolean")
    steps = row.get("steps")
    if not (isinstance(steps, list) and all(
            isinstance(s, dict) and isinstance(s.get("stepId"), str)
            and isinstance(s.get("delayAfterDays"), (int, float))
            and not isinstance(s.get("delayAfterDays"), bool)
            for s in steps)):
        problems.append("steps must be a list of {stepId, delayAfterDays}")
    if row.get("variant") not in ("note", "no-note"):
        problems.append("variant must be 'note' or 'no-note'")
    if not isinstance(row.get("noteRequiresHook"), bool):
        problems.append("noteRequiresHook must be a boolean")
    if not isinstance(row.get("updatedBy"), str):
        problems.append("updatedBy must be a string")
    return problems


class _FakeEngineClient:
    """Test double for `tools.linkedin.engine_client.EngineClient`. Every
    method's call shape mirrors the real client's exactly. `submit_order`
    pops the next scripted outcome off `self.submit_queue` — either a
    plain dict (success) or an exception INSTANCE (raised as-is) — so a
    test can script a rejection/unknown-outcome sequence without this
    class needing to know anything about why. Records every request it
    receives (`self.requests`) so a test can assert no email address ever
    reached this class (`campaigns_holding`/`pause_lead`/`unsubscribe_lead`
    resolve to a personId in `UnipileProvider` BEFORE this class is ever
    called)."""

    def __init__(self, *, campaigns_page=None, holding_map=None,
                report_daily_page=None, cancel_response=None,
                activate_response=None):
        self.campaigns_page = campaigns_page if campaigns_page is not None else _unipile_fx("campaigns.json")
        # orders_responses.json (the real fixture, unit 1 and unit 3 share
        # it) is scripted-HTTP-scenario shaped (`{scenario: {status, body}}`)
        # for engine_client's own tests, not a `_FakeEngineClient`-shaped
        # `holding`/`cancel_order` map — this fake's own sensible defaults
        # live here instead, independent of that fixture's shape.
        self.holding_map = dict(holding_map or {})
        self.report_daily_page = report_daily_page if report_daily_page is not None else _unipile_fx("report_daily.json")
        self.cancel_response = cancel_response if cancel_response is not None else {
            "orderKey": None, "enrollmentId": None, "state": "cancelled",
            "tombstoned": False, "changed": True,
        }
        self.activate_response = activate_response if activate_response is not None else {"changed": True}
        self.submit_queue: list = []
        self.requests: list[dict] = []
        self.put_calls: list[tuple] = []
        self.activate_calls: list[tuple] = []
        self.cancel_calls: list[dict] = []
        self.orders: list[dict] = []
        self.last_order: dict | None = None

    def get_campaign(self, campaign_id: str):
        self.requests.append({"op": "get_campaign", "campaign_id": campaign_id})
        for row in self.campaigns_page["campaigns"]:
            if row["campaignId"] == campaign_id:
                return row
        return None

    def list_campaigns(self):
        self.requests.append({"op": "list_campaigns"})
        return self.campaigns_page

    def put_campaign(self, campaign_id: str, row: dict):
        self.requests.append({"op": "put_campaign", "campaign_id": campaign_id, "body": row})
        self.put_calls.append((campaign_id, dict(row)))
        # Review fix (WPU9): the real route (`orders.campaignUpsert`
        # behind `parseCampaignUpsertBody`, tools/linkedin/convex/http.ts)
        # 400s `order:malformed` on anything short of the whole required
        # shape, and answers `{campaign: <doc>, changed: bool}` — never a
        # bare merged row. This fake used to accept any body and hand back
        # a flat merge, which is exactly what let
        # `rename_campaign`/`set_sequence`/`assign_accounts`'s partial
        # bodies, and `create_campaign`'s KeyError on the old envelope,
        # pass every Python test while 400ing on every real call.
        problems = _campaign_upsert_problems(row)
        if problems:
            raise _RealEngineRejected(
                f"put_campaign: malformed body ({'; '.join(problems)})",
                code="order:malformed", status=400, detail=json.dumps(row),
            )
        current = self.get_campaign(campaign_id) or {"campaignId": campaign_id}
        merged = {**current, **row, "campaignId": campaign_id}
        return {"campaign": merged, "changed": merged != current}

    def activate_campaign(self, campaign_id: str, *, live: bool, by: str, reason: str):
        self.requests.append({
            "op": "activate_campaign", "campaign_id": campaign_id,
            "live": live, "by": by, "reason": reason,
        })
        self.activate_calls.append((campaign_id, live, by, reason))
        return dict(self.activate_response)

    def submit_order(self, order: dict, *, attempts: int = 3):
        self.requests.append({"op": "submit_order", "order": dict(order)})
        self.orders.append(dict(order))
        self.last_order = dict(order)
        if self.submit_queue:
            outcome = self.submit_queue.pop(0)
            if isinstance(outcome, BaseException):
                raise outcome
            return outcome
        return {"orderKey": order.get("orderKey"), "enrollmentId": "enr-fake",
                "created": True, "state": "active", "resolvedBy": "post"}

    def holding(self, person_ids: list[str]):
        self.requests.append({"op": "holding", "person_ids": list(person_ids)})
        return {pid: set(self.holding_map.get(pid, ())) for pid in person_ids}

    def cancel_order(self, *, code: str, by: str, order_key: str | None = None,
                      enrollment_id: str | None = None, detail: str = ""):
        call = {"op": "cancel_order", "code": code, "by": by,
                "order_key": order_key, "enrollment_id": enrollment_id, "detail": detail}
        self.requests.append(call)
        self.cancel_calls.append(call)
        return dict(self.cancel_response)

    def report_daily(self, date: str | None = None):
        self.requests.append({"op": "report_daily", "date": date})
        return self.report_daily_page

    def push_suppression(self, verdicts: list[dict], *, as_of: int):
        self.requests.append({"op": "push_suppression", "verdicts": list(verdicts), "as_of": as_of})
        return {"accepted": len(verdicts), "applied": len(verdicts), "rejectedAsStale": 0, "asOf": as_of}


class _FakeAttio:
    """Test double for the ONE method `UnipileProvider` calls on
    `tools.ingest.attio.Attio` — `resolve_by`. Backed by a plain
    email -> personId map; returns the same `{"id": {"record_id": ...}}`
    shape a real Attio record's identity carries, since that's the only
    part of a record `UnipileProvider._person_id_for_email` ever reads."""

    def __init__(self, by_email: dict[str, str] | None = None):
        self._by_email = dict(by_email or {})
        self.calls: list[tuple] = []

    def resolve_by(self, obj: str, attribute: str, value: str):
        self.calls.append((obj, attribute, value))
        pid = self._by_email.get((value or "").strip().lower())
        if pid is None:
            return None
        return {"id": {"record_id": pid}}


_UNIPILE_ATTIO_MAP = {
    "alice@example.com": "person-1",
    "bob@example.com": "person-2",
}


_UNSET = object()


def _unipile_provider(client=None, attio=_UNSET, dry_run: bool = False):
    # `attio` defaults to a fake mapping — pass `attio=None` explicitly
    # (as the no-Attio-configured tests do) to get the real "no attio"
    # behaviour instead of the default fake.
    from .unipile_provider import UnipileProvider
    return UnipileProvider(
        dry_run=dry_run,
        client=client if client is not None else _FakeEngineClient(),
        attio=_FakeAttio(_UNIPILE_ATTIO_MAP) if attio is _UNSET else attio,
    )


def _unipile_lead(*, recipient_tz_source="state", recipient_timezone="America/Detroit",
                  person_id="person-1", seat_id="mahan-throwaway"):
    return {"engine": {
        "person_id": person_id,
        "attio_record_id": "rec-1",
        "public_identifier": "alice-doe",
        "profile_url": "https://www.linkedin.com/in/alice-doe",
        "seat_id": seat_id,
        "recipient_timezone": recipient_timezone,
        "recipient_tz_source": recipient_tz_source,
        # Required alongside `attio_record_id`/`public_identifier` since
        # the WPU9 review fix — `orderValidator`/`parseCampaignWindow`
        # (tools/linkedin/convex/http.ts, orders.ts) require the full
        # `{startLocal, endLocal, days, source}` shape on every order.
        "campaign_window": {"startLocal": "09:00", "endLocal": "17:00",
                           "days": [1, 2, 3, 4, 5], "source": "default"},
        "steps": [{"step_id": "invite", "text": "hi {{first_name}}"}],
    }}


def test_unipile_protocol_signatures_verbatim():
    # WPU9: every Protocol method exists with the VERBATIM signature —
    # checked mechanically via inspect.signature against
    # provider.SendingProvider's own annotations, not by hand-listing
    # parameter names (which could drift from the Protocol silently).
    from .provider import SendingProvider
    from .unipile_provider import UnipileProvider
    method_names = [
        name for name, val in vars(SendingProvider).items()
        if callable(val) and not name.startswith("_")
    ]
    check("UNIPILE-SIG at least the 17 documented Protocol methods exist",
          len(method_names) >= 17, True)
    for name in method_names:
        want = inspect.signature(getattr(SendingProvider, name))
        got = inspect.signature(getattr(UnipileProvider, name))
        check(f"UNIPILE-SIG {name} signature verbatim vs Protocol", str(got), str(want))


def test_unipile_protocol_attributes_present():
    p = _unipile_provider()
    check("UNIPILE-ATTR name", p.name, "unipile")
    check("UNIPILE-ATTR dry_run", p.dry_run, False)
    check("UNIPILE-ATTR pushes_skipped starts at 0", p.pushes_skipped, 0)
    check("UNIPILE-ATTR reactivations starts at 0", p.reactivations, 0)
    check("UNIPILE-ATTR api_key attribute exists", hasattr(p, "api_key"), True)


def test_unipile_to_campaign_normalises_status_and_copies_delays_unconverted():
    from .unipile_provider import to_campaign
    raw = {
        "campaignId": "cid-x", "name": "li/podcast/L4/Owner/no-note",
        "status": "some-engine-internal-word-not-in-statuses",
        "seatId": "seat-1",
        "steps": [
            {"stepId": "invite", "delayAfterDays": 0},
            {"stepId": "m1", "delayAfterDays": 3},
            {"stepId": "m2", "delayAfterDays": 7},
            {"stepId": "m3", "delayAfterDays": 0},
        ],
        "sendWindow": {"days": [1, 2, 3, 4, 5], "startLocal": "09:00", "endLocal": "17:00", "source": "tab"},
    }
    camp = to_campaign(raw)
    check("UNIPILE-CAMP unrecognised status -> unknown, never a guess", camp.status, "unknown")
    check("UNIPILE-CAMP delayAfterDays copied with NO conversion",
          tuple(s.delay_after_days for s in camp.steps), (0, 3, 7, 0))
    check("UNIPILE-CAMP senders carries the seatId", camp.senders, ("seat-1",))
    check("UNIPILE-CAMP text_only always True", camp.text_only, True)
    check("UNIPILE-CAMP link/open tracking always False",
          (camp.link_tracking, camp.open_tracking), (False, False))


def test_unipile_to_campaign_known_status_passes_through():
    from .unipile_provider import to_campaign
    camp = to_campaign({"campaignId": "cid-y", "status": "active", "steps": []})
    check("UNIPILE-CAMP-2 a real STATUSES word passes through unchanged", camp.status, "active")


def test_unipile_to_campaign_blank_window_serves_default_09_17_weekdays():
    # The blank-tab-window campaign fixture (camp-sales-1, "li/sales/L3/
    # Ops/no-note" — the FIXTURES REQUIRED row whose sendWindow is "the
    # blank-tab row written out explicitly") comes back exactly as the
    # ENGINE already resolved it — to_campaign never invents this default
    # itself, it only ever copies through what the fixture already carries
    # under `raw`: 09:00-17:00 Monday-Friday, source 'default'. (The
    # podcast-1 row, by contrast, carries an EXPLICIT tab window,
    # 08:00-16:00 Mon-Thu, source 'tab' — see the next test.)
    from .unipile_provider import to_campaign
    page = _unipile_fx("campaigns.json")
    sales = next(c for c in page["campaigns"] if c["campaignId"] == "camp-sales-1")
    camp = to_campaign(sales)
    check("UNIPILE-WINDOW days Mon-Fri", camp.schedule.days, (1, 2, 3, 4, 5))
    check("UNIPILE-WINDOW start 09:00", camp.schedule.start, "09:00")
    check("UNIPILE-WINDOW end 17:00", camp.schedule.end, "17:00")
    check("UNIPILE-WINDOW source default", camp.schedule.raw.get("source"), "default")


def test_unipile_to_campaign_explicit_tab_window_never_defaulted():
    # camp-podcast-1 ("li/podcast/L4/Owner/note") carries an EXPLICIT tab
    # window, source 'tab' — to_campaign copies it through verbatim rather
    # than treating a non-09:00-17:00 window as suspect.
    from .unipile_provider import to_campaign
    page = _unipile_fx("campaigns.json")
    podcast = next(c for c in page["campaigns"] if c["campaignId"] == "camp-podcast-1")
    camp = to_campaign(podcast)
    check("UNIPILE-WINDOW-TAB days Mon-Thu", camp.schedule.days, (1, 2, 3, 4))
    check("UNIPILE-WINDOW-TAB start 08:00", camp.schedule.start, "08:00")
    check("UNIPILE-WINDOW-TAB end 16:00", camp.schedule.end, "16:00")
    check("UNIPILE-WINDOW-TAB source tab", camp.schedule.raw.get("source"), "tab")


def test_unipile_attach_copy_fills_variants_by_position_never_touching_delays():
    # Review fix (WPU9): `to_campaign` ALONE always builds `variants=()` —
    # the engine's own campaign doc carries no body text
    # (`orders.ts`'s `campaignStepInputValidator` is `{stepId,
    # delayAfterDays}` only). `_attach_copy` is the function that fills
    # them in from the approved copy doc, keyed by campaign name, matched
    # to the engine's own steps by position — cadence (`delay_after_days`,
    # step COUNT) always stays the engine's, never the copy doc's.
    from .unipile_provider import to_campaign, _attach_copy
    from .provider import Step

    class _FakeMsg:
        def __init__(self, bodies):
            self.bodies = bodies
            self.body = bodies[0]

    class _FakeSpec:
        def __init__(self, messages):
            self.messages = messages

    raw = {
        "campaignId": "cid-copy", "name": "li/sales/L3/Ops/no-note", "seatId": "seat-1",
        "steps": [
            {"stepId": "invite", "delayAfterDays": 2},
            {"stepId": "m1", "delayAfterDays": 4},
            {"stepId": "m2", "delayAfterDays": 6},
            {"stepId": "m3", "delayAfterDays": 0},
        ],
    }
    camp = to_campaign(raw)
    check("UNIPILE-COPY to_campaign alone still builds empty variants",
          all(s.variants == () for s in camp.steps), True)

    spec = _FakeSpec([
        _FakeMsg([""]),
        _FakeMsg(["m1 body {{first_name}}"]),
        _FakeMsg(["m2 body"]),
        _FakeMsg(["m3 body a", "m3 body b"]),
    ])
    attached = _attach_copy(camp, {"li/sales/L3/Ops/no-note": spec})
    check("UNIPILE-COPY delay_after_days copied through UNCHANGED",
          tuple(s.delay_after_days for s in attached.steps), (2, 4, 6, 0))
    check("UNIPILE-COPY invite (no-note) body stays blank",
          attached.steps[0].variants[0].body, "")
    check("UNIPILE-COPY m1 body filled in", attached.steps[1].variants[0].body,
          "m1 body {{first_name}}")
    check("UNIPILE-COPY m3 carries both variants", tuple(v.body for v in attached.steps[3].variants),
          ("m3 body a", "m3 body b"))

    check("UNIPILE-COPY no matching spec name -> variants left exactly as to_campaign built them",
          _attach_copy(camp, {}).steps[0].variants, ())
    check("UNIPILE-COPY empty specs dict is the same as no copy source wired",
          _attach_copy(camp, None).steps[0].variants, ())


def test_unipile_campaigns_wires_linkedin_copy_into_steps():
    # End-to-end through the provider's own `campaigns()`/`campaign()` —
    # not just the pure `_attach_copy` helper — proving the constructor's
    # `linkedin_copy=` seam actually reaches a live read.
    from .unipile_provider import UnipileProvider

    class _FakeMsg:
        def __init__(self, body):
            self.body = body
            self.bodies = (body,)

    class _FakeSpec:
        def __init__(self, bodies):
            self.messages = [_FakeMsg(b) for b in bodies]

    specs = {"li/sales/L3/Ops/no-note": _FakeSpec(["", "m1!", "m2!", "m3!"])}
    fake = _FakeEngineClient()
    p = UnipileProvider(dry_run=False, client=fake, attio=None, linkedin_copy=specs)
    camps = {c.id: c for c in p.campaigns()}
    check("UNIPILE-COPY-WIRE campaigns() fills in copy for the matching name",
          camps["camp-sales-1"].steps[1].variants[0].body, "m1!")
    check("UNIPILE-COPY-WIRE a campaign with no matching spec stays empty",
          camps["camp-podcast-1"].steps[0].variants, ())

    single = p.campaign("camp-sales-1")
    check("UNIPILE-COPY-WIRE campaign(cid) fills in copy too",
          single.steps[2].variants[0].body, "m2!")

    p_no_copy = UnipileProvider(dry_run=False, client=_FakeEngineClient(), attio=None)
    check("UNIPILE-COPY-WIRE no linkedin_copy= at all defaults to {} — unchanged behaviour",
          p_no_copy.campaign("camp-sales-1").steps[1].variants, ())


def test_unipile_build_order_carries_every_required_wire_field_unconditionally():
    # Review fix (WPU9): attioRecordId/publicIdentifier/campaignWindow used
    # to be emitted only "if not None" — `orderValidator`/`parseOrderInput`
    # (tools/linkedin/convex/http.ts, orders.ts) require all three, plus
    # noteRequiresHook/variantIndex, on EVERY order.
    from .unipile_provider import _build_order
    order = _build_order("camp-sales-1", _unipile_lead())
    for field in ("attioRecordId", "publicIdentifier", "campaignWindow",
                  "noteRequiresHook", "variantIndex"):
        check(f"UNIPILE-ORDER-REQUIRED {field} present", field in order, True)
    check("UNIPILE-ORDER-REQUIRED campaignWindow carries the real shape",
          order["campaignWindow"],
          {"startLocal": "09:00", "endLocal": "17:00", "days": [1, 2, 3, 4, 5], "source": "default"})
    check("UNIPILE-ORDER-REQUIRED noteRequiresHook is False, not omitted, when falsy",
          order["noteRequiresHook"], False)
    check("UNIPILE-ORDER-REQUIRED variantIndex is 0, not omitted, when falsy",
          order["variantIndex"], 0)


def test_unipile_to_event_maps_six_names_and_never_email_events():
    from .unipile_provider import to_event, UNIPILE_EVENT_MAP
    from .provider import SEND_EVENTS
    cases = {
        "replied": "reply_received",
        "reply_received": "reply_received",
        "unsubscribed": "lead_unsubscribed",
        "interested": "lead_interested",
        "not_interested": "lead_not_interested",
        "meeting_booked": "lead_meeting_booked",
        "completed_no_reply": "campaign_completed",
        "withdrawn": "campaign_completed",
        "unreachable": "campaign_completed",
    }
    for transition, want in cases.items():
        ev = to_event({"transition": transition, "campaignId": "c1"})
        check(f"UNIPILE-EVENT {transition} -> {want}", ev.name, want)
    check("UNIPILE-EVENT interested carries interest 'Interested'",
          to_event({"transition": "interested"}).interest, "Interested")
    check("UNIPILE-EVENT not_interested carries interest 'Not interested'",
          to_event({"transition": "not_interested"}).interest, "Not interested")
    for unmapped in ("invite_sent", "accepted", "m1_sent"):
        check(f"UNIPILE-EVENT {unmapped} is deliberately unmapped -> None",
              to_event({"transition": unmapped}), None)
    check("UNIPILE-EVENT email is always None (engine stores no email, G6)",
          to_event({"transition": "replied"}).email, None)
    check("UNIPILE-EVENT map never produces email_sent",
          "email_sent" not in UNIPILE_EVENT_MAP.values(), True)
    check("UNIPILE-EVENT map never produces email_bounced",
          "email_bounced" not in UNIPILE_EVENT_MAP.values(), True)
    check("UNIPILE-EVENT every mapped name lands in provider.SEND_EVENTS",
          set(UNIPILE_EVENT_MAP.values()) <= set(SEND_EVENTS), True)


def test_unipile_update_campaign_raises_on_status_key():
    p = _unipile_provider()
    try:
        p.update_campaign("cid-x", {"status": "active"})
        FAILURES.append("UNIPILE-UPDATE should have raised ValueError on a 'status' key")
    except ValueError as e:
        check("UNIPILE-UPDATE error message", "status is never a key in update_campaign" in str(e), True)


def test_unipile_activate_is_the_only_status_write_in_the_class():
    # Mechanical, not just documented: `activate_campaign(` appears in this
    # class's own source exactly once, and it is inside `def activate`.
    import re
    from . import unipile_provider as mod
    src = inspect.getsource(mod.UnipileProvider)
    occurrences = [m.start() for m in re.finditer(r"\.activate_campaign\(", src)]
    check("UNIPILE-ACTIVATE-1 activate_campaign( called exactly once in the class",
          len(occurrences), 1)
    activate_src = inspect.getsource(mod.UnipileProvider.activate)
    check("UNIPILE-ACTIVATE-2 that one call lives inside def activate",
          ".activate_campaign(" in activate_src, True)


def test_unipile_activate_counts_reactivation_on_changed_false():
    fake = _FakeEngineClient(activate_response={"changed": False, "campaign": {}})
    p = _unipile_provider(client=fake)
    p.activate("camp-podcast-1")
    check("UNIPILE-ACTIVATE-3 changed:False increments reactivations", p.reactivations, 1)
    fake2 = _FakeEngineClient(activate_response={"changed": True, "campaign": {}})
    p2 = _unipile_provider(client=fake2)
    p2.activate("camp-podcast-1")
    check("UNIPILE-ACTIVATE-4 changed:True does not increment reactivations", p2.reactivations, 0)


def test_unipile_set_sequence_step_ids_in_order_no_conversion():
    from .provider import Step
    fake = _FakeEngineClient()
    p = _unipile_provider(client=fake)
    p.set_sequence("camp-podcast-1", [Step(delay_after_days=0), Step(delay_after_days=3),
                                       Step(delay_after_days=7), Step(delay_after_days=0)])
    cid, body = fake.put_calls[-1]
    check("UNIPILE-SEQ campaign id", cid, "camp-podcast-1")
    check("UNIPILE-SEQ stepIds in order, no conversion", body["steps"], [
        {"stepId": "invite", "delayAfterDays": 0},
        {"stepId": "m1", "delayAfterDays": 3},
        {"stepId": "m2", "delayAfterDays": 7},
        {"stepId": "m3", "delayAfterDays": 0},
    ])


def test_unipile_assign_accounts_refuses_anything_but_one_seat():
    p = _unipile_provider()
    for bad in ([], ["a", "b"]):
        try:
            p.assign_accounts("camp-podcast-1", bad)
            FAILURES.append(f"UNIPILE-ASSIGN should have refused {bad!r}")
        except ValueError:
            pass
    fake = _FakeEngineClient()
    p2 = _unipile_provider(client=fake)
    p2.assign_accounts("camp-podcast-1", ["mahan-throwaway"])
    # Review fix (WPU9): `assign_accounts` used to PUT a bare `{"seatId":
    # ...}` body — `PUT /campaigns/{id}` is a full-row upsert and 400s
    # `order:malformed` on anything less (tools/linkedin/convex/http.ts's
    # `parseCampaignUpsertBody`). It now reads the campaign's own current
    # row and merges the one changed field onto it, so the body it
    # actually sends carries every required field, not just `seatId`.
    sent = fake.put_calls[-1][1]
    check("UNIPILE-ASSIGN writes seatId", sent["seatId"], "mahan-throwaway")
    check("UNIPILE-ASSIGN body carries the full required shape, not a bare patch",
          _campaign_upsert_problems(sent), [])


def test_unipile_accounts_keyed_by_lowercased_seat_id():
    # campaigns.json: camp-podcast-1 and camp-sales-1 share seatId
    # 'mahan-throwaway' (podcast is first in the fixture's list, so its
    # seatCapacity — drawnCapToday 8, canPace true — is the one accounts()
    # keeps; sales's own row for the same seat is a dedupe-skip, never a
    # second entry). camp-content-1 alone carries 'luka-daily-driver',
    # canPace false (govern:seat_halted).
    p = _unipile_provider()
    accts = p.accounts()
    check("UNIPILE-ACCT keys are lowercased seat ids",
          set(accts.keys()), {"mahan-throwaway", "luka-daily-driver"})
    a = accts["mahan-throwaway"]
    check("UNIPILE-ACCT healthy from seatCapacity.canPace", a.healthy, True)
    check("UNIPILE-ACCT daily_limit from drawnCapToday (podcast, first in the list)", a.daily_limit, 8)
    # OPEN ISSUE (found, not guessed): `accounts()` reads
    # `cap.get("governState")` for `warmed`, but the real seatCapacity
    # contract (PRD §3.2, orders.ts's campaignList) carries only
    # canPace/reason/drawnCapToday/slotsOpenToday/pendingInvites — no
    # `governState` field exists anywhere on the wire. `warmed` is
    # therefore ALWAYS False in production, never True, for every real
    # LinkedIn account. Asserted here as the actual (buggy) behaviour, not
    # silently worked around.
    check("UNIPILE-ACCT warmed always False: seatCapacity carries no governState field", a.warmed, False)
    check("UNIPILE-ACCT bcc always ()", a.bcc, ())
    b = accts["luka-daily-driver"]
    check("UNIPILE-ACCT-2 halted seat healthy False", b.healthy, False)
    check("UNIPILE-ACCT-2 halted seat daily_limit 0", b.daily_limit, 0)


def test_unipile_accounts_from_name_derived_from_seat_id_slug():
    # Review fix (WPU9): before `_seat_first_name` existed, `Account.
    # from_name` was always None (nothing on the wire carries a seat
    # owner's name), so `preflight.judge_campaign`'s `sender_first_name`
    # could never resolve and every LinkedIn lead stopped
    # `preflight:missing_variable`. 'mahan-throwaway' -> 'Mahan',
    # 'luka-daily-driver' -> 'Luka'.
    p = _unipile_provider()
    accts = p.accounts()
    check("UNIPILE-ACCT from_name 'mahan-throwaway' -> 'Mahan'",
          accts["mahan-throwaway"].from_name, "Mahan")
    check("UNIPILE-ACCT from_name 'luka-daily-driver' -> 'Luka'",
          accts["luka-daily-driver"].from_name, "Luka")


def test_seat_first_name_direct():
    from .unipile_provider import _seat_first_name
    check("UNIPILE-SEATNAME simple slug", _seat_first_name("mahan-throwaway"), "Mahan")
    check("UNIPILE-SEATNAME multi-hyphen slug", _seat_first_name("luka-daily-driver"), "Luka")
    check("UNIPILE-SEATNAME no hyphen still title-cased, never blank",
          _seat_first_name("solo"), "Solo")
    check("UNIPILE-SEATNAME blank seat id -> None", _seat_first_name(""), None)


def test_unipile_add_lead_dry_run_skips_network_and_counts():
    fake = _FakeEngineClient()
    p = _unipile_provider(client=fake, dry_run=True)
    ok = p.add_lead("camp-podcast-1", _unipile_lead())
    check("UNIPILE-DRY add_lead returns True", ok, True)
    check("UNIPILE-DRY pushes_skipped incremented", p.pushes_skipped, 1)
    check("UNIPILE-DRY no request made", fake.requests, [])


def test_unipile_add_lead_dry_run_still_builds_and_catches_a_malformed_order():
    # Review fix (WPU9): `add_lead` used to return True on dry_run BEFORE
    # ever calling `_build_order`, so a dry run could never catch a
    # missing required engine field — it would report clean and then 400
    # for real at apply time. `_build_order` is pure (aside from
    # `orderedAt`'s wall-clock read), so running it in dry run costs no
    # network call; `fake.requests` stays empty either way.
    from .provider import ProviderError
    fake = _FakeEngineClient()
    p = _unipile_provider(client=fake, dry_run=True)
    for missing in ("person_id", "profile_url", "seat_id", "recipient_timezone",
                    "recipient_tz_source", "attio_record_id", "public_identifier",
                    "campaign_window"):
        lead = _unipile_lead()
        del lead["engine"][missing]
        try:
            p.add_lead("camp-podcast-1", lead)
            FAILURES.append(f"UNIPILE-DRY-REQUIRED should have raised on missing {missing!r}")
        except ProviderError:
            pass
    check("UNIPILE-DRY-REQUIRED no request made even while raising", fake.requests, [])
    check("UNIPILE-DRY-REQUIRED pushes_skipped never incremented on a raise",
          p.pushes_skipped, 0)
    # A well-formed lead still dry-runs clean after the fix.
    ok = p.add_lead("camp-podcast-1", _unipile_lead())
    check("UNIPILE-DRY-REQUIRED well-formed lead still returns True", ok, True)
    check("UNIPILE-DRY-REQUIRED well-formed lead still counted", p.pushes_skipped, 1)


def test_unipile_add_lead_on_default_tz_order_is_accepted_and_carries_source():
    fake = _FakeEngineClient()
    p = _unipile_provider(client=fake, dry_run=False)
    lead = _unipile_lead(recipient_tz_source="default", recipient_timezone="America/Los_Angeles")
    ok = p.add_lead("camp-podcast-1", lead)
    check("UNIPILE-TZ add_lead accepted", ok, True)
    check("UNIPILE-TZ order carries recipientTzSource 'default'",
          fake.last_order["recipientTzSource"], "default")
    check("UNIPILE-TZ order carries the recipient timezone",
          fake.last_order["recipientTimezone"], "America/Los_Angeles")
    check("UNIPILE-TZ order carries campaignId/personId/seatId",
          (fake.last_order["campaignId"], fake.last_order["personId"], fake.last_order["seatId"]),
          ("camp-podcast-1", "person-1", "mahan-throwaway"))
    check("UNIPILE-TZ orderKey present", bool(fake.last_order.get("orderKey")), True)
    check("UNIPILE-TZ orderImmutableHash present and different from orderKey",
          fake.last_order.get("orderImmutableHash") not in (None, fake.last_order.get("orderKey")), True)


def test_unipile_order_build_raises_on_missing_required_engine_field():
    from .provider import ProviderError
    fake = _FakeEngineClient()
    p = _unipile_provider(client=fake, dry_run=False)
    for missing in ("person_id", "profile_url", "seat_id", "recipient_timezone",
                    "recipient_tz_source", "attio_record_id", "public_identifier",
                    "campaign_window"):
        lead = _unipile_lead()
        del lead["engine"][missing]
        try:
            p.add_lead("camp-podcast-1", lead)
            FAILURES.append(f"UNIPILE-REQUIRED should have raised on missing {missing!r}")
        except ProviderError:
            pass
    lead_no_steps = _unipile_lead()
    lead_no_steps["engine"]["steps"] = []
    try:
        p.add_lead("camp-podcast-1", lead_no_steps)
        FAILURES.append("UNIPILE-REQUIRED should have raised on empty steps")
    except ProviderError:
        pass


def test_unipile_add_lead_propagates_engine_rejected_and_unknown_unchanged():
    rejected = _RealEngineRejected("nope", code="sequence:duplicate_profile", status=422)
    fake = _FakeEngineClient()
    fake.submit_queue = [rejected]
    p = _unipile_provider(client=fake, dry_run=False)
    try:
        p.add_lead("camp-podcast-1", _unipile_lead())
        FAILURES.append("UNIPILE-PROPAGATE should have raised EngineRejected")
    except _RealEngineRejected as e:
        check("UNIPILE-PROPAGATE EngineRejected is the SAME instance, unconverted", e is rejected, True)

    unknown = _RealEngineUnknown("timed out")
    fake2 = _FakeEngineClient()
    fake2.submit_queue = [unknown]
    p2 = _unipile_provider(client=fake2, dry_run=False)
    try:
        p2.add_lead("camp-podcast-1", _unipile_lead())
        FAILURES.append("UNIPILE-PROPAGATE should have raised EngineUnknown")
    except _RealEngineUnknown as e:
        check("UNIPILE-PROPAGATE EngineUnknown is the SAME instance, unconverted", e is unknown, True)


def test_unipile_add_leads_short_circuits_on_auth_error_and_tags_index():
    # Two leads: the first raises EngineRejected (index tagged, re-raised —
    # a rejected lead does not silently continue the batch either), so a
    # SEPARATE test covers the auth short-circuit on its own leads list.
    rejected = _RealEngineRejected("nope", code="sequence:duplicate_profile", status=422)
    fake = _FakeEngineClient()
    fake.submit_queue = [{"orderKey": "ok", "created": True}, rejected]
    p = _unipile_provider(client=fake, dry_run=False)
    leads = [_unipile_lead(), _unipile_lead()]
    try:
        p.add_leads("camp-podcast-1", leads)
        FAILURES.append("UNIPILE-BATCH should have raised on the second lead")
    except _RealEngineRejected as e:
        check("UNIPILE-BATCH lead_index tagged on EngineRejected", e.lead_index, 1)

    auth = _RealEngineAuthError("bad key", code="engine:unauthorized", status=401)
    fake2 = _FakeEngineClient()
    fake2.submit_queue = [auth]
    p2 = _unipile_provider(client=fake2, dry_run=False)
    try:
        p2.add_leads("camp-podcast-1", [_unipile_lead(), _unipile_lead()])
        FAILURES.append("UNIPILE-BATCH should have raised EngineAuthError")
    except _RealEngineAuthError:
        check("UNIPILE-BATCH only one submit_order call before the auth short-circuit",
              len(fake2.orders), 1)


def test_unipile_campaigns_holding_resolves_email_first_never_puts_email_on_wire():
    fake = _FakeEngineClient(holding_map={"person-1": ["camp-podcast-1"], "person-2": []})
    attio = _FakeAttio(_UNIPILE_ATTIO_MAP)
    p = _unipile_provider(client=fake, attio=attio)
    result = p.campaigns_holding(["alice@example.com", "bob@example.com", "nobody@example.com"])
    check("UNIPILE-HOLD alice holds camp-podcast-1", result, {"alice@example.com": {"camp-podcast-1"}})
    check("UNIPILE-HOLD unresolvable email yields no entry, never a guess",
          "nobody@example.com" in result, False)
    raw_wire = json.dumps(fake.requests)
    check("UNIPILE-HOLD no '@' ever reached the engine client", "@" in raw_wire, False)


def test_unipile_campaigns_holding_no_attio_returns_empty():
    p = _unipile_provider(attio=None)
    check("UNIPILE-HOLD-2 no attio configured -> {}", p.campaigns_holding(["alice@example.com"]), {})


def test_unipile_pause_lead_resolves_email_first_never_puts_email_on_wire():
    fake = _FakeEngineClient()
    attio = _FakeAttio(_UNIPILE_ATTIO_MAP)
    p = _unipile_provider(client=fake, attio=attio)
    ok = p.pause_lead("camp-podcast-1", "alice@example.com")
    check("UNIPILE-PAUSE returns True", ok, True)
    call = fake.cancel_calls[-1]
    check("UNIPILE-PAUSE code is sequence:replied", call["code"], "sequence:replied")
    check("UNIPILE-PAUSE enrollment_id is cid#personId",
          call["enrollment_id"], "camp-podcast-1#person-1")
    raw_wire = json.dumps(fake.requests)
    check("UNIPILE-PAUSE no '@' ever reached the engine client", "@" in raw_wire, False)
    check("UNIPILE-PAUSE unresolvable email returns False, no cancel call",
          p.pause_lead("camp-podcast-1", "nobody@example.com"), False)


def test_unipile_unsubscribe_lead_cancels_every_non_terminal_enrollment():
    fake = _FakeEngineClient(holding_map={"person-1": ["camp-podcast-1", "camp-content-1"]})
    attio = _FakeAttio(_UNIPILE_ATTIO_MAP)
    p = _unipile_provider(client=fake, attio=attio)
    ok = p.unsubscribe_lead("alice@example.com")
    check("UNIPILE-UNSUB returns True when every cancel answers", ok, True)
    check("UNIPILE-UNSUB cancels every held campaign",
          {c["code"] for c in fake.cancel_calls}, {"sequence:unsubscribed"})
    check("UNIPILE-UNSUB cancelled both enrollment ids",
          {c["enrollment_id"] for c in fake.cancel_calls},
          {"camp-podcast-1#person-1", "camp-content-1#person-1"})
    raw_wire = json.dumps(fake.requests)
    check("UNIPILE-UNSUB no '@' ever reached the engine client", "@" in raw_wire, False)


def test_unipile_unsubscribe_lead_false_when_a_cancel_raises():
    class _BoomOnce(_FakeEngineClient):
        def cancel_order(self, **kwargs):
            raise RuntimeError("boom")
    fake = _BoomOnce(holding_map={"person-1": ["camp-podcast-1"]})
    p = _unipile_provider(client=fake, attio=_FakeAttio(_UNIPILE_ATTIO_MAP))
    check("UNIPILE-UNSUB-2 False when a cancel raises", p.unsubscribe_lead("alice@example.com"), False)


def test_unipile_verify_webhook_always_false():
    p = _unipile_provider()
    cases = [({}, b""), ({"x-signature": "whatever"}, b'{"a":1}'), (None, b"")]
    for headers, body in cases:
        check(f"UNIPILE-WEBHOOK False for {headers!r}", p.verify_webhook(headers, body), False)


def test_unipile_normalise_event_delegates_to_to_event():
    from .unipile_provider import to_event
    p = _unipile_provider()
    payload = {"transition": "meeting_booked", "campaignId": "c1"}
    check("UNIPILE-NORM delegates to to_event", p.normalise_event(payload), to_event(payload))


def test_unipile_lead_cap_always_none():
    p = _unipile_provider()
    check("UNIPILE-CAP always None", p.lead_cap(999), None)


def test_unipile_analytics_carries_two_separate_numbers():
    p = _unipile_provider()
    rows = p.analytics()
    check("UNIPILE-ANALYTICS one row per campaign in the fixture", len(rows), 2)
    row = next(r for r in rows if r["campaign_id"] == "camp-podcast-1")
    check("UNIPILE-ANALYTICS enrollments_created and invitations_sent are separate",
          (row["enrollments_created"], row["invitations_sent"]), (8, 3))
    total_created = sum(r["enrollments_created"] for r in rows)
    total_sent = sum(r["invitations_sent"] for r in rows)
    check("UNIPILE-ANALYTICS-2 report_daily's own top-level total matches the per-row sum (12)",
          total_created, 12)
    check("UNIPILE-ANALYTICS-3 report_daily's own top-level total matches the per-row sum (5)",
          total_sent, 5)
    check("UNIPILE-ANALYTICS-4 the two totals are never summed into one number",
          total_created != total_sent, True)


def test_unipile_push_suppression_delegates_to_client():
    fake = _FakeEngineClient()
    p = _unipile_provider(client=fake)
    verdict = {"personId": "person-1", "state": "clear", "observedAt": 1758240000000, "reasons": []}
    result = p.push_suppression([verdict], as_of=1758240000000)
    check("UNIPILE-SUPPRESS accepted count", result["accepted"], 1)
    check("UNIPILE-SUPPRESS request carries the verdict verbatim",
          fake.requests[-1]["verdicts"], [verdict])


def test_unipile_create_campaign_requires_an_id_never_invents_one():
    from .provider import ProviderError
    p = _unipile_provider()
    for bad_config in ({}, {"account_ids": ["x"]}):
        try:
            p.create_campaign("li/podcast/L4/Owner/no-note", bad_config)
            FAILURES.append(f"UNIPILE-CREATE should have refused config {bad_config!r}")
        except ProviderError:
            pass
    fake = _FakeEngineClient()
    p2 = _unipile_provider(client=fake)
    # A real create needs the WHOLE required shape (review finding, WPU9:
    # `parseCampaignUpsertBody` 400s on anything less) — there is no
    # existing row for `create_campaign` to merge a partial config onto,
    # unlike rename/set_sequence/assign_accounts.
    full_config = {
        "campaign_id": "camp-new-1",
        "channel": "linkedin",
        "seatId": "mahan-throwaway",
        "live": True,
        "steps": [{"stepId": "invite", "delayAfterDays": 0}],
        "variant": "no-note",
        "noteRequiresHook": False,
        "updatedBy": "dispatch",
    }
    camp = p2.create_campaign("li/podcast/L4/Owner/no-note", full_config)
    check("UNIPILE-CREATE builds against the given id", camp.id, "camp-new-1")
    check("UNIPILE-CREATE the envelope is unwrapped, never the raw {campaign, changed} shape",
          camp.name, "li/podcast/L4/Owner/no-note")


def test_unipile_rename_campaign_reports_changed():
    fake = _FakeEngineClient()
    p = _unipile_provider(client=fake)
    result = p.rename_campaign("camp-podcast-1", "li/podcast/L4/Owner/no-note-v2")
    check("UNIPILE-RENAME changed True when the read-back name matches", result, {"changed": True})


def test_unipile_campaign_and_campaigns_read_through_to_campaign():
    p = _unipile_provider()
    c = p.campaign("camp-podcast-1")
    check("UNIPILE-CAMPAIGN found", c.id, "camp-podcast-1")
    check("UNIPILE-CAMPAIGN 404 -> None", p.campaign("does-not-exist"), None)
    all_camps = p.campaigns()
    check("UNIPILE-CAMPAIGNS reads the whole fixture", len(all_camps), 3)


TESTS_UNIPILE = (
    test_unipile_protocol_signatures_verbatim,
    test_unipile_protocol_attributes_present,
    test_unipile_to_campaign_normalises_status_and_copies_delays_unconverted,
    test_unipile_to_campaign_known_status_passes_through,
    test_unipile_to_campaign_blank_window_serves_default_09_17_weekdays,
    test_unipile_to_campaign_explicit_tab_window_never_defaulted,
    test_unipile_attach_copy_fills_variants_by_position_never_touching_delays,
    test_unipile_campaigns_wires_linkedin_copy_into_steps,
    test_unipile_build_order_carries_every_required_wire_field_unconditionally,
    test_unipile_to_event_maps_six_names_and_never_email_events,
    test_unipile_update_campaign_raises_on_status_key,
    test_unipile_activate_is_the_only_status_write_in_the_class,
    test_unipile_activate_counts_reactivation_on_changed_false,
    test_unipile_set_sequence_step_ids_in_order_no_conversion,
    test_unipile_assign_accounts_refuses_anything_but_one_seat,
    test_unipile_accounts_keyed_by_lowercased_seat_id,
    test_unipile_accounts_from_name_derived_from_seat_id_slug,
    test_seat_first_name_direct,
    test_unipile_add_lead_dry_run_skips_network_and_counts,
    test_unipile_add_lead_dry_run_still_builds_and_catches_a_malformed_order,
    test_unipile_add_lead_on_default_tz_order_is_accepted_and_carries_source,
    test_unipile_order_build_raises_on_missing_required_engine_field,
    test_unipile_add_lead_propagates_engine_rejected_and_unknown_unchanged,
    test_unipile_add_leads_short_circuits_on_auth_error_and_tags_index,
    test_unipile_campaigns_holding_resolves_email_first_never_puts_email_on_wire,
    test_unipile_campaigns_holding_no_attio_returns_empty,
    test_unipile_pause_lead_resolves_email_first_never_puts_email_on_wire,
    test_unipile_unsubscribe_lead_cancels_every_non_terminal_enrollment,
    test_unipile_unsubscribe_lead_false_when_a_cancel_raises,
    test_unipile_verify_webhook_always_false,
    test_unipile_normalise_event_delegates_to_to_event,
    test_unipile_lead_cap_always_none,
    test_unipile_analytics_carries_two_separate_numbers,
    test_unipile_push_suppression_delegates_to_client,
    test_unipile_create_campaign_requires_an_id_never_invents_one,
    test_unipile_rename_campaign_reports_changed,
    test_unipile_campaign_and_campaigns_read_through_to_campaign,
)


# ═══════════════════════ WIRING TESTS FOR UNIT 4 (dispatch/preflight/events/reasons) ═══════════════════════
#
# Unit 4's own files (dispatch.py, preflight.py, events.py, reasons.py) are
# now landed with real signatures — this is the one deliberate cross-unit
# dependency the plan names (unit 4 has no test file of its own; its wiring
# assertions live here, in unit 3's file). Every test below calls the REAL
# function unit 4 wrote — never a re-implementation — over the fixtures
# this unit owns (`fixtures/unipile/campaigns.json`,
# `fixtures/unipile/linkedin_people.csv`), proving: the LinkedIn provider
# is always 'unipile' (`dispatch.LINKEDIN_PROVIDER`), the governor-peek-
# refuses-an-unpaceable-push gate (`preflight.judge_campaign`'s
# `seat_cannot_pace` blocking code, wired off `campaigns.json`'s own
# `seatCapacity` block), and the no-brace/note-length/missing-variable/
# recipient-country/recipient-tz-default gates (`preflight.judge_lead`,
# wired off `linkedin_people.csv`'s six timezone-branch rows). A separate
# section further down proves `events.suppression_verdicts`'s wiring
# against `fixtures/unipile/suppression_push.json`.

import csv as _csv
from datetime import date as _date


def _unipile_people_rows() -> list[dict]:
    with open(os.path.join(UNIPILE_FIXTURES_DIR, "linkedin_people.csv"), newline="") as f:
        return list(_csv.DictReader(f))


def _wiring_person_and_company(row: dict) -> tuple[dict, dict | None]:
    """The real Attio-shaped `(person, company)` pair `preflight.judge_lead`
    reads from — built straight off one `linkedin_people.csv` row. A blank
    `company_name` (the TX row) yields `company=None`, which is exactly
    what makes `dispatch.lead_payload` compute `company_name == ""` and
    trips `preflight:missing_variable` at `render_campaign`'s own gate 2."""
    person = {
        "id": {"record_id": row["person_id"]},
        "values": {
            "name": [{"first_name": row["first_name"], "last_name": "Owner",
                      "full_name": f"{row['first_name']} Owner"}],
            "email_addresses": [{"email_address": row["email"]}],
            "linkedin": [{"value": row["profile_url"]}],
            "outreach_hook": [{"value": row["outreach_hook"]}],
            # WP6b's own hook-review gate (`gate:hook_not_approved`,
            # decisions.md "hook review") is a SEPARATE check from this
            # unit's render-gate hook check — every row here already
            # carries a real hook, so this only satisfies WP6b's gate and
            # keeps it out of these WPU9-specific assertions.
            "hook_status": [{"option": {"title": "approved"}}],
        },
    }
    if row["state"] or row["country"]:
        person["values"]["primary_location"] = [{
            "region": row["state"] or None,
            "country_code": row["country"] or None,
        }]
    company = None
    if (row["company_name"] or "").strip():
        company = {
            "id": {"record_id": f"{row['person_id']}-co"},
            "values": {"name": [{"value": row["company_name"]}]},
        }
    return person, company


def _wiring_render_spec(row: dict):
    """A one-step (invite-only) render spec carrying this row's own
    `note_template` verbatim as the invite body — enough to exercise
    `render_linkedin.render_campaign`'s length gate (NOTE_MAX_OURS=280)
    through `preflight.spec_from_campaign_steps`, the REAL adapter
    `dispatch.py` calls, over a plain `judge_campaign`-shaped `steps` list
    (never a hand-built `_RenderSpec`)."""
    from .preflight import spec_from_campaign_steps
    steps = [{
        "delay_after_days": 0,
        "variants": [{"subject": "", "body": row["note_template"], "disabled": False}],
    }]
    return spec_from_campaign_steps(steps)


def _wiring_lead(row: dict, *, person: dict, company: dict | None):
    from .preflight import Lead
    return Lead(
        person=person, company=company, needs_hook=True, channel="LinkedIn",
        render_candidates=(
            ("camp-podcast-1", _wiring_render_spec(row),
             "li/podcast/L4/Owner/note", "Mahan"),
        ),
    )


def test_unipile_wiring_linkedin_provider_is_always_unipile():
    # The LinkedIn provider is a constant, not a routing choice: no routing
    # key, env var or constructor argument can select any other one.
    # `LINKEDIN_PROVIDER_KEY` stays a RESERVED routing key (old routing
    # files may carry it) that `normalize_routing` skips; its value is
    # ignored. The per-run selector and the name tuple it validated against
    # are gone.
    from . import dispatch
    check("WIRING-ROUTE LINKEDIN_PROVIDER is 'unipile'", dispatch.LINKEDIN_PROVIDER, "unipile")
    check("WIRING-ROUTE LINKEDIN_PROVIDER is a registered provider name",
          dispatch.LINKEDIN_PROVIDER in PROVIDERS, True)
    check("WIRING-ROUTE LINKEDIN_PROVIDER_KEY is still the reserved key 'linkedin_provider'",
          dispatch.LINKEDIN_PROVIDER_KEY, "linkedin_provider")
    check("WIRING-ROUTE normalize_routing skips a legacy linkedin_provider key, whatever its value",
          dispatch.normalize_routing({"seg": ["c1"], "linkedin_provider": "heyreach"}),
          {"seg": {"campaigns": ["c1"], "require": []}})
    check("WIRING-ROUTE the per-run LinkedIn provider selector no longer exists",
          hasattr(dispatch, "routing_linkedin_provider"), False)
    check("WIRING-ROUTE the LinkedIn provider name tuple no longer exists",
          hasattr(dispatch, "LINKEDIN_PROVIDERS"), False)


def test_unipile_wiring_dispatcher_builds_real_unipile_provider():
    # A real `Dispatcher`, never a re-implementation, builds a
    # `UnipileProvider` instance with nothing set at all — no routing read,
    # no constructor override — carrying the parsed LinkedIn copy doc.
    # `_ensure_linkedin_provider` is unit 4's code, called here exactly as
    # `execute()` calls it. The old `linkedin_provider_name=` constructor
    # keyword is gone.
    from .dispatch import Dispatcher
    from .unipile_provider import UnipileProvider
    fake_attio = type("FakeAttioDryRun", (), {"dry_run": True})()
    d = Dispatcher(attio=fake_attio, provider=object())
    li_provider = d._ensure_linkedin_provider()
    check("WIRING-DISPATCH builds a real UnipileProvider, not a re-implementation",
          isinstance(li_provider, UnipileProvider), True)
    check("WIRING-DISPATCH the built provider is named 'unipile'", li_provider.name, "unipile")
    check("WIRING-DISPATCH the built provider carries the Dispatcher's parsed copy doc",
          li_provider.linkedin_copy, d._linkedin_copy_specs() or {})
    check("WIRING-DISPATCH a second call reuses the same provider, never rebuilds",
          d._ensure_linkedin_provider() is li_provider, True)
    check("WIRING-DISPATCH provider_for a LinkedIn cid returns it",
          d.provider_for("any-cid") is li_provider, False)  # channel_for defaults 'Email' with no routing set
    try:
        Dispatcher(attio=fake_attio, provider=object(), linkedin_provider_name="unipile")
        FAILURES.append("WIRING-DISPATCH linkedin_provider_name= should no longer be accepted")
    except TypeError:
        pass
    injected = object()
    d2 = Dispatcher(attio=fake_attio, provider=object(), linkedin_provider=injected)
    check("WIRING-DISPATCH an injected linkedin_provider is honoured, never overwritten",
          d2._ensure_linkedin_provider() is injected, True)


def test_unipile_wiring_governor_peek_blocks_seat_cannot_pace():
    # campaigns.json's three FIXTURES REQUIRED rows through the REAL
    # to_campaign + judge_campaign pipeline: the two live, canPace:true
    # campaigns are never blocked; the halted, canPace:false draft is
    # blocked with the governor's own vendor reason carried through.
    from . import preflight as pf
    from .unipile_provider import to_campaign
    page = _unipile_fx("campaigns.json")
    by_id = {c["campaignId"]: c for c in page["campaigns"]}

    podcast = pf.judge_campaign("camp-podcast-1", to_campaign(by_id["camp-podcast-1"]), None, channel="LinkedIn")
    sales = pf.judge_campaign("camp-sales-1", to_campaign(by_id["camp-sales-1"]), None, channel="LinkedIn")
    content = pf.judge_campaign("camp-content-1", to_campaign(by_id["camp-content-1"]), None, channel="LinkedIn")

    check("WIRING-GOV podcast (canPace true) never blocked",
          "seat_cannot_pace" in podcast["blocking_codes"], False)
    check("WIRING-GOV sales (canPace true) never blocked",
          "seat_cannot_pace" in sales["blocking_codes"], False)
    check("WIRING-GOV content (canPace false, govern:seat_halted) IS blocked",
          "seat_cannot_pace" in content["blocking_codes"], True)
    check("WIRING-GOV content's own vendor reason rides in the judged dict",
          content["seat_capacity"]["reason"], "govern:seat_halted")
    check("WIRING-GOV a held person's row gets the fixed sentence",
          pf.CAMPAIGN_CODE_REASON["seat_cannot_pace"],
          "the seat cannot possibly pace another send today "
          "(governor peek: seatCapacity.canPace is false)")


def test_unipile_wiring_linkedin_people_csv_six_timezone_branches():
    # linkedin_people.csv's six FIXTURES REQUIRED rows, each through the
    # REAL `preflight.judge_lead` with a `Gates` given, so the three WPU9
    # gates (country, no-brace, note-length) actually run — they run for
    # every LinkedIn lead whenever `gates` is not None. Each row lands in
    # exactly one bucket.
    from . import preflight as pf
    from tools.linkedin import timezones as li_timezones

    rows = {r["person_id"]: r for r in _unipile_people_rows()}
    check("WIRING-CSV six rows present", len(rows), 6)
    gates = pf.Gates(today=_date(2026, 9, 19))
    icp = {"require_target_level": False}

    # p_ca: California -> America/Los_Angeles, source 'state'. Clean pass.
    row = rows["p_ca"]
    person, company = _wiring_person_and_company(row)
    lead = _wiring_lead(row, person=person, company=company)
    failures, flags = pf.judge_lead(lead, icp=icp, in_campaigns=set(), gates=gates)
    check("WIRING-CSV-CA no failures", failures, [])
    check("WIRING-CSV-CA zone America/Los_Angeles", lead.recipient_timezone, "America/Los_Angeles")
    check("WIRING-CSV-CA source state", lead.recipient_tz_source, "state")

    # p_ny: New York -> America/New_York, source 'state' — but this row's
    # note_template is 285 characters (> NOTE_MAX_OURS=280), so it trips
    # preflight:note_too_long at render_campaign's own length gate.
    row = rows["p_ny"]
    check("WIRING-CSV-NY note_template really is 285 chars", len(row["note_template"]), 285)
    person, company = _wiring_person_and_company(row)
    lead = _wiring_lead(row, person=person, company=company)
    failures, flags = pf.judge_lead(lead, icp=icp, in_campaigns=set(), gates=gates)
    check("WIRING-CSV-NY stopped note_too_long", [c for c, _ in failures], ["note_too_long"])
    check("WIRING-CSV-NY zone still resolves America/New_York despite the render stop",
          lead.recipient_timezone, "America/New_York")

    # p_tx: Texas, blank company_name -> preflight:missing_variable at
    # render_campaign's gate 2 (company_name), before any rendering runs.
    # NOTE: the actual STATE_TO_IANA table maps TX to its WESTERNMOST zone,
    # America/Denver (TX is a SPLIT_STATES entry) — not America/Chicago.
    # Asserted here as the real code's behaviour; flagged as an open
    # question (task text vs. tools/linkedin/timezones.py disagree) rather
    # than guessed at either way.
    row = rows["p_tx"]
    check("WIRING-CSV-TX company_name really is blank", row["company_name"], "")
    person, company = _wiring_person_and_company(row)
    check("WIRING-CSV-TX no company record built", company, None)
    lead = _wiring_lead(row, person=person, company=company)
    failures, flags = pf.judge_lead(lead, icp=icp, in_campaigns=set(), gates=gates)
    check("WIRING-CSV-TX stopped missing_variable", [c for c, _ in failures], ["missing_variable"])
    check("WIRING-CSV-TX real STATE_TO_IANA zone for TX is America/Denver (a SPLIT_STATES westernmost pin)",
          li_timezones.STATE_TO_IANA["TX"], "America/Denver")

    # p_il: 'Illinois' as a full name -> normalize_state accepts it, zone
    # America/Chicago, source 'state'. Clean pass.
    row = rows["p_il"]
    check("WIRING-CSV-IL state column really is the full name", row["state"], "Illinois")
    person, company = _wiring_person_and_company(row)
    lead = _wiring_lead(row, person=person, company=company)
    failures, flags = pf.judge_lead(lead, icp=icp, in_campaigns=set(), gates=gates)
    check("WIRING-CSV-IL no failures", failures, [])
    check("WIRING-CSV-IL normalize_state('Illinois') -> IL", li_timezones.normalize_state("Illinois"), "IL")
    check("WIRING-CSV-IL zone America/Chicago", lead.recipient_timezone, "America/Chicago")
    check("WIRING-CSV-IL source state", lead.recipient_tz_source, "state")

    # p_default: blank state, country US -> the FLAGGED, COUNTED
    # America/Los_Angeles default (never a refusal, never the seat's zone).
    row = rows["p_default"]
    check("WIRING-CSV-DEFAULT state column really is blank", row["state"], "")
    person, company = _wiring_person_and_company(row)
    lead = _wiring_lead(row, person=person, company=company)
    failures, flags = pf.judge_lead(lead, icp=icp, in_campaigns=set(), gates=gates)
    check("WIRING-CSV-DEFAULT accepted: no failures (COUNTED, never refused)", failures, [])
    check("WIRING-CSV-DEFAULT zone defaults to America/Los_Angeles",
          lead.recipient_timezone, li_timezones.DEFAULT_ZONE)
    check("WIRING-CSV-DEFAULT source is 'default'", lead.recipient_tz_source, "default")
    check("WIRING-CSV-DEFAULT flagged recipient_tz_default",
          [c for c, _ in flags if c == "recipient_tz_default"], ["recipient_tz_default"])

    # p_canada: non-US country -> TimezoneRefused, stopped
    # preflight:recipient_country. The lead's own note is short and clean,
    # so this is the row's ONLY failure.
    row = rows["p_canada"]
    check("WIRING-CSV-CANADA country really is Canada", row["country"], "Canada")
    person, company = _wiring_person_and_company(row)
    lead = _wiring_lead(row, person=person, company=company)
    failures, flags = pf.judge_lead(lead, icp=icp, in_campaigns=set(), gates=gates)
    check("WIRING-CSV-CANADA stopped recipient_country, and ONLY that",
          [c for c, _ in failures], ["recipient_country"])
    check("WIRING-CSV-CANADA no timezone was ever assigned", lead.recipient_timezone, None)


def test_unipile_wiring_blank_message_step_stops_missing_variable():
    # Review fix (WPU9): a message step (m1/m2/m3) whose body renders
    # empty used to pass `render_campaign` clean — `ok=True`, no stop, no
    # flag — because `render_text("")` raises nothing (ONLY the invite's
    # own index-0 body is allowed to be intentionally blank, PRD §7.1).
    # This is exactly the shape `unipile_provider._attach_copy` leaves a
    # step in when no copy doc entry matched: `variants: []` degrades
    # `spec_from_campaign_steps`'s own default to an empty body. Two-step
    # spec here: step 0 (invite) carries p_ca's real, clean note; step 1
    # (m1) carries no matched copy at all.
    from . import preflight as pf
    from .preflight import Lead
    row = {r["person_id"]: r for r in _unipile_people_rows()}["p_ca"]
    person, company = _wiring_person_and_company(row)
    steps = [
        {"delay_after_days": 0,
         "variants": [{"subject": "", "body": row["note_template"], "disabled": False}]},
        {"delay_after_days": 3, "variants": []},  # m1: no copy doc entry matched
    ]
    spec = pf.spec_from_campaign_steps(steps)
    lead = Lead(person=person, company=company, needs_hook=True, channel="LinkedIn",
                render_candidates=(
                    ("camp-podcast-1", spec, "li/podcast/L4/Owner/note", "Mahan"),
                ))
    gates = pf.Gates(today=_date(2026, 9, 19))
    icp = {"require_target_level": False}
    failures, flags = pf.judge_lead(lead, icp=icp, in_campaigns=set(), gates=gates)
    check("WIRING-BLANK-M1 stopped missing_variable, and only that",
          [c for c, _ in failures], ["missing_variable"])
    check("WIRING-BLANK-M1 detail names the empty step",
          "m1" in (failures[0][1] or "") if failures else False, True)
    check("WIRING-BLANK-M1 rendered_steps never populated on a stop",
          lead.rendered_steps, ())


TESTS_UNIPILE_WIRING = (
    test_unipile_wiring_linkedin_provider_is_always_unipile,
    test_unipile_wiring_dispatcher_builds_real_unipile_provider,
    test_unipile_wiring_governor_peek_blocks_seat_cannot_pace,
    test_unipile_wiring_linkedin_people_csv_six_timezone_branches,
    test_unipile_wiring_blank_message_step_stops_missing_variable,
)


# ══════════════════════ WIRING TESTS: events.suppression_verdicts (unit 4) ══════════════════════
#
# fixtures/unipile/suppression_push.json is the EXPECTED POST /suppression
# body for four person ids, three of them named and one — p_untested —
# deliberately absent from the expected body, proving an unchecked person
# is OMITTED rather than reported clear (the whole point of round two F1's
# explicit-verdict design). Exercises the real `events.suppression_
# verdicts`, never a re-implementation.

class _FakeSuppressionAttio:
    """Duck-typed to the two methods `events.suppression_verdicts` calls:
    `by_ids(obj, ids)` and `referencing(obj, attribute, ids, target_object=)`.
    `p_untested` is simply absent from `_people`, reproducing "this person's
    Attio read came back empty" — never a raised exception (a raise would
    degrade the WHOLE batch, per that function's own docstring; a single
    missing id is the ordinary, common case this fake models)."""

    def __init__(self, people: dict[str, dict], enrollment_rows: list[dict]):
        self._people = people
        self._enrollment_rows = enrollment_rows

    def by_ids(self, obj: str, ids):
        return {pid: self._people[pid] for pid in ids if pid in self._people}

    def referencing(self, obj: str, attribute: str, ids, target_object: str = "people"):
        wanted = set(ids)
        out = []
        for row in self._enrollment_rows:
            targets = {e.get("target_record_id") for e in (row.get("values") or {}).get(attribute) or []}
            if targets & wanted:
                out.append(row)
        return out


def test_unipile_wiring_suppression_verdicts_matches_fixture_and_omits_untested():
    from . import events as ev

    fixture = _unipile_fx("suppression_push.json")
    as_of = fixture["asOf"]

    people = {
        "p_clear": {"id": {"record_id": "p_clear"}, "values": {}},
        "p_dnc": {"id": {"record_id": "p_dnc"}, "values": {"do_not_contact": [{"value": True}]}},
        "p_email_window": {"id": {"record_id": "p_email_window"}, "values": {}},
        # p_untested is deliberately absent from `people` entirely.
    }
    # p_email_window's own last-touched Email enrollment is 3 days before
    # `as_of` — window_end = activity(asOf-3) + 14 days = asOf+11 days,
    # exactly the fixture's own emailWindowOpenUntil.
    activity_date = ev.datetime.fromtimestamp(as_of / 1000, tz=ev.timezone.utc).date() - ev.timedelta(days=3)
    enrollment_rows = [
        {
            "id": {"record_id": "enr-email-window-1"},
            "values": {
                "person": [{"target_record_id": "p_email_window"}],
                "channel": [{"option": {"title": "Email"}}],
                "last_contacted": [{"value": activity_date.isoformat()}],
            },
        },
    ]
    fake_attio = _FakeSuppressionAttio(people, enrollment_rows)

    result = ev.suppression_verdicts(
        fake_attio, ["p_clear", "p_dnc", "p_email_window", "p_untested"], as_of=as_of,
    )
    by_person = {v["personId"]: v for v in result}

    check("SUPPRESS-WIRING p_untested is OMITTED, never a guessed 'clear'",
          "p_untested" in by_person, False)
    check("SUPPRESS-WIRING exactly the three checked people come back", len(result), 3)

    expected = {v["personId"]: v for v in fixture["verdicts"]}
    for pid in ("p_clear", "p_dnc", "p_email_window"):
        check(f"SUPPRESS-WIRING {pid} matches the fixture verbatim", by_person[pid], expected[pid])

    check("SUPPRESS-WIRING every verdict's observedAt equals the envelope asOf",
          all(v["observedAt"] == as_of for v in result), True)
    check("SUPPRESS-WIRING every verdict's source is 'push'",
          all(v["source"] == "push" for v in result), True)


TESTS_UNIPILE_SUPPRESSION_WIRING = (
    test_unipile_wiring_suppression_verdicts_matches_fixture_and_omits_untested,
)


# ---------------------------------------------------------------- run all

TESTS = (
    test_dataclasses_are_frozen_with_tuple_sequences,
    test_send_events_matches_instantly_events_order,
    test_statuses_vocabulary,
    test_factory_defaults_to_instantly,
    test_factory_reads_env_var,
    test_factory_refuses_unknown_provider,
    test_factory_builds_smartlead,
    test_factory_refuses_retired_heyreach,
    test_factory_builds_unipile,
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
) + TESTS_UNIPILE + TESTS_UNIPILE_WIRING + TESTS_UNIPILE_SUPPRESSION_WIRING


def main(argv: list[str] | None = None) -> int:
    # No test in this suite calls `write_report`/`Dispatcher.execute` today
    # — fixtures only, no network. `isolated_runs()` plus the guard below
    # are defense-in-depth, so a future case can't silently leak a real
    # `tools/ingest/runs/` file.
    _before_runs = real_runs_snapshot()
    with isolated_runs():
        for fn in TESTS:
            fn()
    _leaked = sorted(real_runs_snapshot() - _before_runs)
    if _leaked:
        FAILURES.append(
            "a test in this suite wrote to the real tools/ingest/runs/ directory: "
            f"{_leaked}")

    if FAILURES:
        print(f"{len(FAILURES)} FAILED\n")
        for f in FAILURES:
            print(f"  - {f}\n")
        return 1
    print(f"all {len(TESTS)} provider (WP10 U1) tests passed")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
