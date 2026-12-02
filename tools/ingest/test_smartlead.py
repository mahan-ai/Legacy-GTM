"""
Tests for WP11's `smartlead.py` — the whole `SendingProvider` surface against
Smartlead. Fixtures only, from `tools/ingest/fixtures/smartlead/`. No test in
this module may reach a live vendor: every provider here is either built
keyless (`api_key=""`, which never falls back to `SMARTLEAD_API_KEY`) or
built with `_request` replaced by a fixture-backed stub before it is ever
called with a real-looking key.

Harness shape copied from `test_provider.py`: a module-level `check(label,
got, want)` collecting into a `FAILURES` list, a `TESTS` tuple, and `main()`
that runs every test and returns 1 if anything failed.

    python3 -m tools.ingest.test_smartlead
"""
from __future__ import annotations

import contextlib
import glob
import hashlib
import hmac
import inspect
import json
import os
import re
import sys
import urllib.error
import urllib.request

from . import provider
from .provider import Account, Campaign, Event, SendingProvider, Step, Variant
from . import smartlead
from .smartlead import (
    SMARTLEAD_BASE,
    SMARTLEAD_LEAD_CAP,
    LEAD_BATCH_MAX,
    CUSTOM_FIELD_CAP,
    HTML_CUSTOM_FIELDS,
    SMARTLEAD_STATUS,
    SMARTLEAD_IGNORED,
    SMARTLEAD_WEEKDAYS_MON_FRI,
    html_field,
    SmartleadError,
    SmartleadRenameUnsupported,
    SmartleadProvider,
    status_word,
    to_smartlead_delays,
    from_smartlead_delays,
    assemble_campaign,
    to_account,
    lead_body,
    route_patch,
    analytics_row,
    load_categories,
    to_event,
    _build_sequences_payload,
    sequence_ids,
)

FAILURES: list[str] = []


def check(label: str, got, want) -> None:
    if got != want:
        FAILURES.append(f"{label}\n     got  {got!r}\n     want {want!r}")


# ---------------------------------------------------------------- env isolation

@contextlib.contextmanager
def _clean_smartlead_env():
    """Clear SMARTLEAD_API_KEY / SMARTLEAD_WEBHOOK_SECRET / SMARTLEAD_LEAD_CAP
    from the environment for the duration, restoring whatever was there (or
    its absence) afterward. Modelled on `test_provider._no_instantly_key` —
    a WP10 test once reached a live POST because the shell had sourced
    `.env`, and every no-key / env-dependent test in this module is isolated
    the same way so that can never happen here."""
    keys = ("SMARTLEAD_API_KEY", "SMARTLEAD_WEBHOOK_SECRET", "SMARTLEAD_LEAD_CAP")
    had = {k: k in os.environ for k in keys}
    saved = {k: os.environ.get(k) for k in keys}
    for k in keys:
        os.environ.pop(k, None)
    try:
        yield
    finally:
        for k in keys:
            if had[k]:
                os.environ[k] = saved[k]
            else:
                os.environ.pop(k, None)


# ---------------------------------------------------------------- fixtures

FIXTURES_DIR = os.path.join(os.path.dirname(__file__), "fixtures", "smartlead")


def fx(name: str):
    with open(os.path.join(FIXTURES_DIR, name)) as f:
        return json.load(f)


def _router(mapping: dict[tuple[str, str], object]):
    """A `_request(method, path, body=None, params=None)` stub that matches
    on `(method, path)` prefix and returns the mapped fixture (a filename,
    loaded via `fx()`) or literal value. Every call is recorded onto the
    returned callable's own `.calls` list so a test can assert against it."""
    calls: list[tuple[str, str, object, object]] = []

    def _request(method, path, body=None, params=None):
        calls.append((method, path, body, params))
        for (want_method, want_prefix), value in mapping.items():
            if method == want_method and path.startswith(want_prefix):
                return fx(value) if isinstance(value, str) else value
        raise AssertionError(f"_router: no route mapped for {method} {path}")

    _request.calls = calls
    return _request


def _raw_has(raw: dict, value) -> bool:
    """True if some value in `raw` IS (or equals) `value` — used where the
    contract promises a fact lands somewhere in `.raw` without naming the
    exact key, so the test does not re-derive an internal key name that
    belongs to the sibling module."""
    return any(v is value or v == value for v in raw.values())


# ------------------------------------------------------------------ no-network guards

def test_no_network_guard():
    with _clean_smartlead_env():
        p = SmartleadProvider(api_key="", dry_run=True)

        def boom(*a, **k):
            raise AssertionError("keyless SmartleadProvider must never call _request")
        p._request = boom

        check("keyless accounts()", p.accounts(), {})
        check("keyless campaigns()", p.campaigns(), [])
        check("keyless lead_cap(10)", p.lead_cap(10), None)
        check("keyless campaigns_holding([...])", p.campaigns_holding(["a@x.com"]), {})
        check("keyless lead_status_counts(cid)", p.lead_status_counts("c-1"), {})


def test_module_never_logs_a_built_url():
    src = inspect.getsource(smartlead)
    src_lines = src.splitlines()

    # Any f-string that interpolates a variable literally named `url` must
    # be wrapped through redact() on the same line.
    for m in re.finditer(r'f(?:"[^"\n]*\{url\}[^"\n]*"|\'[^\'\n]*\{url\}[^\'\n]*\')', src):
        line = m.group(0)
        check(f"f-string interpolating {{url}} is wrapped in redact(): {line!r}",
              "redact(" in line, True)

    # At minimum, every `raise SmartleadError(` call whose message names a
    # url also calls redact() — checked over a short window, not just the
    # opening line, since the f-string with the url in it is often the
    # continuation line of a multi-line call.
    for i, line in enumerate(src_lines):
        if "raise SmartleadError(" not in line:
            continue
        window = " ".join(src_lines[i:i + 5])
        if re.search(r"\burl\b", window, re.IGNORECASE):
            check(f"raise SmartleadError(...) naming a url also calls redact(): {line.strip()!r}",
                  "redact(" in window, True)


def test_smoke_has_no_apply_flag():
    # The module doc legitimately SAYS "there is no --apply flag" in a
    # comment; what must never exist is an actual flag registration
    # (`add_argument("--apply", ...)` or equivalent) — so every line
    # mentioning the string has to be a comment/docstring line, never code.
    src = inspect.getsource(smartlead)
    for line in src.splitlines():
        if "--apply" in line:
            stripped = line.strip()
            check(f"'--apply' mention is a comment/docstring, not a flag definition: {stripped!r}",
                  stripped.startswith("#") or '"""' in stripped or "'''" in stripped,
                  True)


# ------------------------------------------------------------------ 1. delay inversion

def test_delay_inversion_is_exact():
    cases = [
        ([3, 5, 0], [0, 3, 5]),
        ([3, 3, 3, 0], [0, 3, 3, 3]),
        ([0], [0]),
    ]
    for after, before in cases:
        got_before = to_smartlead_delays(after)
        check(f"to_smartlead_delays({after})", got_before, before)
        check(f"round trip from_smartlead_delays(to_smartlead_delays({after})) == {after}",
              from_smartlead_delays(got_before), after)
    check("to_smartlead_delays([]) == []", to_smartlead_delays([]), [])
    check("from_smartlead_delays([]) == []", from_smartlead_delays([]), [])

    c = assemble_campaign(fx("campaign.json"), fx("campaign_sequences.json"),
                           fx("campaign_email_accounts.json"))
    check("assemble_campaign real read-path delay round trip",
          tuple(s.delay_after_days for s in c.steps), (3, 5, 0))

    c1 = assemble_campaign(fx("campaign.json"), fx("campaign_sequences_one_step.json"),
                            fx("campaign_email_accounts.json"))
    check("assemble_campaign one-step read-path delay", tuple(s.delay_after_days for s in c1.steps), (0,))


# ------------------------------------------------------------------ 2. campaign assembly

def test_campaign_assembly():
    camp = fx("campaign.json")
    seqs = fx("campaign_sequences.json")
    accts = fx("campaign_email_accounts.json")
    c = assemble_campaign(camp, seqs, accts)

    check("Campaign.id coerced to str", c.id, str(camp["id"]))
    check("Campaign.name", c.name, camp["name"])
    check("Campaign.status is a valid normalised word", c.status in provider.STATUSES, True)
    check("Campaign.status DRAFTED -> draft", c.status, "draft")

    check("Campaign.steps count", len(c.steps), 3)
    check("steps sorted by seq_number despite the out-of-order fixture list",
          [s.delay_after_days for s in c.steps], [3, 5, 0])

    for i, step in enumerate(c.steps):
        check(f"step[{i}] has two variants", len(step.variants), 2)
        for v in step.variants:
            check(f"step[{i}] variant.disabled is always False (no Smartlead representation)",
                  v.disabled, False)
            check(f"step[{i}] variant.subject is non-empty", bool(v.subject), True)
            check(f"step[{i}] variant.body is non-empty", bool(v.body), True)

    expected_senders = {a["from_email"].lower() for a in accts}
    check("Campaign.senders lowercased from from_email", set(c.senders), expected_senders)

    check("Campaign.text_only True (send_as_plain_text)", c.text_only, True)
    check("Campaign.link_tracking False (DONT_LINK_CLICK)", c.link_tracking, False)
    check("Campaign.open_tracking False (DONT_EMAIL_OPEN)", c.open_tracking, False)

    check("Schedule.timezone", c.schedule.timezone, "America/Detroit")
    check("Schedule.start", c.schedule.start, "09:00")
    check("Schedule.end", c.schedule.end, "18:00")
    check("Schedule.days non-empty", len(c.schedule.days) > 0, True)

    check("raw carries the sequences", _raw_has(c.raw, seqs), True)
    check("raw carries the assigned accounts", _raw_has(c.raw, accts), True)


# ------------------------------------------------------------------ 2b. multi-variant sequence payload
#
# Proven live 2026-09-15 against a real campaign
# (`tools/ingest/runs/2026-09-15-smartlead-variant-probe.json`): a
# multi-variant step carries `variant_distribution_type: "MANUAL_EQUAL"`
# and `seq_variants` (labels A, B, C... by position); a single-variant step
# keeps the old top-level `subject`/`email_body` shape with no
# `seq_variants` key at all. `_build_sequences_payload` used to raise
# `ValueError` on any step with more than one variant — that guard is gone.

def test_build_sequences_payload_multi_variant_shape():
    steps = [
        Step(delay_after_days=3, variants=(
            Variant(subject="probe A", body="plain text body A {{first_name}}"),
            Variant(subject="probe B", body="plain text body B {{first_name}}"),
        )),
        Step(delay_after_days=5, variants=(
            Variant(subject="", body="follow-up A"),
            Variant(subject="", body="follow-up B"),
            Variant(subject="", body="follow-up C"),
        )),
        Step(delay_after_days=0, variants=(
            Variant(subject="", body="single-variant last step"),
        )),
    ]
    before = to_smartlead_delays([s.delay_after_days for s in steps])
    check("to_smartlead_delays([3,5,0]) == [0,3,5]", before, [0, 3, 5])

    payload = _build_sequences_payload(steps, before)
    check("payload has one entry per step", len(payload), 3)

    want = [
        {
            "seq_number": 1,
            "seq_delay_details": {"delay_in_days": 0},
            "variant_distribution_type": "MANUAL_EQUAL",
            "seq_variants": [
                {"subject": "probe A", "email_body": "plain text body A {{first_name}}",
                 "variant_label": "A"},
                {"subject": "probe B", "email_body": "plain text body B {{first_name}}",
                 "variant_label": "B"},
            ],
        },
        {
            "seq_number": 2,
            "seq_delay_details": {"delay_in_days": 3},
            "variant_distribution_type": "MANUAL_EQUAL",
            "seq_variants": [
                {"subject": "", "email_body": "follow-up A", "variant_label": "A"},
                {"subject": "", "email_body": "follow-up B", "variant_label": "B"},
                {"subject": "", "email_body": "follow-up C", "variant_label": "C"},
            ],
        },
        {
            "seq_number": 3,
            "seq_delay_details": {"delay_in_days": 5},
            "subject": "",
            "email_body": "single-variant last step",
        },
    ]
    check("exact payload for a 2/3/1-variant spec, delays converted", payload, want)

    check("multi-variant steps carry no top-level subject/email_body key",
          ("subject" in payload[0], "email_body" in payload[0]), (False, False))
    check("single-variant step carries no seq_variants/variant_distribution_type key",
          ("seq_variants" in payload[2], "variant_distribution_type" in payload[2]), (False, False))


