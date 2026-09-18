"""
Tests for `fleet_order.py` — fixtures only, from
`tools/ingest/fixtures/fleet_order/`. No test in this module reaches a live
vendor: `_FakeCF` and `_FakeIK` implement plain-object fakes exposing just
the methods each stage function calls, exactly `test_inboxkit_export.py`'s
own `_FakeClient` precedent (a fake handed straight to the stage function or
to `run_order`, never a mocked `urllib`).

Harness shape copied from `test_fleet.py`/`test_inboxkit_export.py`: a
module-level `check(label, got, want)` collecting into a `FAILURES` list, a
`TESTS` tuple, and `main()` that runs every test and returns 1 if anything
failed.

    python3 -m tools.ingest.test_fleet_order
"""
from __future__ import annotations

import contextlib
import io
import json
import os
import tempfile

from .fleet_order import (
    InboxKitError,
    apex_and_www,
    build_redirect_rules,
    dmarc_policy,
    merge_token_zone_resources,
    missing_a_records,
    missing_redirect_rules,
    rewrite_dmarc_policy,
    run_order,
    stage_await,
    stage_buy,
    stage_check,
    stage_connect,
    stage_dmarc,
    stage_register,
    stage_token,
    stage_zone,
    validate_plan,
    _chunks,
    _token_zone_ids,
)
from .ledger import Ledger
from .reasons import ORDER_FLAGS, ORDER_REASONS, ORDER_STAGES

FAILURES: list[str] = []

FIXTURES_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures", "fleet_order")


def _fixture(name: str) -> dict:
    with open(os.path.join(FIXTURES_DIR, name)) as f:
        return json.load(f)


def check(label: str, got, want) -> None:
    if got != want:
        FAILURES.append(f"{label}\n     got  {got!r}\n     want {want!r}")


# ══════════════════════════════════════════════════════════════ fakes

class _FakeCF:
    """Plain object exposing exactly `CloudflareClient`'s own method
    surface. `zones`/`dns_records`/`ruleset`/`tokens` are pre-seeded state;
    `created_records`/`updated_records`/`created_rulesets`/`updated_rulesets`/
    `created_tokens`/`updated_tokens` are call logs a test can assert on."""

    def __init__(self, *, domain_check_resp=None, zones=None, dns_records=None,
                 ruleset=None, tokens=None, register_resp=None):
        self.domain_check_resp = domain_check_resp or {"result": {"domains": []}}
        self.zones = zones or {}
        self.dns_records = dns_records or {}
        self.ruleset = ruleset or {}
        self.tokens = tokens if tokens is not None else []
        self.register_resp = register_resp or {}
        self.created_records: list[tuple] = []
        self.updated_records: list[tuple] = []
        self.created_rulesets: list[tuple] = []
        self.updated_rulesets: list[tuple] = []
        self.created_tokens: list[tuple] = []
        self.updated_tokens: list[tuple] = []

    def domain_check(self, domains):
        return self.domain_check_resp

    def get_zone(self, domain_name):
        return self.zones.get(domain_name)

    def list_dns_records(self, zone_id, *, type_=None, name=None):
        records = self.dns_records.get(zone_id, [])
        out = list(records)
        if type_:
            out = [r for r in out if r.get("type") == type_]
        if name:
            out = [r for r in out if r.get("name") == name]
        return out

    def create_dns_record(self, zone_id, *, type_, name, content, proxied=True, ttl=1):
        rec = {"id": f"rec-{len(self.created_records)}", "type": type_, "name": name, "content": content}
        self.created_records.append((zone_id, rec))
        self.dns_records.setdefault(zone_id, []).append(rec)
        return rec

    def update_dns_record(self, zone_id, record_id, *, type_, name, content, ttl=None):
        self.updated_records.append((zone_id, record_id, content))
        return {"id": record_id, "content": content}

    def get_redirect_ruleset(self, zone_id):
        return self.ruleset.get(zone_id)

    def create_redirect_ruleset(self, zone_id, rules, *, name="fleet_order redirects"):
        self.created_rulesets.append((zone_id, rules))
        return {"result": {"id": "rs-new", "rules": rules}}

    def put_redirect_ruleset(self, zone_id, rules, *, name="fleet_order redirects"):
        self.updated_rulesets.append((zone_id, rules))
        return {"result": {"id": "rs-existing", "rules": rules}}

    def list_tokens(self):
        return self.tokens

    def update_token(self, token_id, *, name, policies):
        self.updated_tokens.append((token_id, policies))
        return {"result": {"id": token_id, "policies": policies}}

    def create_token(self, *, name, policies):
        self.created_tokens.append((name, policies))
        return {"result": {"id": "new-token-id", "value": "cf-fake-new-token-value"}}

    def register_domain(self, domain_name, *, auto_renew=True, privacy_mode="redaction"):
        resp = self.register_resp.get(domain_name)
        if isinstance(resp, Exception):
            raise resp
        return resp


