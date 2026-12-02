"""
Tests for WP12 Unit 1's `copy_doc.py` — the pure parser for
`context/strategy/campaign-copy-review-2026-09-15.md`. Fixtures + the real
doc (read only), no network, no writes.

Harness shape copied from `test_provider.py`/`test_smartlead.py`: a
module-level `check(label, got, want)` collecting into a `FAILURES` list, a
`TESTS` tuple, and `main()` that runs every test and returns 1 if anything
failed.

    python3 -m tools.ingest.test_copy_doc
"""
from __future__ import annotations

import dataclasses
import os
import sys

from . import copy_doc as cd
from .copy_doc import (
    COPY_DOC,
    COPY_PENDING,
    KNOWN_TOKENS,
    LINKEDIN_COPY_DOC,
    LINKEDIN_DEFAULT_DELAYS,
    LINKEDIN_KNOWN_TOKENS,
    LINKEDIN_MAX_VARIANTS,
    LINKEDIN_MESSAGE,
    LINKEDIN_NOTE_MAX,
    LINKEDIN_REQUEST,
    SIGNATURE_TOKENS,
    UNFILLABLE_TOKENS,
    VAR_RE,
    VAR_RENAMES,
    CampaignSpec,
    CopyDocError,
    DocStep,
    DocVariant,
    LinkedInMessage,
    LinkedInSpec,
    main as copy_doc_main,
    parse,
    parse_lenient,
    parse_linkedin,
    parse_linkedin_lenient,
    parse_linkedin_text,
    parse_linkedin_text_lenient,
    linkedin_validate_lines,
    parse_text,
    parse_text_lenient,
    rename_required_vars,
    rename_variables,
    scan_tokens,
    strip_signature,
    validate_lines,
)

FAILURES: list[str] = []

_FIXTURES = os.path.join(os.path.dirname(__file__), "fixtures")
_GOOD_FIXTURE = os.path.join(_FIXTURES, "wp12-copy-doc.md")
_BAD_FIXTURE = os.path.join(_FIXTURES, "wp12-copy-doc-bad.md")
_LI_GOOD_FIXTURE = os.path.join(_FIXTURES, "wpl3-linkedin-copy.md")
_LI_BAD_FIXTURE = os.path.join(_FIXTURES, "wpl3-linkedin-copy-bad.md")
_WPU8_GOOD_FIXTURE = os.path.join(_FIXTURES, "wpu8-linkedin-copy-variants.md")
_WPU8_BAD_FIXTURE = os.path.join(_FIXTURES, "wpu8-linkedin-copy-variants-bad.md")


def check(label: str, got, want) -> None:
    if got != want:
        FAILURES.append(f"{label}\n     got  {got!r}\n     want {want!r}")


def _expect_raises(label: str, fn, *args, exc=CopyDocError) -> None:
    try:
        fn(*args)
    except exc:
        return
    except Exception as e:  # pragma: no cover - wrong exception type
        FAILURES.append(f"{label}\n     raised {type(e).__name__}: {e}\n     want {exc.__name__}")
        return
    FAILURES.append(f"{label}\n     did not raise\n     want {exc.__name__}")


# ---------------------------------------------------------------- (a) rename_variables

def test_rename_variables_basic():
    check("firstName renamed",
          rename_variables("Hi {{firstName}}"), "Hi {{first_name}}")
    check("lastName renamed",
          rename_variables("{{lastName}}"), "{{last_name}}")
    check("companyName renamed",
          rename_variables("at {{companyName}}"), "at {{company_name}}")


def test_rename_variables_tolerates_inner_whitespace():
    check("inner whitespace both sides",
          rename_variables("{{ firstName }}"), "{{first_name}}")
    check("inner whitespace one side",
          rename_variables("{{firstName }}"), "{{first_name}}")


def test_rename_variables_leaves_unknown_tokens_alone():
    # (c): {{personalization}} is never a VAR_RENAMES key, so it must survive
    # rename_variables byte-for-byte.
    check("personalization untouched",
          rename_variables("in {{personalization}}"), "in {{personalization}}")
    check("outreach_hook untouched",
          rename_variables("{{outreach_hook}}"), "{{outreach_hook}}")
    check("accountSignature untouched by rename (that's strip_signature's job)",
          rename_variables("{{accountSignature}}"), "{{accountSignature}}")


def test_var_renames_table_is_exactly_three_entries():
    check("VAR_RENAMES", dict(VAR_RENAMES), {
        "firstName": "first_name",
        "lastName": "last_name",
        "companyName": "company_name",
    })


# ---------------------------------------------------------------- (b) strip_signature

def test_strip_signature_drops_the_token_and_its_now_empty_line():
    text = "Hey {{firstName}},\n\nBody line.\n\n{{accountSignature}}"
    check("signature-only line dropped",
          strip_signature(text), "Hey {{firstName}},\n\nBody line.")


def test_strip_signature_keeps_a_line_with_other_content():
    text = "Thanks,\n{{accountSignature}} - Luka"
    check("token removed, rest of line kept",
          strip_signature(text), "Thanks,\n - Luka")


def test_strip_signature_never_touches_a_line_with_no_signature_token():
    text = "Line one.\n\nLine two.\n\nLine three."
    check("no signature token: text unchanged",
          strip_signature(text), text)


def test_strip_signature_collapses_blank_runs_and_rstrips():
    text = "Hey,\n\n{{accountSignature}}\n\n\n"
    check("trailing blank collapsed and rstripped",
          strip_signature(text), "Hey,")


def test_strip_signature_tolerates_inner_whitespace():
    text = "Hey,\n\n{{ accountSignature }}"
    check("whitespace-padded token still recognised as a signature token",
          strip_signature(text), "Hey,")


def test_strip_signature_never_invents_a_replacement():
    text = "{{accountSignature}}"
    check("a signature-only body becomes empty, never a placeholder",
          strip_signature(text), "")


# ---------------------------------------------------------------- scan_tokens

def test_scan_tokens_buckets_known_unmapped_unfillable():
    known, unmapped, unfillable = scan_tokens(
        "{{first_name}} {{location}} {{weirdToken}} {{personalization}}")
    check("known", known, ("first_name", "location"))
    check("unmapped", unmapped, ("weirdToken",))
    check("unfillable", unfillable, ("personalization",))


def test_scan_tokens_deduplicates_in_first_seen_order():
    known, _, _ = scan_tokens("{{first_name}} {{location}} {{first_name}}")
    check("dedup order", known, ("first_name", "location"))


def test_scan_tokens_empty_text():
    check("no tokens at all", scan_tokens("plain text, no braces"), ((), (), ()))


def test_scan_tokens_asserts_on_a_not_yet_renamed_token():
    # A token still spelled firstName/lastName/companyName after (a) is a
    # parser bug, not doc data — this is the regression lock for that.
    try:
        scan_tokens("{{firstName}}")
    except AssertionError:
        return
    FAILURES.append("scan_tokens on an un-renamed token should assert, did not")


def test_known_and_unfillable_tables_do_not_overlap():
    check("KNOWN_TOKENS and UNFILLABLE_TOKENS are disjoint",
          bool(KNOWN_TOKENS & UNFILLABLE_TOKENS), False)
    check("SIGNATURE_TOKENS and KNOWN_TOKENS are disjoint",
          bool(SIGNATURE_TOKENS & KNOWN_TOKENS), False)


# ---------------------------------------------------------------- rename_required_vars

def test_rename_required_vars():
    check("renames the three, passes the rest through",
          rename_required_vars(("firstName", "location", "companyName")),
          ("first_name", "location", "company_name"))
    check("empty stays empty", rename_required_vars(()), ())


# ---------------------------------------------------------------- fixture parse: shape

def _fixture_specs() -> dict[str, CampaignSpec]:
    return parse(_GOOD_FIXTURE)


def test_fixture_has_exactly_seven_sections_keyed_by_heading():
    specs = _fixture_specs()
    check("count", len(specs), 7)
    check("## lane headers are not campaigns",
          any(name.startswith("Sales campaigns") or name.startswith("Podcast")
              or name.startswith("Mentorship") or name.startswith("Content")
              for name in specs), False)