def test_build_sequences_payload_single_variant_keeps_old_shape():
    steps = [
        Step(delay_after_days=0, variants=(Variant(subject="hi {{first_name}}", body="body one"),)),
    ]
    before = to_smartlead_delays([s.delay_after_days for s in steps])
    payload = _build_sequences_payload(steps, before)
    check("single-variant payload, exact shape", payload, [
        {
            "seq_number": 1,
            "seq_delay_details": {"delay_in_days": 0},
            "subject": "hi {{first_name}}",
            "email_body": "body one",
        },
    ])


def test_build_sequences_payload_in_place_ids():
    # 2026-10-09 (the opt-out line on live campaigns): an edit to a running
    # campaign carries every step id AND every variant id, so leads keep
    # their step and A/B stats keep their variant. Proven live on dev
    # 4102459: both ids survive a text change.
    live = [
        {"id": 12, "seq_number": 2, "sequence_variants": None},
        {"id": 11, "seq_number": 1, "sequence_variants": [{"id": 701}, {"id": 702}]},
    ]
    ids = sequence_ids(live)
    check("sequence_ids: seq_number order, variant ids per step, () for single",
          ids, [(11, (701, 702)), (12, ())])
    steps = [
        Step(delay_after_days=3, variants=(Variant(subject="s", body="A\n\nNot a fit?"),
                                           Variant(subject="s", body="B\n\nNot a fit?"))),
        Step(delay_after_days=0, variants=(Variant(subject="", body="bump\n\nNot a fit?"),)),
    ]
    before = to_smartlead_delays([s.delay_after_days for s in steps])
    payload = _build_sequences_payload(steps, before, ids=ids)
    check("in-place payload: step ids", [p.get("id") for p in payload], [11, 12])
    check("in-place payload: variant ids ride on seq_variants",
          [v.get("id") for v in payload[0]["seq_variants"]], [701, 702])
    check("in-place payload: single-variant step keeps the top-level shape plus its id",
          payload[1], {"seq_number": 2, "seq_delay_details": {"delay_in_days": 3}, "id": 12,
                       "subject": "", "email_body": "bump\n\nNot a fit?"})
    check("no ids: the create shape carries no id key at all",
          ["id" in p for p in _build_sequences_payload(steps, before)], [False, False])
    try:
        _build_sequences_payload(steps, before, ids=[(11, (701,)), (12, ())])
        refused = False
    except ValueError:
        refused = True
    check("ids of another shape (a variant fewer) are refused, never guessed", refused, True)


def test_ai_categorisation_options_routes_and_verifies():
    # 2026-10-10 (Luka: "turn it on", OOO auto-categorise): the switch that
    # Smartlead accepts beside autoReactivateOOO is the campaign's AI
    # categorisation list, written as ids and read back as objects
    # (live on dev 4103567: [6] -> [{"id": 6, "label": "Out Of Office"}]).
    check("ai_categorisation_options routes to the settings endpoint",
          route_patch({"ai_categorisation_options": [smartlead.OOO_CATEGORY_ID]})["settings"],
          {"ai_categorisation_options": [6]})
    check("the OOO category id is 6", smartlead.OOO_CATEGORY_ID, 6)
    wv = smartlead._write_verified
    check("[6] verifies against the object read-back",
          wv([6], [{"id": 6, "label": "Out Of Office"}]), True)
    check("[6] does not verify against an empty list", wv([6], []), False)
    check("[6] does not verify against another category",
          wv([6], [{"id": 7, "label": "Wrong Person"}]), False)
    check("[6] does not verify against OOO plus another category",
          wv([6], [{"id": 6, "label": "Out Of Office"}, {"id": 1, "label": "Interested"}]), False)
    check("a plain list still compares as before (track_settings)",
          wv(["DONT_EMAIL_OPEN", "DONT_LINK_CLICK"], ["DONT_LINK_CLICK", "DONT_EMAIL_OPEN"]), True)


def test_build_sequences_payload_write_then_read_round_trips():
    # The write side (`_build_sequences_payload`) and the read side
    # (`assemble_campaign`, off the probe's own real GET response fixture)
    # must agree: build a spec, confirm the payload this module WOULD send,
    # then feed the probe's actual read-back into `assemble_campaign` and
    # confirm subjects/bodies/delays compare equal to the spec that
    # produced the write.
    steps = [
        Step(delay_after_days=3, variants=(
            Variant(subject="probe A", body="plain text body A {{first_name}}"),
            Variant(subject="probe B", body="plain text body B {{first_name}}"),
        )),
        Step(delay_after_days=5, variants=(
            Variant(subject="", body="follow-up A"),
            Variant(subject="", body="follow-up B"),
            Variant(subject="", body="follow-up C"),
        )),
        Step(delay_after_days=0, variants=(
            Variant(subject="", body="single-variant last step"),
        )),
    ]
    before = to_smartlead_delays([s.delay_after_days for s in steps])
    payload = _build_sequences_payload(steps, before)
    check("write payload seq_delay_details, before conversion",
          [p["seq_delay_details"]["delay_in_days"] for p in payload], [0, 3, 5])

    readback = fx("variant-probe-readback.json")
    c = assemble_campaign({"id": 3964227, "name": "zz-probe-variants"}, readback, [])

    check("round trip: same step count", len(c.steps), len(steps))
    check("round trip: delays, after conversion back to our own semantics (before <-> after)",
          tuple(s.delay_after_days for s in c.steps),
          tuple(s.delay_after_days for s in steps))

    for i, (got_step, want_step) in enumerate(zip(c.steps, steps)):
        check(f"round trip: step[{i}] variant count", len(got_step.variants), len(want_step.variants))
        got_pairs = [(v.subject, v.body) for v in got_step.variants]
        want_pairs = [(v.subject, v.body) for v in want_step.variants]
        check(f"round trip: step[{i}] subjects/bodies, in order", got_pairs, want_pairs)
        for v in got_step.variants:
            check(f"round trip: step[{i}] variant.disabled always False", v.disabled, False)


def test_schedule_parses_the_live_nested_shape():
    # Confirmed live 2026-09-15 against a real campaign: `GET /campaigns/{id}`
    # nests the schedule under `scheduler_cron_value` (`tz`/`days`/
    # `startHour`/`endHour`), never the flat keys — a real response shaped
    # like this used to leave Campaign.schedule silently None.
    camp = {
        "id": 999, "name": "live-shape", "status": "ACTIVE",
        "scheduler_cron_value": {
            "tz": "America/Detroit", "days": [1, 2, 3, 4, 5],
            "startHour": "09:00", "endHour": "18:00",
        },
        "min_time_btwn_emails": 20, "max_leads_per_day": 100,
    }
    c = assemble_campaign(camp, [], [])
    check("nested shape: schedule is not None", c.schedule is not None, True)
    check("nested shape: timezone", c.schedule.timezone, "America/Detroit")
    check("nested shape: start", c.schedule.start, "09:00")
    check("nested shape: end", c.schedule.end, "18:00")
    check("nested shape: days", c.schedule.days, (1, 2, 3, 4, 5))

    # A campaign with no schedule configured at all (a fresh create) reads
    # back with `scheduler_cron_value: null` — must stay None, not error.
    fresh = {"id": 1000, "name": "fresh", "status": "DRAFTED",
             "scheduler_cron_value": None}
    c2 = assemble_campaign(fresh, [], [])
    check("no schedule configured yet -> Campaign.schedule is None", c2.schedule, None)

    # The flat fixture shape (never seen live, but kept as a fallback) must
    # still parse — this is test_campaign_assembly's existing coverage,
    # re-asserted here as the explicit dual-shape contract.
    flat = {"id": 1001, "name": "flat", "status": "DRAFTED",
            "timezone": "Etc/UTC", "days_of_the_week": [2], "start_hour": "10:00",
            "end_hour": "17:00"}
    c3 = assemble_campaign(flat, [], [])
    check("flat fallback shape still parses", c3.schedule.timezone, "Etc/UTC")


def test_current_schedule_for_write_translates_read_names_to_write_names():
    live_raw = {
        "scheduler_cron_value": {
            "tz": "America/Detroit", "days": [1, 2, 3, 4, 5],
            "startHour": "09:00", "endHour": "18:00",
        },
        "min_time_btwn_emails": 20, "max_leads_per_day": 100,
        "schedule_start_time": None,
    }
    out = smartlead._current_schedule_for_write(live_raw)
    check("tz -> timezone", out.get("timezone"), "America/Detroit")
    check("days -> days_of_the_week", out.get("days_of_the_week"), [1, 2, 3, 4, 5])
    check("startHour -> start_hour", out.get("start_hour"), "09:00")
    check("endHour -> end_hour", out.get("end_hour"), "18:00")
    check("min_time_btwn_emails -> min_time_btw_emails", out.get("min_time_btw_emails"), 20)
    check("max_leads_per_day -> max_new_leads_per_day", out.get("max_new_leads_per_day"), 100)
    check("a None schedule_start_time is omitted, not written as None",
          "schedule_start_time" in out, False)

    check("no scheduler_cron_value at all -> empty (nothing to merge from)",
          smartlead._current_schedule_for_write({}), {})


def test_post_full_schedule_merges_and_refuses_when_timezone_is_still_missing():
    # A campaign that already has a schedule: a partial patch is layered on
    # top of the translated current state and posted as a FULL object.
    p = SmartleadProvider(api_key="test-key", dry_run=False)
    p.campaign = lambda cid: Campaign(id=cid, raw={
        "scheduler_cron_value": {"tz": "America/Detroit", "days": [1, 2, 3, 4, 5],
                                 "startHour": "09:00", "endHour": "18:00"},
        "min_time_btwn_emails": 20, "max_leads_per_day": 100,
    })
    posted = {}
    def _request(method, path, body=None, params=None):
        posted["method"], posted["path"], posted["body"] = method, path, body
        return {}
    p._request = _request
    p._post_full_schedule("cmp-1", {"days_of_the_week": [1]})
    check("posts to the schedule endpoint", posted["path"], "/campaigns/cmp-1/schedule")
    check("the patched field wins", posted["body"].get("days_of_the_week"), [1])
    check("timezone is carried over from the current state, not dropped",
          posted["body"].get("timezone"), "America/Detroit")
    check("start_hour is carried over too", posted["body"].get("start_hour"), "09:00")

    # A campaign with NO schedule yet: a bare field patch cannot supply the
    # required timezone by itself — this must raise a clear ValueError
    # naming the problem, never let Smartlead's opaque 400 through, and
    # never silently guess a timezone.
    p2 = SmartleadProvider(api_key="test-key", dry_run=False)
    p2.campaign = lambda cid: Campaign(id=cid, raw={"scheduler_cron_value": None})
    p2._request = lambda *a, **k: (_ for _ in ()).throw(
        AssertionError("must never reach the vendor without a timezone"))
    try:
        p2._post_full_schedule("cmp-2", {"days_of_the_week": [1]})
        FAILURES.append("_post_full_schedule should refuse when timezone is still missing")
    except ValueError as e:
        check("the error names the missing field", "timezone" in str(e), True)