class _FakeIK:
    """Plain object exposing exactly `OrderInboxKitClient`'s own method
    surface used by the stages (never `show_credentials`/`list_mailboxes` —
    those belong to `inboxkit_export.py`'s own tests)."""

    def __init__(self, *, cf_domains_resp=None, connect_resp=None, wallet_resp=None,
                 buy_resp=None, mailboxes_by_domain=None, raise_list=None, raise_connect=None,
                 raise_buy=None, raise_wallet=None):
        self.cf_domains_resp = cf_domains_resp or {"domains": []}
        self.connect_resp = connect_resp or {"domains": [], "results": []}
        self.wallet_resp = wallet_resp or {"credits_remaining": 1000}
        self.buy_resp = buy_resp or {"error": False}
        self.mailboxes_by_domain = mailboxes_by_domain or {}
        self.raise_list = raise_list
        self.raise_connect = raise_connect
        self.raise_buy = raise_buy
        self.raise_wallet = raise_wallet
        self.buy_calls: list[list[dict]] = []
        self.wallet_calls = 0
        self.list_mailboxes_calls: list[str] = []
        self.connect_calls: list[list[str]] = []

    def list_cloudflare_domains(self, *, page=1, limit=100):
        if self.raise_list:
            raise self.raise_list
        return self.cf_domains_resp

    def connect_cloudflare_domains(self, *, api_token, domains):
        self.connect_calls.append(list(domains))
        if self.raise_connect:
            raise self.raise_connect
        return self.connect_resp

    def buy_mailboxes(self, *, mailboxes, use_wallet_balance=True):
        if self.raise_buy:
            raise self.raise_buy
        self.buy_calls.append(mailboxes)
        return self.buy_resp

    def get_wallet(self):
        self.wallet_calls += 1
        if self.raise_wallet:
            raise self.raise_wallet
        return self.wallet_resp

    def list_mailboxes_for_domain(self, domain, *, page=1, limit=50):
        self.list_mailboxes_calls.append(domain)
        return self.mailboxes_by_domain.get(domain, {"mailboxes": []})


def _new_ledger() -> Ledger:
    return Ledger("fleet_order", vocabulary=ORDER_REASONS, flag_vocabulary=ORDER_FLAGS)


def _rows_for(names: list[str]) -> dict:
    from .fleet_order import COLUMNS
    rows = {}
    for name in names:
        rows[name] = {col: None for col in COLUMNS}
        rows[name]["domain"] = name
    return rows


def _stage(report: dict, name: str) -> dict:
    for s in report["stages"]:
        if s["name"] == name:
            return s
    raise AssertionError(f"no stage {name!r} in report")


# ══════════════════════════════════════════════════════════════ validate_plan

def test_validate_plan_accepts_a_well_formed_plan():
    plan = {
        "batch": "b1", "redirect_to": "https://naironai.com/", "daily_limit": 10,
        "domains": [{"name": "ok.com", "platform": "google",
                     "mailboxes": [{"username": "luka", "first_name": "Luka", "last_name": "Eric"}]}],
    }
    check("valid plan has no problems", validate_plan(plan), [])


def test_validate_plan_rejects_bad_platform():
    plan = {"batch": "b", "redirect_to": "https://x.com/",
            "domains": [{"name": "a.com", "platform": "aol",
                         "mailboxes": [{"username": "a", "first_name": "A", "last_name": "B"}]}]}
    problems = validate_plan(plan)
    check("flags bad platform", any("platform" in p for p in problems), True)


def test_validate_plan_rejects_over_mailbox_cap():
    mailboxes = [{"username": f"u{i}", "first_name": "A", "last_name": "B"} for i in range(6)]
    plan = {"batch": "b", "redirect_to": "https://x.com/",
            "domains": [{"name": "a.com", "platform": "google", "mailboxes": mailboxes}]}
    problems = validate_plan(plan)
    check("flags over-cap mailboxes", any("cap" in p for p in problems), True)


def test_validate_plan_rejects_duplicate_domain():
    plan = {"batch": "b", "redirect_to": "https://x.com/",
            "domains": [
                {"name": "dup.com", "platform": "google",
                 "mailboxes": [{"username": "a", "first_name": "A", "last_name": "B"}]},
                {"name": "DUP.com", "platform": "google",
                 "mailboxes": [{"username": "b", "first_name": "A", "last_name": "B"}]},
            ]}
    problems = validate_plan(plan)
    check("flags duplicate domain (case-insensitive)", any("duplicate domain" in p for p in problems), True)


def test_validate_plan_rejects_duplicate_username_on_same_domain():
    plan = {"batch": "b", "redirect_to": "https://x.com/",
            "domains": [{"name": "a.com", "platform": "google",
                         "mailboxes": [{"username": "luka", "first_name": "A", "last_name": "B"},
                                       {"username": "Luka", "first_name": "C", "last_name": "D"}]}]}
    problems = validate_plan(plan)
    check("flags duplicate username", any("duplicate username" in p for p in problems), True)


