"""
Tests for `tools/ingest/canary.py` — `is_e2e`/`is_canary` (F22). Fixtures
only, no network.

    python3 -m tools.ingest.test_canary
"""
from __future__ import annotations

import sys

from .canary import CANARY_COMPANY_NAME, E2E_ADDRESS_RE, is_canary, is_e2e
from .canary import main as canary_main
from .canary import selftest as canary_selftest

FAILURES: list[str] = []


def check(label: str, got, want) -> None:
    if got != want:
        FAILURES.append(f"{label}\n     got  {got!r}\n     want {want!r}")


def test_canary_company_name_is_the_fixed_string():
    check("CANARY_COMPANY_NAME", CANARY_COMPANY_NAME, "Nairon E2E Canary")


def test_is_e2e_accepts_every_allowed_domain():
    for domain in ("naironapp.com", "naironteam.com", "naironworks.com", "getnairon.com"):
        check(f"is_e2e accepts {domain}", is_e2e(f"a+e2e-x@{domain}"), True)


def test_is_e2e_rejects_a_disallowed_domain():
    check("is_e2e rejects naironai.com (not in the allowed list)",
          is_e2e("a+e2e-x@naironai.com"), False)
    check("is_e2e rejects a plain gmail address", is_e2e("a+e2e-x@gmail.com"), False)


def test_is_e2e_requires_the_e2e_dash_marker():
    check("no +e2e- marker at all", is_e2e("a@naironapp.com"), False)
    check("a different +tag- marker", is_e2e("a+test-x@naironapp.com"), False)


def test_is_e2e_slug_length_bounds():
    check("empty slug (just 'e2e-' then '@') is rejected",
          is_e2e("a+e2e-@naironapp.com"), False)
    check("a 1-char slug is accepted", is_e2e("a+e2e-x@naironapp.com"), True)
    check("a 48-char slug is accepted", is_e2e("a+e2e-" + "x" * 48 + "@naironapp.com"), True)
    check("a 49-char slug is rejected", is_e2e("a+e2e-" + "x" * 49 + "@naironapp.com"), False)


def test_is_e2e_is_case_insensitive():
    check("upper-case local part and domain still match",
          is_e2e("BOB.SMITH+E2E-S1-001@NAIRONAPP.COM"), True)


def test_is_e2e_none_and_blank_are_false():
    check("None email", is_e2e(None), False)
    check("blank email", is_e2e(""), False)
    check("whitespace-only email", is_e2e("   "), False)


def test_e2e_address_re_matches_the_documented_pattern():
    check("E2E_ADDRESS_RE.pattern", E2E_ADDRESS_RE.pattern,
          r"^[a-z.]+\+e2e-[a-z0-9-]{1,48}@(naironapp|naironteam|naironworks|getnairon)\.com$")


def test_is_canary_requires_both_e2e_and_the_canary_company():
    check("e2e email + canary company -> True",
          is_canary("bob+e2e-s1-001@naironapp.com", "Nairon E2E Canary"), True)
    check("e2e email + a real company -> False (never swept into a canary cleanup)",
          is_canary("bob+e2e-s1-001@naironapp.com", "Acme Property Management"), False)
    check("a real email + the canary company name -> False",
          is_canary("bob@acmepm.com", "Nairon E2E Canary"), False)
    check("neither -> False",
          is_canary("bob@acmepm.com", "Acme Property Management"), False)


def test_is_canary_company_name_is_exact_and_case_sensitive():
    check("lower-cased company name does not match",
          is_canary("bob+e2e-s1-001@naironapp.com", "nairon e2e canary"), False)
    check("a superstring of the company name does not match",
          is_canary("bob+e2e-s1-001@naironapp.com", "Nairon E2E Canary, LLC"), False)
    check("surrounding whitespace on the company name is tolerated",
          is_canary("bob+e2e-s1-001@naironapp.com", "  Nairon E2E Canary  "), True)


def test_is_canary_none_inputs_are_false_not_an_exception():
    check("None email, real company name", is_canary(None, CANARY_COMPANY_NAME), False)
    check("real email, None company", is_canary("bob+e2e-s1-001@naironapp.com", None), False)
    check("both None", is_canary(None, None), False)


def test_selftest_function_passes_with_zero_failures():
    check("canary.selftest() returns no failures", canary_selftest(), [])


def test_cli_selftest_exits_0_and_prints_the_pass_line():
    import contextlib
    import io
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        rc = canary_main(["--selftest"])
    check("exit code", rc, 0)
    check("pass line printed", "canary selftest: all checks passed" in buf.getvalue(), True)


def test_cli_with_no_flag_prints_help_and_exits_1():
    import contextlib
    import io
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        rc = canary_main([])
    check("exit code with no flag", rc, 1)


TESTS = (
    test_canary_company_name_is_the_fixed_string,
    test_is_e2e_accepts_every_allowed_domain,
    test_is_e2e_rejects_a_disallowed_domain,
    test_is_e2e_requires_the_e2e_dash_marker,
    test_is_e2e_slug_length_bounds,
    test_is_e2e_is_case_insensitive,
    test_is_e2e_none_and_blank_are_false,
    test_e2e_address_re_matches_the_documented_pattern,
    test_is_canary_requires_both_e2e_and_the_canary_company,
    test_is_canary_company_name_is_exact_and_case_sensitive,
    test_is_canary_none_inputs_are_false_not_an_exception,
    test_selftest_function_passes_with_zero_failures,
    test_cli_selftest_exits_0_and_prints_the_pass_line,
    test_cli_with_no_flag_prints_help_and_exits_1,
)


def main(argv: list[str] | None = None) -> int:
    for fn in TESTS:
        fn()

    if FAILURES:
        print(f"{len(FAILURES)} FAILED\n")
        for f in FAILURES:
            print(f"  - {f}\n")
        return 1
    print(f"all {len(TESTS)} canary tests passed")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
