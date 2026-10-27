"""
Canary identification (sales hook x magnet phase 1, F22; CONTEXT.md §3.1,
§3.14). A canary is the synthetic end-to-end exerciser: a person at the
`Nairon E2E Canary` company whose email matches the e2e seed-address shape.
Every canary-only code path (`sales_campaigns canary-clean`, the
`daily_review`/`batch_log` exclusions, the preflight exemptions) checks
`is_canary`, never `is_e2e` alone — an e2e-shaped address could in theory
exist at a real company (a typo, a copy-paste), and that is still a real
send target, never to be swept up by a canary-only cleanup.

This module has its own copy of the address shape and merges BEFORE W4's
`tools/ingest/sales_send.py` (CONTEXT.md §4.2: "its first commit, merged
before W4"), so `sales_send` imports `E2E_ADDRESS_RE`/`is_e2e` from here
rather than this module ever importing anything from `sales_send` — no
cycle, and no dependency on a module that doesn't exist yet. stdlib only,
relative imports only (Lambda-safe): both Lambdas import this.

    python3 -m tools.ingest.canary --selftest
"""
from __future__ import annotations

import argparse
import re
import sys

# The company every canary person belongs to (CONTEXT.md §3.14 "Canaries").
CANARY_COMPANY_NAME = "Nairon E2E Canary"

# CONTEXT.md §3.1: `^[a-z.]+\+e2e-[a-z0-9-]{1,48}@(naironapp|naironteam|naironworks|getnairon)\.com$`
E2E_ADDRESS_RE = re.compile(
    r"^[a-z.]+\+e2e-[a-z0-9-]{1,48}@(naironapp|naironteam|naironworks|getnairon)\.com$"
)


def is_e2e(email: str | None) -> bool:
    """True when `email` matches the e2e seed-address shape. The regex is
    lowercase-only by design (every real seed is written lowercase); the
    whole address is lowercased first so a hand-typed `Bob+E2E-...` still
    matches, the same tolerance `is_role_mailbox`/`same_company` give
    elsewhere in this package."""
    return bool(E2E_ADDRESS_RE.match(str(email or "").strip().lower()))


def is_canary(email: str | None, company_name: str | None) -> bool:
    """True only when BOTH hold: the email is an e2e seed, and the company
    is exactly `CANARY_COMPANY_NAME` (case-sensitive: this is a fixed
    Attio company record's name, never a loose match). Either alone is
    not enough — a real person's address is never swept into a canary-only
    cleanup just because it happens to look like a seed, and an e2e-shaped
    address at a real company (never created by this loop, but not this
    function's job to assume) is not waved through as a canary either."""
    return is_e2e(email) and str(company_name or "").strip() == CANARY_COMPANY_NAME


def selftest() -> list[str]:
    """Fixtures only, no network. Returns the list of failure strings (empty
    = all passed) — the `tools.test_all` discovery pattern this repo's
    `--selftest` modules (chase.py, dev_relay.py) share."""
    failures: list[str] = []

    def check(label: str, got, want) -> None:
        if got != want:
            failures.append(f"{label}\n     got  {got!r}\n     want {want!r}")

    cases = [
        ("bob.smith+e2e-s1-001@naironapp.com", "Nairon E2E Canary", True),
        ("bob.smith+e2e-s1-001@naironapp.com", "Acme Property Management", False),
        ("bob.smith@naironapp.com", "Nairon E2E Canary", False),          # no +e2e- slug
        ("bob+e2e-s1-001@getnairon.com", "Nairon E2E Canary", True),
        ("bob+e2e-s1-001@naironteam.com", "Nairon E2E Canary", True),
        ("bob+e2e-s1-001@naironworks.com", "Nairon E2E Canary", True),
        ("bob+e2e-s1-001@gmail.com", "Nairon E2E Canary", False),         # not an allowed domain
        ("BOB.SMITH+E2E-S1-001@NAIRONAPP.COM", "Nairon E2E Canary", True),  # case-insensitive
        (None, "Nairon E2E Canary", False),
        ("bob+e2e-s1-001@naironapp.com", None, False),
        ("bob+e2e-s1-001@naironapp.com", "", False),
        ("bob+e2e-s1-001@naironapp.com", "nairon e2e canary", False),    # case-sensitive
        ("bob+e2e-s1-001@naironapp.com", "Nairon E2E Canary ", True),    # whitespace is stripped
        ("bob+e2e-s1-001@naironapp.com", "Nairon E2E Canary, LLC", False),  # exact name only
        ("alice+e2e-x@naironapp.com", "Nairon E2E Canary", True),        # shortest legal slug
    ]
    for email, company, want in cases:
        got = is_canary(email, company)
        check(f"is_canary({email!r}, {company!r})", got, want)

    check("is_e2e: bare +e2e- with no slug does not match (needs 1-48 chars)",
          is_e2e("bob+e2e-@naironapp.com"), False)
    check("is_e2e: no leading local-part segment does not match",
          is_e2e("+e2e-x@naironapp.com"), False)
    check("is_e2e: a disallowed domain does not match even with a good slug",
          is_e2e("bob+e2e-s1-001@naironai.com"), False)
    check("is_e2e: an upper-case local part is still e2e (case folded)",
          is_e2e("Bob.Smith+E2E-s1-001@NaironApp.com"), True)
    check("is_e2e: a slug over 48 chars does not match",
          is_e2e("bob+e2e-" + ("x" * 49) + "@naironapp.com"), False)
    check("is_e2e: a slug of exactly 48 chars matches",
          is_e2e("bob+e2e-" + ("x" * 48) + "@naironapp.com"), True)

    return failures


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python3 -m tools.ingest.canary", description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--selftest", action="store_true", help="fixtures only, no network")
    args = parser.parse_args(argv)
    if args.selftest:
        failures = selftest()
        if failures:
            print(f"{len(failures)} FAILURE(S)")
            for f in failures:
                print(f"- {f}")
            return 1
        print("canary selftest: all checks passed")
        return 0
    parser.print_help()
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