def test_validate_plan_rejects_bad_username_charset():
    plan = {"batch": "b", "redirect_to": "https://x.com/",
            "domains": [{"name": "a.com", "platform": "google",
                         "mailboxes": [{"username": "luka!eric", "first_name": "A", "last_name": "B"}]}]}
    problems = validate_plan(plan)
    check("flags bad username charset", any("invalid characters" in p for p in problems), True)


def test_validate_plan_rejects_missing_redirect_to():
    plan = {"batch": "b", "redirect_to": "not-a-url",
            "domains": [{"name": "a.com", "platform": "google",
                         "mailboxes": [{"username": "a", "first_name": "A", "last_name": "B"}]}]}
    problems = validate_plan(plan)
    check("flags bad redirect_to", any("redirect_to" in p for p in problems), True)


def test_validate_plan_rejects_empty_domains_list():
    plan = {"batch": "b", "redirect_to": "https://x.com/", "domains": []}
    problems = validate_plan(plan)
    check("flags empty domains", any("domains" in p for p in problems), True)


# ══════════════════════════════════════════════════════════════ dmarc (pure)

def test_dmarc_policy_extracts_p_tag():
    check("extracts p tag", dmarc_policy("v=DMARC1; p=reject; pct=100"), "reject")


def test_dmarc_policy_none_when_absent():
    check("no p tag -> None", dmarc_policy("v=DMARC1; rua=mailto:x@y.com"), None)


def test_dmarc_policy_never_confused_by_sp_tag():
    check("sp tag never mistaken for p tag",
          dmarc_policy("v=DMARC1; p=reject; sp=quarantine"), "reject")


def test_rewrite_dmarc_policy_matches_pilot_fixture_exactly():
    # Exact strings recorded live, tools/ingest/runs/2026-09-18-pilot-dmarc-none.json
    check("getnairon.com before->after",
          rewrite_dmarc_policy("v=DMARC1; p=reject; pct=100; rua=mailto:dmarcrua@getnairon.c"),
          "v=DMARC1; p=none; pct=100; rua=mailto:dmarcrua@getnairon.c")
    check("naironhq.com before->after",
          rewrite_dmarc_policy("v=DMARC1; p=reject; pct=100; rua=mailto:domainreports@nairon"),
          "v=DMARC1; p=none; pct=100; rua=mailto:domainreports@nairon")
    check("naironteam.com before->after",
          rewrite_dmarc_policy("v=DMARC1; p=reject; pct=100; rua=mailto:dmarcintel@nairontea"),
          "v=DMARC1; p=none; pct=100; rua=mailto:dmarcintel@nairontea")


def test_rewrite_dmarc_policy_never_touches_sp_tag():
    check("sp tag survives untouched",
          rewrite_dmarc_policy("v=DMARC1; p=reject; sp=quarantine; rua=mailto:x@y.com"),
          "v=DMARC1; p=none; sp=quarantine; rua=mailto:x@y.com")


def test_rewrite_dmarc_policy_no_p_tag_returns_unchanged():
    check("no p tag -> unchanged",
          rewrite_dmarc_policy("v=DMARC1; rua=mailto:x@y.com"), "v=DMARC1; rua=mailto:x@y.com")


# ══════════════════════════════════════════════════════════════ zone/redirect (pure)

def test_apex_and_www():
    check("apex/www pair", apex_and_www("example.com"), ("example.com", "www.example.com"))


def test_missing_a_records_both_missing():
    check("both missing", missing_a_records([], "a.com", "www.a.com"), ["a.com", "www.a.com"])


def test_missing_a_records_one_present():
    existing = [{"type": "A", "name": "a.com"}]
    check("only www missing", missing_a_records(existing, "a.com", "www.a.com"), ["www.a.com"])


def test_missing_redirect_rules_none_missing():
    apex, www = "a.com", "www.a.com"
    existing = [{"ref": f"fleet-order-redirect-{apex}"}, {"ref": f"fleet-order-redirect-{www}"}]
    check("none missing", missing_redirect_rules(existing, apex, www), [])


def test_build_redirect_rules_refs_and_status_code():
    rules = build_redirect_rules("a.com", "www.a.com", "https://dest.com/")
    check("two rules", len(rules), 2)
    check("apex ref", rules[0]["ref"], "fleet-order-redirect-a.com")
    check("301 redirect", rules[0]["action_parameters"]["from_value"]["status_code"], 301)


# ══════════════════════════════════════════════════════════════ token merge (pure)

def test_token_zone_ids_extracts_prefixed_keys():
    token = {"policies": [{"resources": {"com.cloudflare.api.account.zone.z1": "*", "other": "*"}}]}
    check("extracts only zone-prefixed ids", _token_zone_ids(token), {"z1"})