def test_fixture_basic_rename_section():
    spec = _fixture_specs()["sales/Ops/L4/Owner/11-250/fx-basic-rename"]
    check("status", spec.status, "draft")
    check("instantly_id", spec.instantly_id, "11111111-1111-1111-1111-111111111111")
    check("tab_row", spec.tab_row, 2)
    check("sender_count", spec.sender_count, 57)
    check("bcc_list", spec.bcc_list, ("luka+crm@riverwelldata.com",))
    check("text_only", spec.text_only, True)
    check("daily_limit", spec.daily_limit, 10000)
    check("email_gap", spec.email_gap, 12)
    check("delays", spec.delays, (0,))
    check("schedule", (spec.schedule_start, spec.schedule_end, spec.timezone),
          ("09:00", "18:00", "America/Detroit"))
    check("required_vars renamed", spec.required_vars, ("first_name", "location"))
    check("one step", len(spec.steps), 1)
    check("two variants", len(spec.steps[0].variants), 2)
    check("subject renamed", spec.steps[0].variants[0].subject,
          "Hi {{first_name}}, quick one")
    check("body renamed and signature stripped",
          "{{accountSignature}}" in spec.steps[0].variants[0].body, False)
    check("body carries the renamed company/location tokens",
          "{{company_name}}" in spec.steps[0].variants[0].body
          and "{{location}}" in spec.steps[0].variants[0].body, True)
    check("copy_pending", spec.copy_pending, False)
    check("no unmapped", spec.unmapped_tokens, ())
    check("no unfillable", spec.unfillable_tokens, ())
    check("signature_stripped is True: this section's raw body carries "
          "{{accountSignature}} before (b) drops it",
          spec.signature_stripped, True)


def test_fixture_uneven_variant_counts_per_step():
    spec = _fixture_specs()["podcast/Ops/L3/Head/11-250/fx-uneven-variants"]
    check("status", spec.status, "active")
    check("signature_stripped is False: this section never carries "
          "{{accountSignature}} to begin with",
          spec.signature_stripped, False)
    check("delays", spec.delays, (3, 5, 0))
    check("three steps", len(spec.steps), 3)
    check("variant counts differ per step (3, 1, 1)",
          tuple(len(s.variants) for s in spec.steps), (3, 1, 1))
    check("step delays carried verbatim (after-semantics, no inversion)",
          tuple(s.delay_after_days for s in spec.steps), (3, 5, 0))
    check("blank subject on step 2 parses to empty string, not None",
          spec.steps[1].variants[0].subject, "")
    check("required_vars includes outreach_hook, renamed table untouched it",
          spec.required_vars, ("first_name", "outreach_hook"))


def test_fixture_paused_status_maps_correctly():
    spec = _fixture_specs()["mentorship/L4/Owner/11-250/fx-paused-status"]
    check("Paused (2) -> paused", spec.status, "paused")
    check("three steps, delays intact", spec.delays, (3, 5, 0))


def test_fixture_copy_pending_flag():
    spec = _fixture_specs()["content/Ops/L2/Manager/11-250/fx-copy-pending"]
    check("copy_pending detected in subject or body", spec.copy_pending, True)
    check("required_vars renamed", spec.required_vars, ("first_name", "company_name"))


def test_fixture_copy_pending_true_only_for_that_one_section():
    specs = _fixture_specs()
    pending = [name for name, spec in specs.items() if spec.copy_pending]
    check("exactly one fixture section is copy_pending",
          pending, ["content/Ops/L2/Manager/11-250/fx-copy-pending"])


def test_fixture_personalization_carried_unchanged():
    spec = _fixture_specs()["sales/Leasing/L4/Owner/11-250/fx-personalization-carry"]
    check("personalization token survives rename+strip verbatim",
          "{{personalization}}" in spec.steps[0].variants[0].body, True)
    check("reported as unfillable, not unmapped",
          spec.unfillable_tokens, ("personalization",))
    check("never counted as unmapped", spec.unmapped_tokens, ())
    check("empty required vars parses to empty tuple", spec.required_vars, ())


def test_fixture_unknown_status_and_unmapped_token():
    spec = _fixture_specs()["sales/Ops/L2/Manager/11-250/fx-unknown-status-and-unmapped"]
    check("Bounced (9) is not in the closed map -> unknown", spec.status, "unknown")
    check("unmapped token reported", spec.unmapped_tokens, ("weirdToken",))
    check("two-address bcc_list parses as a tuple of two",
          spec.bcc_list, ("luka+crm@riverwelldata.com", "ops@naironai.com"))


def test_fixture_whitespace_tolerant_rename_and_lastname_email():
    spec = _fixture_specs()["sales/Maintenance/L3/Head/11-250/fx-whitespace-tolerant"]
    body = spec.steps[0].variants[0].body
    check("firstName renamed despite inner whitespace",
          "{{first_name}}" in spec.steps[0].variants[0].subject, True)
    check("lastName renamed", "{{last_name}}" in body, True)
    check("email is a known token, present verbatim", "{{email}}" in body, True)
    check("whitespace-padded accountSignature still stripped",
          "accountSignature" in body, False)
    check("required_vars all renamed", spec.required_vars,
          ("first_name", "last_name", "email"))
    check("no unmapped, no unfillable",
          (spec.unmapped_tokens, spec.unfillable_tokens), ((), ()))


# ---------------------------------------------------------------- FAIL LOUD

def _bad_section_text(name_fragment: str) -> str:
    text = open(_BAD_FIXTURE, encoding="utf-8").read()
    for chunk in cd._SECTION_SPLIT_RE.split(text)[1:]:
        if chunk.split("\n", 1)[0].strip().endswith(name_fragment):
            return "### " + chunk
    raise AssertionError(f"no bad-fixture section ending in {name_fragment!r}")


def test_missing_config_table_raises():
    _expect_raises("no config table at all",
                    parse_text, _bad_section_text("fx-bad-no-config-table"))


def test_delay_step_count_mismatch_raises():
    _expect_raises("delays length != step count",
                    parse_text, _bad_section_text("fx-bad-delay-mismatch"))


def test_zero_step_blocks_raises():
    text = (
        "### sales/Ops/L4/Owner/11-250/fx-zero-steps\n\n"
        "Instantly id: `aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa`  \n"
        "Tab row 2 · target_level `L4` · persona `Owner` · use-case `fx-zero-steps` · live column `TRUE`\n\n"
        "| field | value |\n|---|---|\n| status | Draft (0) |\n| senders | 57 |\n"
        "| bcc_list | luka+crm@riverwelldata.com |\n| text_only | True |\n| daily_limit | 10000 |\n"
        "| email_gap | 12 |\n| delays per step | [0] |\n"
        "| schedule window / timezone | 09:00–18:00 / America/Detroit |\n"
        "| required vars (tab) | firstName |\n| variables copy actually uses | firstName |\n"
        "| variables outside the known set | (none) |\n\n"
        "judge_campaign flags: preflight:draft_needs_activation\n"
    )
    _expect_raises("no **Step** blocks at all", parse_text, text)


def test_zero_variant_step_raises():
    text = (
        "### sales/Ops/L4/Owner/11-250/fx-zero-variants\n\n"
        "Instantly id: `bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb`  \n"
        "Tab row 2 · target_level `L4` · persona `Owner` · use-case `fx-zero-variants` · live column `TRUE`\n\n"
        "| field | value |\n|---|---|\n| status | Draft (0) |\n| senders | 57 |\n"
        "| bcc_list | luka+crm@riverwelldata.com |\n| text_only | True |\n| daily_limit | 10000 |\n"
        "| email_gap | 12 |\n| delays per step | [0] |\n"
        "| schedule window / timezone | 09:00–18:00 / America/Detroit |\n"
        "| required vars (tab) | firstName |\n| variables copy actually uses | firstName |\n"
        "| variables outside the known set | (none) |\n\n"
        "judge_campaign flags: preflight:draft_needs_activation\n\n"
        "**Step 1** (delay 0d)\n\n"
        "no _Variant_ block follows this step header at all.\n"
    )
    _expect_raises("a Step header with no variant blocks", parse_text, text)


def test_parse_never_returns_a_half_built_dict_on_error():
    # parse_text raises before returning anything for a doc where the FIRST
    # section is fine and the SECOND is broken — the good one must not leak
    # out as a partial result. This is `parse`/`parse_text`'s deliberate,
    # permanent contract (the `--validate` CLI wants an all-or-nothing
    # verdict); `parse_lenient`/`parse_text_lenient` below are the OTHER
    # contract, for a caller that must not lose 34 good campaigns to 1 bad
    # one (WP12 review, 2026-09-15).
    good = open(_GOOD_FIXTURE, encoding="utf-8").read()
    bad_section = _bad_section_text("fx-bad-no-config-table")
    combined = good + "\n" + bad_section
    _expect_raises("a good section followed by a broken one still raises whole",
                    parse_text, combined)