def test_post_full_schedule_requires_days_of_the_week_too():
    # LIVE-CONFIRMED 2026-09-15: Smartlead's schedule endpoint 400'd
    # "\"days_of_the_week\" is required" on a fresh campaign even though
    # timezone/start_hour/end_hour/min_time_btw_emails/max_new_leads_per_day
    # were all present. A patch supplying timezone but not days_of_the_week,
    # against a campaign with no existing schedule to inherit it from, must
    # raise naming days_of_the_week — never reach the vendor and reproduce
    # the live 400.
    p = SmartleadProvider(api_key="test-key", dry_run=False)
    p.campaign = lambda cid: Campaign(id=cid, raw={"scheduler_cron_value": None})
    p._request = lambda *a, **k: (_ for _ in ()).throw(
        AssertionError("must never reach the vendor without days_of_the_week"))
    try:
        p._post_full_schedule("cmp-3", {
            "timezone": "America/Detroit", "start_hour": "09:00", "end_hour": "18:00",
            "min_time_btw_emails": 12, "max_new_leads_per_day": 100,
        })
        FAILURES.append("_post_full_schedule should refuse when days_of_the_week "
                        "is still missing")
    except ValueError as e:
        check("the error names days_of_the_week", "days_of_the_week" in str(e), True)
        check("the error names ONLY days_of_the_week as missing (timezone was supplied)",
              "has no existing schedule for days_of_the_week and this patch" in str(e), True)

    # Both missing at once: the error names both fields together, one raise.
    p2 = SmartleadProvider(api_key="test-key", dry_run=False)
    p2.campaign = lambda cid: Campaign(id=cid, raw={"scheduler_cron_value": None})
    p2._request = lambda *a, **k: (_ for _ in ()).throw(
        AssertionError("must never reach the vendor with nothing to inherit"))
    try:
        p2._post_full_schedule("cmp-4", {"start_hour": "09:00"})
        FAILURES.append("_post_full_schedule should refuse when both timezone "
                        "and days_of_the_week are missing")
    except ValueError as e:
        check("both missing fields are named", "timezone" in str(e) and
              "days_of_the_week" in str(e), True)

    # THE EXACT PAYLOAD (the incident's fix, proven): a fresh campaign with
    # no existing schedule, given this repo's standard WP12/WP13 window
    # (America/Detroit, 09:00-18:00, Mon-Fri, 12-minute gap, 100/day),
    # posts exactly these seven keys and no others, with days_of_the_week
    # the documented Monday-Friday encoding.
    check("Monday-Friday is [1,2,3,4,5] per the official reference "
          "(0=Sunday..6=Saturday)", SMARTLEAD_WEEKDAYS_MON_FRI, (1, 2, 3, 4, 5))
    p3 = SmartleadProvider(api_key="test-key", dry_run=False)
    p3.campaign = lambda cid: Campaign(id=cid, raw={"scheduler_cron_value": None})
    posted3 = {}
    def _request3(method, path, body=None, params=None):
        posted3["method"], posted3["path"], posted3["body"] = method, path, body
        return {}
    p3._request = _request3
    p3._post_full_schedule("cmp-5", {
        "timezone": "America/Detroit",
        "days_of_the_week": list(SMARTLEAD_WEEKDAYS_MON_FRI),
        "start_hour": "09:00",
        "end_hour": "18:00",
        "min_time_btw_emails": 12,
        "max_new_leads_per_day": 100,
    })
    check("exact payload: method", posted3["method"], "POST")
    check("exact payload: path", posted3["path"], "/campaigns/cmp-5/schedule")
    check("exact payload: body", posted3["body"], {
        "timezone": "America/Detroit",
        "days_of_the_week": [1, 2, 3, 4, 5],
        "start_hour": "09:00",
        "end_hour": "18:00",
        "min_time_btw_emails": 12,
        "max_new_leads_per_day": 100,
    })


def test_schedule_verification_uses_the_nested_read_shape_not_the_raw_write_names():
    # A SEPARATE bug from the missing-days_of_the_week 400 fixed above, in
    # the same neighbourhood: `create_campaign`'s and `update_campaign`'s
    # own post-write schedule verification used to compare the WRITE-side
    # field name (`timezone`, `days_of_the_week`, ...) straight against the
    # raw `GET /campaigns/{id}` body — which never carries those names at
    # top level (they're nested under `scheduler_cron_value` as `tz`/
    # `days`/`startHour`/`endHour`, plus the differently-spelled top-level
    # `min_time_btwn_emails`/`max_leads_per_day`). That made EVERY schedule
    # write report as "did not take" even when Smartlead genuinely applied
    # it, which would have sunk `campaign_reconcile`'s WP12 adopt-and-
    # configure apply path (2026-09-16) the moment the missing-
    # days_of_the_week 400 stopped firing: 35 rows would have adopted
    # cleanly, then every one immediately stopped `apply:verify_failed` on
    # a schedule that had, in fact, just landed correctly.
    desired_schedule = {
        "timezone": "America/Detroit", "days_of_the_week": [1, 2, 3, 4, 5],
        "start_hour": "09:00", "end_hour": "18:00",
        "min_time_btw_emails": 12, "max_new_leads_per_day": 100,
    }
    live_camp = {
        "id": "cmp-live", "name": "n", "status": "DRAFTED",
        "scheduler_cron_value": {"tz": "America/Detroit", "days": [1, 2, 3, 4, 5],
                                 "startHour": "09:00", "endHour": "18:00"},
        "min_time_btwn_emails": 12, "max_leads_per_day": 100,
    }

    # -- create_campaign: a schedule that genuinely landed must not raise
    # SmartleadCreateIncomplete over a false verification mismatch.
    p = SmartleadProvider(api_key="test-key", dry_run=False)
    def _request(method, path, body=None, params=None):
        if method == "POST" and path == "/campaigns/create":
            return {"id": "cmp-live"}
        if method == "POST" and path.endswith("/schedule"):
            return {}
        if method == "GET" and path == "/campaigns/cmp-live":
            return dict(live_camp)
        if method == "GET" and path == "/campaigns/cmp-live/sequences":
            return []
        if method == "GET" and path == "/campaigns/cmp-live/email-accounts":
            return []
        raise AssertionError(f"unexpected call {method} {path}")
    p._request = _request
    created = p.create_campaign("n", {"schedule": dict(desired_schedule)})
    check("create_campaign does not falsely report a landed schedule as "
          "unverified (no SmartleadCreateIncomplete)", created.id, "cmp-live")

    # -- update_campaign: same proof, same bucket-verification code path.
    p2 = SmartleadProvider(api_key="test-key", dry_run=False)
    p2.campaign = lambda cid: Campaign(id=cid, raw=dict(live_camp))
    def _request2(method, path, body=None, params=None):
        if method == "POST" and path.endswith("/schedule"):
            return {}
        if method == "GET" and path == "/campaigns/cmp-live":
            return dict(live_camp)
        raise AssertionError(f"unexpected call {method} {path}")
    p2._request = _request2
    result = p2.update_campaign("cmp-live", dict(desired_schedule))
    check("update_campaign does not falsely report a landed schedule as unverified",
          result["unverified"], [])

    # -- negative control: a field that genuinely did NOT land is still caught.
    wrong_camp = dict(live_camp)
    wrong_camp["scheduler_cron_value"] = dict(wrong_camp["scheduler_cron_value"])
    wrong_camp["scheduler_cron_value"]["startHour"] = "10:00"
    p3 = SmartleadProvider(api_key="test-key", dry_run=False)
    p3.campaign = lambda cid: Campaign(id=cid, raw=dict(wrong_camp))
    def _request3(method, path, body=None, params=None):
        if method == "POST" and path.endswith("/schedule"):
            return {}
        if method == "GET" and path == "/campaigns/cmp-live":
            return dict(wrong_camp)
        raise AssertionError(f"unexpected call {method} {path}")
    p3._request = _request3
    result3 = p3.update_campaign("cmp-live", dict(desired_schedule))
    check("a schedule field that genuinely did not land is still caught",
          result3["unverified"], ["start_hour"])


# ------------------------------------------------------------------ 3. bcc intersection

def test_campaign_bcc_is_an_intersection_not_a_union():
    camp = fx("campaign.json")
    seqs = fx("campaign_sequences.json")

    both = fx("campaign_email_accounts.json")
    c = assemble_campaign(camp, seqs, both)
    check("bcc is the intersection when every assigned account carries it",
          c.bcc, ("luka+crm@riverwelldata.com",))

    mixed = fx("campaign_email_accounts_mixed_bcc.json")
    c2 = assemble_campaign(camp, seqs, mixed)
    check("bcc is EMPTY when one assigned account lacks it (a union would wrongly pass)",
          c2.bcc, ())

    c3 = assemble_campaign(camp, seqs, [])
    check("bcc is empty with no assigned accounts (never 'everything')", c3.bcc, ())


# ------------------------------------------------------------------ 4. account remap

def test_account_remap():
    accounts = fx("email_accounts.json")
    by_id = {a["id"]: a for a in accounts}

    a11 = to_account(by_id[11])
    check("account 11 from_name", a11.from_name, "Luka Eric")
    check("account 11 healthy", a11.healthy, True)
    check("account 11 daily_limit", a11.daily_limit, 15)
    check("account 11 warmed", a11.warmed, True)
    check("account 11 bcc", a11.bcc, ("luka+crm@riverwelldata.com",))

    a12 = to_account(by_id[12])
    check("account 12 from_name (bare single-name shape)", a12.from_name, "Jay")

    a13 = to_account(by_id[13])
    check("account 13 from_name is None (blank first+last)", a13.from_name, None)
    check("account 13 warmed False (PAUSED)", a13.warmed, False)
    check("account 13 bcc empty (blank string)", a13.bcc, ())

    a14 = to_account(by_id[14])
    check("account 14 healthy False (is_suspended)", a14.healthy, False)
    check("account 14 LIST-shaped bcc parses the same as the comma-string one",
          a14.bcc, ("luka+crm@riverwelldata.com",))

    # `fleet.credentials_body` (verified 2026-09-17 against Smartlead's own
    # docs) sends a single `from_name` string, never `first_name`/
    # `last_name` — no documented Smartlead account shape carries those two
    # fields at all. `to_account` must read `from_name` back when there's
    # no first/last pair to prefer, so a mailbox this repo just created
    # doesn't read as sender-name-less the moment it comes back off a GET.
    from_name_only = {"id": 99, "from_email": "solo@nairon-pm.com",
                      "from_name": "Solo Sender", "is_suspended": False}
    a_solo = to_account(from_name_only)
    check("to_account falls back to from_name when first/last are absent",
          a_solo.from_name, "Solo Sender")

    first_last_wins = {"id": 98, "from_email": "both@nairon-pm.com",
                       "from_name": "Should Not Win", "first_name": "Real", "last_name": "Name"}
    a_both = to_account(first_last_wins)
    check("a real first+last pair still wins over from_name when both are present",
          a_both.from_name, "Real Name")

    warmup = fx("warmup_stats.json")
    a11w = to_account(by_id[11], warmup)
    ws = a11w.raw.get("warmup_stats")
    check("warmup_stats reachable at Account.raw['warmup_stats']", ws is not None, True)
    check("warmup_reputation reachable", ws.get("warmup_reputation"), warmup["warmup_reputation"])
    check("days_in_warmup reachable", ws.get("days_in_warmup"), warmup["days_in_warmup"])

    # Fixed 2026-09-18 (live pilot verification, `fleet bcc --apply`
    # against 8 real Google mailboxes): the live GET /email-accounts/ row
    # carries the BCC under `bcc_email`, never a bare `bcc` key — every
    # fixture in this repo happened to use `bcc` for both read and write,
    # which is why this only surfaced against the real API.
    bcc_email_shape = {"id": 97, "from_email": "live-shape@nairon-pm.com",
                       "bcc_email": "luka+crm@riverwelldata.com"}
    a_bcc_email = to_account(bcc_email_shape)
    check("to_account reads the live bcc_email field when bcc is absent",
          a_bcc_email.bcc, ("luka+crm@riverwelldata.com",))

    both_bcc_keys = {"id": 96, "from_email": "both-bcc@nairon-pm.com",
                     "bcc": "old@nairon-pm.com", "bcc_email": "luka+crm@riverwelldata.com"}
    a_both_bcc = to_account(both_bcc_keys)
    check("bcc wins over bcc_email when both are present (every existing fixture's shape)",
          a_both_bcc.bcc, ("old@nairon-pm.com",))