def test_merge_token_zone_resources_adds_new_zone_reusing_value():
    policies = [{"resources": {"com.cloudflare.api.account.zone.z1": "*"}}]
    merged = merge_token_zone_resources(policies, {"z2"})
    check("original untouched (pure)", "com.cloudflare.api.account.zone.z2" in policies[0]["resources"], False)
    check("new zone added with same value", merged[0]["resources"]["com.cloudflare.api.account.zone.z2"], "*")
    check("old zone kept", merged[0]["resources"]["com.cloudflare.api.account.zone.z1"], "*")


def test_merge_token_zone_resources_empty_policies_builds_one():
    merged = merge_token_zone_resources([], {"z1"})
    check("one policy built", len(merged), 1)
    check("carries the zone", "com.cloudflare.api.account.zone.z1" in merged[0]["resources"], True)


def test_chunks_splits_by_n():
    check("chunks of 2", list(_chunks([1, 2, 3, 4, 5], 2)), [[1, 2], [3, 4], [5]])


# ══════════════════════════════════════════════════════════════ stage_check

def test_stage_check_passes_registrable_stops_unregistrable():
    resp = _fixture("domain_check_mixed.json")
    cf = _FakeCF(domain_check_resp=resp)
    names = ["naironhub-order-fixture.com", "google.com"]
    rows = _rows_for(names)
    led = _new_ledger()
    survivors = stage_check(cf, led, names, rows)
    check("only the registrable one survives", survivors, ["naironhub-order-fixture.com"])
    check("unregistrable stopped with reason", rows["google.com"]["registrable"],
          "false (domain_unavailable)")
    led.balance()  # raises if unbalanced


# ══════════════════════════════════════════════════════════════ stage_register

def test_stage_register_already_registered_is_idempotent_skip():
    cf = _FakeCF(zones={"a.com": {"id": "z1", "status": "active"}})
    rows = _rows_for(["a.com"])
    led = _new_ledger()
    survivors = stage_register(cf, led, ["a.com"], rows, apply_=True)
    check("passes without ever calling register", survivors, ["a.com"])
    check("marked already", rows["a.com"]["registered"], "already")
    check("register_domain never called", cf.register_resp, {})


def test_stage_register_dry_run_previews_without_writing():
    cf = _FakeCF(zones={"a.com": None})
    rows = _rows_for(["a.com"])
    led = _new_ledger()
    survivors = stage_register(cf, led, ["a.com"], rows, apply_=False)
    check("dry run still passes (preview)", survivors, ["a.com"])
    check("preview text", rows["a.com"]["registered"], "would register")


def test_stage_register_apply_success():
    resp = _fixture("register_succeeded.json")
    cf = _FakeCF(zones={"naironhub-order-fixture.com": None},
                 register_resp={"naironhub-order-fixture.com": resp})
    rows = _rows_for(["naironhub-order-fixture.com"])
    led = _new_ledger()
    survivors = stage_register(cf, led, ["naironhub-order-fixture.com"], rows, apply_=True)
    check("registered domain passes", survivors, ["naironhub-order-fixture.com"])
    check("marked registered", rows["naironhub-order-fixture.com"]["registered"], "registered")


def test_stage_register_apply_failure_matches_pilot_billing_quote():
    # Reproduces the pilot's own first attempt EXACTLY:
    # success:true at the envelope, result.state:'failed'.
    resp = _fixture("register_failed_billing.json")
    cf = _FakeCF(zones={"naironhub-order-fixture.com": None},
                 register_resp={"naironhub-order-fixture.com": resp})
    rows = _rows_for(["naironhub-order-fixture.com"])
    led = _new_ledger()
    survivors = stage_register(cf, led, ["naironhub-order-fixture.com"], rows, apply_=True)
    check("failed domain does not survive", survivors, [])
    stage = led._stages["register"]
    check("stopped with the vendor message verbatim", stage._stopped[0].detail, "Failed to create a quote")
    check("stopped reason", stage._stopped[0].reason, "order:register_failed")


# ══════════════════════════════════════════════════════════════ stage_zone

def test_stage_zone_already_ready_skips_all_writes():
    apex, www = "ready.com", "www.ready.com"
    cf = _FakeCF(
        zones={apex: {"id": "z1", "status": "active"}},
        dns_records={"z1": [{"type": "A", "name": apex}, {"type": "A", "name": www}]},
        ruleset={"z1": {"rules": [{"ref": f"fleet-order-redirect-{apex}"},
                                   {"ref": f"fleet-order-redirect-{www}"}]}},
    )
    rows = _rows_for([apex])
    led = _new_ledger()
    survivors = stage_zone(cf, led, [apex], rows, redirect_to="https://dest.com/", apply_=True)
    check("passes", survivors, [apex])
    check("marked already", rows[apex]["redirect"], "already")
    check("no records created", cf.created_records, [])
    check("no rulesets created", cf.created_rulesets, [])


