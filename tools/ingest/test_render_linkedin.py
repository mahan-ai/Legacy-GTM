"""
Tests for WPU8 Unit 2's `render_linkedin.py` — the four rendering rules,
the no-brace gate, the two-point length check, and deterministic variants.

Harness shape copied from `test_copy_doc.py`: a module-level
`check(label, got, want)` collecting into a `FAILURES` list, a `TESTS`
tuple, and `main()` that runs every test and returns 1 if anything failed.

Every fixture row here is an in-test literal — this unit creates NO file
under `tools/ingest/fixtures/` (U1 owns that directory). `.copy_doc` is
imported in exactly one place below (the integration test), never at
module level, matching the unit's own import contract.

    python3 -m tools.ingest.test_render_linkedin
"""
from __future__ import annotations

import dataclasses
import sys
import tempfile

from .render_linkedin import (
    BRACE_RE,
    HOOK_LANES,
    LINKEDIN_VARS,
    NOTE_MAX_OURS,
    NOTE_MAX_PLATFORM,
    RENDER_FLAGS,
    RENDER_STAGE,
    RENDER_STOPS,
    STEP_IDS,
    RenderError,
    RenderInput,
    RenderResult,
    RenderedStep,
    check_note_at_load,
    lane_of,
    main as render_linkedin_main,
    normalize_outbound_text,
    render_batch,
    render_campaign,
    render_text,
    requires_hook,
    variant_index,
)
from .ledger import Ledger

FAILURES: list[str] = []


def check(label: str, got, want) -> None:
    if got != want:
        FAILURES.append(f"{label}\n     got  {got!r}\n     want {want!r}")


def _expect_raises(label: str, fn, *args, exc=RenderError, **kwargs) -> None:
    try:
        fn(*args, **kwargs)
    except exc:
        return
    except Exception as e:  # pragma: no cover - wrong exception type
        FAILURES.append(f"{label}\n     raised {type(e).__name__}: {e}\n     want {exc.__name__}")
        return
    FAILURES.append(f"{label}\n     did not raise\n     want {exc.__name__}")


# --------------------------------------------------------------- fixtures
#
# Minimal stand-ins for copy_doc.LinkedInSpec/LinkedInMessage — render_
# campaign only ever reads `spec.approved`, `spec.approval_note`,
# `spec.messages`, and each message's `.index`, `.body`, and (optionally)
# `.bodies`, so a plain dataclass here is enough and keeps this test file
# from importing copy_doc at module level.

@dataclasses.dataclass
class FakeMessage:
    index: int
    body: str
    bodies: tuple = ()


@dataclasses.dataclass
class FakeSpec:
    name: str
    messages: tuple
    approved: bool | None = None
    approval_note: str = ""


def _lead(person_id="p1", *, first_name="Jamie", company_name="Acme Corp",
          sender_first_name="Luka",
          outreach_hook="you mentioned pet-friendly buildings on the podcast"):
    return RenderInput(
        person_id=person_id, campaign_name="li/sales/L3/Ops/no-note",
        first_name=first_name, company_name=company_name,
        sender_first_name=sender_first_name, outreach_hook=outreach_hook,
    )


def _with_campaign(inp: RenderInput, campaign_name: str) -> RenderInput:
    return dataclasses.replace(inp, campaign_name=campaign_name)


_SALES_HOOK_MESSAGE = FakeMessage(
    index=1,
    body="{{first_name}}, we build AI systems that take on the repetitive "
         "parts of leasing, owner reporting and maintenance coordination. "
         "Worth a 15 minute look at how it fits {{company_name}}?",
)


# ------------------------------------------------------------- lane rules