def test_lenient_isolates_one_bad_section_and_keeps_the_good_ones():
    good = open(_GOOD_FIXTURE, encoding="utf-8").read()
    bad_section = _bad_section_text("fx-bad-no-config-table")
    combined = good + "\n" + bad_section
    specs, errors = parse_text_lenient(combined)
    good_specs, _ = parse_text_lenient(good)
    check("every good section still parses despite the trailing bad one",
          sorted(specs), sorted(good_specs))
    check("the bad section is named in errors, not silently dropped",
          any(name.endswith("fx-bad-no-config-table") for name in errors), True)
    check("the bad section never sneaks into specs",
          any(name.endswith("fx-bad-no-config-table") for name in specs), False)


def test_lenient_a_bad_section_first_does_not_cost_the_good_one_after_it():
    good = open(_GOOD_FIXTURE, encoding="utf-8").read()
    bad_section = _bad_section_text("fx-bad-delay-mismatch")
    combined = bad_section + "\n" + good
    specs, errors = parse_text_lenient(combined)
    good_specs, _ = parse_text_lenient(good)
    check("order doesn't matter: the good sections after a bad one still parse",
          sorted(specs), sorted(good_specs))
    check("exactly one error, for the bad section",
          list(errors), [n for n in errors if n.endswith("fx-bad-delay-mismatch")])


def test_lenient_error_message_is_the_same_carried_by_the_strict_raise():
    bad_section = _bad_section_text("fx-bad-no-config-table")
    _, errors = parse_text_lenient(bad_section)
    try:
        parse_text(bad_section)
        raise AssertionError("expected CopyDocError")
    except CopyDocError as e:
        strict_message = str(e)
    name = next(iter(errors))
    check("lenient records the identical message the strict parser raises",
          errors[name], strict_message)


def test_lenient_on_a_clean_doc_has_no_errors_and_matches_strict():
    good = open(_GOOD_FIXTURE, encoding="utf-8").read()
    specs, errors = parse_text_lenient(good)
    strict_specs = parse_text(good)
    check("no errors on an entirely well-formed doc", errors, {})
    check("lenient matches strict when nothing is broken",
          sorted(specs), sorted(strict_specs))


def test_lenient_an_unnamed_heading_still_raises():
    # There is no name to file the error under, so this one case stays
    # fatal even for the lenient parser.
    _expect_raises("a '### ' heading with an empty name", parse_text_lenient, "### \n\nbody\n")


def test_parse_lenient_reads_the_real_doc_with_no_errors():
    specs, errors = parse_lenient()
    check("the real doc has 35 clean campaigns under the lenient parser too",
          len(specs), 35)
    check("no malformed sections in the real doc", errors, {})


# ---------------------------------------------------------------- validate_lines / CLI

def test_validate_lines_format():
    specs = _fixture_specs()
    lines = validate_lines({"sales/Ops/L4/Owner/11-250/fx-basic-rename":
                             specs["sales/Ops/L4/Owner/11-250/fx-basic-rename"]})
    check("one line", len(lines), 1)
    line = lines[0]
    check("names the campaign", line.startswith("sales/Ops/L4/Owner/11-250/fx-basic-rename"), True)
    check("carries steps=", "steps=1" in line, True)
    check("carries variants=", "variants=2" in line, True)
    check("copy_pending=n", "copy_pending=n" in line, True)
    check("unmapped placeholder is a dash when empty", "unmapped=-" in line, True)
    check("unfillable placeholder is a dash when empty", "unfillable=-" in line, True)


def test_validate_lines_lists_unmapped_and_unfillable_by_name():
    specs = _fixture_specs()
    key = "sales/Ops/L2/Manager/11-250/fx-unknown-status-and-unmapped"
    line = validate_lines({key: specs[key]})[0]
    check("unmapped token named", "unmapped=weirdToken" in line, True)

    key2 = "sales/Leasing/L4/Owner/11-250/fx-personalization-carry"
    line2 = validate_lines({key2: specs[key2]})[0]
    check("unfillable token named", "unfillable=personalization" in line2, True)


def test_cli_exit_1_on_the_good_fixture_because_it_has_an_unmapped_token():
    rc = copy_doc_main(["--validate", _GOOD_FIXTURE])
    check("exit 1: the fixture deliberately carries one unmapped token", rc, 1)


def test_cli_exit_1_on_a_malformed_doc():
    rc = copy_doc_main(["--validate", _BAD_FIXTURE])
    check("exit 1: CopyDocError caught and reported, not raised out of main", rc, 1)


def test_cli_exit_0_on_the_real_doc():
    rc = copy_doc_main(["--validate", COPY_DOC])
    check("the real doc is clean: exit 0", rc, 0)


def test_cli_default_path_is_copy_doc_constant():
    rc = copy_doc_main([])
    check("no --validate given: defaults to COPY_DOC, still clean", rc, 0)


# ---------------------------------------------------------------- the real doc

def test_real_doc_parses_to_35_campaigns():
    specs = parse()
    check("35 campaigns", len(specs), 35)


def test_real_doc_keys_are_exactly_its_35_headings():
    text = open(COPY_DOC, encoding="utf-8").read()
    headings = []
    for chunk in cd._SECTION_SPLIT_RE.split(text)[1:]:
        first_line = chunk.split("\n", 1)[0].strip()
        if "/" in first_line:  # a real campaign heading, not a lane divider
            headings.append(first_line)
    specs = parse()
    check("parsed keys == the doc's own ### headings",
          sorted(specs.keys()), sorted(headings))


def test_real_doc_lane_shape_matches_design_section_3_2():
    specs = parse()
    by_lane: dict[str, set[tuple[int, tuple[int, ...]]]] = {}
    for name, spec in specs.items():
        lane = name.split("/", 1)[0]
        shape = (len(spec.steps), tuple(len(s.variants) for s in spec.steps))
        by_lane.setdefault(lane, set()).add(shape)

    check("24 sales campaigns, 1 step / 2 variants",
          sum(1 for n in specs if n.startswith("sales/")), 24)
    check("sales campaigns are uniformly 1-step/2-variant",
          by_lane.get("sales"), {(1, (2,))})

    check("4 podcast campaigns, 3 steps",
          sum(1 for n in specs if n.startswith("podcast/")), 4)
    check("4 mentorship campaigns, 3 steps",
          sum(1 for n in specs if n.startswith("mentorship/")), 4)
    check("3 content campaigns, 3 steps",
          sum(1 for n in specs if n.startswith("content/")), 3)


def test_real_doc_delays_are_after_semantics_never_inverted():
    specs = parse()
    for name, spec in specs.items():
        if len(spec.steps) == 1:
            check(f"{name}: single-step delay is [0]", spec.delays, (0,))
        elif len(spec.steps) == 3:
            check(f"{name}: three-step delay is our after-semantics [3, 5, 0]",
                  spec.delays, (3, 5, 0))


def test_real_doc_renamed_spelling_actually_appears():
    # The absence check (below) would pass vacuously on a doc with no name
    # tokens at all. Prove the renamed spellings are actually present.
    specs = parse()
    seen_first_name = False
    seen_company_name = False
    for spec in specs.values():
        for step in spec.steps:
            for variant in step.variants:
                text = variant.subject + variant.body
                seen_first_name = seen_first_name or "{{first_name}}" in text
                seen_company_name = seen_company_name or "{{company_name}}" in text
    check("{{first_name}} appears somewhere in the real doc", seen_first_name, True)
    check("{{company_name}} appears somewhere in the real doc", seen_company_name, True)


def test_real_doc_has_no_leftover_old_spelling_anywhere():
    # If rename_variables ever regressed, scan_tokens's own assert would have
    # already raised during parse() — this is a second, independent check
    # straight over the parsed text.
    specs = parse()
    for name, spec in specs.items():
        for step in spec.steps:
            for variant in step.variants:
                for old in VAR_RENAMES:
                    check(f"{name}: no literal {{{{{old}}}}} survives in subject",
                          old in variant.subject, False)
                    check(f"{name}: no literal {{{{{old}}}}} survives in body",
                          old in variant.body, False)


def test_real_doc_never_has_the_signature_token_left_in_a_body():
    specs = parse()
    for name, spec in specs.items():
        for step in spec.steps:
            for variant in step.variants:
                check(f"{name}: accountSignature stripped",
                      "accountSignature" in variant.body, False)