def test_stage_zone_dry_run_previews_missing_pieces_without_writing():
    cf = _FakeCF(zones={"dry.com": {"id": "z2", "status": "active"}})
    rows = _rows_for(["dry.com"])
    led = _new_ledger()
    survivors = stage_zone(cf, led, ["dry.com"], rows, redirect_to="https://dest.com/", apply_=False)
    check("dry run passes", survivors, ["dry.com"])
    check("preview text", rows["dry.com"]["redirect"], "would create")
    check("nothing written", cf.created_records, [])


def test_stage_zone_apply_creates_missing_records_and_ruleset():
    cf = _FakeCF(zones={"apply-zone.com": {"id": "z-apply", "status": "active"}})
    rows = _rows_for(["apply-zone.com"])
    led = _new_ledger()
    survivors = stage_zone(cf, led, ["apply-zone.com"], rows, redirect_to="https://dest.com/",
                            apply_=True, sleep=lambda s: None)
    check("passes", survivors, ["apply-zone.com"])
    check("created both A records", len(cf.created_records), 2)
    check("created one ruleset (none existed)", len(cf.created_rulesets), 1)
    check("ruleset carries both rules", len(cf.created_rulesets[0][1]), 2)


def test_stage_zone_never_active_stops():
    cf = _FakeCF(zones={"pending.com": {"id": "z3", "status": "pending"}})
    rows = _rows_for(["pending.com"])
    led = _new_ledger()
    survivors = stage_zone(cf, led, ["pending.com"], rows, redirect_to="https://dest.com/",
                            apply_=False)
    check("dry run zone-not-active still stops (never active)", survivors, [])
    check("reason", rows["pending.com"]["zone"], "not active (pending)")


# ══════════════════════════════════════════════════════════════ stage_token

def test_stage_token_already_covers():
    tokens = _fixture("tokens_list.json")["result"]
    cf = _FakeCF(tokens=tokens)
    rows = _rows_for(["a.com"])
    rows["a.com"]["_zone_id"] = "zone-getnairon"
    led = _new_ledger()
    survivors = stage_token(cf, led, ["a.com"], rows, apply_=False)
    check("passes", survivors, ["a.com"])
    check("already covers", rows["a.com"]["token"], "already covers")
    check("no token update attempted", cf.updated_tokens, [])


def test_stage_token_dry_run_would_extend():
    tokens = _fixture("tokens_list.json")["result"]
    cf = _FakeCF(tokens=tokens)
    rows = _rows_for(["b.com"])
    rows["b.com"]["_zone_id"] = "zone-new-one"
    led = _new_ledger()
    survivors = stage_token(cf, led, ["b.com"], rows, apply_=False)
    check("dry run passes", survivors, ["b.com"])
    check("preview text", rows["b.com"]["token"], "would extend")
    check("no write happened", cf.updated_tokens, [])


def test_stage_token_apply_extends_existing():
    tokens = _fixture("tokens_list.json")["result"]
    cf = _FakeCF(tokens=tokens)
    rows = _rows_for(["c.com"])
    rows["c.com"]["_zone_id"] = "zone-new-two"
    led = _new_ledger()
    survivors = stage_token(cf, led, ["c.com"], rows, apply_=True)
    check("passes", survivors, ["c.com"])
    check("one PUT issued", len(cf.updated_tokens), 1)
    check("new zone landed in the resent policy",
          "com.cloudflare.api.account.zone.zone-new-two" in cf.updated_tokens[0][1][0]["resources"], True)


# ══════════════════════════════════════════════════════════════ stage_connect

def test_stage_connect_already_connected_skips():
    ik = _FakeIK(cf_domains_resp=_fixture("cloudflare_domains_list.json"))
    rows = _rows_for(["already-connected-fixture.com"])
    led = _new_ledger()
    survivors = stage_connect(None, ik, led, ["already-connected-fixture.com"], rows, apply_=True)
    check("passes without calling connect", survivors, ["already-connected-fixture.com"])
    check("marked already", rows["already-connected-fixture.com"]["connected"], "already")
    check("connect never called", ik.connect_calls, [])


def test_stage_connect_dry_run_previews():
    ik = _FakeIK()
    rows = _rows_for(["new.com"])
    led = _new_ledger()
    survivors = stage_connect(None, ik, led, ["new.com"], rows, apply_=False)
    check("dry run passes", survivors, ["new.com"])
    check("preview text", rows["new.com"]["connected"], "would connect")
    check("connect never called", ik.connect_calls, [])