def test_lane_of_and_requires_hook():
    check("lane_of podcast", lane_of("li/podcast/L4/Owner/no-note"), "podcast")
    check("lane_of sales", lane_of("li/sales/L3/Ops/note"), "sales")
    check("requires_hook podcast", requires_hook("li/podcast/L4/Owner/no-note"), True)
    check("requires_hook mentorship", requires_hook("li/mentorship/L4/Owner/note"), True)
    # Sales joined the hook lanes 2026-10-08: the approved October copy
    # (context/strategy/linkedin-copy-2026-10.md) opens sales message 1 with
    # `{{outreach_hook}}` too.
    check("requires_hook sales", requires_hook("li/sales/L4/luka/no-note"), True)
    check("requires_hook sales (old name)", requires_hook("li/sales/L3/Ops/no-note"), True)
    check("requires_hook content", requires_hook("li/content/L2/Manager/note"), False)
    check("HOOK_LANES is podcast, mentorship and sales", HOOK_LANES,
          frozenset({"podcast", "mentorship", "sales"}))
    _expect_raises("lane_of raises on a malformed name", lane_of, "not-a-campaign-name")


# ------------------------------------------------------- hook lane exclusion

def test_hook_lane_blank_hook_stops_and_produces_no_braces():
    spec = FakeSpec(name="li/podcast/L4/Owner/note", messages=(
        FakeMessage(0, "{{first_name}}, working on a podcast about AI."),
        FakeMessage(1, "{{first_name}}, {{outreach_hook}} Would you be up for a call?\n\n- {{sender_first_name}}"),
    ), approved=True)
    inp = _with_campaign(_lead(outreach_hook=""), "li/podcast/L4/Owner/note")
    res = render_campaign(spec, inp)
    check("podcast blank hook stops", res.ok, False)
    check("podcast blank hook reason", res.stop_reason, "preflight:hook")
    check("podcast blank hook detail", res.stop_detail, "outreach_hook")
    check("podcast blank hook steps empty", res.steps, ())
    for field in (res.stop_detail,):
        check(f"no braces in {field!r}", "{{" in field or "}}" in field, False)


def test_hook_lane_none_hook_stops_and_produces_no_braces():
    spec = FakeSpec(name="li/mentorship/L4/Owner/no-note", messages=(
        FakeMessage(0, ""),
        FakeMessage(1, "{{first_name}}, {{outreach_hook}} Up for a call?\n\n- {{sender_first_name}}"),
    ), approved=True)
    inp = _with_campaign(_lead(outreach_hook=None), "li/mentorship/L4/Owner/no-note")
    res = render_campaign(spec, inp)
    check("mentorship None hook stops", res.ok, False)
    check("mentorship None hook reason", res.stop_reason, "preflight:hook")
    check("mentorship None hook steps empty", res.steps, ())


def test_non_hook_lane_blank_hook_renders_fine():
    # The hook gate is lane-scoped, not global: a lane outside HOOK_LANES
    # (content) never even looks at outreach_hook.
    spec = FakeSpec(name="li/content/L2/Manager/no-note", messages=(
        FakeMessage(0, ""), _SALES_HOOK_MESSAGE,
    ), approved=True)
    inp = _with_campaign(_lead(outreach_hook=""), "li/content/L2/Manager/no-note")
    res = render_campaign(spec, inp)
    check("content blank hook still ok", res.ok, True)
    check("content blank hook stop_reason None", res.stop_reason, None)


def test_sales_campaign_blank_hook_stops_before_enrollment():
    # 2026-10-08: sales is a hook lane. A sales pick with no approved hook
    # stops `preflight:hook`, exactly like podcast and mentorship, so its
    # `{{first_name}},\n\n{{outreach_hook}}` opener can never ship blank.
    spec = FakeSpec(name="li/sales/L4/luka/no-note", messages=(
        FakeMessage(0, ""),
        FakeMessage(1, "{{first_name}},\n\n{{outreach_hook}}\n\nWant me to send a short video?"),
    ), approved=True)
    inp = _with_campaign(_lead(outreach_hook=""), "li/sales/L4/luka/no-note")
    res = render_campaign(spec, inp)
    check("sales blank hook stops", res.ok, False)
    check("sales blank hook reason", res.stop_reason, "preflight:hook")
    check("sales blank hook steps empty", res.steps, ())
    ok = render_campaign(spec, _with_campaign(_lead(), "li/sales/L4/luka/no-note"))
    check("sales with a hook renders", ok.ok, True)
    check("sales m1 carries the hook", "pet-friendly" in ok.steps[1].text, True)