def test_accounts_cache_is_keyed_by_warmup_stats():
    # A `warmup_stats=False` fetch omits every account's warmup data. If the
    # cache were one shared map regardless of the flag, a later
    # `accounts(warmup_stats=True)` call could be served that no-warmup
    # snapshot instead of ever making the per-account warmup-stats calls it
    # asked for — this locks in that the two flag values are cached
    # separately and each triggers its own fleet read.
    accounts_page = fx("email_accounts.json")
    calls: list[tuple[str, str]] = []

    def _request(method, path, body=None, params=None):
        calls.append((method, path))
        if path == "/email-accounts/":
            return accounts_page
        if path.endswith("/warmup-stats"):
            return {"warmup_reputation": "100%"}
        raise AssertionError(f"unexpected call: {method} {path}")

    p = SmartleadProvider(api_key="test-key", dry_run=False)
    p._request = _request

    out_false = p.accounts(warmup_stats=False)
    calls_after_false = len(calls)
    check("warmup_stats=False makes no per-account warmup-stats calls",
          all("warmup-stats" not in c[1] for c in calls), True)
    check("warmup_stats is the empty-dict default on every account (False fetch)",
          all(a.raw.get("warmup_stats") == {} for a in out_false.values()), True)

    out_false_again = p.accounts(warmup_stats=False)
    check("a second False call is served from cache (no new requests)",
          len(calls), calls_after_false)
    check("cached False result is the same object", out_false_again is out_false, True)

    out_true = p.accounts(warmup_stats=True)
    check("warmup_stats=True triggers its OWN fresh fleet read, not the False cache",
          len(calls) > calls_after_false, True)
    check("True fetch DOES carry warmup data",
          all(a.raw.get("warmup_stats", {}).get("warmup_reputation") == "100%"
              for a in out_true.values()), True)
    check("False cache is untouched by the True fetch (still the empty-dict default)",
          all(a.raw.get("warmup_stats") == {} for a in p.accounts(warmup_stats=False).values()),
          True)


# ------------------------------------------------------------------ 5. status_word

def test_status_word_every_documented_string():
    pairs = {
        "DRAFTED": "draft", "ACTIVE": "active", "PAUSED": "paused",
        "STOPPED": "stopped", "ARCHIVED": "stopped", "COMPLETED": "completed",
    }
    for raw, want in pairs.items():
        check(f"status_word({raw!r})", status_word(raw), want)
        check(f"status_word({raw.lower()!r}) lowercase spelling resolves the same",
              status_word(raw.lower()), want)
        check(f"status_word({('  ' + raw + '  ')!r}) whitespace-padded resolves the same",
              status_word(f"  {raw}  "), want)

    for bad in (None, "", "NOPE", 1, True):
        check(f"status_word({bad!r}) -> unknown", status_word(bad), "unknown")

    for raw, word in SMARTLEAD_STATUS.items():
        check(f"SMARTLEAD_STATUS[{raw!r}] is a member of provider.STATUSES",
              word in provider.STATUSES, True)

    check("the two sendable words are active and paused",
          {"active", "paused"} <= set(provider.STATUSES), True)


# ------------------------------------------------------------------ 6. add_lead payload shape

def test_add_lead_payload_shape():
    lead = {
        "email": "dana@examplepm.com", "first_name": "Dana", "last_name": "Reeve",
        "company_name": "Example PM",
        "custom_variables": {
            "outreach_hook": "...", "company_domain": "examplepm.com",
            "primary_location": "Detroit, MI",
            "linkedin": "https://www.linkedin.com/in/dana",
            "phone": "+1 555 0100", "unit_count": 640,
        },
    }
    body = lead_body(lead)
    check("body has lead_list", "lead_list" in body, True)
    check("body has settings", "settings" in body, True)
    check("exactly one entry in lead_list", len(body["lead_list"]), 1)
    check("lead_list within LEAD_BATCH_MAX", len(body["lead_list"]) <= LEAD_BATCH_MAX, True)
    check("ignore_duplicate_leads_in_other_campaign is False (Smartlead's own safety net stays armed)",
          body["settings"].get("ignore_duplicate_leads_in_other_campaign"), False)

    out = body["lead_list"][0]
    check("custom_variables became custom_fields", "custom_fields" in out, True)
    cf = out.get("custom_fields", {})

    check("website promoted to a first-class field", out.get("website"), "examplepm.com")
    check("location promoted to a first-class field", out.get("location"), "Detroit, MI")
    check("linkedin_profile promoted to a first-class field", out.get("linkedin_profile"),
          "https://www.linkedin.com/in/dana")
    check("phone_number promoted to a first-class field", out.get("phone_number"), "+1 555 0100")

    for gone in ("company_domain", "primary_location", "linkedin", "phone"):
        check(f"{gone!r} no longer a key of custom_fields", gone in cf, False)
    for stays in ("outreach_hook", "unit_count"):
        check(f"{stays!r} still a key of custom_fields", stays in cf, True)
        check(f"{stays!r} value unchanged", cf.get(stays), lead["custom_variables"][stays])


def test_add_lead_never_truncates_custom_fields():
    check("CUSTOM_FIELD_CAP is None until --smoke answers §7 Q3", CUSTOM_FIELD_CAP, None)
    custom = {f"key_{i}": f"value_{i}" for i in range(25)}
    lead = {"email": "many@examplepm.com", "custom_variables": custom}
    body = lead_body(lead)
    cf = body["lead_list"][0].get("custom_fields", {})
    check("25 custom keys survive intact", len(cf), 25)
    for k, v in custom.items():
        check(f"custom field {k} survives untruncated", cf.get(k), v)


def test_custom_fields_landed_counts_the_readback_not_the_push():
    # §7 Q3 can only be answered by counting what a read-back of the lead
    # actually carries — add_lead's own ok/upload_count says nothing about
    # whether Smartlead silently dropped keys.
    full = {"data": [{"id": 1, "email": "a@x.com",
                      "custom_fields": {f"k{i}": i for i in range(25)}}]}
    check("25 keys landed, all present", smartlead._custom_fields_landed(full), 25)

    truncated = {"data": [{"id": 1, "email": "a@x.com",
                           "custom_fields": {f"k{i}": i for i in range(20)}}]}
    check("a real cap shows up as fewer landed than pushed",
          smartlead._custom_fields_landed(truncated), 20)

    no_row = {"data": []}
    check("no lead row at all -> None, never 0 (0 would misreport as a cap)",
          smartlead._custom_fields_landed(no_row), None)

    no_custom_fields_key = {"data": [{"id": 1, "email": "a@x.com"}]}
    check("a row with no custom_fields key at all -> None, not 0",
          smartlead._custom_fields_landed(no_custom_fields_key), None)

    empty_but_present = {"data": [{"id": 1, "email": "a@x.com", "custom_fields": {}}]}
    check("an explicitly empty custom_fields IS 0, distinct from missing/None",
          smartlead._custom_fields_landed(empty_but_present), 0)

    check("a bare list response (no 'data' wrapper) is also parsed",
          smartlead._custom_fields_landed([{"id": 1, "custom_fields": {"a": 1}}]), 1)


# ----------------------------------------------- 6b. DS-4: html_field / HTML_CUSTOM_FIELDS

def test_html_custom_fields_constant():
    check("HTML_CUSTOM_FIELDS is exactly the 3 per-lead body variables",
          HTML_CUSTOM_FIELDS, frozenset({"email_1", "email_2", "email_3"}))


def test_html_field_paragraphs_and_line_breaks():
    check("one paragraph, no line break", html_field("hello"), "<p>hello</p>")
    check("a line break within one paragraph becomes <br>",
          html_field("line one\nline two"), "<p>line one<br>line two</p>")
    check("a blank line separates paragraphs into separate <p> tags",
          html_field("para one\n\npara two"), "<p>para one</p><p>para two</p>")
    check("multiple blank lines still separate exactly two paragraphs",
          html_field("para one\n\n\n\npara two"), "<p>para one</p><p>para two</p>")
    check("leading/trailing whitespace on the whole text is stripped first",
          html_field("\n\n  hello  \n\n"), "<p>hello</p>")


def test_html_field_escapes_and_never_quotes():
    check("& and < are escaped", html_field("a & b < c"), "<p>a &amp; b &lt; c</p>")
    check("a literal quote is left alone (quote=False, matching referrals.to_field)",
          html_field('say "hi"'), '<p>say "hi"</p>')
    check("none/empty text is an empty string, never a <p></p> shell",
          (html_field(None), html_field("")), ("", ""))
    check("whitespace-only text is also empty", html_field("   \n   "), "")


def test_html_field_matches_referrals_to_field_byte_for_byte():
    # DS-4: referrals.to_field('html', ...) is specified to delegate to this
    # exact function; a lazy import here (not at module import time) avoids
    # referrals.py's own heavier import chain just to prove the contract.
    from .referrals import to_field as referrals_to_field
    for sample in ("hi {{first_name}},\n\nhere's the link.\n\nBest,\nLuka",
                  "one & two < three\n\nnext paragraph", "", "no paragraphs at all here"):
        check(f"referrals.to_field({sample!r}, 'html') == smartlead.html_field(...)",
              referrals_to_field(sample, "html"), html_field(sample))


def test_lead_body_html_converts_only_the_3_email_fields():
    lead = {"email": "bob@examplepm.com",
            "custom_variables": {
                "subject_1": "leasing at Acme & co",
                "email_1": "Hi Bob,\n\nline one & line two.\n\nBest,\nLuka",
                "email_2": "Bob, one more thing.\n\nBest,\nLuka",
                "email_3": "Last note.\n\nBest,\nLuka",
                "outreach_hook": "stays untouched\nwith a raw newline",
            }}
    cf = lead_body(lead)["lead_list"][0]["custom_fields"]
    check("subject_1 stays raw (never HTML-converted, even though it holds '&')",
          cf["subject_1"], "leasing at Acme & co")
    for key in ("email_1", "email_2", "email_3"):
        check(f"{key} is HTML-converted (matches html_field directly)",
              cf[key], html_field(lead["custom_variables"][key]))
        check(f"{key} is no longer the raw text (the & got escaped somewhere)",
              "&" not in cf[key] or "&amp;" in cf[key], True)
    check("a field outside HTML_CUSTOM_FIELDS keeps its raw newline untouched",
          cf["outreach_hook"], "stays untouched\nwith a raw newline")


def test_lead_body_html_conversion_skips_a_blank_or_missing_email_field():
    lead = {"email": "bob@examplepm.com",
            "custom_variables": {"subject_1": "x", "email_1": "", "email_2": "body two"}}
    cf = lead_body(lead)["lead_list"][0]["custom_fields"]
    check("a blank email_1 stays the empty string, not '<p></p>'-wrapped", cf.get("email_1"), "")
    check("email_3, entirely absent, never appears as a key", "email_3" in cf, False)
    check("email_2 (present, non-blank) is still converted",
          cf["email_2"], html_field("body two"))


def test_lead_body_html_ready_keeps_prebuilt_html():
    sig = '<table><tr><td><a href="https://x.com">x</a></td></tr></table>'
    built = html_field("Hi Bob,\n\nA & B.") + sig
    lead = {"email": "bob@x.com", "html_ready": True,
            "custom_variables": {"subject_1": "s", "email_1": built, "email_2": built}}
    body = lead_body(lead)
    cf = body["lead_list"][0]["custom_fields"]
    check("html_ready: email_1 arrives exactly as built (signature tags unescaped)", cf["email_1"], built)
    check("html_ready: the flag itself never reaches Smartlead",
          "html_ready" in body["lead_list"][0] or "html_ready" in cf, False)
    plain = lead_body({**lead, "html_ready": False})["lead_list"][0]["custom_fields"]
    check("without the flag the old conversion still runs (tags escaped)", "&lt;table&gt;" in plain["email_1"], True)


# -------------------------------------------------------- 6c. DS-4: resume_lead

def test_resume_lead_dry_run_or_no_key_short_circuits_true():
    for p in (SmartleadProvider(api_key="k", dry_run=True),
             SmartleadProvider(api_key="", dry_run=False)):
        check("resume_lead short-circuits True with no live call possible",
              p.resume_lead("cid-1", "bob@examplepm.com"), True)


def test_resume_lead_resolves_the_id_then_posts_resume():
    calls = []

    def fake(req, timeout=None):
        calls.append((req.get_method(), req.full_url))
        if "/leads/" in req.full_url and req.get_method() == "GET":
            return _FakeResponse(b'{"data": [{"id": 777, "email": "bob@examplepm.com"}]}')
        return _FakeResponse(b'{"ok": true}')

    p = SmartleadProvider(api_key="test-key", dry_run=False)
    got = _with_urlopen(fake, lambda: p.resume_lead("cid-1", "bob@examplepm.com"))
    check("resume_lead returns True once the lead resolves", got, True)
    check("it POSTs to the campaign's lead-resume endpoint, by the resolved id",
          calls[-1], ("POST", f"{SMARTLEAD_BASE}/campaigns/cid-1/leads/777/resume?api_key=test-key"))