def test_stage_connect_apply_success():
    prior = os.environ.get("CLOUDFLARE_INBOXKIT_TOKEN")
    os.environ["CLOUDFLARE_INBOXKIT_TOKEN"] = "fixture-scoped-token-never-real"
    try:
        ik = _FakeIK(connect_resp=_fixture("connect_response.json"))
        rows = _rows_for(["naironhub-order-fixture.com"])
        led = _new_ledger()
        survivors = stage_connect(None, ik, led, ["naironhub-order-fixture.com"], rows, apply_=True)
        check("connected domain passes", survivors, ["naironhub-order-fixture.com"])
        check("marked connected", rows["naironhub-order-fixture.com"]["connected"], "connected")
    finally:
        if prior is None:
            os.environ.pop("CLOUDFLARE_INBOXKIT_TOKEN", None)
        else:
            os.environ["CLOUDFLARE_INBOXKIT_TOKEN"] = prior


# ══════════════════════════════════════════════════════════════ stage_buy

def test_stage_buy_insufficient_credits_stops_whole_stage_before_any_call():
    ik = _FakeIK(wallet_resp=_fixture("wallet_insufficient.json"),
                 mailboxes_by_domain={"buy1.com": {"mailboxes": []}})
    domains_cfg = {"buy1.com": {"mailboxes": [{"username": "a", "first_name": "A", "last_name": "B"}]}}
    rows = _rows_for(["buy1.com"])
    led = _new_ledger()
    survivors = stage_buy(ik, led, ["buy1.com"], rows, domains_cfg, apply_=True)
    check("stopped, never bought", survivors, [])
    check("reason", rows["buy1.com"]["bought"], "insufficient credits")
    check("no buy call was made", ik.buy_calls, [])


def test_stage_buy_already_bought_is_idempotent_and_skips_wallet_check():
    ik = _FakeIK(mailboxes_by_domain={"buy2.com": {"mailboxes": [{"username": "a"}]}})
    domains_cfg = {"buy2.com": {"mailboxes": [{"username": "a", "first_name": "A", "last_name": "B"}]}}
    rows = _rows_for(["buy2.com"])
    led = _new_ledger()
    survivors = stage_buy(ik, led, ["buy2.com"], rows, domains_cfg, apply_=True)
    check("passes", survivors, ["buy2.com"])
    check("marked already", rows["buy2.com"]["bought"], "already")
    check("wallet never checked (nothing pending)", ik.wallet_calls, 0)


def test_stage_buy_dry_run_previews_without_buying():
    ik = _FakeIK(wallet_resp=_fixture("wallet_sufficient.json"),
                 mailboxes_by_domain={"buy3.com": {"mailboxes": []}})
    domains_cfg = {"buy3.com": {"mailboxes": [{"username": "a", "first_name": "A", "last_name": "B"}]}}
    rows = _rows_for(["buy3.com"])
    led = _new_ledger()
    survivors = stage_buy(ik, led, ["buy3.com"], rows, domains_cfg, apply_=False)
    check("dry run passes", survivors, ["buy3.com"])
    check("preview text", rows["buy3.com"]["bought"], "would buy 1")
    check("no buy call was made", ik.buy_calls, [])


def test_stage_buy_apply_success():
    ik = _FakeIK(wallet_resp=_fixture("wallet_sufficient.json"),
                 mailboxes_by_domain={"buy4.com": {"mailboxes": []}},
                 buy_resp=_fixture("buy_response_success.json"))
    domains_cfg = {"buy4.com": {"mailboxes": [{"username": "luka", "first_name": "Luka", "last_name": "Eric"}]}}
    rows = _rows_for(["buy4.com"])
    led = _new_ledger()
    survivors = stage_buy(ik, led, ["buy4.com"], rows, domains_cfg, apply_=True)
    check("passes", survivors, ["buy4.com"])
    check("one buy call issued", len(ik.buy_calls), 1)
    check("bought text", rows["buy4.com"]["bought"], "bought 1")


# ══════════════════════════════════════════════════════════════ stage_await

def test_stage_await_dry_run_never_polls():
    ik = _FakeIK()
    domains_cfg = {"await0.com": {"mailboxes": [{"username": "luka"}]}}
    rows = _rows_for(["await0.com"])
    led = _new_ledger()
    survivors = stage_await(ik, led, ["await0.com"], rows, domains_cfg, apply_=False)
    check("dry run passes", survivors, ["await0.com"])
    check("no poll issued", ik.list_mailboxes_calls, [])


def test_stage_await_apply_not_active_yet():
    ik = _FakeIK(mailboxes_by_domain={"await1.com": _fixture("mailboxes_list_one_scheduled.json")})
    domains_cfg = {"await1.com": {"mailboxes": [{"username": "luka"}]}}
    rows = _rows_for(["await1.com"])
    led = _new_ledger()
    survivors = stage_await(ik, led, ["await1.com"], rows, domains_cfg, apply_=True,
                             wait_minutes=0, sleep=lambda s: None)
    check("stopped, still provisioning", survivors, [])
    check("reason text", rows["await1.com"]["active"], "0/1")