# --------------------------------------------------------------- first name

def test_blank_first_name_drops_leading_clause_and_capitalises_no_filler():
    text, dropped = render_text(
        "{{first_name}}, we build AI systems that take on the repetitive "
        "parts of leasing.",
        {"first_name": "", "company_name": "Acme", "sender_first_name": "Luka",
         "outreach_hook": ""},
    )
    check("dropped_first_name", dropped, True)
    check("capitalised remainder",
          text, "We build AI systems that take on the repetitive parts of leasing.")
    for filler in ("there", "friend", "Hi ", "Hey "):
        check(f"no {filler!r} in rendered text", filler in text, False)


def test_blank_first_name_via_render_campaign_flags_first_name_dropped():
    spec = FakeSpec(name="li/sales/L3/Ops/no-note", messages=(
        FakeMessage(0, ""), _SALES_HOOK_MESSAGE,
    ), approved=True)
    inp = _with_campaign(_lead(first_name=""), "li/sales/L3/Ops/no-note")
    res = render_campaign(spec, inp)
    check("ok despite dropped first name", res.ok, True)
    check("m1 dropped_first_name True", res.steps[1].dropped_first_name, True)
    check("flag present", ("preflight:first_name_dropped", "m1") in res.flags, True)
    check("no braces in m1 text", bool(BRACE_RE.search(res.steps[1].text)), False)


def test_first_name_in_middle_with_no_value_stops_unrendered_variable():
    spec = FakeSpec(name="li/sales/L3/Ops/no-note", messages=(
        FakeMessage(0, ""),
        FakeMessage(1, "Hey, {{first_name}} — following up on this."),
    ), approved=True)
    inp = _with_campaign(_lead(first_name=""), "li/sales/L3/Ops/no-note")
    res = render_campaign(spec, inp)
    check("mid-body missing first_name stops", res.ok, False)
    check("mid-body missing first_name reason", res.stop_reason,
          "preflight:unrendered_variable")
    _expect_raises("render_text raises on mid-body missing first_name",
                   render_text, "Hey, {{first_name}} — following up on this.",
                   {"first_name": "", "company_name": "Acme",
                    "sender_first_name": "Luka", "outreach_hook": ""})


# ------------------------------------------------------- company / sender

def test_blank_company_name_stops_missing_variable():
    spec = FakeSpec(name="li/sales/L3/Ops/no-note", messages=(
        FakeMessage(0, ""), _SALES_HOOK_MESSAGE,
    ), approved=True)
    inp = _with_campaign(_lead(company_name=""), "li/sales/L3/Ops/no-note")
    res = render_campaign(spec, inp)
    check("blank company stops", res.ok, False)
    check("blank company reason", res.stop_reason, "preflight:missing_variable")
    check("blank company detail", res.stop_detail, "company_name")


def test_blank_sender_first_name_stops_missing_variable():
    spec = FakeSpec(name="li/sales/L3/Ops/no-note", messages=(
        FakeMessage(0, ""), _SALES_HOOK_MESSAGE,
    ), approved=True)
    inp = _with_campaign(_lead(sender_first_name=""), "li/sales/L3/Ops/no-note")
    res = render_campaign(spec, inp)
    check("blank sender stops", res.ok, False)
    check("blank sender reason", res.stop_reason, "preflight:missing_variable")
    check("blank sender detail", res.stop_detail, "sender_first_name")


# ------------------------------------------------------------------- typo