def test_resume_lead_false_when_the_lead_cannot_be_resolved():
    def fake(req, timeout=None):
        return _FakeResponse(b'{"data": []}')
    p = SmartleadProvider(api_key="test-key", dry_run=False)
    got = _with_urlopen(fake, lambda: p.resume_lead("cid-1", "ghost@examplepm.com"))
    check("resume_lead is False, not an exception, when Smartlead has no such lead", got, False)


def test_delete_lead_dry_run_or_no_key_short_circuits_true():
    for p in (SmartleadProvider(api_key="k", dry_run=True),
             SmartleadProvider(api_key="", dry_run=False)):
        check("delete_lead short-circuits True with no live call possible",
              p.delete_lead("cid-1", "bob@examplepm.com"), True)


def test_delete_lead_resolves_the_id_then_deletes():
    calls = []

    def fake(req, timeout=None):
        calls.append((req.get_method(), req.full_url))
        if req.get_method() == "GET":
            return _FakeResponse(b'{"data": [{"id": 555, "email": "bob@examplepm.com"}]}')
        return _FakeResponse(b'{"ok": true}')

    p = SmartleadProvider(api_key="test-key", dry_run=False)
    got = _with_urlopen(fake, lambda: p.delete_lead("cid-1", "bob@examplepm.com"))
    check("delete_lead returns True once the lead resolves", got, True)
    check("it DELETEs the resolved lead id",
          calls[-1], ("DELETE", f"{SMARTLEAD_BASE}/campaigns/cid-1/leads/555?api_key=test-key"))


def test_delete_lead_false_when_the_lead_cannot_be_resolved():
    def fake(req, timeout=None):
        return _FakeResponse(b'{"data": []}')
    p = SmartleadProvider(api_key="test-key", dry_run=False)
    got = _with_urlopen(fake, lambda: p.delete_lead("cid-1", "ghost@examplepm.com"))
    check("delete_lead is False, not an exception, when Smartlead has no such lead", got, False)


def test_resume_lead_and_pause_lead_use_the_sibling_endpoint_shape():
    # Byte-for-byte proof the two are a mirrored pair. Only the verb differs.
    calls = []

    def fake(req, timeout=None):
        calls.append((req.get_method(), req.full_url))
        if req.get_method() == "GET":
            return _FakeResponse(b'{"data": [{"id": 42}]}')
        return _FakeResponse(b'{"ok": true}')

    p = SmartleadProvider(api_key="test-key", dry_run=False)
    _with_urlopen(fake, lambda: p.pause_lead("cid-9", "a@x.com"))
    _with_urlopen(fake, lambda: p.resume_lead("cid-9", "a@x.com"))
    posts = [url for method, url in calls if method == "POST"]
    check("pause_lead POSTs .../leads/42/pause",
          any(u.startswith(f"{SMARTLEAD_BASE}/campaigns/cid-9/leads/42/pause") for u in posts), True)
    check("resume_lead POSTs .../leads/42/resume (the same shape, verb swapped)",
          any(u.startswith(f"{SMARTLEAD_BASE}/campaigns/cid-9/leads/42/resume") for u in posts), True)


def test_lead_status_counts_pages_and_counts_by_status():
    # Page 1 is a full 100 rows (so the real limit=100/offset=100 loop
    # keeps going, the same `len(rows) < limit` stop rule `campaigns()`
    # uses), mostly blank-status filler plus one INPROGRESS and one
    # lower-cased "inprogress"; page 2 is short (1 row), which stops it.
    # Mirrors the 2026-10-25 pause run's own status_before shape
    # (INPROGRESS/COMPLETED/BLOCKED/PAUSED).
    page1 = [{"status": None} for _ in range(98)] + [{"status": "INPROGRESS"},
                                                      {"status": "inprogress"}]
    page2 = [{"status": "COMPLETED"}]
    calls = []

    def fake(method, path, params=None, body=None):
        calls.append((method, path, dict(params or {})))
        offset = (params or {}).get("offset", 0)
        return {"data": page1 if offset == 0 else (page2 if offset == 100 else [])}

    with _clean_smartlead_env():
        p = SmartleadProvider(api_key="test-key", dry_run=False)
        p._request = fake
        counts = p.lead_status_counts("cid-1")
    check("lead_status_counts: paginated past the first 100-row page",
          len(calls), 2)
    check("lead_status_counts: every row counted, case folded "
          "(INPROGRESS appears twice, once already lower-cased)",
          counts.get("INPROGRESS"), 2)
    check("lead_status_counts: COMPLETED counted once from page 2", counts.get("COMPLETED"), 1)
    check("lead_status_counts: a row with no status contributes nothing",
          sum(counts.values()), 3)
    check("lead_status_counts: GET /campaigns/{id}/leads, not the bare /leads/ lookup",
          all(path == "/campaigns/cid-1/leads" for _, path, _ in calls), True)
    check("lead_status_counts: keyless short-circuits to {} with no call at all",
          SmartleadProvider(api_key="", dry_run=True).lead_status_counts("cid-1"), {})


def test_lead_status_counts_reads_campaign_lead_map_when_present():
    # A row shaped like the per-email GET /leads/?email= membership list
    # (`campaign_lead_map`) rather than a flat `status` key: the same
    # per-campaign status must still resolve, scoped to THIS campaign id
    # and never a sibling campaign's status on the same lead.
    row = {"id": 1, "campaign_lead_map": [
        {"campaign_id": "cid-2", "status": "PAUSED"},
        {"campaign_id": "cid-9", "status": "COMPLETED"},
    ]}
    with _clean_smartlead_env():
        p = SmartleadProvider(api_key="test-key", dry_run=False)
        p._request = lambda *a, **k: {"data": [row]}
        counts = p.lead_status_counts("cid-2")
    check("lead_status_counts: resolves via campaign_lead_map, scoped to cid",
          counts, {"PAUSED": 1})


# ------------------------------------------------------------------ 7. lead_cap arithmetic

def test_lead_cap_arithmetic():
    with _clean_smartlead_env():
        p = SmartleadProvider(api_key="test-key", dry_run=False)
        p.analytics = lambda: [{"leads_count": 10000}, {"leads_count": 10000}, {"leads_count": 9000}]

        cap = p.lead_cap(500)
        # Same keys `preflight.fetch_lead_cap`'s analytics fallback returns
        # (held/incoming/limit/free/would_be/over) — `judge_batch` and its
        # refusal message read exactly these, not `used`/`would_exceed`
        # (review fix, 2026-09-16: the old shape never matched the gate).
        check("lead_cap limit == SMARTLEAD_LEAD_CAP", cap["limit"], SMARTLEAD_LEAD_CAP)
        check("lead_cap held sums leads_count", cap["held"], 29000)
        check("lead_cap incoming", cap["incoming"], 500)
        check("lead_cap free", cap["free"], SMARTLEAD_LEAD_CAP - 29000)
        check("lead_cap over False under the cap", cap["over"], False)

        cap2 = p.lead_cap(2000)
        check("lead_cap over True over the cap", cap2["over"], True)

        os.environ["SMARTLEAD_LEAD_CAP"] = "40000"
        p2 = SmartleadProvider(api_key="test-key", dry_run=False)
        p2.analytics = lambda: [{"leads_count": 29000}]
        check("SMARTLEAD_LEAD_CAP env override raises the limit", p2.lead_cap(500)["limit"], 40000)
        os.environ.pop("SMARTLEAD_LEAD_CAP", None)

        os.environ["SMARTLEAD_LEAD_CAP"] = "0"
        p3 = SmartleadProvider(api_key="test-key", dry_run=False)
        p3.analytics = lambda: [{"leads_count": 29000}]
        check("SMARTLEAD_LEAD_CAP=0 means no ceiling (None)", p3.lead_cap(500), None)
        os.environ.pop("SMARTLEAD_LEAD_CAP", None)

        p4 = SmartleadProvider(api_key="", dry_run=True)
        check("a keyless client's lead_cap is None", p4.lead_cap(10), None)


# ------------------------------------------------------------------ 8. analytics_row

def test_analytics_row_shape():
    camp = assemble_campaign(fx("campaign.json"), fx("campaign_sequences.json"),
                              fx("campaign_email_accounts.json"))
    raw = fx("campaign_analytics.json")
    row = analytics_row(camp, raw)

    for key in ("sent_count", "open_count", "reply_count", "bounce_count",
                "unsubscribed_count", "campaign_lead_stats"):
        check(f"analytics_row carries {key}", key in row, True)

    check("campaign_lead_stats.total is 96", row["campaign_lead_stats"]["total"], 96)
    check("leads_count == campaign_lead_stats.total (Instantly-overlap key)",
          row["leads_count"], row["campaign_lead_stats"]["total"])
    check("leads_count == 96", row["leads_count"], 96)
    check("contacted_count == unique_sent_count (Instantly-overlap key)",
          row["contacted_count"], raw["unique_sent_count"])
    check("contacted_count == 96", row["contacted_count"], 96)


# ------------------------------------------------------------------ 9. verify_webhook

def test_verify_webhook():
    good = fx("webhook_hmac.json")
    secret = good["secret"]
    raw_body = good["body"].encode()
    recomputed = hmac.new(secret.encode(), raw_body, hashlib.sha256).hexdigest()
    fixture_hex = good["signature"].split("sha256=", 1)[-1]
    check("the fixture's own signature is genuinely correct (recomputed)",
          fixture_hex, recomputed)

    bad = fx("webhook_hmac_bad.json")
    bad_raw = bad["body"].encode()

    with _clean_smartlead_env():
        os.environ["SMARTLEAD_WEBHOOK_SECRET"] = secret
        p = SmartleadProvider(api_key="", dry_run=True)

        check("good signature verifies True",
              p.verify_webhook({"X-Smartlead-Signature": good["signature"]}, raw_body), True)
        check("bad signature verifies False",
              p.verify_webhook({"X-Smartlead-Signature": bad["signature"]}, bad_raw), False)
        check("lowercase header key verifies True (case-insensitive lookup)",
              p.verify_webhook({"x-smartlead-signature": good["signature"]}, raw_body), True)
        check("bare hex with no sha256= prefix verifies True",
              p.verify_webhook({"X-Smartlead-Signature": fixture_hex}, raw_body), True)
        check("a missing header verifies False",
              p.verify_webhook({}, raw_body), False)

        os.environ.pop("SMARTLEAD_WEBHOOK_SECRET", None)
        p2 = SmartleadProvider(api_key="", dry_run=True)
        check("a missing secret means even the GOOD signature verifies False (never a silent bypass)",
              p2.verify_webhook({"X-Smartlead-Signature": good["signature"]}, raw_body), False)


# ------------------------------------------------------------------ 10-13. event normalisation

# event_type -> fixture file, one per name and alias in design §2.5.
EVENT_FIXTURES = {
    "EMAIL_SENT": "event_email_sent.json",
    "FIRST_EMAIL_SENT": "event_first_email_sent.json",
    "EMAIL_REPLY": "event_email_reply.json",
    "EMAIL_REPLIED": "event_email_replied.json",
    "LEAD_REPLIED": "event_lead_replied.json",
    "EMAIL_BOUNCE": "event_email_bounce.json",
    "EMAIL_BOUNCED": "event_email_bounced.json",
    "LEAD_BOUNCED": "event_lead_bounced.json",
    "LEAD_UNSUBSCRIBED": "event_lead_unsubscribed.json",
    "LEAD_CATEGORY_UPDATED": "event_lead_category_updated.json",
    "CAMPAIGN_STATUS_CHANGED": "event_campaign_status_changed.json",
    "EMAIL_OPEN": "event_email_open.json",
    "EMAIL_LINK_CLICK": "event_email_link_click.json",
    "UNTRACKED_REPLIES": "event_untracked_replies.json",
    "MANUAL_STEP_REACHED": "event_manual_step_reached.json",
}