def test_stage_await_apply_all_active():
    ik = _FakeIK(mailboxes_by_domain={"await2.com": _fixture("mailboxes_list_one_active.json")})
    domains_cfg = {"await2.com": {"mailboxes": [{"username": "luka"}]}}
    rows = _rows_for(["await2.com"])
    led = _new_ledger()
    survivors = stage_await(ik, led, ["await2.com"], rows, domains_cfg, apply_=True,
                             wait_minutes=0, sleep=lambda s: None)
    check("passes", survivors, ["await2.com"])
    check("marked all active", rows["await2.com"]["active"], "all active")


# ══════════════════════════════════════════════════════════════ stage_dmarc

def test_stage_dmarc_already_p_none_skips_write():
    cf = _FakeCF(
        zones={"noopdmarc.com": {"id": "z-dmarc-1", "status": "active"}},
        dns_records={"z-dmarc-1": [{"id": "txt1", "type": "TXT", "name": "_dmarc.noopdmarc.com",
                                     "content": "v=DMARC1; p=none; rua=mailto:x@y.com"}]},
    )
    rows = _rows_for(["noopdmarc.com"])
    led = _new_ledger()
    survivors = stage_dmarc(cf, led, ["noopdmarc.com"], rows, apply_=True)
    check("passes", survivors, ["noopdmarc.com"])
    check("marked already", rows["noopdmarc.com"]["dmarc"], "already p=none")
    check("no write attempted", cf.updated_records, [])


def test_stage_dmarc_missing_record_stops():
    cf = _FakeCF(zones={"nodmarc.com": {"id": "z-dmarc-2", "status": "active"}}, dns_records={})
    rows = _rows_for(["nodmarc.com"])
    led = _new_ledger()
    survivors = stage_dmarc(cf, led, ["nodmarc.com"], rows, apply_=True)
    check("stopped", survivors, [])
    check("reason", rows["nodmarc.com"]["dmarc"], "missing")


def test_stage_dmarc_apply_rewrites_p_none_matching_pilot():
    cf = _FakeCF(
        zones={"getnairon.com": {"id": "z-dmarc-3", "status": "active"}},
        dns_records={"z-dmarc-3": [{"id": "txt2", "type": "TXT", "name": "_dmarc.getnairon.com",
                                     "content": "v=DMARC1; p=reject; pct=100; "
                                                "rua=mailto:dmarcrua@getnairon.com"}]},
    )
    rows = _rows_for(["getnairon.com"])
    led = _new_ledger()
    survivors = stage_dmarc(cf, led, ["getnairon.com"], rows, apply_=True)
    check("passes", survivors, ["getnairon.com"])
    check("one write issued", len(cf.updated_records), 1)
    check("new content matches the pilot's own recorded 'after'",
          cf.updated_records[0][2], "v=DMARC1; p=none; pct=100; rua=mailto:dmarcrua@getnairon.com")


# ══════════════════════════════════════════════════════════════ run_order (resume selectors)

def _full_flow_clients_and_plan():
    domain = "fullflow.com"
    apex, www = domain, f"www.{domain}"
    cf = _FakeCF(
        domain_check_resp={"result": {"domains": [{"name": domain, "registrable": True, "tier": "standard"}]}},
        zones={domain: {"id": "z-full", "status": "active"}},
        dns_records={"z-full": [{"type": "A", "name": apex}, {"type": "A", "name": www},
                                 {"type": "TXT", "name": f"_dmarc.{domain}",
                                  "content": "v=DMARC1; p=none; rua=mailto:x@y.com"}]},
        ruleset={"z-full": {"rules": [{"ref": f"fleet-order-redirect-{apex}"},
                                       {"ref": f"fleet-order-redirect-{www}"}]}},
        tokens=[{"id": "t1", "name": "inboxkit-dns-fixture",
                 "policies": [{"resources": {"com.cloudflare.api.account.zone.z-full": "*"}}]}],
    )
    ik = _FakeIK(
        cf_domains_resp={"domains": [{"name": domain}]},
        mailboxes_by_domain={domain: {"mailboxes": [{"username": "luka"}]}},
    )
    plan = {
        "batch": "full-flow-test", "redirect_to": "https://dest.com/",
        "domains": [{"name": domain, "platform": "google",
                     "mailboxes": [{"username": "luka", "first_name": "Luka", "last_name": "Eric"}]}],
    }
    return cf, ik, plan


def test_run_order_full_dry_run_pipeline_is_balanced_end_to_end():
    cf, ik, plan = _full_flow_clients_and_plan()
    with tempfile.TemporaryDirectory() as tmp:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code, report = run_order(plan, apply_=False, cf_client=cf, ik_client=ik, directory=tmp)
    check("exit 0", code, 0)
    check("balanced", report["balanced"], True)
    check("every stage ran", report["report"]["stages_run"], list(ORDER_STAGES))
    row = report["report"]["rows"]["fullflow.com"]
    check("registrable true", row["registrable"], True)
    check("dmarc already none", row["dmarc"], "already p=none")


