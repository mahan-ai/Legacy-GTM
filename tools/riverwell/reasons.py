"""The closed reason vocabulary for tools/riverwell's seller batches
(tools/CLAUDE.md, the ledger law). Data only. A new way to drop a row means
adding its code here first; an unknown code raises `LedgerError`
(tools/ingest/ledger.py).

Stages of `python3 -m tools.riverwell.sellers`:
  screen  every row of Mahan's 5 project tabs
  pick    the rows that passed screen, in pick order (company by company)
  check   the built rows of a batch (code rules + checker-agent verdicts)
  send    the rows of a checked batch
"""
from __future__ import annotations

# Template variables (single braces in the Templates tab). A variable with no
# value for a row holds that row with `hold_<variable>`.
VARIABLES = ("first_name", "company", "staff", "years", "range", "band",
             "what_they_do", "city", "state", "title")

SCREEN = frozenset({
    "template_refused",   # the project's template is missing, not approved (real mode) or broken
    "no_email",           # no Email in Mahan's row
    "flagged",            # "Check before sending" is not empty
    "in_tab",             # contact id or email already in the mode's tab (Contacts real, Dev dev)
})

PICK = frozenset({
    "quota_full",         # the project already has --per-project rows built (never looked up)
    "company_in_batch",   # a colleague at the same domain is already built in this batch
    "duplicate_email",    # the same address is already built in this batch
    "in_smartlead",       # the address is already in a Smartlead campaign (Nairon or Riverwell)
    "colleague_pending",  # a colleague at the domain is in the tab but no opener has gone out yet
    "colleague_recent",   # the first opener at the domain is less than 7 days old
    "colleague_replied",  # somebody at the domain replied
} | {f"hold_{v}" for v in VARIABLES})

CHECK = frozenset({
    "em_dash",            # an em dash anywhere
    "en_dash",            # an en dash used as a dash (anything but digit-digit)
    "brace",              # a { or } left in subject or body
    "no_company_name",    # the short company name is not in the email
    "full_company_name",  # the full legal name is in the email when it differs from the short one
    "foreign_figure",     # a dollar figure that is not one of the project's own range values
    "staff_mismatch",     # a staff number that is not the row's staff (or the project's band)
    "years_mismatch",     # years in business / founding year not the row's
    "opt_out_line",       # unsubscribe / reply stop / opt out / "not a fit?" style line
    "not_signed_luka",    # email 1 or 2 is not signed Luka
    "empty_subject",      # subject is blank
    "empty_body",         # email 1 or 2 is blank
    "agent_fail",         # the checker agent's verdict failed the row
    "unchecked",          # no checker-agent verdict for the row (not sendable)
})

SEND = frozenset({
    "not_passed",         # the row's check result is not pass
    "over_limit",         # past this run's cap (10 in dev mode, or --limit)
    "held_by_owner",      # Mahan held the row after the check (sellers_csv send --hold FILE)
    "in_smartlead",       # the recipient is already in a Smartlead campaign
    "add_refused",        # Smartlead did not accept the lead
    "flagged_since_build",  # Mahan filled "Check before sending" after the batch was built
    "changed_since_build",  # the row is gone from Mahan's tab, or its email is no longer the one built
})

SELLERS_REASONS: dict[str, frozenset[str]] = {
    "screen": SCREEN, "pick": PICK, "check": CHECK, "send": SEND,
}