def test_typo_token_stops_unrendered_variable_and_render_text_raises():
    template = "{{fist_name}}, quick note about {{company_name}}.\n\n- {{sender_first_name}}"
    spec = FakeSpec(name="li/sales/L3/Ops/no-note", messages=(
        FakeMessage(0, ""), FakeMessage(1, template),
    ), approved=True)
    inp = _with_campaign(_lead(), "li/sales/L3/Ops/no-note")
    res = render_campaign(spec, inp)
    check("typo token stops", res.ok, False)
    check("typo token reason", res.stop_reason, "preflight:unrendered_variable")
    _expect_raises("render_text raises on the same typo template",
                   render_text, template,
                   {"first_name": "Jamie", "company_name": "Acme",
                    "sender_first_name": "Luka", "outreach_hook": ""})


# ------------------------------------------------------------ length gates

def test_note_length_280_passes_281_stops_at_preflight_passes_at_load():
    ok_text = "x" * 280
    long_text = "x" * 281
    spec_ok = FakeSpec(name="li/sales/L3/Ops/note", messages=(
        FakeMessage(0, ok_text),
    ), approved=True)
    spec_long = FakeSpec(name="li/sales/L3/Ops/note", messages=(
        FakeMessage(0, long_text),
    ), approved=True)
    inp = _with_campaign(_lead(), "li/sales/L3/Ops/note")

    res_ok = render_campaign(spec_ok, inp, at="preflight")
    check("280-char note passes at preflight", res_ok.ok, True)
    check("280-char note text length", len(res_ok.steps[0].text), 280)

    res_long_pre = render_campaign(spec_long, inp, at="preflight")
    check("281-char note stops at preflight", res_long_pre.ok, False)
    check("281-char note reason", res_long_pre.stop_reason, "preflight:note_too_long")
    check("281-char note detail", res_long_pre.stop_detail, "281>280")

    res_long_load = render_campaign(spec_long, inp, at="load")
    check("same 281-char result passes at load", res_long_load.ok, True)
    check("281-char note text length at load", len(res_long_load.steps[0].text), 281)

    check("301-char TEMPLATE fails check_note_at_load",
          check_note_at_load("x" * 301), "preflight:note_too_long")
    check("300-char TEMPLATE passes check_note_at_load",
          check_note_at_load("x" * 300), None)


# ----------------------------------------------------------- determinism

def test_variant_index_deterministic_across_two_ids_and_two_renders():
    id_a = id_b = None
    for i in range(200):
        cand = f"person-{i}"
        v = variant_index(cand, 2)
        if id_a is None:
            id_a = cand
            v_a = v
        elif v != v_a:
            id_b = cand
            v_b = v
            break
    check("found two ids with different variant_index(*, 2)", id_b is not None, True)

    spec = FakeSpec(name="li/sales/L3/Ops/note", messages=(
        FakeMessage(0, "", bodies=()),
        FakeMessage(1, "", bodies=(
            "{{first_name}}, variant A copy for {{company_name}}.\n\n- {{sender_first_name}}",
            "{{first_name}}, variant B copy for {{company_name}}.\n\n- {{sender_first_name}}",
        )),
    ), approved=True)

    branches_seen = set()
    for pid in (id_a, id_b):
        inp = _with_campaign(_lead(person_id=pid), "li/sales/L3/Ops/note")
        first = render_campaign(spec, inp)
        second = render_campaign(spec, inp)
        check(f"{pid}: two renders are identical", first, second)
        branches_seen.add(first.steps[1].variant_index)

    check("both variant branches reached", branches_seen, {0, 1})


def test_variant_index_count_one_and_count_zero():
    for i in range(20):
        check(f"variant_index(person-{i}, 1) == 0", variant_index(f"person-{i}", 1), 0)
    _expect_raises("variant_index(id, 0) raises", variant_index, "person-0", 0)


# --------------------------------------------------------------- normalise

def test_normalize_outbound_text_mixed_line_endings_and_padding():
    raw = "  Hello\r\nWorld\r\n\r\nBye  \r"
    check("normalised text", normalize_outbound_text(raw), "Hello\nWorld\n\nBye")


# ---------------------------------------------------------- blank request