def test_run_order_only_selector_runs_a_single_stage():
    cf, ik, plan = _full_flow_clients_and_plan()
    with tempfile.TemporaryDirectory() as tmp:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code, report = run_order(plan, apply_=False, cf_client=cf, ik_client=ik,
                                     only="check", directory=tmp)
    check("exit 0", code, 0)
    check("only check ran", report["report"]["stages_run"], ["check"])
    check("exactly one ledger stage recorded", len(report["stages"]), 1)


def test_run_order_from_selector_resumes_the_rest_of_the_pipeline():
    cf, ik, plan = _full_flow_clients_and_plan()
    with tempfile.TemporaryDirectory() as tmp:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code, report = run_order(plan, apply_=False, cf_client=cf, ik_client=ik,
                                     from_stage="buy", directory=tmp)
    check("exit 0", code, 0)
    check("resumes from buy onward", report["report"]["stages_run"], ["buy", "await", "dmarc"])
    check("balanced", report["balanced"], True)


def test_run_order_rejects_an_invalid_plan_before_touching_any_vendor():
    cf, ik, _ = _full_flow_clients_and_plan()
    with tempfile.TemporaryDirectory() as tmp:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code, report = run_order({"batch": "bad"}, apply_=False, cf_client=cf, ik_client=ik,
                                     directory=tmp)
    check("exit 2 on an invalid plan", code, 2)
    check("no report written", report, {})


TESTS = (
    test_validate_plan_accepts_a_well_formed_plan,
    test_validate_plan_rejects_bad_platform,
    test_validate_plan_rejects_over_mailbox_cap,
    test_validate_plan_rejects_duplicate_domain,
    test_validate_plan_rejects_duplicate_username_on_same_domain,
    test_validate_plan_rejects_bad_username_charset,
    test_validate_plan_rejects_missing_redirect_to,
    test_validate_plan_rejects_empty_domains_list,
    test_dmarc_policy_extracts_p_tag,
    test_dmarc_policy_none_when_absent,
    test_dmarc_policy_never_confused_by_sp_tag,
    test_rewrite_dmarc_policy_matches_pilot_fixture_exactly,
    test_rewrite_dmarc_policy_never_touches_sp_tag,
    test_rewrite_dmarc_policy_no_p_tag_returns_unchanged,
    test_apex_and_www,
    test_missing_a_records_both_missing,
    test_missing_a_records_one_present,
    test_missing_redirect_rules_none_missing,
    test_build_redirect_rules_refs_and_status_code,
    test_token_zone_ids_extracts_prefixed_keys,
    test_merge_token_zone_resources_adds_new_zone_reusing_value,
    test_merge_token_zone_resources_empty_policies_builds_one,
    test_chunks_splits_by_n,
    test_stage_check_passes_registrable_stops_unregistrable,
    test_stage_register_already_registered_is_idempotent_skip,
    test_stage_register_dry_run_previews_without_writing,
    test_stage_register_apply_success,
    test_stage_register_apply_failure_matches_pilot_billing_quote,
    test_stage_zone_already_ready_skips_all_writes,
    test_stage_zone_dry_run_previews_missing_pieces_without_writing,
    test_stage_zone_apply_creates_missing_records_and_ruleset,
    test_stage_zone_never_active_stops,
    test_stage_token_already_covers,
    test_stage_token_dry_run_would_extend,
    test_stage_token_apply_extends_existing,
    test_stage_connect_already_connected_skips,
    test_stage_connect_dry_run_previews,
    test_stage_connect_apply_success,
    test_stage_buy_insufficient_credits_stops_whole_stage_before_any_call,
    test_stage_buy_already_bought_is_idempotent_and_skips_wallet_check,
    test_stage_buy_dry_run_previews_without_buying,
    test_stage_buy_apply_success,
    test_stage_await_dry_run_never_polls,
    test_stage_await_apply_not_active_yet,
    test_stage_await_apply_all_active,
    test_stage_dmarc_already_p_none_skips_write,
    test_stage_dmarc_missing_record_stops,
    test_stage_dmarc_apply_rewrites_p_none_matching_pilot,
    test_run_order_full_dry_run_pipeline_is_balanced_end_to_end,
    test_run_order_only_selector_runs_a_single_stage,
    test_run_order_from_selector_resumes_the_rest_of_the_pipeline,
    test_run_order_rejects_an_invalid_plan_before_touching_any_vendor,
)


def main() -> int:
    for t in TESTS:
        t()
    if FAILURES:
        print(f"{len(FAILURES)} of {len(TESTS)} tests failed:\n")
        for f in FAILURES:
            print(f"FAIL {f}\n")
        return 1
    print(f"all {len(TESTS)} tests passed")
    return 0


if __name__ == "__main__":
    import sys
    sys.exit(main())