def test_normalise_event_every_name_and_alias():
    categories = load_categories()

    ev = to_event(fx(EVENT_FIXTURES["EMAIL_SENT"]))
    check("EMAIL_SENT -> email_sent", ev.name, "email_sent")
    check("Event.campaign_id is the STRING '4001', never the int", ev.campaign_id, "4001")

    for key in ("EMAIL_REPLY", "EMAIL_REPLIED", "LEAD_REPLIED"):
        payload = fx(EVENT_FIXTURES[key])
        ev = to_event(payload)
        check(f"{key} -> reply_received", ev.name, "reply_received")
        check(f"{key} Event.interest is None (sentiment never rides on a reply)", ev.interest, None)
        check(f"{key} reply text reachable only through Event.raw",
              ev.raw.get("reply_body"), payload["reply_body"])

    for key in ("EMAIL_BOUNCE", "EMAIL_BOUNCED", "LEAD_BOUNCED"):
        ev = to_event(fx(EVENT_FIXTURES[key]))
        check(f"{key} -> email_bounced", ev.name, "email_bounced")

    unsub_payload = fx(EVENT_FIXTURES["LEAD_UNSUBSCRIBED"])
    ev = to_event(unsub_payload)
    check("LEAD_UNSUBSCRIBED -> lead_unsubscribed", ev.name, "lead_unsubscribed")
    check("Event.email taken from lead_email", ev.email, unsub_payload["lead_email"])
    check("Event.email does NOT equal the fixture's to_email",
          ev.email == unsub_payload["to_email"], False)

    cat_payload = fx(EVENT_FIXTURES["LEAD_CATEGORY_UPDATED"])
    ev = to_event(cat_payload, categories=categories)
    check("LEAD_CATEGORY_UPDATED (Interested) -> lead_interested", ev.name, "lead_interested")


def test_identity_is_the_enrolled_address_first():
    # Audit 2026-10-08 finding #5: the live EMAIL_REPLY has no lead_email;
    # sl_lead_email is the enrolled address, to_email whoever replied.
    other = fx("event_email_reply_other_address.json")
    check("live reply payload carries no lead_email key", "lead_email" in other, False)
    check("reply from another address: Event.email is sl_lead_email",
          to_event(other).email, "dana@examplepm.com")
    check("then the reply address, lowercased, as the fallback",
          smartlead.identity_emails(other), ["dana@examplepm.com", "dlee@pmgroupmail.example"])
    enrolled = fx("event_email_reply_live_enrolled.json")
    check("reply from the enrolled address: one candidate, no duplicate",
          smartlead.identity_emails(enrolled), ["dana@examplepm.com"])
    check("an older shape with only lead_email/to_email still resolves",
          to_event(fx(EVENT_FIXTURES["EMAIL_REPLY"])).email, "dana@examplepm.com")
    unsub = fx(EVENT_FIXTURES["LEAD_UNSUBSCRIBED"])
    check("LEAD_UNSUBSCRIBED never offers to_email, even as a fallback",
          "noreply@smartlead.ai" in smartlead.identity_emails(unsub), False)


def test_enrollment_keys():
    # Finding #10: the lead id, our sending inbox and the step, as text.
    live = fx("event_email_reply_live_enrolled.json")
    check("reply: lead id, inbox and step from the live payload",
          smartlead.enrollment_keys(live, "reply_received"),
          {"smartlead_lead_id": "4713616226", "sending_inbox": "luka@naironmail.example",
           "step_reached": "2"})
    check("bounce (fields undocumented): only the unambiguous lead id",
          smartlead.enrollment_keys({"sl_email_lead_id": 7, "from_email": "a@b.c",
                                     "sequence_number": 2}, "email_bounced"),
          {"smartlead_lead_id": "7"})
    bare = {k: v for k, v in fx(EVENT_FIXTURES["EMAIL_REPLY"]).items() if k != "sequence_number"}
    check("no sequence_number, no lead id, no inbox: nothing invented",
          smartlead.enrollment_keys(bare, "reply_received"), {})


def test_first_email_sent_is_refused():
    check("FIRST_EMAIL_SENT normalises to None",
          to_event(fx(EVENT_FIXTURES["FIRST_EMAIL_SENT"])), None)
    check("'FIRST_EMAIL_SENT' is in SMARTLEAD_IGNORED",
          "FIRST_EMAIL_SENT" in SMARTLEAD_IGNORED, True)


def test_ignored_events_return_none():
    for key in ("EMAIL_OPEN", "EMAIL_LINK_CLICK", "CAMPAIGN_STATUS_CHANGED",
                "UNTRACKED_REPLIES", "MANUAL_STEP_REACHED"):
        check(f"{key} normalises to None (ignored)", to_event(fx(EVENT_FIXTURES[key])), None)


def test_unmapped_category_returns_none():
    check("an unmapped lead_category normalises to None, never a guess",
          to_event(fx("event_lead_category_unmapped.json"), categories=load_categories()), None)


def test_never_produces_campaign_completed():
    categories = load_categories()
    seen_any = False
    for path in glob.glob(os.path.join(FIXTURES_DIR, "event_*.json")):
        with open(path) as f:
            payload = json.load(f)
        seen_any = True
        ev = to_event(payload, categories=categories)
        if ev is not None:
            check(f"{os.path.basename(path)} never normalises to campaign_completed",
                  ev.name == "campaign_completed", False)
    check("at least one event fixture was actually swept", seen_any, True)


def test_event_id_from_x_request_id():
    payload = fx(EVENT_FIXTURES["EMAIL_SENT"])
    ev = to_event(payload, headers={"X-Request-Id": "req-abc"})
    check("event_id from X-Request-Id header", ev.event_id, "req-abc")

    ev2 = to_event(payload, headers={"x-request-id": "req-lower"})
    check("header lookup is case-insensitive", ev2.event_id, "req-lower")

    ev3 = to_event(payload, headers=None)
    check("with no header, event_id falls back to the payload's own id or None",
          ev3.event_id == payload.get("id") or ev3.event_id is None, True)


# ------------------------------------------------------------------ 15. categories stub

def test_categories_stub():
    cats = load_categories()
    check("interested -> lead_interested", cats.get("interested"), "lead_interested")
    check("meeting request -> lead_meeting_booked", cats.get("meeting request"), "lead_meeting_booked")
    check("not interested -> lead_not_interested", cats.get("not interested"), "lead_not_interested")
    check("keys are lowercased", all(k == k.lower() for k in cats), True)
    check("'_comment' key is ignored", "_comment" not in cats, True)
    check("every value is a member of provider.SEND_EVENTS",
          all(v in provider.SEND_EVENTS for v in cats.values()), True)
    check("a nonexistent path returns {}",
          load_categories("/definitely/not/a/real/path/nope.json"), {})


# ------------------------------------------------------------------ 16. update_campaign / route_patch

def test_update_campaign_refuses_status_and_routes_fields():
    p = SmartleadProvider(api_key="", dry_run=True)

    def boom(*a, **k):
        raise AssertionError("dry-run update_campaign must never call _request")
    p._request = boom

    try:
        p.update_campaign("cmp-1", {"status": "START"})
        FAILURES.append("update_campaign should refuse a 'status' key")
    except ValueError:
        pass

    routed = route_patch({
        "send_as_plain_text": True,
        "timezone": "America/Detroit",
        "start_hour": "09:20",
        "email_list": ["a@x.com"],
    })
    check("send_as_plain_text routes to settings", "send_as_plain_text" in routed.get("settings", {}), True)
    check("timezone routes to schedule", "timezone" in routed.get("schedule", {}), True)
    check("start_hour routes to schedule", "start_hour" in routed.get("schedule", {}), True)
    check("email_list routes to email-accounts",
          "email_list" in routed.get("email-accounts", {}), True)

    try:
        route_patch({"nonsense_field": 1})
        FAILURES.append("route_patch should raise ValueError on an unrouteable key")
    except ValueError as e:
        check("route_patch's ValueError names the bad key", "nonsense_field" in str(e), True)

    result = p.update_campaign("cmp-1", {"send_as_plain_text": True})
    check("dry-run update_campaign returns dry_run True", result.get("dry_run"), True)


# ------------------------------------------------------------------ 17. activate()

def test_activate_is_the_only_status_write():
    # Only status-WRITING calls are logged (a body carrying a `status` key) —
    # this stays correct whether activate() reads the current status via
    # `self.campaign(cid)` (monkeypatched below, and cheaper given the
    # per-instance cache) or via its own `_request` read, since a read call
    # never carries a `status` key in its body.
    def _recorder(calls):
        def _request(method, path, body=None, params=None):
            if body and "status" in body:
                calls.append(("request", body["status"]))
            return {"ok": True}
        return _request

    # ACTIVE + an apply_change: PAUSED -> the change -> START, in that order.
    calls = []
    p = SmartleadProvider(api_key="test-key", dry_run=False)
    p.campaign = lambda cid: Campaign(id=cid, status="active")
    p._request = _recorder(calls)
    p.activate("cmp-1", apply_change=lambda: calls.append(("change", None)))
    check("ACTIVE+apply_change call order is PAUSED, change, START", calls,
          [("request", "PAUSED"), ("change", None), ("request", "START")])
    check("reactivations counted exactly once", p.reactivations, 1)

    # DRAFTED: only START, reactivations stays 0.
    calls2 = []
    p2 = SmartleadProvider(api_key="test-key", dry_run=False)
    p2.campaign = lambda cid: Campaign(id=cid, status="draft")
    p2._request = _recorder(calls2)
    p2.activate("cmp-2")
    check("DRAFTED: only one status call, START", calls2, [("request", "START")])
    check("DRAFTED reactivations stays 0", p2.reactivations, 0)

    # ACTIVE, apply_change=None: no status call at all.
    calls3 = []
    p3 = SmartleadProvider(api_key="test-key", dry_run=False)
    p3.campaign = lambda cid: Campaign(id=cid, status="active")
    p3._request = _recorder(calls3)
    p3.activate("cmp-3", apply_change=None)
    check("ACTIVE+no apply_change: no status call is made", calls3, [])

    # STOPPED never appears as a value this module SENDS. Reading it (the
    # SMARTLEAD_STATUS vocabulary entry that maps the vendor's own STOPPED
    # status into our "stopped" word) is fine and expected; what must never
    # exist is a call that writes it. A short window (not just the single
    # line) covers a refusal guard whose `raise ValueError` sits on the next
    # line, e.g. `if status == "STOPPED": / raise ValueError(...)`.
    src = inspect.getsource(smartlead)
    src_lines = src.splitlines()
    for i, line in enumerate(src_lines):
        if "STOPPED" not in line:
            continue
        stripped = line.strip()
        window = " ".join(src_lines[i:i + 3])
        is_read_refusal_or_comment = (
            stripped.startswith("#") or '"""' in stripped or "'''" in stripped
            or re.match(r'^"STOPPED"\s*:', stripped) is not None
            or "raise" in window or "ValueError" in window or "permanent" in window.lower()
        )
        check(f"STOPPED-mentioning line is a read-mapping, refusal, or comment: {stripped!r}",
              is_read_refusal_or_comment, True)

    p_guard = SmartleadProvider(api_key="test-key", dry_run=False)
    p_guard._request = _recorder([])
    try:
        p_guard._set_status("cmp-9", "STOPPED")
        FAILURES.append("_set_status(cid, 'STOPPED') should raise ValueError")
    except ValueError:
        pass

    # Dry-run activate performs no request.
    p4 = SmartleadProvider(api_key="", dry_run=True)

    def boom(*a, **k):
        raise AssertionError("dry-run activate() must never call _request")
    p4._request = boom
    p4.campaign = lambda cid: Campaign(id=cid, status="active")
    p4.activate("cmp-4", apply_change=lambda: None)


def test_activate_resumes_even_when_apply_change_raises():
    # This method is the one that deliberately pauses a LIVE campaign, so
    # it must never leave it paused just because the edit inside raised —
    # unlike InstantlyProvider._patch_and_recover, which recovers from a
    # pause INSTANTLY itself causes, this one owns the pause it made.
    calls: list[tuple] = []

    def _request(method, path, body=None, params=None):
        if body and "status" in body:
            calls.append(("status", body["status"]))
        return {"ok": True}

    p = SmartleadProvider(api_key="test-key", dry_run=False)
    p.campaign = lambda cid: Campaign(id=cid, status="active")
    p._request = _request

    def boom():
        raise smartlead.SmartleadError("sequence write failed")

    try:
        p.activate("cmp-1", apply_change=boom)
        FAILURES.append("activate() should re-raise apply_change's exception")
    except smartlead.SmartleadError:
        pass

    check("PAUSED then START both ran despite apply_change raising", calls,
          [("status", "PAUSED"), ("status", "START")])
    check("reactivations still counted (a pause/resume cycle DID happen)",
          p.reactivations, 1)