def test_blank_no_note_request_yields_empty_text_no_gate_no_length_check():
    spec = FakeSpec(name="li/sales/L3/Ops/no-note", messages=(
        FakeMessage(0, ""), _SALES_HOOK_MESSAGE,
    ), approved=True)
    inp = _with_campaign(_lead(), "li/sales/L3/Ops/no-note")
    res = render_campaign(spec, inp)
    check("blank request renders ok overall", res.ok, True)
    check("blank request step text is empty", res.steps[0].text, "")
    check("blank request step id", res.steps[0].step_id, "invite")
    check("blank request dropped_first_name False", res.steps[0].dropped_first_name, False)


# ------------------------------------------------------------- ledger round trip

def test_render_batch_ledger_round_trip_and_persisted_report():
    pass_spec = FakeSpec(name="li/sales/pass", messages=(
        FakeMessage(0, ""), _SALES_HOOK_MESSAGE,
    ), approved=True)
    hook_pass_spec = FakeSpec(name="li/podcast/pass", messages=(
        FakeMessage(0, ""),
        FakeMessage(1, "{{first_name}}, {{outreach_hook}} Up for a call?\n\n- {{sender_first_name}}"),
    ), approved=True)
    hook_stop_spec = FakeSpec(name="li/podcast/stophook", messages=(
        FakeMessage(0, ""),
        FakeMessage(1, "{{first_name}}, {{outreach_hook}} Up for a call?\n\n- {{sender_first_name}}"),
    ), approved=True)
    company_stop_spec = FakeSpec(name="li/sales/stopcompany", messages=(
        FakeMessage(0, ""), _SALES_HOOK_MESSAGE,
    ), approved=True)
    typo_stop_spec = FakeSpec(name="li/sales/stoptypo", messages=(
        FakeMessage(0, ""),
        FakeMessage(1, "{{fist_name}}, quick note.\n\n- {{sender_first_name}}"),
    ), approved=True)
    long_stop_spec = FakeSpec(name="li/sales/stoplong", messages=(
        FakeMessage(0, "y" * 281),
    ), approved=True)

    spec_by_campaign = {
        "li/sales/pass": pass_spec,
        "li/podcast/pass": hook_pass_spec,
        "li/podcast/stophook": hook_stop_spec,
        "li/sales/stopcompany": company_stop_spec,
        "li/sales/stoptypo": typo_stop_spec,
        "li/sales/stoplong": long_stop_spec,
    }

    inputs = [
        _with_campaign(_lead(person_id="pass-1"), "li/sales/pass"),
        _with_campaign(_lead(person_id="pass-2"), "li/podcast/pass"),
        _with_campaign(_lead(person_id="stop-hook", outreach_hook=""), "li/podcast/stophook"),
        _with_campaign(_lead(person_id="stop-company", company_name=""), "li/sales/stopcompany"),
        _with_campaign(_lead(person_id="stop-typo"), "li/sales/stoptypo"),
        _with_campaign(_lead(person_id="stop-long"), "li/sales/stoplong"),
    ]

    led = Ledger("ingest", vocabulary={RENDER_STAGE: RENDER_STOPS},
                 flag_vocabulary={RENDER_STAGE: RENDER_FLAGS})
    stage = led.stage(RENDER_STAGE)
    results = render_batch(spec_by_campaign, inputs, stage=stage)

    check("6 results", len(results), 6)
    check("2 pass", sum(1 for r in results if r.ok), 2)
    check("4 stopped", sum(1 for r in results if not r.ok), 4)
    check("ledger balances", led.balanced(), True)

    reasons_seen = {r.stop_reason for r in results if not r.ok}
    check("four distinct stop reasons", reasons_seen, {
        "preflight:hook", "preflight:missing_variable",
        "preflight:unrendered_variable", "preflight:note_too_long",
    })

    stop_ids = {s.id for s in led._stages[RENDER_STAGE]._stopped}
    check("stop ids are the person ids", stop_ids, {
        "stop-hook", "stop-company", "stop-typo", "stop-long",
    })

    from .report import build_report
    with tempfile.TemporaryDirectory() as tmp:
        from .report import write_report
        path, report = write_report(
            tool="ingest", label="render-linkedin-roundtrip", ledger=led,
            started="2026-09-18T00:00:00Z", ended="2026-09-18T00:00:01Z",
            directory=tmp,
        )
        check("report written", path is not None, True)
        stage_report = next(s for s in report["stages"] if s["name"] == RENDER_STAGE)
        check("4 stop rows persisted individually, not a tally",
              len(stage_report["stopped"]), 4)
        persisted_ids = {row["id"] for row in stage_report["stopped"]}
        check("persisted stop ids match", persisted_ids, {
            "stop-hook", "stop-company", "stop-typo", "stop-long",
        })