def test_real_doc_signature_stripped_flag_is_reachable_and_sales_only():
    """WP12 review finding: `copy:signature_stripped` was in the flag
    vocabulary but nothing on `CampaignSpec` could ever set it, so the
    real doc's 24 sales campaigns lost their signature line silently. This
    checks the flag's only source (`CampaignSpec.signature_stripped`)
    actually fires on the real doc, and only where {{accountSignature}}
    lived (sales — never podcast/mentorship/content, design §3.2)."""
    specs = parse()
    stripped = [name for name, spec in specs.items() if spec.signature_stripped]
    check("at least one real campaign had accountSignature stripped",
          len(stripped) > 0, True)
    check("every campaign with the flag set is sales-lane",
          all(name.startswith("sales/") for name in stripped), True)


def test_real_doc_sender_counts_and_bcc_present_on_every_campaign():
    specs = parse()
    for name, spec in specs.items():
        check(f"{name}: sender_count is a positive count, not an email list",
              spec.sender_count > 0, True)
        check(f"{name}: bcc_list is a non-empty tuple of strings",
              len(spec.bcc_list) > 0 and all(isinstance(a, str) for a in spec.bcc_list), True)


# ---------------------------------------------------------------- WPL3 U1: LinkedIn parser

def test_scan_tokens_default_args_are_unchanged_for_existing_callers():
    # No `known=`/`unfillable=` passed: must behave exactly as the
    # single-argument function did before the widening.
    known, unmapped, unfillable = scan_tokens(
        "{{first_name}} {{personalization}} {{weird_one}}")
    check("scan_tokens default known", known, ("first_name",))
    check("scan_tokens default unmapped", unmapped, ("weird_one",))
    check("scan_tokens default unfillable", unfillable, ("personalization",))


def test_sender_first_name_unmapped_by_default_known_under_linkedin():
    known, unmapped, unfillable = scan_tokens("{{sender_first_name}}")
    check("sender_first_name unmapped under default known", unmapped,
          ("sender_first_name",))
    check("sender_first_name not known under default known", known, ())

    known2, unmapped2, unfillable2 = scan_tokens(
        "{{sender_first_name}}", known=LINKEDIN_KNOWN_TOKENS)
    check("sender_first_name known under LINKEDIN_KNOWN_TOKENS", known2,
          ("sender_first_name",))
    check("sender_first_name not unmapped under LINKEDIN_KNOWN_TOKENS", unmapped2, ())

    check("LINKEDIN_KNOWN_TOKENS is KNOWN_TOKENS plus sender_first_name",
          LINKEDIN_KNOWN_TOKENS, KNOWN_TOKENS | {"sender_first_name"})
    check("KNOWN_TOKENS itself never gained sender_first_name",
          "sender_first_name" in KNOWN_TOKENS, False)


def test_linkedin_fixture_has_exactly_eight_sections_keyed_by_heading():
    specs = parse_linkedin(_LI_GOOD_FIXTURE)
    check("fixture section names", set(specs.keys()), {
        "li/podcast/L4/Owner/no-note",
        "li/podcast/L4/Owner/note",
        "li/mentorship/L4/Owner/note",
        "li/content/L2/Manager/no-note",
        "li/sales/L3/Ops/note",
        "li/sales/L3/Ops/no-note",
        "li/mentorship/L4/Owner/no-note",
        "li/content/L2/Manager/note",
    })


def test_linkedin_fixture_no_note_sections_have_blank_request_and_no_note():
    specs = parse_linkedin(_LI_GOOD_FIXTURE)
    no_note_names = (
        "li/podcast/L4/Owner/no-note",
        "li/content/L2/Manager/no-note",
        "li/sales/L3/Ops/no-note",
        "li/mentorship/L4/Owner/no-note",
    )
    check("exactly 4 no-note sections in the fixture",
          {n for n in specs if n.endswith("/no-note")}, set(no_note_names))
    for name in no_note_names:
        spec = specs[name]
        check(f"{name}: blank request body", spec.messages[0].body, "")
        check(f"{name}: has_note False", spec.has_note, False)
        check(f"{name}: note_chars 0", spec.note_chars, 0)
        check(f"{name}: request kind/index", (spec.messages[0].kind, spec.messages[0].index),
              (LINKEDIN_REQUEST, 0))


def test_linkedin_fixture_note_sections_have_a_real_note():
    specs = parse_linkedin(_LI_GOOD_FIXTURE)
    for name in ("li/podcast/L4/Owner/note", "li/mentorship/L4/Owner/note",
                 "li/sales/L3/Ops/note", "li/content/L2/Manager/note"):
        spec = specs[name]
        check(f"{name}: has_note True", spec.has_note, True)
        check(f"{name}: note_chars matches body length", spec.note_chars,
              len(spec.messages[0].body))


def test_linkedin_fixture_no_delay_labels_default_to_0_3_7_0():
    # li/podcast/L4/Owner/no-note carries no "(+N days)" label anywhere.
    spec = parse_linkedin(_LI_GOOD_FIXTURE)["li/podcast/L4/Owner/no-note"]
    check("default delays", [m.delay_after_days for m in spec.messages], [0, 3, 7, 0])
    check("all defaulted", [m.delay_explicit for m in spec.messages],
          [False, False, False, False])
    check("delays_defaulted True", spec.delays_defaulted, True)
    check("LINKEDIN_DEFAULT_DELAYS", LINKEDIN_DEFAULT_DELAYS, (3, 7))


def test_linkedin_fixture_explicit_delay_labels_shift_onto_the_prior_message():
    # li/podcast/L4/Owner/note carries "Message 2 (+5 days)" and
    # "Message 3 (+9 days)" -> message 1's delay is 5 (from Message 2's own
    # label), message 2's delay is 9 (from Message 3's own label), message 3
    # (last) is always 0, and nothing here was defaulted.
    spec = parse_linkedin(_LI_GOOD_FIXTURE)["li/podcast/L4/Owner/note"]
    delays = [m.delay_after_days for m in spec.messages]
    explicit = [m.delay_explicit for m in spec.messages]
    check("delays with two explicit annotations", delays, [0, 5, 9, 0])
    check("explicit flags", explicit, [False, True, True, False])
    check("delays_defaulted False (nothing defaulted)", spec.delays_defaulted, False)
    check("last message kind/index", (spec.messages[-1].kind, spec.messages[-1].index),
          (LINKEDIN_MESSAGE, 3))


def test_linkedin_fixture_approval_markers_cover_all_three_states():
    specs = parse_linkedin(_LI_GOOD_FIXTURE)
    yes_spec = specs["li/podcast/L4/Owner/no-note"]
    check("**Approve:** yes -> approved True", yes_spec.approved, True)
    check("approval_note verbatim value", yes_spec.approval_note, "yes")

    changes_spec = specs["li/mentorship/L4/Owner/note"]
    check("Approve: changes -> approved False", changes_spec.approved, False)
    check("approval_note verbatim value", changes_spec.approval_note, "changes")

    unmarked_spec = specs["li/content/L2/Manager/no-note"]
    check("no marker -> approved None", unmarked_spec.approved, None)
    check("no marker -> approval_note empty", unmarked_spec.approval_note, "")


def test_linkedin_fixture_note_chars_320_over_the_cap_parser_only_reports():
    # The parser never enforces LINKEDIN_NOTE_MAX; it only reports the
    # count. The length stop (copy:note_too_long) belongs to the reconciler.
    spec = parse_linkedin(_LI_GOOD_FIXTURE)["li/sales/L3/Ops/note"]
    check("note_chars 320", spec.note_chars, 320)
    check("320 is over LINKEDIN_NOTE_MAX (280)", spec.note_chars > LINKEDIN_NOTE_MAX, True)
    check("parsing itself does not raise on an over-cap note", spec.has_note, True)


def test_linkedin_fixture_unfillable_and_unmapped_tokens():
    spec = parse_linkedin(_LI_GOOD_FIXTURE)["li/sales/L3/Ops/no-note"]
    check("personalization is unfillable", spec.unfillable_tokens, ("personalization",))
    check("job_title is unmapped", spec.unmapped_tokens, ("job_title",))


def test_linkedin_fixture_copy_pending_flag():
    spec = parse_linkedin(_LI_GOOD_FIXTURE)["li/mentorship/L4/Owner/no-note"]
    check("copy_pending True", spec.copy_pending, True)

    others = parse_linkedin(_LI_GOOD_FIXTURE)
    check("copy_pending True for exactly one section",
          [n for n, s in others.items() if s.copy_pending],
          ["li/mentorship/L4/Owner/no-note"])