# ------------------------------------------------------------------ 18. rename_campaign

def test_rename_is_readback_proven():
    p = SmartleadProvider(api_key="test-key", dry_run=False)
    p._request = lambda *a, **k: {"id": "cmp-1", "name": "new-name"}
    p.campaign = lambda cid: Campaign(id=cid, name="new-name")
    result = p.rename_campaign("cmp-1", "new-name")
    check("rename_campaign returns normally when the read-back shows the new name",
          result is not None, True)

    p2 = SmartleadProvider(api_key="test-key", dry_run=False)
    p2._request = lambda *a, **k: {"id": "cmp-1", "name": "old-name"}
    p2.campaign = lambda cid: Campaign(id=cid, name="old-name")
    try:
        p2.rename_campaign("cmp-1", "new-name")
        FAILURES.append("rename_campaign should raise SmartleadRenameUnsupported when the "
                         "read-back still shows the OLD name")
    except SmartleadRenameUnsupported:
        pass

    check("SmartleadRenameUnsupported subclasses NotImplementedError "
          "(campaign_reconcile catches on that)",
          issubclass(SmartleadRenameUnsupported, NotImplementedError), True)


# ------------------------------------------------------------------ 19. assign_accounts

def test_assign_accounts_verifies_and_refuses_unknown_emails():
    accounts = {
        "a@x.com": Account(email="a@x.com", raw={"id": 1}),
        "b@x.com": Account(email="b@x.com", raw={"id": 2}),
    }
    p = SmartleadProvider(api_key="test-key", dry_run=False)
    p.accounts = lambda **k: accounts

    try:
        p.assign_accounts("cmp-1", ["unknown@x.com"])
        FAILURES.append("assign_accounts should refuse an unresolvable email")
    except ValueError as e:
        check("ValueError names the unresolvable email", "unknown@x.com" in str(e), True)

    calls = []

    def _request(method, path, body=None, params=None):
        calls.append((method, path, body))
        if method == "POST":
            return {"email_account_ids": [1, 2]}
        return {"email_account_ids": [1]}   # read-back missing id 2

    p._request = _request
    try:
        p.assign_accounts("cmp-1", ["a@x.com", "b@x.com"])
        FAILURES.append("assign_accounts should raise SmartleadError when the read-back "
                         "is missing one of the requested ids")
    except SmartleadError:
        pass
    check("the POST body carries email_account_ids", calls[0][2], {"email_account_ids": [1, 2]})


# ------------------------------------------------------------------ 19b. set_account_bcc

def test_set_account_bcc_uses_the_dedicated_update_route_not_save():
    """Fixed 2026-09-18 (live pilot failure, tools/ingest/runs/
    2026-09-17-pilot-connect-apply-2.json: 8/8 already-connected Google
    mailboxes 400'd "from_name" is required" POSTing {"id", "bcc"} to
    /email-accounts/save). The write must hit the DEDICATED update route,
    POST /email-accounts/{id} — never /email-accounts/save — and must
    carry ONLY the field being changed: no from_name, no password, no id
    in the body (the id is in the URL)."""
    calls = []
    reads = {"n": 0}

    def _accounts(**k):
        reads["n"] += 1
        bcc = ("luka+crm@riverwelldata.com",) if reads["n"] > 1 else ()
        return {"a@x.com": Account(email="a@x.com", bcc=bcc, raw={"id": 42, "bcc": ",".join(bcc)})}

    def _request(method, path, body=None, params=None):
        calls.append((method, path, body))
        return {"ok": True}

    p = SmartleadProvider(api_key="test-key", dry_run=False)
    p.accounts = _accounts
    p._request = _request

    p.set_account_bcc("a@x.com", ["luka+crm@riverwelldata.com"])

    check("exactly one write call", len(calls), 1)
    method, path, body = calls[0]
    check("the write is a POST", method, "POST")
    check("the write hits the dedicated update route, by id, never /save",
          path, "/email-accounts/42")
    check("the write body carries ONLY bcc — no from_name, no password, no id",
          body, {"bcc": "luka+crm@riverwelldata.com"})


def test_set_account_bcc_still_raises_when_the_value_does_not_land():
    def _accounts(**k):
        return {"a@x.com": Account(email="a@x.com", bcc=(), raw={"id": 42, "bcc": ""})}

    p = SmartleadProvider(api_key="test-key", dry_run=False)
    p.accounts = _accounts
    p._request = lambda *a, **k: {"ok": True}

    try:
        p.set_account_bcc("a@x.com", ["luka+crm@riverwelldata.com"])
        FAILURES.append("set_account_bcc should raise when the read-back bcc never changed")
    except SmartleadError:
        pass


# ------------------------------------------------------------------ 19c. set_daily_limit

def test_set_daily_limit_uses_the_dedicated_update_route_with_max_email_per_day():
    """`fleet limits`'s write — the SAME dedicated update route
    `set_account_bcc` uses, field `max_email_per_day` per the adopted
    platform-ramp plan."""
    calls = []
    reads = {"n": 0}

    def _accounts(**k):
        reads["n"] += 1
        limit = 7 if reads["n"] > 1 else 5
        return {"a@x.com": Account(email="a@x.com", daily_limit=limit,
                                   raw={"id": 42, "max_email_per_day": limit})}

    def _request(method, path, body=None, params=None):
        calls.append((method, path, body))
        return {"ok": True}

    p = SmartleadProvider(api_key="test-key", dry_run=False)
    p.accounts = _accounts
    p._request = _request

    p.set_daily_limit("a@x.com", 7)

    check("exactly one write call", len(calls), 1)
    method, path, body = calls[0]
    check("the write is a POST", method, "POST")
    check("the write hits the dedicated update route, by id, never /save",
          path, "/email-accounts/42")
    check("the write body carries ONLY max_email_per_day — no other field, no id",
          body, {"max_email_per_day": 7})


def test_set_daily_limit_accepts_either_read_back_field_spelling():
    """The read-back tolerates the value landing under EITHER
    `Account.daily_limit` (`max_email_per_day`, `to_account`'s own
    precedence) or a bare `message_per_day` key — the same
    write-vs-read-name uncertainty `set_account_bcc`'s own bcc/bcc_email
    split already established for this API."""
    def _accounts(**k):
        # daily_limit stays 5 (max_email_per_day never moved) but the raw
        # row now carries message_per_day=7 — the OTHER possible real shape.
        return {"a@x.com": Account(email="a@x.com", daily_limit=5,
                                   raw={"id": 42, "max_email_per_day": 5, "message_per_day": 7})}

    p = SmartleadProvider(api_key="test-key", dry_run=False)
    p.accounts = _accounts
    p._request = lambda *a, **k: {"ok": True}

    try:
        p.set_daily_limit("a@x.com", 7)
    except SmartleadError:
        FAILURES.append("set_daily_limit should accept message_per_day landing "
                        "even when daily_limit itself didn't move")


def test_set_daily_limit_still_raises_when_neither_field_landed():
    def _accounts(**k):
        return {"a@x.com": Account(email="a@x.com", daily_limit=5,
                                   raw={"id": 42, "max_email_per_day": 5})}

    p = SmartleadProvider(api_key="test-key", dry_run=False)
    p.accounts = _accounts
    p._request = lambda *a, **k: {"ok": True}

    try:
        p.set_daily_limit("a@x.com", 7)
        FAILURES.append("set_daily_limit should raise when the read-back limit never changed")
    except SmartleadError:
        pass


# ------------------------------------------------------------------ 20. campaigns_holding

def test_campaigns_holding_parses_a_membership_list():
    membership = fx("leads_by_email.json")
    empty = {"data": []}
    calls = []

    def _request(method, path, body=None, params=None):
        calls.append((method, path, params))
        haystack = f"{path} {params or {}}".lower()
        if "empty@examplepm.com" in haystack:
            return empty
        return membership

    p = SmartleadProvider(api_key="test-key", dry_run=False)
    p._request = _request

    result = p.campaigns_holding(["dana@examplepm.com", "Dana@ExamplePM.com", "empty@examplepm.com"])
    check("campaigns_holding returns STRING ids, BOTH memberships",
          result.get("dana@examplepm.com"), {"4001", "4002"})
    check("an address with no membership is omitted from the result",
          "empty@examplepm.com" in result, False)
    check("exactly one request per unique lowercased address (deduped input)", len(calls), 2)


# ------------------------------------------------------------------ 21. Protocol conformance

FLEET_ONLY_METHODS = ("save_oauth_account", "save_smtp_account", "set_warmup",
                      "warmup_stats", "set_account_bcc")

PROTOCOL_METHODS = ("campaign", "campaigns", "create_campaign", "rename_campaign",
                    "update_campaign", "activate", "set_sequence", "accounts",
                    "assign_accounts", "add_lead", "campaigns_holding", "pause_lead",
                    "unsubscribe_lead", "analytics", "lead_cap", "verify_webhook",
                    "normalise_event")


def test_implements_every_protocol_method():
    p = SmartleadProvider(api_key="", dry_run=True)
    for method in PROTOCOL_METHODS:
        check(f"SmartleadProvider has {method}()",
              hasattr(p, method) and callable(getattr(p, method)), True)
    for attr in ("name", "api_key", "dry_run", "pushes_skipped", "reactivations"):
        check(f"SmartleadProvider has attribute {attr}", hasattr(p, attr), True)
    check("SmartleadProvider.name == 'smartlead'", p.name, "smartlead")

    for extension in FLEET_ONLY_METHODS:
        check(f"SmartleadProvider has fleet-only extension {extension}()",
              hasattr(p, extension) and callable(getattr(p, extension)), True)
        check(f"{extension} is deliberately NOT named on the SendingProvider Protocol",
              hasattr(SendingProvider, extension), False)
    for method in PROTOCOL_METHODS:
        check(f"{method} IS named on the SendingProvider Protocol",
              hasattr(SendingProvider, method), True)


# ------------------------------------------------------------------ 22. backoff on 429

class _FakeResponse:
    """A minimal stand-in for `http.client.HTTPResponse` — a context manager
    with `.headers` and `.read()`, since `_request` does
    `with urllib.request.urlopen(...) as r: r.headers ... r.read()`."""

    def __init__(self, body: bytes, headers=None):
        self._body = body
        self.headers = headers or {}

    def read(self):
        return self._body

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def test_backoff_on_429():
    sleeps: list[float] = []
    attempts = {"n": 0}
    real_urlopen = urllib.request.urlopen

    def fake_urlopen(req, timeout=None):
        attempts["n"] += 1
        if attempts["n"] <= 2:
            raise urllib.error.HTTPError(
                getattr(req, "full_url", "https://server.smartlead.ai/api/v1/campaigns"),
                429, "Too Many Requests", {}, None)
        return _FakeResponse(b'{"ok": true}')

    p = SmartleadProvider(api_key="test-key", dry_run=False, max_retries=6,
                           sleep=lambda s: sleeps.append(s))
    urllib.request.urlopen = fake_urlopen
    try:
        result = p._request("GET", "/campaigns")
    finally:
        urllib.request.urlopen = real_urlopen

    check("the call eventually succeeded", result is not None, True)
    check("sleep was called twice (two 429s before success)", len(sleeps), 2)
    check("sleep values increase (exponential backoff)", sleeps[1] > sleeps[0], True)
    check("max_retries is a constructor argument, not a buried literal",
          "max_retries" in inspect.signature(SmartleadProvider.__init__).parameters, True)



def _with_urlopen(fake, fn):
    real = urllib.request.urlopen
    urllib.request.urlopen = fake
    try:
        return fn()
    finally:
        urllib.request.urlopen = real


def test_get_retries_network_errors_and_5xx():
    """2026-10-12: one timed-out warm-up read killed three dispatches. A GET
    backs off and retries on a timeout, a dropped connection or a 5xx."""
    for label, failure in (
            ("timeout", lambda req: TimeoutError("timed out")),
            ("dropped connection", lambda req: urllib.error.URLError("connection reset")),
            ("503", lambda req: urllib.error.HTTPError(req.full_url, 503, "Unavailable", {}, None))):
        sleeps: list[float] = []
        attempts = {"n": 0}

        def fake(req, timeout=None, failure=failure):
            attempts["n"] += 1
            if attempts["n"] <= 2:
                raise failure(req)
            return _FakeResponse(b'{"ok": true}')

        p = SmartleadProvider(api_key="test-key", dry_run=False, sleep=lambda s: sleeps.append(s))
        got = _with_urlopen(fake, lambda: p._request("GET", "/email-accounts/1/warmup-stats"))
        check(f"GET survives two {label}s", got, {"ok": True})
        check(f"GET {label}: two backoff sleeps", len(sleeps), 2)