def test_render_batch_sequence_missing_stop():
    led = Ledger("ingest", vocabulary={RENDER_STAGE: RENDER_STOPS},
                 flag_vocabulary={RENDER_STAGE: RENDER_FLAGS})
    stage = led.stage(RENDER_STAGE)
    inputs = [_with_campaign(_lead(person_id="orphan"), "li/sales/does-not-exist")]
    results = render_batch({}, inputs, stage=stage)
    check("missing spec stops", results[0].ok, False)
    check("missing spec reason", results[0].stop_reason, "preflight:sequence_missing")
    check("ledger balances on sequence_missing", led.balanced(), True)


# --------------------------------------------------------------- integration

def test_integration_real_doc_all_12_campaigns_complete_lead_no_braces():
    from . import copy_doc  # the ONLY test that imports copy_doc

    specs = copy_doc.parse_linkedin()
    check("12 real campaigns", len(specs), 12)

    for name, spec in specs.items():
        inp = _with_campaign(_lead(person_id=f"integration-{name}"), name)
        res = render_campaign(spec, inp)
        check(f"{name}: ok", res.ok, True)
        check(f"{name}: approved, no copy_unapproved flag",
              [c for c, _d in res.flags if c == "preflight:copy_unapproved"], [])
        check(f"{name}: invite, m1, m2", [st.step_id for st in res.steps],
              ["invite", "m1", "m2"])
        for step in res.steps:
            check(f"{name}/{step.step_id}: no brace",
                  bool(BRACE_RE.search(step.text)), False)
            if step.step_id == "invite":
                check(f"{name}/invite: under 280",
                      len(step.text) <= NOTE_MAX_OURS, True)
        invite = res.steps[0].text
        # The 50/50 note test: a /no-note campaign sends a blank request, a
        # /note campaign a short note that opens with the first name.
        if name.endswith("/no-note"):
            check(f"{name}: blank request", invite, "")
        else:
            check(f"{name}: note opens with the first name",
                  invite.startswith("Jamie, "), True)
        check(f"{name}: m1 carries the hook", "pet-friendly" in res.steps[1].text, True)
        # Every lane is a hook lane: the same lead with no hook never enrolls.
        no_hook = render_campaign(spec, _with_campaign(_lead(outreach_hook=""), name))
        check(f"{name}: no hook stops", no_hook.stop_reason, "preflight:hook")


# ---------------------------------------------------------------- CLI

def test_cli_main_runs_against_the_real_doc_in_a_tempdir_and_balances():
    with tempfile.TemporaryDirectory() as tmp:
        rc = render_linkedin_main(["--report-dir", tmp, "--label", "wpu8-render-test"])
    check("cli exit code balanced", rc, 0)


# -------------------------------------------------------------- vocabulary

def test_render_stops_and_flags_are_disjoint_and_preflight_prefixed():
    check("RENDER_STOPS and RENDER_FLAGS are disjoint",
          RENDER_STOPS & RENDER_FLAGS, frozenset())
    for code in RENDER_STOPS | RENDER_FLAGS:
        check(f"{code} is preflight:-prefixed", code.startswith("preflight:"), True)


# ------------------------------------------------------------ module hygiene