def test_linkedin_fixture_two_message_section_stays_valid_with_delays_0_3_0():
    # li/content/L2/Manager/note carries only Message 1 and Message 2 —
    # fewer than the usual three, and still a valid section.
    spec = parse_linkedin(_LI_GOOD_FIXTURE)["li/content/L2/Manager/note"]
    check("request + 2 messages, not 4", len(spec.messages), 3)
    check("delays [0, 3, 0]", [m.delay_after_days for m in spec.messages], [0, 3, 0])
    check("message 1 defaulted, message 2 (last) is not", spec.delays_defaulted, True)


def test_linkedin_fixture_tokens_accumulate_across_the_whole_section():
    spec = parse_linkedin(_LI_GOOD_FIXTURE)["li/sales/L3/Ops/note"]
    check("known tokens include request + message vars",
          set(spec.known_tokens),
          {"first_name", "company_name", "sender_first_name"})


def test_linkedin_fixture_bogus_stat_bullets_are_ignored_by_the_parser():
    # li/podcast/L4/Owner/no-note's own "- chars: 999 | words: 999" /
    # "- variables: nonexistent_token_zzz" bullets under its Request block
    # disagree with the real (blank) body — proving the parser never reads
    # them for anything.
    spec = parse_linkedin(_LI_GOOD_FIXTURE)["li/podcast/L4/Owner/no-note"]
    check("request body is really blank, not 999 chars", spec.messages[0].body, "")
    check("the bogus token never entered known/unmapped/unfillable",
          "nonexistent_token_zzz" in (spec.known_tokens + spec.unmapped_tokens
                                       + spec.unfillable_tokens), False)
    for m in spec.messages:
        check(f"{m.kind}{m.index}: no stray bullet text leaked into the body",
              ("chars:" in m.body) or ("variables:" in m.body), False)


def test_linkedin_lenient_isolates_bad_sections_and_keeps_the_good_one():
    specs, errors = parse_linkedin_lenient(_LI_BAD_FIXTURE)
    check("only the good section survives", set(specs.keys()),
          {"li/podcast/L4/Owner/no-note"})
    check("five bad sections recorded by name", set(errors.keys()), {
        "li/bad/L4/Owner/no-request",
        "li/bad/L4/Owner/no-messages",
        "li/bad/L4/Owner/gap",
        "li/bad/L4/Owner/blank-message",
        "li/bad/L4/Owner/no-fence",
    })
    check("no **Request** block",
          "no **Request** block" in errors["li/bad/L4/Owner/no-request"], True)
    check("zero **Message N** blocks",
          "zero **Message N** blocks" in errors["li/bad/L4/Owner/no-messages"], True)
    check("message numbers not contiguous",
          "not contiguous from 1" in errors["li/bad/L4/Owner/gap"], True)
    check("blank placeholder used in a Message block",
          "blank placeholder used in a Message block" in errors["li/bad/L4/Owner/blank-message"],
          True)
    check("label with no fenced body",
          "has no fenced body" in errors["li/bad/L4/Owner/no-fence"], True)
    check("every error prefixed with its section name",
          all(errors[name].startswith(name + ":") for name in errors), True)


def test_linkedin_parse_strict_raises_on_the_bad_fixture():
    _expect_raises("strict parse_linkedin raises on the bad fixture",
                    parse_linkedin, _LI_BAD_FIXTURE)


def test_linkedin_an_unnamed_heading_still_raises_even_lenient():
    _expect_raises("strict: '## ' with no name raises",
                    parse_linkedin_text, "## \nbody\n")
    _expect_raises("lenient: '## ' with no name still raises",
                    parse_linkedin_text_lenient, "## \nbody\n")


def test_linkedin_non_li_sections_are_discarded_without_error():
    text = (
        "# Title\n\nSome preamble.\n\n---\n\n"
        "## not-a-campaign-heading\n\nignored text\n\n---\n\n"
        "## li/only/one\n\n**Request**\n```\n"
        "(blank — no note, plain connection request)\n```\n\n"
        "**Message 1**\n```\nBody one.\n\n- {{sender_first_name}}\n```\n"
    )
    specs = parse_linkedin_text(text)
    check("only the li/ section is kept", set(specs.keys()), {"li/only/one"})


def test_linkedin_validate_lines_format():
    specs = parse_linkedin(_LI_GOOD_FIXTURE)
    lines = linkedin_validate_lines(specs)
    check("one line per campaign", len(lines), len(specs))
    for line in lines:
        check(f"line has the steps field: {line!r}", "steps=" in line, True)
        check(f"line has the note field: {line!r}", "· note=" in line, True)
        check(f"line has the approved field: {line!r}", "· approved=" in line, True)
        check(f"line has the delays field: {line!r}", "· delays=" in line, True)
        check(f"line has the unmapped field: {line!r}", "· unmapped=" in line, True)
        check(f"line has the unfillable field: {line!r}", "· unfillable=" in line, True)


def test_linkedin_cli_exit_1_on_the_good_fixture_because_it_has_an_unmapped_token():
    check("--linkedin exit code on the fixture",
          copy_doc_main(["--linkedin", "--validate", _LI_GOOD_FIXTURE]), 1)


def test_linkedin_cli_exit_1_on_a_malformed_doc():
    check("--linkedin exit code on the bad fixture",
          copy_doc_main(["--linkedin", "--validate", _LI_BAD_FIXTURE]), 1)


def test_linkedin_cli_exit_0_on_the_real_doc():
    check("--linkedin exit code on the real doc", copy_doc_main(["--linkedin"]), 0)


def test_linkedin_cli_bare_validate_reads_the_linkedin_constant():
    # `--linkedin --validate` with no PATH parses LINKEDIN_COPY_DOC (2026-10-08).
    check("--linkedin --validate (no PATH) exit code", copy_doc_main(["--linkedin", "--validate"]), 0)
    check("--validate PATH still reads PATH",
          copy_doc_main(["--linkedin", "--validate", _LI_BAD_FIXTURE]), 1)


def test_linkedin_cli_default_path_is_the_linkedin_constant():
    # The approved October copy (Luka, 2026-10-08); the 2026-09-16 doc is
    # history only.
    check("LINKEDIN_COPY_DOC points at the approved October doc", LINKEDIN_COPY_DOC,
          "context/strategy/linkedin-copy-2026-10.md")


def test_linkedin_cli_without_the_flag_uses_the_old_parser_and_default_path():
    # Byte-identical to the pre-existing Smartlead-doc CLI path: no
    # --linkedin means COPY_DOC's parser (splits on '### ', which the
    # LinkedIn fixture has none of) — zero sections, clean, exit 0 — not
    # the LinkedIn parser's 8-section reading of the same file.
    check("no --linkedin against the li fixture: old parser sees 0 sections",
          copy_doc_main(["--validate", _LI_GOOD_FIXTURE]), 0)



_LI_LANES = ("podcast", "mentorship", "sales")
_LI_SENDERS = ("luka", "mahan")


def test_real_linkedin_doc_has_exactly_12_sections_lane_x_sender_x_note():
    # 3 lanes x 2 senders (one engine seat each) x note / no-note: the
    # 50/50 note test is two rows per lane per sender (2026-10-08).
    specs = parse_linkedin()
    check("12 LinkedIn campaigns", len(specs), 12)
    check("names are li/<lane>/L4/<sender>/<note|no-note>", set(specs.keys()), {
        f"li/{lane}/L4/{sender}/{variant}"
        for lane in _LI_LANES for sender in _LI_SENDERS
        for variant in ("no-note", "note")
    })


def test_real_linkedin_doc_every_section_has_3_messages_with_delays_0_3_0():
    # Request, message 1 on accept, one follow-up 3 days later.
    specs = parse_linkedin()
    for name, spec in specs.items():
        check(f"{name}: 3 messages", len(spec.messages), 3)
        check(f"{name}: delays [0,3,0]",
              [m.delay_after_days for m in spec.messages], [0, 3, 0])


def test_real_linkedin_doc_no_note_sections_have_no_note():
    specs = parse_linkedin()
    no_note = [name for name in specs if name.endswith("/no-note")]
    check("exactly 6 no-note sections", len(no_note), 6)
    for name in no_note:
        check(f"{name}: has_note False", specs[name].has_note, False)
        check(f"{name}: request body blank", specs[name].messages[0].body, "")


def test_real_linkedin_doc_note_and_no_note_differ_only_in_the_request():
    # The 50/50 test isolates the note: within one lane and sender, the
    # /note and /no-note sections carry byte-identical messages 1 and 2.
    specs = parse_linkedin()
    for lane in _LI_LANES:
        for sender in _LI_SENDERS:
            base = f"li/{lane}/L4/{sender}"
            note, no_note = specs[f"{base}/note"], specs[f"{base}/no-note"]
            check(f"{base}: note has a note", note.has_note, True)
            check(f"{base}: note opens with first_name",
                  note.messages[0].body.startswith("{{first_name}}, "), True)
            check(f"{base}: messages 1-2 identical",
                  [m.body for m in note.messages[1:]],
                  [m.body for m in no_note.messages[1:]])