def test_get_network_error_exhausted_raises_smartlead_error():
    def fake(req, timeout=None):
        raise TimeoutError("timed out")
    p = SmartleadProvider(api_key="secret-key-xyz", dry_run=False, max_retries=2, sleep=lambda s: None)
    try:
        _with_urlopen(fake, lambda: p._request("GET", "/email-accounts/"))
        check("exhausted GET raises", "no raise", "SmartleadError")
    except SmartleadError as e:
        check("exhausted GET raises SmartleadError (callers' own handling applies)", True, True)
        check("the error never carries the api key", "secret-key-xyz" in str(e), False)


def test_writes_are_never_retried_on_network_errors_or_5xx():
    """A POST that timed out or 5xx'd may have landed: a retry could push twice."""
    for label, failure, want in (
            ("timeout", lambda req: TimeoutError("timed out"), TimeoutError),
            ("503", lambda req: urllib.error.HTTPError(req.full_url, 503, "Unavailable", {}, None),
             SmartleadError)):
        attempts = {"n": 0}

        def fake(req, timeout=None, failure=failure):
            attempts["n"] += 1
            raise failure(req)

        p = SmartleadProvider(api_key="test-key", dry_run=False, sleep=lambda s: None)
        try:
            _with_urlopen(fake, lambda: p._request("POST", "/campaigns/1/leads", {"lead_list": []}))
            check(f"POST {label} raises", "no raise", want.__name__)
        except want:
            check(f"POST {label}: raised {want.__name__}", True, True)
        check(f"POST {label}: exactly one attempt", attempts["n"], 1)


def test_write_with_a_non_json_2xx_body_returns_ok_raw():
    """2026-10-27, DS4 step 8: `DELETE /campaigns/{cid}/leads/{id}` answered
    200 'Lead deleted' (plain text). The delete LANDED, but `_request`
    raised JSONDecodeError, so `unpush` never set the enrollment to Never
    sent. A write with a non-JSON 2xx body now returns ok/raw."""
    calls = []

    def fake(req, timeout=None):
        calls.append(req.get_method())
        if req.get_method() == "GET":
            return _FakeResponse(b'{"data": [{"id": 555, "email": "bob@examplepm.com"}]}')
        return _FakeResponse(b"Lead deleted")

    p = SmartleadProvider(api_key="test-key", dry_run=False, sleep=lambda s: None)
    try:
        got = _with_urlopen(fake, lambda: p._request("DELETE", "/campaigns/cid-1/leads/555"))
    except Exception as e:      # noqa: BLE001 - the regression IS a raise
        got = f"raised {type(e).__name__}"
    check("DELETE with a plain-text 200 returns ok/raw", got, {"ok": True, "raw": "Lead deleted"})

    calls.clear()
    try:
        deleted = _with_urlopen(fake, lambda: p.delete_lead("cid-1", "bob@examplepm.com"))
    except Exception as e:      # noqa: BLE001
        deleted = f"raised {type(e).__name__}"
    check("delete_lead returns True on a plain-text 200", deleted, True)
    check("delete_lead made exactly one DELETE (no retry)", calls, ["GET", "DELETE"])

    # Every write method, a long body capped at 500 chars, and the key
    # scrubbed if a vendor page ever echoes the request URL.
    long_body = ("x" * 600).encode()
    for method in ("POST", "PATCH", "PUT", "DELETE"):
        try:
            r = _with_urlopen(lambda req, timeout=None: _FakeResponse(long_body),
                              lambda: p._request(method, "/campaigns/1/leads", {"a": 1}))
            got = (r.get("ok"), len(r.get("raw", "")))
        except Exception as e:      # noqa: BLE001
            got = f"raised {type(e).__name__}"
        check(f"{method} non-JSON body capped at 500 chars", got, (True, 500))
    echoed = b"<html>see https://server.smartlead.ai/api/v1/x?api_key=test-key</html>"
    try:
        r = _with_urlopen(lambda req, timeout=None: _FakeResponse(echoed),
                          lambda: p._request("POST", "/campaigns/1/status", {"status": "PAUSED"}))
        leaked = "test-key" in r["raw"]
    except Exception as e:      # noqa: BLE001
        leaked = f"raised {type(e).__name__}"
    check("the key never appears in a write's raw text", leaked, False)


def test_get_with_a_non_json_2xx_body_raises_redacted_smartlead_error():
    """A GET has no usable answer without JSON: it fails loudly, as a
    SmartleadError naming the path and status, never the key."""
    resp = _FakeResponse(b"<html>gateway says hi, api_key=test-key</html>")
    resp.status = 200
    p = SmartleadProvider(api_key="test-key", dry_run=False, sleep=lambda s: None)
    try:
        _with_urlopen(lambda req, timeout=None: resp,
                      lambda: p._request("GET", "/campaigns/9/leads", params={"limit": 1}))
        check("GET non-JSON 200 raises", "no raise", "SmartleadError")
    except SmartleadError as e:
        msg = str(e)
        check("the error names the path", "/campaigns/9/leads" in msg, True)
        check("the error names the status", "-> 200" in msg, True)
        check("the error never carries the key", "test-key" in msg, False)
        check("the key is shown redacted", "api_key=***" in msg, True)
    except Exception as e:      # noqa: BLE001
        check("GET non-JSON 200 raises SmartleadError", type(e).__name__, "SmartleadError")


def test_empty_and_json_2xx_bodies_are_unchanged():
    p = SmartleadProvider(api_key="test-key", dry_run=False, sleep=lambda s: None)
    for method in ("GET", "POST", "DELETE"):
        got = _with_urlopen(lambda req, timeout=None: _FakeResponse(b""),
                            lambda: p._request(method, "/campaigns/1"))
        check(f"{method} empty 2xx body returns {{}}", got, {})
    got = _with_urlopen(lambda req, timeout=None: _FakeResponse(b'{"id": 7, "name": "c"}'),
                        lambda: p._request("POST", "/campaigns/create", {"name": "c"}))
    check("a JSON dict body is returned as parsed", got, {"id": 7, "name": "c"})
    got = _with_urlopen(lambda req, timeout=None: _FakeResponse(b'[{"id": 1}, {"id": 2}]'),
                        lambda: p._request("GET", "/campaigns"))
    check("a bare JSON list is returned as parsed", got, [{"id": 1}, {"id": 2}])


# ---------------------------------------------------------------- run all

def test_enrich_warmup():
    """Live warmup-stats body has no days/reputation; they come from the account row."""
    from datetime import date
    live = json.load(open(os.path.join(FIXTURES_DIR, "warmup_stats_live.json")))
    raw = {"id": 23437544, "warmup_details": {"warmup_created_at": "2026-09-17T20:11:30.666Z", "warmup_reputation": "0%"}}
    out = smartlead.enrich_warmup(raw, live, today=date(2026, 10, 2))
    check("days_in_warmup derived from warmup_created_at", out["days_in_warmup"], 15)
    check("warmup_reputation copied from warmup_details", out["warmup_reputation"], "0%")
    check("stats counts untouched", out["sent_count"], "0")
    kept = smartlead.enrich_warmup(raw, {"days_in_warmup": 21, "warmup_reputation": "95%"}, today=date(2026, 10, 2))
    check("explicit days never overridden", kept["days_in_warmup"], 21)
    check("explicit reputation never overridden", kept["warmup_reputation"], "95%")
    check("error bodies pass through", smartlead.enrich_warmup(raw, {"error": "x"}), {"error": "x"})
    check("None passes through", smartlead.enrich_warmup(raw, None), None)
    check("no created_at -> no days", "days_in_warmup" in (smartlead.enrich_warmup({"id": 1}, dict(live)) or {}), False)


TESTS = (
    test_html_custom_fields_constant,
    test_html_field_paragraphs_and_line_breaks,
    test_html_field_escapes_and_never_quotes,
    test_html_field_matches_referrals_to_field_byte_for_byte,
    test_lead_body_html_converts_only_the_3_email_fields,
    test_lead_body_html_conversion_skips_a_blank_or_missing_email_field,
    test_lead_body_html_ready_keeps_prebuilt_html,
    test_resume_lead_dry_run_or_no_key_short_circuits_true,
    test_resume_lead_resolves_the_id_then_posts_resume,
    test_resume_lead_false_when_the_lead_cannot_be_resolved,
    test_delete_lead_dry_run_or_no_key_short_circuits_true,
    test_delete_lead_resolves_the_id_then_deletes,
    test_delete_lead_false_when_the_lead_cannot_be_resolved,
    test_resume_lead_and_pause_lead_use_the_sibling_endpoint_shape,
    test_lead_status_counts_pages_and_counts_by_status,
    test_lead_status_counts_reads_campaign_lead_map_when_present,
    test_enrich_warmup,
    test_no_network_guard,
    test_module_never_logs_a_built_url,
    test_smoke_has_no_apply_flag,
    test_delay_inversion_is_exact,
    test_campaign_assembly,
    test_build_sequences_payload_multi_variant_shape,
    test_build_sequences_payload_single_variant_keeps_old_shape,
    test_build_sequences_payload_write_then_read_round_trips,
    test_build_sequences_payload_in_place_ids,
    test_ai_categorisation_options_routes_and_verifies,
    test_schedule_parses_the_live_nested_shape,
    test_current_schedule_for_write_translates_read_names_to_write_names,
    test_post_full_schedule_merges_and_refuses_when_timezone_is_still_missing,
    test_post_full_schedule_requires_days_of_the_week_too,
    test_schedule_verification_uses_the_nested_read_shape_not_the_raw_write_names,
    test_campaign_bcc_is_an_intersection_not_a_union,
    test_account_remap,
    test_accounts_cache_is_keyed_by_warmup_stats,
    test_status_word_every_documented_string,
    test_add_lead_payload_shape,
    test_add_lead_never_truncates_custom_fields,
    test_custom_fields_landed_counts_the_readback_not_the_push,
    test_lead_cap_arithmetic,
    test_analytics_row_shape,
    test_verify_webhook,
    test_normalise_event_every_name_and_alias,
    test_identity_is_the_enrolled_address_first,
    test_enrollment_keys,
    test_first_email_sent_is_refused,
    test_ignored_events_return_none,
    test_unmapped_category_returns_none,
    test_never_produces_campaign_completed,
    test_event_id_from_x_request_id,
    test_categories_stub,
    test_update_campaign_refuses_status_and_routes_fields,
    test_activate_is_the_only_status_write,
    test_activate_resumes_even_when_apply_change_raises,
    test_rename_is_readback_proven,
    test_assign_accounts_verifies_and_refuses_unknown_emails,
    test_set_account_bcc_uses_the_dedicated_update_route_not_save,
    test_set_account_bcc_still_raises_when_the_value_does_not_land,
    test_set_daily_limit_uses_the_dedicated_update_route_with_max_email_per_day,
    test_set_daily_limit_accepts_either_read_back_field_spelling,
    test_set_daily_limit_still_raises_when_neither_field_landed,
    test_campaigns_holding_parses_a_membership_list,
    test_implements_every_protocol_method,
    test_backoff_on_429,
    test_get_retries_network_errors_and_5xx,
    test_get_network_error_exhausted_raises_smartlead_error,
    test_writes_are_never_retried_on_network_errors_or_5xx,
    test_write_with_a_non_json_2xx_body_returns_ok_raw,
    test_get_with_a_non_json_2xx_body_raises_redacted_smartlead_error,
    test_empty_and_json_2xx_bodies_are_unchanged,
)


def main(argv: list[str] | None = None) -> int:
    for fn in TESTS:
        fn()

    if FAILURES:
        print(f"{len(FAILURES)} FAILED\n")
        for f in FAILURES:
            print(f"  - {f}\n")
        return 1
    print(f"all {len(TESTS)} smartlead (WP11) tests passed")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