def test_no_network_import_by_construction():
    import ast
    import inspect
    from . import render_linkedin as mod

    src = inspect.getsource(mod)
    tree = ast.parse(src)
    banned = {"urllib", "http", "socket", "requests"}
    imported = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                imported.add(alias.name.split(".")[0])
        elif isinstance(node, ast.ImportFrom) and node.module:
            imported.add(node.module.split(".")[0])
    check("no network-capable modules imported", imported & banned, set())


def test_internal_imports_limited_to_ledger_and_report():
    import ast
    import inspect
    from . import render_linkedin as mod

    src = inspect.getsource(mod)
    tree = ast.parse(src)
    internal_relative = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.level and node.level > 0:
            if node.module:
                internal_relative.add(node.module)
            else:
                # `from . import copy_doc` — no dotted module, the names
                # imported are the package members themselves.
                for alias in node.names:
                    internal_relative.add(alias.name)
    check("only .ledger and .report (plus .copy_doc, lazily, in the CLI)",
          internal_relative <= {"ledger", "report", "copy_doc"}, True)


def test_dataclasses_are_frozen():
    from .render_linkedin import RenderInput, RenderResult, RenderedStep
    for cls in (RenderInput, RenderResult, RenderedStep):
        check(f"{cls.__name__} is frozen", cls.__dataclass_params__.frozen, True)


def test_step_ids_and_render_error_shape():
    check("STEP_IDS", STEP_IDS, ("invite", "m1", "m2", "m3"))
    check("LINKEDIN_VARS", LINKEDIN_VARS,
          ("first_name", "company_name", "sender_first_name", "outreach_hook"))
    check("NOTE_MAX_PLATFORM", NOTE_MAX_PLATFORM, 300)
    check("NOTE_MAX_OURS", NOTE_MAX_OURS, 280)
    check("RenderError is a ValueError", issubclass(RenderError, ValueError), True)


TESTS = (
    test_lane_of_and_requires_hook,
    test_hook_lane_blank_hook_stops_and_produces_no_braces,
    test_hook_lane_none_hook_stops_and_produces_no_braces,
    test_non_hook_lane_blank_hook_renders_fine,
    test_sales_campaign_blank_hook_stops_before_enrollment,
    test_blank_first_name_drops_leading_clause_and_capitalises_no_filler,
    test_blank_first_name_via_render_campaign_flags_first_name_dropped,
    test_first_name_in_middle_with_no_value_stops_unrendered_variable,
    test_blank_company_name_stops_missing_variable,
    test_blank_sender_first_name_stops_missing_variable,
    test_typo_token_stops_unrendered_variable_and_render_text_raises,
    test_note_length_280_passes_281_stops_at_preflight_passes_at_load,
    test_variant_index_deterministic_across_two_ids_and_two_renders,
    test_variant_index_count_one_and_count_zero,
    test_normalize_outbound_text_mixed_line_endings_and_padding,
    test_blank_no_note_request_yields_empty_text_no_gate_no_length_check,
    test_render_batch_ledger_round_trip_and_persisted_report,
    test_render_batch_sequence_missing_stop,
    test_integration_real_doc_all_12_campaigns_complete_lead_no_braces,
    test_cli_main_runs_against_the_real_doc_in_a_tempdir_and_balances,
    test_render_stops_and_flags_are_disjoint_and_preflight_prefixed,
    test_no_network_import_by_construction,
    test_internal_imports_limited_to_ledger_and_report,
    test_dataclasses_are_frozen,
    test_step_ids_and_render_error_shape,
)


def main(argv: list[str] | None = None) -> int:
    for t in TESTS:
        try:
            t()
        except Exception as e:  # pragma: no cover - a crashing test still reports
            FAILURES.append(f"{t.__name__} CRASHED: {type(e).__name__}: {e}")

    if FAILURES:
        for f in FAILURES:
            print(f"FAIL {f}", file=sys.stderr)
        print(f"{len(FAILURES)} failures out of {len(TESTS)} tests", file=sys.stderr)
        return 1

    print(f"{len(TESTS)} tests passed")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