def test_real_linkedin_doc_every_message_1_opens_with_the_hook():
    # Every lane is a hook lane (render_linkedin.HOOK_LANES, 2026-10-08).
    specs = parse_linkedin()
    for name, spec in specs.items():
        check(f"{name}: message 1 carries outreach_hook",
              "{{outreach_hook}}" in spec.messages[1].body, True)


def test_real_linkedin_doc_note_sections_stay_under_the_character_cap():
    specs = parse_linkedin()
    for name, spec in specs.items():
        if spec.has_note:
            check(f"{name}: note_chars <= LINKEDIN_NOTE_MAX",
                  spec.note_chars <= LINKEDIN_NOTE_MAX, True)


def test_real_linkedin_doc_has_no_unmapped_tokens_anywhere():
    specs = parse_linkedin()
    for name, spec in specs.items():
        check(f"{name}: no unmapped tokens", spec.unmapped_tokens, ())


def test_real_linkedin_doc_every_section_is_approved():
    # Luka approved all 12 on 2026-10-08 ("other than that its live").
    specs = parse_linkedin()
    for name, spec in specs.items():
        check(f"{name}: approved True", spec.approved, True)
        check(f"{name}: approval note", spec.approval_note, "yes")


def test_linkedin_parse_lenient_reads_the_good_fixture_with_no_errors():
    specs, errors = parse_linkedin_lenient(_LI_GOOD_FIXTURE)
    check("no errors on a clean doc", errors, {})
    check("lenient matches strict on a clean doc", specs, parse_linkedin(_LI_GOOD_FIXTURE))


# ---------------------------------------------------------------- WPU8 U1: LinkedIn copy variants

def test_wpu8_max_variants_constant_is_3():
    check("LINKEDIN_MAX_VARIANTS", LINKEDIN_MAX_VARIANTS, 3)


def test_wpu8_real_linkedin_doc_variant_counts_all_1_and_descriptor_line_ignored():
    # No real section carries a `**Variant N**` label: the note test is
    # two campaigns, never a variant inside one (a blank request cannot
    # carry a variant, `_li_collect_bodies`), so every real message's
    # `bodies` tuple stays length 1.
    specs = parse_linkedin()
    check("12 sections", len(specs), 12)
    for name, spec in specs.items():
        check(f"{name}: variant_counts is all 1s",
              spec.variant_counts, tuple(1 for _ in spec.messages))
        for m in spec.messages:
            check(f"{name} {m.kind}{m.index}: bodies is (body,)", m.bodies, (m.body,))


def test_wpu8_good_fixture_variant_counts_per_section():
    specs = parse_linkedin(_WPU8_GOOD_FIXTURE)
    check("3 sections in the good fixture", set(specs.keys()), {
        "li/podcast/L4/Owner/no-note",
        "li/sales/L3/Ops/note",
        "li/content/L2/Manager/no-note",
    })
    check("podcast/no-note: zero variant labels anywhere -> all single-body",
          specs["li/podcast/L4/Owner/no-note"].variant_counts, (1, 1, 1, 1))
    check("sales/note: request=2 message1=2 message2=3 message3=1",
          specs["li/sales/L3/Ops/note"].variant_counts, (2, 2, 3, 1))
    check("content/no-note: request=1 message1=2 message2=1 message3=1",
          specs["li/content/L2/Manager/no-note"].variant_counts, (1, 2, 1, 1))


def test_wpu8_bodies_0_is_body_identity_across_both_fixtures_and_the_real_doc():
    good_specs = parse_linkedin(_WPU8_GOOD_FIXTURE)
    bad_specs, bad_errors = parse_linkedin_lenient(_WPU8_BAD_FIXTURE)
    check("exactly the keeper survives the bad fixture", set(bad_specs.keys()),
          {"li/good/keeper"})
    real_specs = parse_linkedin()
    for specs in (good_specs, bad_specs, real_specs):
        for name, spec in specs.items():
            for m in spec.messages:
                check(f"{name} {m.kind}{m.index}: bodies[0] is body",
                      m.bodies[0] is m.body, True)


def test_wpu8_good_fixture_variants_carry_the_same_token_set_as_variant_1():
    spec = parse_linkedin(_WPU8_GOOD_FIXTURE)["li/sales/L3/Ops/note"]
    msg2 = spec.messages[2]
    check("message 2 has 3 bodies", len(msg2.bodies), 3)
    known0, unmapped0, unfillable0 = scan_tokens(msg2.bodies[0], known=LINKEDIN_KNOWN_TOKENS)
    base = frozenset(known0) | frozenset(unmapped0) | frozenset(unfillable0)
    for body in msg2.bodies[1:]:
        k, u, f = scan_tokens(body, known=LINKEDIN_KNOWN_TOKENS)
        check("variant token set matches variant 1's",
              frozenset(k) | frozenset(u) | frozenset(f), base)


def test_wpu8_good_fixture_token_accumulated_once_though_every_variant_carries_it():
    # `{{personalization}}` appears in ALL THREE bodies of the sales
    # section's message 2 (keeping their token sets equal, as the parser
    # requires) — proving `_accumulate` runs over every body in the slot
    # while still de-duplicating in the spec's own known/unfillable tuples.
    spec = parse_linkedin(_WPU8_GOOD_FIXTURE)["li/sales/L3/Ops/note"]
    msg2 = spec.messages[2]
    check("personalization actually appears in every one of message 2's bodies",
          all("{{personalization}}" in b for b in msg2.bodies), True)
    check("personalization appears exactly once in unfillable_tokens",
          spec.unfillable_tokens.count("personalization"), 1)
    check("company_name (also in every body) appears exactly once in known_tokens",
          spec.known_tokens.count("company_name"), 1)


def test_wpu8_good_fixture_collision_variant_colon_descriptor_never_becomes_a_variant():
    spec = parse_linkedin(_WPU8_GOOD_FIXTURE)["li/content/L2/Manager/no-note"]
    check("request stays single-body despite the '**Variant:**' descriptor line",
          spec.messages[0].bodies, ("",))
    check("content section variant_counts unaffected by the descriptor line",
          spec.variant_counts, (1, 2, 1, 1))


def test_wpu8_linkedin_validate_lines_carries_the_variants_term_after_delays():
    specs = parse_linkedin(_WPU8_GOOD_FIXTURE)
    lines = linkedin_validate_lines(specs)
    check("one line per campaign", len(lines), len(specs))
    for line in lines:
        check(f"variants= present: {line!r}", "· variants=" in line, True)
        delays_pos = line.index("· delays=")
        variants_pos = line.index("· variants=")
        check(f"variants comes after delays, nothing reordered: {line!r}",
              variants_pos > delays_pos, True)


def test_wpu8_bad_fixture_strict_parse_raises():
    _expect_raises("strict parse_linkedin raises on the WPU8 bad fixture",
                    parse_linkedin, _WPU8_BAD_FIXTURE)


def test_wpu8_bad_lenient_isolates_all_seven_and_keeps_the_keeper():
    specs, errors = parse_linkedin_lenient(_WPU8_BAD_FIXTURE)
    check("only the keeper survives", set(specs.keys()), {"li/good/keeper"})
    check("seven bad sections recorded by name", set(errors.keys()), {
        "li/bad/noncontiguous",
        "li/bad/too-many",
        "li/bad/duplicate-number",
        "li/bad/no-fence",
        "li/bad/variant-on-blank",
        "li/bad/token-drift",
        "li/bad/identical",
    })
    check("every error names its own section",
          all(errors[name].startswith(name + ":") for name in errors), True)
    check("noncontiguous message names 'not contiguous from 2'",
          "not contiguous from 2" in errors["li/bad/noncontiguous"], True)
    check("too-many message names LINKEDIN_MAX_VARIANTS",
          "LINKEDIN_MAX_VARIANTS" in errors["li/bad/too-many"], True)
    check("duplicate-number message names the repeated label",
          "two **Variant 2** labels" in errors["li/bad/duplicate-number"], True)
    check("no-fence message names the missing fence",
          "has no fenced body" in errors["li/bad/no-fence"], True)
    check("variant-on-blank message names the blank slot",
          "blank but carries a variant" in errors["li/bad/variant-on-blank"], True)
    check("token-drift message names the token-set mismatch",
          "token set differs" in errors["li/bad/token-drift"], True)
    check("identical message names the duplicate body",
          "byte-identical" in errors["li/bad/identical"], True)


def test_wpu8_bad_keeper_section_parses_with_a_real_variant():
    specs, _ = parse_linkedin_lenient(_WPU8_BAD_FIXTURE)
    spec = specs["li/good/keeper"]
    check("keeper's message 1 carries 2 bodies", len(spec.messages[1].bodies), 2)
    check("keeper's variant_counts", spec.variant_counts, (1, 2, 1))


def test_wpu8_variant_more_than_max_raises_with_the_constant_named():
    text = (
        "# t\n\n## li/only/one\n\n"
        "**Request**\n```\n(blank — no note, plain connection request)\n```\n\n"
        "**Message 1**\n```\nPrimary.\n\n- {{sender_first_name}}\n```\n"
        "**Variant 2**\n```\nTwo.\n\n- {{sender_first_name}}\n```\n"
        "**Variant 3**\n```\nThree.\n\n- {{sender_first_name}}\n```\n"
        "**Variant 4**\n```\nFour.\n\n- {{sender_first_name}}\n```\n"
    )
    _expect_raises("more than LINKEDIN_MAX_VARIANTS bodies raises",
                    parse_linkedin_text, text)


def test_wpu8_module_still_has_no_forbidden_imports_after_the_variants_extension():
    # The two existing guard tests already scan the WHOLE file for
    # forbidden imports, so they cover this unit's new code automatically
    # without needing to be edited — this test just pins that the module
    # still compiles clean and still exposes the pure functions this unit
    # added, as a direct regression lock for the extension itself.
    src = open(os.path.join(os.path.dirname(__file__), "copy_doc.py"),
               encoding="utf-8").read()
    for forbidden in ("smartlead", "campaign_reconcile", "dispatch", "provider",
                       "urllib", "socket", "http", "subprocess"):
        check(f"copy_doc.py (post-WPU8) never imports {forbidden}",
              (f"import {forbidden}" in src) or (f"from {forbidden}" in src)
              or (f"from .{forbidden}" in src) or (f"from tools.ingest.{forbidden}" in src),
              False)
    check("_li_variant_bodies exists", hasattr(cd, "_li_variant_bodies"), True)
    check("_li_collect_bodies exists", hasattr(cd, "_li_collect_bodies"), True)


# ---------------------------------------------------------------- module hygiene

def test_module_imports_stdlib_and_dataclasses_only():
    src = open(os.path.join(os.path.dirname(__file__), "copy_doc.py"),
               encoding="utf-8").read()
    for forbidden in ("smartlead", "campaign_reconcile", "dispatch", "provider"):
        check(f"copy_doc.py never imports {forbidden}",
              (f"import {forbidden}" in src) or (f"from .{forbidden}" in src)
              or (f"from tools.ingest.{forbidden}" in src),
              False)


def test_module_makes_no_network_calls_by_construction():
    # `parse` must be pure: a source scan for the modules that would let this
    # file reach a socket at all. Absence of the import is the guarantee,
    # not just absence of a call site.
    src = open(os.path.join(os.path.dirname(__file__), "copy_doc.py"),
               encoding="utf-8").read()
    for forbidden in ("urllib", "socket", "http", "subprocess"):
        check(f"copy_doc.py never imports {forbidden}",
              (f"import {forbidden}" in src) or (f"from {forbidden}" in src),
              False)


def test_dataclasses_are_frozen():
    for cls in (DocVariant, DocStep, CampaignSpec, LinkedInMessage, LinkedInSpec):
        check(f"{cls.__name__} is frozen",
              cls.__dataclass_params__.frozen, True)


def test_var_re_matches_the_documented_shape():
    check("VAR_RE finds names inside braces",
          VAR_RE.findall("{{firstName}} {{ location }}"), ["firstName", "location"])


def test_copy_pending_constant_is_the_literal_string():
    check("COPY_PENDING literal", COPY_PENDING, "COPY PENDING")


# ---------------------------------------------------------------- run all


def test_per_lead_tokens_are_known_and_match_sales_send():
    """DS-3: the 4 per-lead Smartlead variables are known tokens, so
    `copy_stage`'s token scan never calls `subject_1`/`email_1`/`email_2`/
    `email_3` unmapped on the sales hook x magnet campaigns. `sales_send.
    PER_LEAD_VARS` (W4, built in a parallel wave) is meant to pin equal to
    this tuple; the cross-check degrades to a no-op rather than an import
    error while that module doesn't exist yet in this worktree."""
    check("PER_LEAD_TOKENS has exactly the 4 per-lead variables",
          tuple(cd.PER_LEAD_TOKENS), ("subject_1", "email_1", "email_2", "email_3"))
    check("every per-lead token is a known token",
          set(cd.PER_LEAD_TOKENS) <= cd.KNOWN_TOKENS, True)
    check("per-lead and per-pick token sets never collide",
          set(cd.PER_LEAD_TOKENS) & set(cd.PICK_VAR_TOKENS), set())
    try:
        from tools.ingest import sales_send
    except ImportError:
        return
    check("copy_doc.PER_LEAD_TOKENS == sales_send.PER_LEAD_VARS",
          set(cd.PER_LEAD_TOKENS), set(sales_send.PER_LEAD_VARS))


_MAGNET_SPEC = CampaignSpec(
    name="sales/Leasing/L4/C-suite/11-250/magnet", instantly_id=None, tab_row=None,
    status="draft", sender_count=138, bcc_list=("luka+crm@riverwelldata.com",), text_only=True,
    daily_limit=10000, email_gap=12, delays=(3, 5, 0),
    schedule_start="10:00", schedule_end="18:00", timezone="America/Detroit",
    required_vars=("subject_1", "email_1", "email_2", "email_3"),
    steps=(), copy_pending=False, unmapped_tokens=(), unfillable_tokens=(),
    signature_stripped=False)


def test_uses_per_lead_copy():
    pick_spec = dataclasses.replace(
        _MAGNET_SPEC, name="sales/Leasing/L4/C-suite/11-250/slow-listing",
        required_vars=("first_name", "listing_name", "outreach_hook"))
    check("the 4-var per-lead row reads as per-lead copy",
          cd.uses_per_lead_copy(_MAGNET_SPEC), True)
    check("a research-driven row (first_name/listing_name/outreach_hook) does not",
          cd.uses_per_lead_copy(pick_spec), False)
    check("order does not matter (a set comparison)",
          cd.uses_per_lead_copy(dataclasses.replace(
              _MAGNET_SPEC,
              required_vars=("email_1", "email_3", "subject_1", "email_2"))),
          True)
    check("a subset (missing email_3) is not per-lead copy",
          cd.uses_per_lead_copy(dataclasses.replace(
              _MAGNET_SPEC, required_vars=("subject_1", "email_1", "email_2"))),
          False)
    check("extra vars alongside the 4 is not per-lead copy",
          cd.uses_per_lead_copy(dataclasses.replace(
              _MAGNET_SPEC,
              required_vars=("subject_1", "email_1", "email_2", "email_3", "first_name"))),
          False)
    check("no required vars at all is not per-lead copy",
          cd.uses_per_lead_copy(dataclasses.replace(_MAGNET_SPEC, required_vars=())),
          False)


def test_real_doc_four_magnet_sections_parse_as_per_lead_copy():
    specs = cd.parse("context/strategy/campaign-copy-2026-10.md")
    magnet_names = [n for n in specs if n.endswith("/magnet")]
    check("4 magnet campaigns in the live copy doc",
          sorted(magnet_names),
          ["sales/Leasing/L1/Agent/11-250/magnet", "sales/Leasing/L2/Manager/11-250/magnet",
           "sales/Leasing/L3/Head/11-250/magnet", "sales/Leasing/L4/C-suite/11-250/magnet"])
    for name in magnet_names:
        check(f"{name}: uses_per_lead_copy", cd.uses_per_lead_copy(specs[name]), True)
        check(f"{name}: delays [3, 5, 0]", specs[name].delays, (3, 5, 0))
        check(f"{name}: no unmapped tokens", specs[name].unmapped_tokens, ())
        check(f"{name}: bcc luka+crm@riverwelldata.com", specs[name].bcc_list, ("luka+crm@riverwelldata.com",))
        check(f"{name}: plain text", specs[name].text_only, True)
    legacy_sales = [n for n in specs if n.startswith("sales/") and not n.endswith("/magnet")]
    check("the 5 legacy sales rows are still in the doc", len(legacy_sales), 5)
    for name in legacy_sales:
        check(f"{name}: not per-lead copy", cd.uses_per_lead_copy(specs[name]), False)


def test_pick_var_tokens_match_planner_and_dispatch():
    """One send-variable list, three readers: the copy parser must know every
    per-pick variable the planner writes and dispatch sends, or a campaign
    using one stops copy:unmapped_variable at reconcile."""
    from tools.ingest import dispatch
    from tools.planner import models
    check("copy_doc.PICK_VAR_TOKENS == planner WALK_FACT_NAMES",
          tuple(cd.PICK_VAR_TOKENS), tuple(models.WALK_FACT_NAMES))
    check("copy_doc.PICK_VAR_TOKENS == dispatch.PICK_VARS",
          tuple(cd.PICK_VAR_TOKENS), tuple(dispatch.PICK_VARS))
    check("every send variable is a known token",
          set(cd.PICK_VAR_TOKENS) <= cd.KNOWN_TOKENS, True)

TESTS = (
    test_rename_variables_basic,
    test_rename_variables_tolerates_inner_whitespace,
    test_rename_variables_leaves_unknown_tokens_alone,
    test_var_renames_table_is_exactly_three_entries,
    test_strip_signature_drops_the_token_and_its_now_empty_line,
    test_strip_signature_keeps_a_line_with_other_content,
    test_strip_signature_never_touches_a_line_with_no_signature_token,
    test_strip_signature_collapses_blank_runs_and_rstrips,
    test_strip_signature_tolerates_inner_whitespace,
    test_strip_signature_never_invents_a_replacement,
    test_scan_tokens_buckets_known_unmapped_unfillable,
    test_scan_tokens_deduplicates_in_first_seen_order,
    test_scan_tokens_empty_text,
    test_scan_tokens_asserts_on_a_not_yet_renamed_token,
    test_known_and_unfillable_tables_do_not_overlap,
    test_rename_required_vars,
    test_fixture_has_exactly_seven_sections_keyed_by_heading,
    test_fixture_basic_rename_section,
    test_fixture_uneven_variant_counts_per_step,
    test_fixture_paused_status_maps_correctly,
    test_fixture_copy_pending_flag,
    test_fixture_copy_pending_true_only_for_that_one_section,
    test_fixture_personalization_carried_unchanged,
    test_fixture_unknown_status_and_unmapped_token,
    test_fixture_whitespace_tolerant_rename_and_lastname_email,
    test_missing_config_table_raises,
    test_delay_step_count_mismatch_raises,
    test_zero_step_blocks_raises,
    test_zero_variant_step_raises,
    test_parse_never_returns_a_half_built_dict_on_error,
    test_lenient_isolates_one_bad_section_and_keeps_the_good_ones,
    test_lenient_a_bad_section_first_does_not_cost_the_good_one_after_it,
    test_lenient_error_message_is_the_same_carried_by_the_strict_raise,
    test_lenient_on_a_clean_doc_has_no_errors_and_matches_strict,
    test_lenient_an_unnamed_heading_still_raises,
    test_parse_lenient_reads_the_real_doc_with_no_errors,
    test_validate_lines_format,
    test_validate_lines_lists_unmapped_and_unfillable_by_name,
    test_cli_exit_1_on_the_good_fixture_because_it_has_an_unmapped_token,
    test_cli_exit_1_on_a_malformed_doc,
    test_cli_exit_0_on_the_real_doc,
    test_cli_default_path_is_copy_doc_constant,
    test_real_doc_parses_to_35_campaigns,
    test_real_doc_keys_are_exactly_its_35_headings,
    test_real_doc_lane_shape_matches_design_section_3_2,
    test_real_doc_delays_are_after_semantics_never_inverted,
    test_real_doc_renamed_spelling_actually_appears,
    test_real_doc_has_no_leftover_old_spelling_anywhere,
    test_real_doc_never_has_the_signature_token_left_in_a_body,
    test_real_doc_signature_stripped_flag_is_reachable_and_sales_only,
    test_real_doc_sender_counts_and_bcc_present_on_every_campaign,
    test_scan_tokens_default_args_are_unchanged_for_existing_callers,
    test_sender_first_name_unmapped_by_default_known_under_linkedin,
    test_linkedin_fixture_has_exactly_eight_sections_keyed_by_heading,
    test_linkedin_fixture_no_note_sections_have_blank_request_and_no_note,
    test_linkedin_fixture_note_sections_have_a_real_note,
    test_linkedin_fixture_no_delay_labels_default_to_0_3_7_0,
    test_linkedin_fixture_explicit_delay_labels_shift_onto_the_prior_message,
    test_linkedin_fixture_approval_markers_cover_all_three_states,
    test_linkedin_fixture_note_chars_320_over_the_cap_parser_only_reports,
    test_linkedin_fixture_unfillable_and_unmapped_tokens,
    test_linkedin_fixture_copy_pending_flag,
    test_linkedin_fixture_two_message_section_stays_valid_with_delays_0_3_0,
    test_linkedin_fixture_tokens_accumulate_across_the_whole_section,
    test_linkedin_fixture_bogus_stat_bullets_are_ignored_by_the_parser,
    test_linkedin_lenient_isolates_bad_sections_and_keeps_the_good_one,
    test_linkedin_parse_strict_raises_on_the_bad_fixture,
    test_linkedin_an_unnamed_heading_still_raises_even_lenient,
    test_linkedin_non_li_sections_are_discarded_without_error,
    test_linkedin_validate_lines_format,
    test_linkedin_cli_exit_1_on_the_good_fixture_because_it_has_an_unmapped_token,
    test_linkedin_cli_exit_1_on_a_malformed_doc,
    test_linkedin_cli_exit_0_on_the_real_doc,
    test_linkedin_cli_bare_validate_reads_the_linkedin_constant,
    test_linkedin_cli_default_path_is_the_linkedin_constant,
    test_linkedin_cli_without_the_flag_uses_the_old_parser_and_default_path,
    test_real_linkedin_doc_has_exactly_12_sections_lane_x_sender_x_note,
    test_real_linkedin_doc_every_section_has_3_messages_with_delays_0_3_0,
    test_real_linkedin_doc_no_note_sections_have_no_note,
    test_real_linkedin_doc_note_and_no_note_differ_only_in_the_request,
    test_real_linkedin_doc_every_message_1_opens_with_the_hook,
    test_real_linkedin_doc_note_sections_stay_under_the_character_cap,
    test_real_linkedin_doc_has_no_unmapped_tokens_anywhere,
    test_real_linkedin_doc_every_section_is_approved,
    test_linkedin_parse_lenient_reads_the_good_fixture_with_no_errors,
    test_wpu8_max_variants_constant_is_3,
    test_wpu8_real_linkedin_doc_variant_counts_all_1_and_descriptor_line_ignored,
    test_wpu8_good_fixture_variant_counts_per_section,
    test_wpu8_bodies_0_is_body_identity_across_both_fixtures_and_the_real_doc,
    test_wpu8_good_fixture_variants_carry_the_same_token_set_as_variant_1,
    test_wpu8_good_fixture_token_accumulated_once_though_every_variant_carries_it,
    test_wpu8_good_fixture_collision_variant_colon_descriptor_never_becomes_a_variant,
    test_wpu8_linkedin_validate_lines_carries_the_variants_term_after_delays,
    test_wpu8_bad_fixture_strict_parse_raises,
    test_wpu8_bad_lenient_isolates_all_seven_and_keeps_the_keeper,
    test_wpu8_bad_keeper_section_parses_with_a_real_variant,
    test_wpu8_variant_more_than_max_raises_with_the_constant_named,
    test_wpu8_module_still_has_no_forbidden_imports_after_the_variants_extension,
    test_module_imports_stdlib_and_dataclasses_only,
    test_module_makes_no_network_calls_by_construction,
    test_dataclasses_are_frozen,
    test_var_re_matches_the_documented_shape,
    test_copy_pending_constant_is_the_literal_string,
    test_pick_var_tokens_match_planner_and_dispatch,
    test_per_lead_tokens_are_known_and_match_sales_send,
    test_uses_per_lead_copy,
    test_real_doc_four_magnet_sections_parse_as_per_lead_copy,
)


def main(argv: list[str] | None = None) -> int:
    for fn in TESTS:
        fn()

    if FAILURES:
        print(f"{len(FAILURES)} FAILED\n")
        for f in FAILURES:
            print(f"  - {f}\n")
        return 1
    print(f"all {len(TESTS)} copy_doc (WP12 U1) tests passed")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
